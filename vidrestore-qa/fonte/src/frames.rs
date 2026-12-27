use super::*;
pub(super) fn size(p: &Path) -> Result<(u32, u32)> {
    let mut h = [0u8; 24];
    fs::File::open(p)?.read_exact(&mut h)?;
    if &h[..8] != b"\x89PNG\r\n\x1a\n" || &h[12..16] != b"IHDR" {
        bail!("PNG inválido");
    }
    Ok((
        u32::from_be_bytes(h[16..20].try_into()?),
        u32::from_be_bytes(h[20..24].try_into()?),
    ))
}
fn scale(s: &str) -> Result<u32> {
    match s {
        "2" | "3" | "4" => Ok(s.parse()?),
        _ => bail!("Escala inválida"),
    }
}
pub fn frames(cli: &str, input: &str, output: &str, model: &str, s: &str, faces:u32) -> Result<()> {
    let factor = scale(s)?;
    if !matches!(
        model,
        "general" | "photo" | "art" | "text" | "web-photo" | "fine-detail"
    ) {
        bail!("Modelo desconhecido");
    }
    let src = fs::canonicalize(input)?;
    let dst = fs::canonicalize(output)?;
    if dst == src || dst.read_dir()?.next().is_some() {
        bail!("Use uma pasta de saída vazia e distinta");
    }
    let count = src.read_dir()?.collect::<std::io::Result<Vec<_>>>()?.len();
    if count == 0 {
        bail!("Sem quadros");
    }
    let dims = size(&src.join("00000001.png"))?;
    let target = (
        dims.0.checked_mul(factor).context("Largura inválida")?,
        dims.1.checked_mul(factor).context("Altura inválida")?,
    );
    for first in (1..=count).step_by(12) {
        let last = count.min(first + 11);
        let mut cmd = Command::new(cli);
        cmd.args([
            "upscale", "--model", model, "--scale", s, "--format", "png", "--out",
        ])
        .arg(&dst);if faces>0{cmd.args(["--faces","--face-strength",&faces.to_string()]);}
        for i in first..=last {
            let frame = src.join(format!("{i:08}.png"));
            if size(&frame)? != dims {
                bail!(format!("Tamanho inconsistente no quadro {i}"));
            }
            cmd.arg(frame);
        }
        exec(&mut cmd)?;
        for i in first..=last {
            let p = dst.join(format!("{i:08}-repixel.png"));
            if size(&p)? != target {
                bail!(format!("Escala incorreta no quadro {i}"));
            }
            fs::rename(p, dst.join(format!("{i:08}.png")))?;
        }
        if dst.read_dir()?.count() != last {
            bail!("Contagem de PNG inconsistente");
        }
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn limits() {
        assert_eq!(scale("4").unwrap(), 4);
        for x in ["1", "0", "5", "-1", "2.1"] {
            assert!(scale(x).is_err())
        }
    }
    #[test]
    fn invalid_model() {
        assert!(frames("", "", ".", "--help", "2",0).is_err())
    }
    #[test]
    fn same_directory() {
        assert!(frames("", ".", ".", "general", "2",0).is_err())
    }
}
