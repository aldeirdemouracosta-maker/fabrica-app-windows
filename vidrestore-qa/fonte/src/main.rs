#![forbid(unsafe_code)]
use anyhow::{bail, ensure, Context, Result};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    env, fs,
    io::{BufReader, Read, Write},
    path::Path,
    process::{Child, Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex, OnceLock,
    },
    thread,
    time::{Duration, Instant},
};
mod analysis;
mod config;
mod frames;
mod preview;
mod video;
mod web;
use config::Config;
type Job = Arc<Mutex<Value>>;
static STOP: AtomicBool = AtomicBool::new(false);
static DIR: OnceLock<String> = OnceLock::new();
thread_local! {static CURRENT:Job=Arc::new(Mutex::new(json!({"log":[]})));}
fn check() -> Result<()> {
    ensure!(
        !STOP.load(Ordering::SeqCst) && !current(|j| j.lock().unwrap()["cancel"] == true),
        "Cancelado"
    );
    Ok(())
}
fn log(s: impl ToString) {
    let s = s.to_string();
    eprintln!("{s}");
    current(|j| {
        let mut j = j.lock().unwrap();
        if let Some(a) = j["log"].as_array_mut() {
            if a.len() >= 100 {
                a.remove(0);
            }
            a.push(json!(s));
        }
    })
}
fn strp(p: &Path) -> String {
    p.to_string_lossy().into_owned()
}
fn ext(p: &Path) -> &str {
    p.extension().and_then(|v| v.to_str()).unwrap_or("")
}
fn tool(name: &str) -> String {
    let exe = format!("{name}{}", env::consts::EXE_SUFFIX);
    let mut dirs = vec![];
    for v in [DIR.get().cloned(), env::var("VIDRESTORE_TOOLS").ok()]
        .into_iter()
        .flatten()
    {
        dirs.extend(env::split_paths(&v).filter(|p| !p.as_os_str().is_empty()))
    }
    if let Ok(p) = env::current_exe() {
        let d = p.parent().unwrap();
        dirs.extend([d.join("tools"), d.to_owned()])
    }
    if let Ok(h) = env::var("HOME") {
        dirs.push(Path::new(&h).join(".local/share/vidrestore/tools"))
    }
    let mut all = vec![];
    for d in dirs {
        all.push(d.clone());
        if let Ok(r) = d.read_dir() {
            all.extend(r.flatten().map(|e| e.path()).filter(|p| p.is_dir()))
        }
    }
    all.extend(
        env::split_paths(&env::var_os("PATH").unwrap_or_default()).filter(|p| p.is_absolute()),
    );
    for d in all {
        let p = d.join(&exe);
        if p.is_file() {
            return strp(&fs::canonicalize(&p).unwrap_or(p));
        }
    }
    exe
}
fn doctor() -> Value {
    let mut a = vec![];
    for name in [
        "ffmpeg",
        "ffprobe",
        "repixel-cli",
        "realesrgan-ncnn-vulkan",
        "rife-ncnn-vulkan",
        "vtracer",
        "rsvg-convert",
        "resvg",
        "vulkaninfo",
    ] {
        let t = tool(name);
        a.push(json!({"name":name,"ok":Path::new(&t).is_file(),"info":t}))
    }
    json!({"checks":a})
}
fn ff() -> Command {
    let mut c = Command::new(tool("ffmpeg"));
    c.args(["-nostdin", "-hide_banner", "-loglevel", "error", "-y"]);
    c
}
struct Running(Child);
impl Drop for Running {
    fn drop(&mut self) {
        if self.0.try_wait().ok().flatten().is_none() {
            #[cfg(unix)]
            {
                let _ = Command::new("kill")
                    .args(["-KILL", "--", &format!("-{}", self.0.id())])
                    .status();
            }
            #[cfg(windows)]
            {
                let _ = Command::new("taskkill")
                    .args(["/T", "/F", "/PID", &self.0.id().to_string()])
                    .status();
            }
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }
}
thread_local! {static VERBOSE:std::cell::Cell<bool>=const{std::cell::Cell::new(false)};}
fn spawn(c: &mut Command) -> Result<Running> {
    if VERBOSE.with(|v| v.get()) {
        log(format!("{c:?}"));
    }
    check()?;
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        c.process_group(0);
    }
    Ok(Running(c.stdin(Stdio::null()).spawn().with_context(
        || format!("Não foi possível iniciar {:?}", c.get_program()),
    )?))
}
fn exec(c: &mut Command) -> Result<()> {
    let mut err = tempfile::tempfile()?;
    let mut p = spawn(c.stdout(Stdio::null()).stderr(err.try_clone()?))?;
    loop {
        check()?;
        if let Some(s) = p.0.try_wait()? {
            if !s.success() {
                use std::io::Seek;
                err.rewind()?;
                let mut b = vec![];
                err.take(4096).read_to_end(&mut b)?;
                bail!("{:?} {s}: {}", c.get_program(), String::from_utf8_lossy(&b))
            }
            return Ok(());
        }
        thread::sleep(Duration::from_millis(35))
    }
}
fn main() -> Result<()> {
    ctrlc::set_handler(|| STOP.store(true, Ordering::SeqCst))?;
    let a: Vec<_> = env::args().skip(1).collect();
    if let Some(i) = a.iter().position(|s| s == "-ferramentas") {
        DIR.set(a.get(i + 1).context("Falta pasta")?.clone()).ok();
    }
    match a.first().map(String::as_str){
 Some("doctor")=>println!("{}",serde_json::to_string_pretty(&doctor())?),
 Some("serve")|None=>web::serve(&a)?,
 Some("run") if !a.iter().any(|x|x=="-h"||x=="--help")=>{let mut c=config::parse(&a[1..])?;c.prepare(false)?;video::process(c)?},
 Some("probe")=>println!("{}",video::probe(Path::new(a.get(1).context("Falta vídeo")?))?),
 _=>println!("VidRestore Fluxo 0.4.1 • Rust\nserve | doctor | probe ARQUIVO | run -i ENTRADA -o SAIDA\n{}",include_str!("../opcoes.txt"))
 }
    Ok(())
}
thread_local! {static ACTIVE:std::cell::RefCell<Option<Job>>=const{std::cell::RefCell::new(None)};}
fn current<T>(f: impl FnOnce(&Job) -> T) -> T {
    ACTIVE.with(|a| match &*a.borrow() {
        Some(j) => f(j),
        None => CURRENT.with(f),
    })
}
