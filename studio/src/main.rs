//! yev-studio CLI: `serve` (Studio web IDE + HTTP registry) and
//! `publish` (push a package to a registry over HTTP).

use std::net::{IpAddr, TcpListener};
use std::path::PathBuf;
use std::process::ExitCode;
use yev_studio::studio::discover_yevc;
use yev_studio::{serve, App, Config};

const VERSION: &str = env!("CARGO_PKG_VERSION");

fn usage() -> &'static str {
    "yev-studio — YEV Studio web IDE + HTTP package registry\n\
     \n\
     usage:\n\
     \x20 yev-studio serve [--host 127.0.0.1] [--port 7878]\n\
     \x20                  [--registry <dir>] [--no-registry]\n\
     \x20                  [--token <token> | --token-env <VAR>]\n\
     \x20                  [--allow-anonymous-publish] [--allow-host <name>] [--yevc <path>] [--lang ar|en]\n\
     \x20 yev-studio publish <project-dir> <registry-url>\n\
     \x20                    [--token <token> | --token-env <VAR>]\n\
     \x20                    [--yevc <path>] [--no-check] [--sign-key <file>]\n\
     \x20 yev-studio --help | --version\n\
     \n\
     serve: Studio at http://<host>:<port>/ and the registry API under\n\
     /packages (default registry dir ./yev-registry, created if missing).\n\
     Point yevc at it with YEV_REGISTRY=http://<host>:<port> so that\n\
     `yevc add` and `import \"pkg:name\"` download over HTTP with\n\
     SHA-256 verification. Publishing needs the bearer token when one\n\
     is configured; without a token only loopback publishers are\n\
     accepted, and binding a non-loopback host without a token is\n\
     refused unless --allow-anonymous-publish is given.\n\
     \n\
     Studio UI language: Arabic (RTL) by default; --lang en (or\n\
     YEV_STUDIO_LANG=en) defaults to English (LTR). The in-page\n\
     selector overrides either and persists in the browser.\n\
     \n\
     publish: checks the package with yevc (unless --no-check), then\n\
     POSTs it to the registry. Versions are immutable (409 on repeat).\n\
     --sign-key <file> (or YEV_SIGNING_KEY_FILE) Ed25519-signs the\n\
     package; create a key with `yevc keygen <file>`. The registry\n\
     verifies the signature and clients verify it before caching.\n"
}

struct Args {
    positional: Vec<String>,
    flags: Vec<(String, Option<String>)>,
}

fn parse_args(args: &[String], valued: &[&str], boolean: &[&str]) -> Result<Args, String> {
    let mut parsed = Args {
        positional: Vec::new(),
        flags: Vec::new(),
    };
    let mut i = 0;
    while i < args.len() {
        let arg = &args[i];
        if let Some(flag) = arg.strip_prefix("--") {
            let (name, inline) = match flag.split_once('=') {
                Some((n, v)) => (n, Some(v.to_string())),
                None => (flag, None),
            };
            if valued.contains(&name) {
                let value = match inline {
                    Some(v) => v,
                    None => {
                        i += 1;
                        args.get(i)
                            .cloned()
                            .ok_or_else(|| format!("--{name} takes a value"))?
                    }
                };
                parsed.flags.push((name.to_string(), Some(value)));
            } else if boolean.contains(&name) {
                if inline.is_some() {
                    return Err(format!("--{name} takes no value"));
                }
                parsed.flags.push((name.to_string(), None));
            } else {
                return Err(format!("unknown flag --{name}"));
            }
        } else {
            parsed.positional.push(arg.clone());
        }
        i += 1;
    }
    Ok(parsed)
}

impl Args {
    fn flag(&self, name: &str) -> Option<&str> {
        self.flags
            .iter()
            .find(|(n, _)| n == name)
            .and_then(|(_, v)| v.as_deref())
    }
    fn has(&self, name: &str) -> bool {
        self.flags.iter().any(|(n, _)| n == name)
    }
    fn token(&self) -> Result<Option<String>, String> {
        match (self.flag("token"), self.flag("token-env")) {
            (Some(_), Some(_)) => Err("pass only one of --token and --token-env".into()),
            (Some(token), None) => {
                if token.is_empty() {
                    Err("--token must not be empty".into())
                } else {
                    Ok(Some(token.to_string()))
                }
            }
            (None, Some(var)) => std::env::var(var)
                .map(Some)
                .map_err(|_| format!("environment variable {var} (from --token-env) is not set")),
            (None, None) => Ok(None),
        }
    }
}

fn cmd_serve(args: &[String]) -> Result<(), String> {
    let args = parse_args(
        args,
        &[
            "host", "port", "registry", "token", "token-env",
            "yevc", "allow-host", "lang",
        ],
        &["no-registry", "allow-anonymous-publish"],
    )?;
    if !args.positional.is_empty() {
        return Err(format!(
            "serve takes no positional arguments (got `{}`)",
            args.positional[0]
        ));
    }
    let host = args.flag("host").unwrap_or("127.0.0.1");
    let ip: IpAddr = host
        .parse()
        .map_err(|_| format!("--host `{host}` is not an IP address"))?;
    let port: u16 = args
        .flag("port")
        .unwrap_or("7878")
        .parse()
        .map_err(|_| "invalid --port".to_string())?;
    let token = args.token()?;
    if args.flag("token").is_some() {
        eprintln!("warning: --token is visible in process listings; prefer --token-env <VAR>");
    }
    let mut allowed_hosts: Vec<String> = args
        .flags
        .iter()
        .filter(|(name, _)| name == "allow-host")
        .filter_map(|(_, value)| value.clone())
        .collect();
    allowed_hosts.push(ip.to_string());
    let allow_anonymous = args.has("allow-anonymous-publish");
    if !ip.is_loopback() && token.is_none() && !allow_anonymous {
        return Err(
            "refusing to bind a non-loopback host without a publish token: \
             pass --token/--token-env, or --allow-anonymous-publish if you \
             really want anyone on the network to publish (and note Studio \
             run executes code, so a public bind is dangerous)"
                .into(),
        );
    }
    let registry_dir = if args.has("no-registry") {
        if args.flag("registry").is_some() {
            return Err("pass only one of --registry and --no-registry".into());
        }
        None
    } else {
        let dir = PathBuf::from(args.flag("registry").unwrap_or("yev-registry"));
        std::fs::create_dir_all(&dir)
            .map_err(|e| format!("cannot create registry directory {}: {e}", dir.display()))?;
        Some(dir)
    };
    // Closure67-a: Studio UI default language.
    let ui_lang = match args.flag("lang") {
        Some(lang @ ("ar" | "en")) => lang.to_string(),
        Some(other) => {
            return Err(format!("--lang `{other}` is not supported; use ar or en"));
        }
        None => match std::env::var("YEV_STUDIO_LANG") {
            Ok(lang) if lang == "ar" || lang == "en" => lang,
            Ok(other) => {
                return Err(format!(
                    "YEV_STUDIO_LANG `{other}` is not supported; use ar or en"
                ));
            }
            Err(_) => "ar".to_string(),
        },
    };
    let yevc = discover_yevc(args.flag("yevc").map(PathBuf::from).as_deref());
    let listener =
        TcpListener::bind((ip, port)).map_err(|e| format!("cannot bind {ip}:{port}: {e}"))?;
    let addr = listener.local_addr().unwrap();
    println!("YEV Studio:  http://{addr}/");
    match &registry_dir {
        Some(dir) => {
            println!(
                "Registry:    http://{addr}/packages  (dir: {})",
                dir.display()
            );
            println!("Use it:      YEV_REGISTRY=http://{addr} yevc add <project> <name> <version>");
            println!(
                "Publish:     yev-studio publish <project> http://{addr}{}",
                if token.is_some() {
                    " --token <token>"
                } else {
                    ""
                }
            );
        }
        None => println!("Registry:    disabled (--no-registry)"),
    }
    if token.is_none() && registry_dir.is_some() {
        println!(
            "Note: no publish token configured; only loopback publishers are accepted{}",
            if allow_anonymous {
                " (anonymous publish explicitly allowed)"
            } else {
                ""
            }
        );
    }
    println!("yevc:        {}", yevc.display());
    println!("UI language: {ui_lang} (selector in the page overrides)");
    serve(
        listener,
        App::new(Config {
            registry_dir,
            token,
            allow_anonymous_publish: allow_anonymous,
            yevc,
            allowed_hosts,
        })
        .with_ui_lang(&ui_lang),
    );
    Ok(())
}

fn cmd_publish(args: &[String]) -> Result<(), String> {
    let args = parse_args(
        args,
        &["token", "token-env", "yevc", "sign-key"],
        &["no-check"],
    )?;
    if args.positional.len() != 2 {
        return Err("publish takes <project-dir> <registry-url>".into());
    }
    let token = args.token()?;
    let yevc = if args.has("no-check") {
        None
    } else {
        Some(discover_yevc(
            args.flag("yevc").map(PathBuf::from).as_deref(),
        ))
    };
    let sign_key = args
        .flag("sign-key")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("YEV_SIGNING_KEY_FILE").map(PathBuf::from));
    let summary = yev_studio::publish::publish_project(
        &PathBuf::from(&args.positional[0]),
        &args.positional[1],
        token.as_deref(),
        yevc.as_ref(),
        sign_key.as_deref(),
    )?;
    println!("{summary}");
    Ok(())
}

fn main() -> ExitCode {
    let argv: Vec<String> = std::env::args().collect();
    let Some(cmd) = argv.get(1).map(|s| s.as_str()) else {
        eprint!("{}", usage());
        return ExitCode::from(2);
    };
    let result = match cmd {
        "--help" | "-h" | "help" => {
            print!("{}", usage());
            return ExitCode::SUCCESS;
        }
        "--version" | "-V" | "version" => {
            println!("yev-studio {VERSION}");
            return ExitCode::SUCCESS;
        }
        "serve" => cmd_serve(&argv[2..]),
        "publish" => cmd_publish(&argv[2..]),
        other => Err(format!("unknown command `{other}`")),
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("yev-studio: {e}");
            ExitCode::from(2)
        }
    }
}
