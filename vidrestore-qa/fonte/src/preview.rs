use super::*;
pub fn make(mut c:Config,base:&Path,id:u64)->Result<()>{
 let tmp=tempfile::tempdir_in(base)?;
 let raw=tmp.path().join("trecho.mkv");
 log("Preparando até cinco segundos sem alterar o original");
 exec(ff().arg("-i").arg(&c.input).args(["-t","5","-map","0:v:0","-an","-c:v","ffv1"]).arg(&raw))?;
 c.input=strp(&raw);c.output=strp(&tmp.path().join("previa.mp4"));
 c.compare=true;c.audio="none".into();c.audio_clean=0;c.no_analysis=true;c.no_record=true;c.keep=false;c.overwrite=false;
 video::process(c)?;
 let dst=base.join(format!("{id}.webm"));
 exec(ff().arg("-i").arg(tmp.path().join("previa_comparacao.mp4")).args(["-vf","scale=w='min(1920,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=4,setsar=1","-an","-c:v","libvpx-vp9","-threads","2","-deadline","realtime","-cpu-used","6","-b:v","0","-crf","22","-pix_fmt","yuv420p"]).arg(dst))?;
 Ok(())
}
pub fn machine()->Value{
 let mut v=json!({"threads":thread::available_parallelism().map(|x|x.get()).unwrap_or(1),"system":env::consts::OS,"gpu":"Não identificada","cpu":env::consts::ARCH});
 #[cfg(windows)]{
 let query=r#"$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;$os=Get-CimInstance Win32_OperatingSystem;$g=Get-CimInstance Win32_VideoController;@{cpu=(Get-CimInstance Win32_Processor|Select-Object -First 1).Name;gpu=($g.Name -join ', ');total=[int]($os.TotalVisibleMemorySize/1024);free=[int]($os.FreePhysicalMemory/1024)}|ConvertTo-Json -Compress"#;
 if let Ok(o)=Command::new("powershell.exe").args(["-NoProfile","-NonInteractive","-Command",query]).output(){if let Ok(Value::Object(m))=serde_json::from_slice(&o.stdout){for(k,x)in m{v[k]=x}}}
 }
 #[cfg(target_os="linux")]{
 if let Ok(s)=fs::read_to_string("/proc/cpuinfo"){if let Some((_,name))=s.lines().find(|l|l.starts_with("model name")).and_then(|l|l.split_once(':')){v["cpu"]=json!(name.trim());}}
 if let Ok(s)=fs::read_to_string("/proc/meminfo"){for(k,f)in [("MemAvailable:","free"),("MemTotal:","total")]{if let Some(m)=s.lines().find(|l|l.starts_with(k)).and_then(|l|l.split_whitespace().nth(1)?.parse::<u64>().ok()){v[f]=json!(m/1024)}}}
 if let Ok(o)=Command::new("lspci").output(){let t=String::from_utf8_lossy(&o.stdout);let g=t.lines().filter(|s|s.contains("VGA")||s.contains("3D controller")).collect::<Vec<_>>().join(", ");if !g.is_empty(){v["gpu"]=json!(g)}}
 }
 if let Ok(o)=Command::new("nvidia-smi").args(["--query-gpu=name,temperature.gpu,memory.used,memory.total","--format=csv,noheader,nounits"]).output(){if o.status.success(){v["nvidia"]=json!(String::from_utf8_lossy(&o.stdout).trim())}}
 v
}
