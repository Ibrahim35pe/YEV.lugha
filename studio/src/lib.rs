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
pub mod publish;
pub mod registry;
pub mod sign;
pub mod studio;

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
}

pub struct App {
    studio: Studio,
    registry: Option<Registry>,
}

impl App {
    pub fn new(config: Config) -> App {
        App {
            studio: Studio {
                jobs: std::sync::Arc::new(std::sync::Mutex::new(std::collections::HashMap::new())),
                yevc: config.yevc,
                token: config.token.clone(),
            },
            registry: config.registry_dir.map(|dir| Registry {
                dir,
                token: config.token,
                allow_anonymous_publish: config.allow_anonymous_publish,
            }),
        }
    }

    pub fn handle(&self, request: &Request) -> Response {
        let segments = match request.segments() {
            Ok(s) => s,
            Err(e) => return Response::error(400, &e),
        };
        match segments.first().map(|s| s.as_str()) {
            None => {
                if matches!(request.method.as_str(), "GET" | "HEAD") {
                    Response::text(
                        200,
                        "text/html; charset=utf-8",
                        studio::UI_HTML.as_bytes().to_vec(),
                    )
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
