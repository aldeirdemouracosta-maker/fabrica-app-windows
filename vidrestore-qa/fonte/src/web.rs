use super::*;
use std::sync::mpsc;
use tiny_http::{Header, Request, Response, Server};
type Jobs = Arc<Mutex<Vec<Job>>>;
fn home() -> String {
    env::var("HOME")
        .or_else(|_| env::var("USERPROFILE"))
        .unwrap_or(".".into())
}
fn api(req: &mut Request, jobs: &Jobs, tx: &mpsc::Sender<(Job, Config)>) -> Result<Value> {
    let u = req.url().to_owned();
    let (path, q) = u.split_once('?').unwrap_or((&u, ""));
    let file = urlencoding::decode(q.strip_prefix("path=").unwrap_or(""))?;
    match (req.method().as_str(), path) {
        ("GET", "/api/meta") => {
            Ok(json!({"defaults":Config::default(),"profiles":config::profiles(),"home":home()}))
        }
        ("GET","/api/machine")=>Ok(preview::machine()), ("GET", "/api/doctor") => Ok(doctor()),
        ("GET", "/api/probe") => video::probe(Path::new(file.as_ref())),
        ("GET", "/api/ls") => {
            let p = fs::canonicalize(if file.is_empty() {
                home()
            } else {
                file.to_string()
            })?;
            let mut items = vec![];
            for e in p.read_dir()?.flatten() {
                let name = e.file_name().to_string_lossy().to_string();
                let f = e.path();
                if name.starts_with('.')
                    || (!f.is_dir()
                        && !"mp4 mkv avi mov mpg mpeg webm ts vob m4v flv wmv mts m2ts dv 3gp"
                            .split_whitespace()
                            .any(|x| x.eq_ignore_ascii_case(ext(&f))))
                {
                    continue;
                }
                items.push(json!({"name":name,"dir":f.is_dir(),"size":e.metadata().map(|m|m.len()).unwrap_or(0)}))
            }
            items.sort_by_key(|v| (v["dir"] != true, v["name"].to_string()));
            Ok(json!({"path":p,"parent":p.parent().unwrap_or(&p),"entries":items}))
        }
        ("GET", "/api/jobs") => Ok(Value::Array(
            jobs.lock()
                .unwrap()
                .iter()
                .rev()
                .map(|j| j.lock().unwrap().clone())
                .collect(),
        )),
        ("POST", "/api/jobs"|"/api/preview") => { let preview=path=="/api/preview";
            let mut c: Config = serde_json::from_reader(req.as_reader().take(65536))?;
            if preview {c.output=std::env::temp_dir().join(format!("fluxo-prev-{}-{}.mp4",std::process::id(),jobs.lock().unwrap().len())).to_string_lossy().into_owned();c.overwrite=false;c.audio_clean=0;} c.prepare(true)?;
            let mut list = jobs.lock().unwrap();
            ensure!(
                !list.iter().any(|j| {
                    let j = j.lock().unwrap();
                    j["output"] == c.output
                        && (j["status"] == "na fila" || j["status"] == "executando")
                }),
                "Saída já está na fila"
            );
            let v = json!({"preview":preview,"id":list.len()+1,"name":Path::new(&c.input).file_name().unwrap().to_string_lossy(),"status":"na fila","progress":{"fraction":0},"output":c.output,"log":[]});
            let j = Arc::new(Mutex::new(v.clone()));
            list.push(j.clone());
            tx.send((j, c))
                .map_err(|_| anyhow::anyhow!("Fila indisponível"))?;
            Ok(v)
        }
        ("POST", p) if p.starts_with("/api/jobs/") && p.ends_with("/cancel") => {
            let id = p[10..].trim_end_matches("/cancel").parse::<usize>()?;
            let list = jobs.lock().unwrap();
            let mut j = list
                .get(id.checked_sub(1).context("ID inválido")?)
                .context("ID inválido")?
                .lock()
                .unwrap();
            j["cancel"] = json!(true);
            if j["status"] == "na fila" {
                j["status"] = json!("cancelado")
            }
            Ok(json!({}))
        }
        _ => bail!("Rota inválida"),
    }
}
pub fn serve(a: &[String]) -> Result<()> {
    let addr = a
        .windows(2)
        .find(|v| v[0] == "-addr")
        .map(|v| v[1].as_str())
        .unwrap_or("127.0.0.1:0");
    ensure!(addr.starts_with("127.0.0.1:"), "Use 127.0.0.1");
    let srv = Server::http(addr).map_err(|e| anyhow::anyhow!("{e}"))?;
    let host = srv.server_addr().to_string();
    let mut bytes = [0u8; 24];
    getrandom::getrandom(&mut bytes).map_err(|_| anyhow::anyhow!("Falha de entropia"))?;
    let token = format!("{:x}", Sha256::digest(bytes));
    println!("http://{host}/#token={token}");
    std::io::stdout().flush()?;
    let jobs: Jobs = Default::default();
    let (tx, rx) = mpsc::channel::<(Job, Config)>();
    let cache=tempfile::tempdir()?;let base=cache.path().to_owned();let worker = thread::spawn(move || {
        for (j, c) in rx {
            if STOP.load(Ordering::SeqCst) {
                break;
            }
            {
                let mut v = j.lock().unwrap();
                if v["cancel"] == true {
                    continue;
                }
                v["status"] = json!("executando");
            }
            let task = j.clone();let base=base.clone();let is_preview=j.lock().unwrap()["preview"]==true;let id=j.lock().unwrap()["id"].as_u64().unwrap();
            let handle = thread::spawn(move || {
                ACTIVE.with(|cell| *cell.borrow_mut() = Some(task));
                if is_preview{preview::make(c,&base,id)}else{video::process(c)}
            });
            let r = handle
                .join()
                .unwrap_or_else(|_| Err(anyhow::anyhow!("Falha interna")));
            let mut v = j.lock().unwrap();
            v["status"] = json!(if r.is_ok() {
                "concluído"
            } else if v["cancel"] == true {
                "cancelado"
            } else {
                "erro"
            });
            if let Err(e) = r {
                v["error"] = json!(format!("{e:#}"))
            }
        }
    });
    while !STOP.load(Ordering::SeqCst) {
        let Some(mut req) = srv.recv_timeout(Duration::from_millis(150))? else {
            continue;
        };
        let has = |name: &'static str, v: &str| {
            req.headers()
                .iter()
                .any(|h| h.field.equiv(name) && h.value.as_str() == v)
        };
        if req.method().as_str()=="GET"&&has("Host",&host)&&has("X-Token",&token){
 if let Some(id)=req.url().strip_prefix("/api/preview/").and_then(|s|s.parse::<u64>().ok()){
 if let Ok(file)=fs::File::open(cache.path().join(format!("{id}.webm"))){
 let _=req.respond(Response::from_file(file).with_header(Header::from_bytes("Content-Type","video/webm").unwrap()).with_header(Header::from_bytes("Cache-Control","no-store").unwrap()));continue;}
 }}
 let (code, mime, body) = if !has("Host", &host) {
            (403, "text/plain", "Host inválido".into())
        } else if req.url() == "/" && req.method().as_str() == "GET" {
            (
                200,
                "text/html; charset=utf-8",
                include_str!("../web/index.html").to_owned(),
            )
        } else if !has("X-Token", &token) {
            (
                403,
                "application/json",
                json!({"error":"Token inválido"}).to_string(),
            )
        } else {
            match api(&mut req, &jobs, &tx) {
                Ok(v) => (200, "application/json", v.to_string()),
                Err(e) => (
                    400,
                    "application/json",
                    json!({"error":format!("{e:#}")}).to_string(),
                ),
            }
        };
        let _ = req.respond(
            Response::from_string(body)
                .with_status_code(code)
                .with_header(Header::from_bytes("Content-Type", mime).unwrap())
                .with_header(Header::from_bytes("X-Frame-Options", "DENY").unwrap()),
        );
    }
    drop(tx);
    let _ = worker.join();
    Ok(())
}
