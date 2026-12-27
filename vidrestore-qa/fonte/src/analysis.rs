use super::*;
fn small(p: &Path) -> Result<Vec<u8>> {
    let o = ff()
        .arg("-i")
        .arg(p)
        .args(["-vf", "scale=24:16,format=gray", "-f", "rawvideo", "-"])
        .output()?;
    ensure!(o.status.success() && !o.stdout.is_empty(), "PNG inválido");
    Ok(o.stdout)
}
pub fn guard(src: &Path, dst: &Path, n: usize) -> Result<()> {
    for i in [1, (n + 1) / 2, n] {
        let name = format!("{i:08}.png");
        if small(&dst.join(&name))?.iter().all(|&x| x < 5) {
            ensure!(
                small(&src.join(name))?.iter().all(|&x| x < 15),
                "Motor retornou quadro preto {i}"
            )
        }
    }
    Ok(())
}
fn median(a: &[f64]) -> f64 {
    let mut v = a.to_vec();
    v.sort_by(f64::total_cmp);
    v[v.len() / 2]
}
fn threshold(a: &[f64]) -> f64 {
    let m = median(a);
    m + (6. * median(&a.iter().map(|x| (x - m).abs()).collect::<Vec<_>>())).max(8.)
}
fn diff(a: &[u8], b: &[u8]) -> f64 {
    a.iter()
        .zip(b)
        .map(|(x, y)| x.abs_diff(*y) as f64)
        .sum::<f64>()
        / a.len() as f64
}
pub fn finish(c: &Config, file: &Path, w: u64, h: u64, rate: &str, temp: &Path) -> Result<Value> {
    let out = Path::new(&c.output);
    let stem = out.file_stem().unwrap().to_string_lossy();
    let pair = |width: u64, height: u64| {
        format!("[0:v]setpts=PTS-STARTPTS,fps={rate},scale={width}:{height}:flags=lanczos,setsar=1[a];[1:v]setpts=PTS-STARTPTS,fps={rate},scale={width}:{height},setsar=1[b];[a][b]hstack=shortest=1")
    };
    let inputs = || {
        let mut cmd = ff();
        cmd.arg("-i").arg(&c.input).arg("-i").arg(file);
        cmd
    };
    if c.compare {
        let p = temp.join("lado.mp4");
        exec(
            inputs()
                .args([
                    "-filter_complex",
                    &pair(w, h),
                    "-map",
                    "1:a?",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                ])
                .arg(&p),
        )?;
        video::publish(&p, &out.with_file_name(format!("{stem}_comparacao.mp4")), c)?;
    }
    if c.no_analysis {
        return Ok(Value::Null);
    }
    let mut child = spawn(
        inputs()
            .args([
                "-filter_complex",
                &format!("{},format=gray", pair(48, 32)),
                "-an",
                "-f",
                "rawvideo",
                "-",
            ])
            .stdout(Stdio::piped()),
    )?;
    let mut stream = child.0.stdout.take().unwrap();
    let mut buf = [0; 3072];
    let (mut x, mut y) = (vec![], vec![]);
    let (mut prev_a, mut prev_b) = (vec![], vec![]);
    while stream.read_exact(&mut buf).is_ok() {
        check()?;
        let (mut a, mut b) = (Vec::with_capacity(1536), Vec::with_capacity(1536));
        for row in buf.chunks_exact(96) {
            a.extend_from_slice(&row[..48]);
            b.extend_from_slice(&row[48..]);
        }
        x.push(diff(&a, &b));
        y.push(if prev_a.is_empty() {
            0.
        } else {
            (diff(&b, &prev_b) - diff(&a, &prev_a)).max(0.)
        });
        prev_a = a;
        prev_b = b;
    }
    ensure!(
        child.0.wait()?.success() && !x.is_empty(),
        "Falha ao comparar vídeo"
    );
    let (tx, ty) = (threshold(&x), threshold(&y));
    let mut alerts: Vec<_> = (0..x.len()).filter(|&i| x[i] > tx || y[i] > ty).collect();
    alerts.sort_by(|&a, &b| (x[b] + y[b]).total_cmp(&(x[a] + y[a])));
    let mut samples = vec![];
    for &i in alerts.iter().take(5) {
        let p = temp.join("quadro.png");
        exec(
            inputs()
                .args([
                    "-filter_complex",
                    &format!("{},select=eq(n\\,{i})", pair(w.min(640), h.min(480))),
                    "-frames:v",
                    "1",
                ])
                .arg(&p),
        )?;
        let dest = out.with_file_name(format!("{stem}_anomalia_{i:08}.png"));
        video::publish(&p, &dest, c)?;
        if p.exists(){fs::remove_file(p)?;}
        samples.push(json!({"indice":i,"desvio":x[i],"instabilidade":y[i]}));
    }
    log(format!(
        "Análise de {} quadros, {} alertas",
        x.len(),
        alerts.len()
    ));
    Ok(
        json!({"quadros":x.len(),"alertas":alerts.len(),"amostras":samples,"desvio_mediano":median(&x),"instabilidade_mediana":median(&y)}),
    )
}
