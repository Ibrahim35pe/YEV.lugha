//! YEV Studio + HTTP package registry server.
//!
//! One process serves both:
//! - `/` — the Studio web IDE (edit / check / format / run via yevc)
//! - `/api/health|check|format|build|test|run` — Studio JSON API
//! - `/packages/...` — package registry API (when a registry
//!   directory is configured), consumed by `yevc` itself when
//!   `YEV_REGISTRY=http://...` and by `yev-studio publish`.

pub mod base64;
pub mod build_plan;
pub mod designer;
pub mod hash;
pub mod http;
pub mod json;
pub mod local_registry;
pub mod mui_preview;
pub mod publish;
pub mod registry;
pub mod sign;
pub mod studio;
pub mod tools_client;

use http::{Request, Response};
use registry::Registry;
use std::path::PathBuf;
use std::sync::Arc;
use studio::Studio;

pub struct Config {
    /// Registry directory; `None` disables the /packages API.
    pub registry_dir: Option<PathBuf>,
    /// Bearer token required to publish. Without one, publishing is
    /// loopback-only unless `allow_anonymous_publish` is set.
    pub token: Option<String>,
    pub allow_anonymous_publish: bool,
    /// Path to the yevc binary used by Studio check/format/run.
    pub yevc: PathBuf,
    /// Extra Host header values allowed besides loopback names/IPs
    /// and the bind IP supplied by the CLI. This is the DNS
    /// rebinding guard: a browser page resolving an attacker name
    /// to 127.0.0.1 still sends that attacker name in Host.
    pub allowed_hosts: Vec<String>,
}

pub struct App {
    studio: Studio,
    registry: Option<Registry>,
    allowed_hosts: Vec<String>,
    /// Default Studio UI language: "ar" (RTL) or "en"
    /// (LTR). The page's own selector (persisted in
    /// localStorage, or `?lang=`) overrides this.
    ui_lang: String,}

fn host_name(host: &str) -> String {
    let host = host.trim();
    if let Some(rest) = host.strip_prefix('[') {
        return rest.split(']').next().unwrap_or("").to_ascii_lowercase();
    }
    host.rsplit_once(':')
        .filter(|(_, port)| !port.is_empty() && port.chars().all(|c| c.is_ascii_digit()))
        .map(|(name, _)| name)
        .unwrap_or(host)
        .trim_end_matches('.')
        .to_ascii_lowercase()
}

fn host_allowed(request: &Request, allowed_hosts: &[String]) -> bool {
    let Some(host) = request.header("host") else {
        return false;
    };
    let name = host_name(host);
    if matches!(name.as_str(), "localhost" | "127.0.0.1" | "::1") {
        return true;
    }
    if let Ok(ip) = name.parse::<std::net::IpAddr>() {
        if ip.is_loopback() {
            return true;
        }
    }
    allowed_hosts.iter().any(|allowed| host_name(allowed) == name)
}

impl App {
    pub fn new(config: Config) -> App {
        App {
            studio: Studio::new(
                config.yevc,
                config.token.clone(),
                config.registry_dir.clone(),
            ),
            allowed_hosts: config.allowed_hosts,
            registry: config.registry_dir.map(|dir| Registry {
                dir,
                token: config.token,
                allow_anonymous_publish: config.allow_anonymous_publish,
            }),
            ui_lang: "ar".to_string(),
        }
    }

    /// Closure67-a: set the default Studio UI language
    /// ("en" for English LTR, anything else Arabic RTL).
    pub fn with_ui_lang(mut self, lang: &str) -> App {
        self.ui_lang = if lang == "en" { "en" } else { "ar" }.to_string();
        self
    }

    fn ui_html(&self) -> Vec<u8> {
        if self.ui_lang == "en" {
            studio::UI_HTML
                .replacen(
                    "<html lang=\"ar\" dir=\"rtl\">",
                    "<html lang=\"en\" dir=\"ltr\">",
                    1,
                )
                .into_bytes()
        } else {
            studio::UI_HTML.as_bytes().to_vec()
        }
    }

    pub fn handle(&self, request: &Request) -> Response {
        if !host_allowed(request, &self.allowed_hosts) {
            return Response::error(
                403,
                "Host header is not allowed for this Studio server (DNS rebinding guard); use localhost/127.0.0.1 or start with --allow-host <name>",
            );
        }
        let segments = match request.segments() {
            Ok(s) => s,
            Err(e) => return Response::error(400, &e),
        };
        match segments.first().map(|s| s.as_str()) {
            None => {
                if matches!(request.method.as_str(), "GET" | "HEAD") {
                    Response::text(200, "text/html; charset=utf-8", self.ui_html())
                } else {
                    Response::error(405, "method not allowed")
                }
            }
            Some("api") => self.studio.handle_api(request, &segments),
            Some("packages") => match &self.registry {
                Some(registry) => registry.handle(request, &segments),
                None => Response::error(
                    404,
                    "registry is not enabled on this server; start with --registry <dir>",
                ),
            },
            Some("favicon.ico") => Response::text(404, "text/plain", Vec::new()),
            _ => Response::error(404, "not found (Studio at /, registry at /packages)"),
        }
    }
}

/// Serve `app` on `listener` forever (one thread per connection).
pub fn serve(listener: std::net::TcpListener, app: App) {
    let app = Arc::new(app);
    http::serve(listener, move |request| app.handle(request));
}
