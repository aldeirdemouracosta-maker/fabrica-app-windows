use super::*;
use fs2::FileExt;
pub fn probe(p: &Path) -> Result<Value> {
    let p = p.canonicalize()?;
    ensure!(p.is_file(), "Arquivo inválido");
    let o = Command::new(tool("ffprobe"))
        .args([
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
        ])
        .arg(p)
        .output()?;
    ensure!(o.status.success(), "FFprobe não leu o arquivo");
    let v: Value = serde_json::from_slice(&o.stdout)?;
    let s = &v["streams"][0];
    let (mut w, mut h) = (
        s["width"].as_u64().context("Sem vídeo")?,
        s["height"].as_u64().context("Sem altura")?,
    );
    let mut sar = ratio(s["sample_aspect_ratio"].as_str().unwrap_or("1:1")).unwrap_or((1, 1));
    if s["side_data_list"].as_array().is_some_and(|a| {
        a.iter()
            .any(|d| d["rotation"].as_i64().unwrap_or(0) % 180 != 0)
    }) {
        std::mem::swap(&mut w, &mut h);
        sar = (sar.1, sar.0)
    }
    let (n, d) = ["avg_frame_rate", "r_frame_rate"]
        .iter()
        .find_map(|k| ratio(s[k].as_str()?))
        .context("FPS desconhecido")?;
    let fps = n as f64 / d as f64;
    ensure!(fps > 0.0 && fps <= 500., "FPS inválido");
    let sec = s["duration"]
        .as_str()
        .or(v["format"]["duration"].as_str())
        .unwrap_or("0")
        .parse::<f64>()
        .unwrap_or(0.);
    Ok(
        json!({"width":w,"height":h,"sar":sar.0 as f64/sar.1 as f64,"n":n,"d":d,"duration":sec,"frames":s["nb_frames"],"field":s["field_order"],"summary":format!("{w}×{h} · {fps:.3} fps · {sec:.2} s")}),
    )
}
fn ratio(s: &str) -> Option<(u64, u64)> {
    let (a, b) = s.split_once(['/', ':'])?;
    let a = a.parse().ok()?;
    let b = b.parse().ok()?;
    (a > 0 && b > 0 && a < 100000000 && b < 100000000).then_some((a, b))
}
fn filter(c: &Config, deint: &str) -> String {
    let mut f = Vec::new();
    match deint {
        "bob" => f.push("yadif=1"),
        "on" => f.push("yadif=0"),
        _ => (),
    }
    if c.deflicker {f.push("deflicker=size=5:mode=am");} let dn = c.denoise.max(if c.vectorize { 4 } else { 0 });
    if dn >= 4 {
        f.push("atadenoise=0a=0.05:0b=0.10:1a=0.05:1b=0.10:2a=0.05:2b=0.10:s=9")
    }
    if dn > 0 {
        f.push(
            [
                "",
                "hqdn3d=2:1.5:3:2.25",
                "hqdn3d=4:3:6:4.5",
                "hqdn3d=8:6:10:7.5",
                "hqdn3d=6:5:10:7.5",
                "nlmeans=s=3:p=5:r=11",
            ][dn as usize],
        )
    }
    if c.chroma {
        f.push("chromanr=thres=40:sizew=7:sizeh=7:stepw=1:steph=1,hqdn3d=0:10:0:8")
    }
    f.push("format=rgb24");
    f.join(",")
}
// Um fluxo PNG contínuo mantém o estado dos filtros temporais entre segmentos.
fn next_png(r: &mut impl Read, mut w: impl Write) -> Result<bool> {
    let mut sig = [0; 8];
    if r.read(&mut sig[..1])? == 0 {
        return Ok(false);
    }
    r.read_exact(&mut sig[1..])?;
    ensure!(&sig == b"\x89PNG\r\n\x1a\n", "Fluxo de quadros inválido");
    w.write_all(&sig)?;
    loop {
        let mut h = [0; 8];
        r.read_exact(&mut h)?;
        w.write_all(&h)?;
        let len = u32::from_be_bytes(h[..4].try_into()?) as u64 + 4;
        ensure!(
            std::io::copy(&mut r.take(len), &mut w)? == len,
            "PNG truncado"
        );
        if &h[4..] == b"IEND" {
            return Ok(true);
        }
    }
}
fn sequence(dir: &Path, n: usize) -> Result<()> {
    let mut a = dir
        .read_dir()?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| ext(p) == "png")
        .collect::<Vec<_>>();
    a.sort();
    ensure!(a.len() == n, "Esperados {n} quadros, recebidos {}", a.len());
    for (i, p) in a.iter().enumerate() {
        fs::rename(p, dir.join(format!("{i}.tmp")))?
    }
    for i in 0..n {
        fs::rename(
            dir.join(format!("{i}.tmp")),
            dir.join(format!("{:08}.png", i + 1)),
        )?
    }
    Ok(())
}
fn ncnn(
    c: &Config,
    name: &str,
    src: &Path,
    dst: &Path,
    model: &str,
    n: usize,
    scale: u32,
) -> Result<()> {
    let exe = tool(name);
    let mut cmd = Command::new(&exe);
    if let Some(d) = Path::new(&exe).parent() {
        if d.is_dir() {
            cmd.current_dir(d);
        }
    }
    cmd.arg("-i")
        .arg(src)
        .arg("-o")
        .arg(dst)
        .args(["-j", &c.threads]);
    if scale==0 && c.interp_engine=="rife-cpu"{cmd.args(["-g","-1"]);}else if c.gpu != "auto" {
        cmd.args(["-g", &c.gpu]);
    }
    if scale > 0 {
        cmd.args(["-n", model, "-s", &scale.to_string(), "-f", "png"]);
        if c.tile > 0 {
            cmd.args(["-t", &c.tile.to_string()]);
        }
        if !c.models_dir.is_empty() {
            cmd.arg("-m").arg(fs::canonicalize(&c.models_dir)?);
        }
    } else {
        cmd.args(["-n", &n.to_string(), "-m", model]);
    }
    exec(&mut cmd)?;
    sequence(dst, n)
}
fn upscale(c: &Config, src: &Path, dst: &Path, n: usize, s: u32, w: u64, h: u64) -> Result<()> {
    if c.vectorize {
        for i in 1..=n {
            let name = format!("{i:08}.png");
            let svg = dst.join("trace.svg");
            exec(
                Command::new(tool("vtracer"))
                    .arg("--input")
                    .arg(src.join(&name))
                    .arg("--output")
                    .arg(&svg)
                    .args([
                        "--colormode",
                        "color",
                        "--hierarchical",
                        "stacked",
                        "--mode",
                        "spline",
                        "--filter_speckle",
                        "2",
                        "--color_precision",
                        "8",
                        "--gradient_step",
                        "6",
                    ]),
            )?;
            let raster = tool("rsvg-convert");
            let r = Path::new(&raster).is_file();
            let mut cmd = Command::new(if r { raster } else { tool("resvg") });
            cmd.args(["-w", &w.to_string(), "-h", &h.to_string()]);
            if r {
                cmd.arg("-o").arg(dst.join(name)).arg(svg);
            } else {
                cmd.arg(svg).arg(dst.join(name));
            }
            exec(&mut cmd)?;
        }
        return Ok(());
    }
    match c.engine.as_str() {
        "repixel" => frames::frames(
            &tool("repixel-cli"),
            &strp(src),
            &strp(dst),
            &c.model,
            &s.to_string(),c.faces,
        ),
        "realesrgan" => ncnn(c, "realesrgan-ncnn-vulkan", src, dst, &c.model, n, s),
        "custom" => {
            let quote = |p: &Path| format!("'{}'", strp(p).replace(char::from(39), "'\"'\"'"));
            let line = c
                .custom_cmd
                .replace("{in}", &quote(src))
                .replace("{out}", &quote(dst))
                .replace("{scale}", &s.to_string())
                .replace("{gpu}", &c.gpu);
            exec(Command::new("sh").args(["-c", &line]))?;
            sequence(dst, n)
        }
        _ => bail!("Motor inválido"),
    }
}
fn progress(stage: &str, i: usize, total: usize, start: Instant) {
    let frac = (i as f64 / total.max(1) as f64).min(0.99);
    current(|j| {
        let mut v = j.lock().unwrap();
        v["progress"] = json!({"stage":stage,"segment":i+1,"segments":total.max(i+1),"fraction":frac,"message":stage});
        if frac > 0. {
            v["eta_sec"] = json!((start.elapsed().as_secs_f64() * (1. - frac) / frac) as usize)
        }
    })
}
fn hash(v: &[u8]) -> String {
    format!("{:x}", Sha256::digest(v))
}
pub fn process(c: Config) -> Result<()> {
    let start = Instant::now();
    VERBOSE.with(|v| v.set(c.verbose));
    let input = Path::new(&c.input);
    let out = Path::new(&c.output);
    let info = probe(input)?;
    let get = |k: &str| info[k].as_u64().unwrap();
    let mut deint = c.deinterlace.as_str();
    if deint == "auto" {
        let o = ff()
            .args([
                "-loglevel",
                "info",
                "-i",
                &c.input,
                "-vf",
                "idet",
                "-frames:v",
                "160",
                "-an",
                "-f",
                "null",
                "-",
            ])
            .output()?;
        let t = String::from_utf8_lossy(&o.stderr);
        let line = t
            .lines()
            .find(|l| l.contains("Multi frame detection"))
            .unwrap_or("");
        let num = |k: &str| {
            line.split_once(k)
                .and_then(|(_, a)| a.split_whitespace().next()?.parse::<usize>().ok())
                .unwrap_or(0)
        };
        deint = if num("TFF:") + num("BFF:") > num("Progressive:")
            || matches!(info["field"].as_str(), Some("tt" | "bb" | "tb" | "bt"))
        {
            "on"
        } else {
            "off"
        };
    }
    let n = get("n") * if deint == "bob" { 2 } else { 1 };
    let d = get("d");
    let fps = n as f64 / d as f64;
    let ratio = if c.target_height > 0 {
        c.target_height as f64 / get("height") as f64
    } else {
        if c.scale == 0 {
            2.
        } else {
            c.scale as f64
        }
    };
    let even = |x: f64| ((x / 2.).round() as u64).max(1) * 2;
    let w = even(get("width") as f64 * ratio * info["sar"].as_f64().unwrap());
    let h = even(get("height") as f64 * ratio);
    ensure!(w <= 32768 && h <= 16384, "Saída muito grande");
    let s = if ratio <= 1. || c.engine == "lanczos" {
        1
    } else if c.engine == "realesrgan" && !c.model.starts_with("realesr-animevideov3") {
        4
    } else {
        (ratio.ceil() as u32).min(4)
    };
    ensure!(c.faces==0||s>1,"Rostos exige ampliação superior a 1×");let factor = c.interp.max(1) as usize;
    let rate = format!("{}/{d}", n * factor as u64);
    let bytes =
        4. * (get("width") * get("height")) as f64 * (1. + (s * s) as f64 * (1. + factor as f64))
            + 4. * (w * h) as f64 * factor as f64;
    let mut per = if c.segment_sec > 0 {
        (fps * c.segment_sec as f64).round() as usize
    } else {
        ((c.tmp_budget_gb * 1e9 / bytes) as usize).min((fps * 60.).ceil() as usize)
    }
    .max(1);
    if c.segment_sec==0 { if let Ok(free)=fs2::available_space(out.parent().unwrap()){per=per.min(((free as f64*0.6/bytes)as usize).max(1))} }let total = ((info["duration"].as_f64().unwrap_or(0.) * fps).round() as usize).div_ceil(per);
    log(format!(
        "{} → {w}×{h} • {rate} fps • {} • {deint} • até {per} quadros/segmento",
        info["summary"], c.engine
    ));
    if c.dry_run {
        return Ok(());
    }
    if !c.overwrite {
        if !c.no_record {
            ensure!(
                !out.with_extension("registro.json").exists(),
                "Registro já existe"
            )
        }
        if c.compare {
            ensure!(
                !out.with_file_name(format!(
                    "{}_comparacao.mp4",
                    out.file_stem().unwrap().to_string_lossy()
                ))
                .exists(),
                "Comparação já existe"
            )
        }
    }
    if s > 1 && !c.vectorize && c.engine == "repixel" {
        ensure!(
            Path::new(&tool("repixel-cli")).is_file(),
            "Instale repixel-cli ou selecione Lanczos"
        )
    }
    let base = if c.workdir.is_empty() {
        out.parent().unwrap().to_owned()
    } else {
        fs::create_dir_all(&c.workdir)?;
        fs::canonicalize(&c.workdir)?
    };
    let dir = base.join(format!(".fluxo-{}", &hash(c.output.as_bytes())[..20]));
    fs::create_dir_all(&dir)?;
    ensure!(!dir.is_symlink(), "Diretório de trabalho inválido");
    for name in ["assinatura", "lista.txt", "lock"] {
        ensure!(!dir.join(name).is_symlink(), "Pasta de trabalho inválida");
    }
    let lock = fs::OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(false)
        .open(dir.join("lock"))?;
    lock.try_lock_exclusive().context("Saída ocupada")?;
    let mut key = serde_json::to_value(&c)?;
    for k in [
        "keep",
        "overwrite",
        "restart",
        "verbose",
        "compare",
        "no_analysis",
        "no_record",
    ] {
        key[k] = Value::Null
    }
    let meta = input.metadata()?;
    let sig = hash(format!("v4{key}{info}{}{:?}{per}", meta.len(), meta.modified()?).as_bytes());
    let manifest = dir.join("assinatura");
    if manifest.exists() && !c.restart {
        ensure!(
            fs::read_to_string(&manifest)? == sig,
            "Opções ou entrada mudaram. Use -recomecar"
        )
    }
    if c.restart || !manifest.exists() {
        for e in dir.read_dir()? {
            let p = e?.path();
            if ext(&p) == "mp4" && p.file_stem().unwrap().to_string_lossy().starts_with("seg") {
                fs::remove_file(p)?
            }
        }
        fs::write(&manifest, sig)?;
    }
    let mut list = String::new();
    let mut i = 0;
    let mut count = 0;
    let mut dec = spawn(
        ff().args([
            "-i",
            &c.input,
            "-map",
            "0:v:0",
            "-an",
            "-vf",
            &filter(&c, deint),
            "-r",
            &format!("{n}/{d}"),
            "-c:v",
            "png",
            "-threads",
            "2",
            "-f",
            "image2pipe",
            "pipe:1",
        ])
        .stdout(Stdio::piped()),
    )?;
    let mut stream = BufReader::new(dec.0.stdout.take().unwrap());
    loop {
        progress("Extração", i, total, start);
        let tmp = tempfile::tempdir_in(&dir)?;
        let a = tmp.path().join("in");
        let b = tmp.path().join("up");
        let z = tmp.path().join("interp");
        for p in [&a, &b, &z] {
            fs::create_dir(p)?
        }
        let name = format!("seg{i:06}.mp4");
        let part = dir.join(&name);
        let resume = part.is_file() && !part.is_symlink();
        let mut len = 0;
        for j in 1..=per {
            check()?;
            let ok = if resume {
                next_png(&mut stream, std::io::sink())?
            } else {
                let p = a.join(format!("{j:08}.png"));
                let ok = next_png(&mut stream, fs::File::create(&p)?)?;
                if !ok {
                    fs::remove_file(p)?
                }
                ok
            };
            if !ok {
                break;
            }
            len += 1;
        }
        if len == 0 {
            break;
        }
        count += len;
        list.push_str(&format!("file {name}\nduration {:.9}\n", len as f64 / fps));
        if resume {
            ensure!(
                probe(&part)?["frames"] == (len * factor).to_string(),
                "Segmento inválido. Use -recomecar"
            );
            log(format!("Retomado segmento {}", i + 1));
            i += 1;
            continue;
        }
        let mut cur = &a;
        if s > 1 || c.vectorize {
            progress("Ampliação", i, total, start);
            upscale(&c, &a, &b, len, s, w, h)?;
            analysis::guard(&a, &b, len)?;
            cur = &b;
        }
        let mut vf = String::new();
        if factor > 1 {
            progress("Interpolação", i, total, start);
            if len==1 {for idx in 1..=factor{fs::copy(cur.join("00000001.png"),z.join(format!("{idx:08}.png")))?;}cur=&z;}else if c.interp_engine.starts_with("rife") {
                // NCNN CPU 20221029 can return striped intermediate frames at unaligned strides.
                let (iw, ih) = frames::size(&cur.join("00000001.png"))?;
                let (left,right) = margins(iw);
                let (top,bottom) = margins(ih);
                let aligned = tmp.path().join("rife32");
                let source = if left+right+top+bottom > 0 {
                    fs::create_dir(&aligned)?;
                    let pad = format!("format=gbrp,pad=iw+{}:ih+{}:{left}:{top},fillborders=left={left}:right={right}:top={top}:bottom={bottom}:mode=smear,format=rgb24",left+right,top+bottom);
                    exec(ff().args(["-start_number","1","-i"]).arg(cur.join("%08d.png"))
                        .args(["-vf",&pad,"-threads","3","-compression_level","1"]).arg(aligned.join("%08d.png")))?;
                    ensure!(aligned.join(format!("{len:08}.png")).is_file(),"Sequência RIFE incompleta");
                    vf = format!("crop={iw}:{ih}:{left}:{top}:exact=1,");
                    log(format!("RIFE 32 • {iw}×{ih} → {}×{} → {iw}×{ih}",iw+left+right,ih+top+bottom));
                    &aligned
                } else {cur};
                ncnn(
                    &c,
                    "rife-ncnn-vulkan",
                    source,
                    &z,
                    &c.interp_model,
                    len * factor,
                    0,
                )?;
                cur = &z;
            } else {
                vf = format!(
                    "tpad=stop_mode=clone:stop=4,minterpolate=fps={rate}:mi_mode=mci:vsbmc=1,"
                )
            }
        }
        let tag = if h >= 720 { "bt709" } else { "smpte170m" };
        let sharp = [
            "",
            ",cas=strength=0.30",
            ",cas=strength=0.45,unsharp=5:5:0.35",
            ",cas=strength=0.60,unsharp=5:5:0.50",
        ][c.sharpen as usize];
        vf.push_str(&format!("scale={w}:{h}:flags=lanczos:out_color_matrix={tag}:out_range=tv,setsar=1,format=yuv420p{sharp}"));
        progress("Codificação", i, total, start);
        let mut cmd = ff();
        let src_rate = if cur == &z {
            rate.clone()
        } else {
            format!("{n}/{d}")
        };
        cmd.args(["-framerate", &src_rate, "-start_number", "1", "-i"])
            .arg(cur.join("%08d.png"))
            .args([
                "-vf",
                &vf,
                "-frames:v",
                &(len * factor).to_string(),
                "-colorspace",
                tag,
                "-color_primaries",
                tag,
                "-color_trc",
                tag,
                "-c:v",
                &c.codec,
                "-preset",
                &c.preset,
            ]);
        if c.codec.contains("nvenc") {
            cmd.args(["-rc", "vbr", "-b:v", "0", "-cq"]);
        } else {
            cmd.arg("-crf");
        }
        cmd.arg(c.crf.to_string());
        if c.codec.contains("265") || c.codec.contains("hevc") {
            cmd.args(["-tag:v", "hvc1"]);
        }
        let temp = tmp.path().join("out.mp4");
        exec(cmd.arg(&temp))?;
        ensure!(
            probe(&temp)?["frames"] == (len * factor).to_string(),
            "Contagem incorreta na codificação"
        );
        fs::rename(temp, part)?;
        i += 1;
        log(format!("Segmento {i} concluído ({len} quadros)"))
    }
    ensure!(
        dec.0.wait()?.success() && count > 0,
        "Falha na leitura do vídeo"
    );
    progress("Finalização", i - 1, i, start);
    let lf = dir.join("lista.txt");
    fs::write(&lf, list)?;
    let dest = tempfile::tempdir_in(out.parent().unwrap())?;
    let finalfile = dest.path().join(format!("video.{}", ext(out)));
    let mut cmd = ff();
    cmd.args(["-f", "concat", "-safe", "1", "-i"])
        .current_dir(&dir).arg("lista.txt")
        .args(["-i", &c.input, "-map", "0:v:0", "-c:v", "copy"]);
    if c.audio != "none" {
        cmd.args(["-map", "1:a:0?", "-c:a", &c.audio]);
        if c.audio == "aac" {
            cmd.args(["-b:a", "192k"]);
            if c.audio_clean > 0 {
                cmd.args([
                    "-af",
                    [
                        "",
                        "highpass=f=60,afftdn=nr=12:nf=-30:tn=1",
                        "highpass=f=80,lowpass=f=9000,afftdn=nr=20:nf=-35:tn=1",
                        "highpass=f=80,anlmdn=s=0.0001:p=0.002:r=0.01",
                    ][c.audio_clean as usize],
                ]);
            }
        }
    }
    if ext(out) != "mkv" {
        cmd.args(["-movflags", "+faststart"]);
    }
    exec(
        cmd.args([
            "-metadata",
            "comment=VidRestore Fluxo 0.4.1. A restauração pode sintetizar detalhes.",
        ])
        .arg(&finalfile),
    )?;
    let result = probe(&finalfile)?;
    if let Some(fr) = result["frames"].as_str() {
        ensure!(
            fr == (count * factor).to_string(),
            "Perda de quadros ao unir"
        )
    }
    let report = analysis::finish(&c, &finalfile, w, h, &rate, dest.path())?;
    if !c.no_record {
        let mut cfg = serde_json::to_value(&c)?;
        cfg["custom_cmd"] = Value::Null;
        let rec = json!({"versao":"0.4.1","entrada":info,"saida":result,"config":cfg,"segmentos":i,"quadros":count*factor,"analise_de_anomalias":report,"aviso":"A IA pode inventar detalhes. Preserve o original."});
        let path = dest.path().join("registro.json");
        fs::write(&path, serde_json::to_vec_pretty(&rec)?)?;
        publish(&path, &out.with_extension("registro.json"), &c)?;
    }
    publish(&finalfile, out, &c)?;
    if !c.keep {
        for j in 0..i {
            let _ = fs::remove_file(dir.join(format!("seg{j:06}.mp4")));
        }
        let _ = fs::remove_file(manifest);
        let _ = fs::remove_file(lf);
    }
    log(format!(
        "Salvo em {} • {} quadros",
        c.output,
        count * factor
    ));
    Ok(())
}
pub fn publish(src: &Path, dst: &Path, c: &Config) -> Result<()> {
    check()?;
    ensure!(
        dst != Path::new(&c.input) && !dst.is_symlink(),
        "Destino protegido"
    );
    if !c.overwrite {
        if let Err(e) = fs::hard_link(src, dst) {
            if e.kind() == std::io::ErrorKind::AlreadyExists {
                bail!("Destino ocupado")
            }
            let mut input = fs::File::open(src)?;
            let mut output = fs::File::create_new(dst)?;
            if let Err(e) = std::io::copy(&mut input, &mut output).and_then(|_| output.sync_all()) {
                drop(output);
                let _ = fs::remove_file(dst);
                return Err(e.into());
            }
        }
    } else {
        fs::rename(src, dst)?
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rates() {
        assert_eq!(ratio("30000/1001"), Some((30000, 1001)));
        assert_eq!(ratio("0/0"), None);
        assert_eq!(ratio("16:15"), Some((16, 15)))
    }
    #[test]
    fn cut_png() {
        assert!(next_png(
            &mut &b"\x89PNG\r\n\x1a\n\0\0\0\x04IHDRxy"[..],
            std::io::sink()
        )
        .is_err())
    }
    #[test]
    fn temporal() {
        let c = Config {
            vectorize: true,
            ..Config::default()
        };
        assert!(filter(&c, "bob").starts_with("yadif=1,atadenoise"))
    }
    #[test]
    fn profile() {
        let a = ["-perfil", "anime", "-ruido", "0"].map(String::from);
        let c = config::parse(&a).unwrap();
        assert_eq!(c.model, "art");
        assert_eq!(c.denoise, 0)
    }
    #[test]
    fn web_restriction() {
        let mut c = Config {
            input: "Cargo.toml".into(),
            tools_dir: "x".into(),
            ..Config::default()
        };
        assert!(c.prepare(true).is_err())
    }
}

fn margins(n:u32)->(u32,u32) {
    let extra = (32 - n%32)%32;
    (extra/2,extra-extra/2)
}
#[test]
fn rife_dimensions(){
    assert_eq!(margins(720),(8,8));
    assert_eq!(margins(1280),(0,0));
    for n in 1..=8192 {
        let (a,b)=margins(n);
        assert_eq!((a+n+b)%32,0);
        assert!(a+b<32 && a.abs_diff(b)<=1);
    }
}
