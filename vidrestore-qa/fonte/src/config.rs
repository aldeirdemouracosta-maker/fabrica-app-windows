use super::*;
#[derive(serde::Serialize, serde::Deserialize, Clone, Debug)]
#[serde(default, deny_unknown_fields)]
pub struct Config {
    pub input: String,
    pub output: String,
    pub workdir: String,
    pub profile: String,
    pub engine: String,
    pub model: String,
    pub models_dir: String,
    pub scale: u32,
    pub target_height: u32,
    pub deinterlace: String,
    pub deflicker:bool,pub faces:u32,pub denoise: u32,
    pub interp: u32,
    pub interp_engine: String,
    pub interp_model: String,
    pub crf: u32,
    pub preset: String,
    pub codec: String,
    pub audio: String,
    pub segment_sec: u32,
    pub tmp_budget_gb: f64,
    pub gpu: String,
    pub tile: u32,
    pub chroma: bool,
    pub vectorize: bool,
    pub audio_clean: u32,
    pub compare: bool,
    pub sharpen: u32,
    pub no_analysis: bool,
    pub no_record: bool,
    pub threads: String,
    pub custom_cmd: String,
    pub tools_dir: String,
    pub keep: bool,
    pub overwrite: bool,
    pub restart: bool,
    pub dry_run: bool,
    pub verbose: bool,
}
impl Default for Config {
    fn default() -> Self {
        Self {
            input: Default::default(),
            output: Default::default(),
            workdir: Default::default(),
            profile: Default::default(),
            engine: "repixel".into(),
            model: "general".into(),
            models_dir: Default::default(),
            scale: Default::default(),
            target_height: Default::default(),
            deinterlace: "auto".into(),
            deflicker:false,faces:0,denoise: 1,
            interp: Default::default(),
            interp_engine: "rife".into(),
            interp_model: "rife-v4.6".into(),
            crf: 20,
            preset: "medium".into(),
            codec: "libx264".into(),
            audio: "aac".into(),
            segment_sec: Default::default(),
            tmp_budget_gb: 6.0,
            gpu: "auto".into(),
            tile: Default::default(),
            chroma: Default::default(),
            vectorize: Default::default(),
            audio_clean: Default::default(),
            compare: Default::default(),
            sharpen: Default::default(),
            no_analysis: Default::default(),
            no_record: Default::default(),
            threads: "1:2:2".into(),
            custom_cmd: Default::default(),
            tools_dir: Default::default(),
            keep: Default::default(),
            overwrite: Default::default(),
            restart: Default::default(),
            dry_run: Default::default(),
            verbose: Default::default(),
        }
    }
}
pub fn parse(args: &[String]) -> Result<Config> {
    let mut c = Config::default();
    let mut it = args.iter();
    let mut set = Vec::new();
    while let Some(k) = it.next() {
        let k = k.trim_start_matches('-');
        set.push(k);
        match k {
            "i" => c.input = it.next().context("Falta valor")?.parse()?,
            "o" => c.output = it.next().context("Falta valor")?.parse()?,
            "perfil" => c.profile = it.next().context("Falta valor")?.parse()?,
            "motor" => c.engine = it.next().context("Falta valor")?.parse()?,
            "modelo" => c.model = it.next().context("Falta valor")?.parse()?,
            "pasta-modelos" => c.models_dir = it.next().context("Falta valor")?.parse()?,
            "escala" => c.scale = it.next().context("Falta valor")?.parse()?,
            "altura" => c.target_height = it.next().context("Falta valor")?.parse()?,
            "desentrelacar" => c.deinterlace = it.next().context("Falta valor")?.parse()?,
            "ruido" => c.denoise = it.next().context("Falta valor")?.parse()?,
            "vetorizar" => c.vectorize = true,
            "cor" => c.chroma = true,
            "audio-limpar" => c.audio_clean = it.next().context("Falta valor")?.parse()?,
            "comparar" => c.compare = true,
            "nitidez" => c.sharpen = it.next().context("Falta valor")?.parse()?,
            "sem-analise" => c.no_analysis = true,
            "sem-registro" => c.no_record = true,
            "interp" => c.interp = it.next().context("Falta valor")?.parse()?,
            "interp-motor" => c.interp_engine = it.next().context("Falta valor")?.parse()?,
            "cintilacao"=>c.deflicker=true,"rostos"=>c.faces=it.next().context("Falta intensidade")?.parse()?,"interp-modelo" => c.interp_model = it.next().context("Falta valor")?.parse()?,
            "crf" => c.crf = it.next().context("Falta valor")?.parse()?,
            "preset" => c.preset = it.next().context("Falta valor")?.parse()?,
            "codec" => c.codec = it.next().context("Falta valor")?.parse()?,
            "audio" => c.audio = it.next().context("Falta valor")?.parse()?,
            "segmento" => c.segment_sec = it.next().context("Falta valor")?.parse()?,
            "disco-gb" => c.tmp_budget_gb = it.next().context("Falta valor")?.parse()?,
            "gpu" => c.gpu = it.next().context("Falta valor")?.parse()?,
            "tile" => c.tile = it.next().context("Falta valor")?.parse()?,
            "threads" => c.threads = it.next().context("Falta valor")?.parse()?,
            "cmd" => c.custom_cmd = it.next().context("Falta valor")?.parse()?,
            "ferramentas" => c.tools_dir = it.next().context("Falta valor")?.parse()?,
            "workdir" => c.workdir = it.next().context("Falta valor")?.parse()?,
            "manter" => c.keep = true,
            "y" => c.overwrite = true,
            "recomecar" => c.restart = true,
            "dry-run" => c.dry_run = true,
            "v" => c.verbose = true,
            _ => bail!("Opção desconhecida {k}"),
        }
    }
    if !c.profile.is_empty() {
        let ps = profiles();
        let p = &ps[&c.profile];
        ensure!(!p.is_null(), "Perfil inválido");
        if !set.contains(&"ruido") {
            c.denoise = p["denoise"].as_u64().unwrap() as u32
        }
        if !set.contains(&"desentrelacar") {
            c.deinterlace = p["deinterlace"].as_str().unwrap().into()
        }
    }
    if !set.contains(&"modelo") {
        c.model = match (c.engine.as_str(), c.profile.as_str()) {
            ("repixel", "anime") => "art",
            ("realesrgan", "anime") => "realesr-animevideov3",
            ("realesrgan", _) => "realesrgan-x4plus",
            _ => "general",
        }
        .into()
    }
    Ok(c)
}
pub fn profiles() -> Value {
    let mut p = json!({});
    for (k, d, v) in [
        ("vhs", 3, "Fita caseira"),
        ("dvd", 1, "DVD e TV"),
        ("anime", 1, "Animação"),
        ("hd", 1, "Vídeo progressivo"),
    ] {
        p[k] = json!({"model":if k=="anime"{"realesr-animevideov3"}else{"realesrgan-x4plus"},"denoise":d,"deinterlace":if k=="hd"{"off"}else{"auto"},"descricao":v});
    }
    p
}
impl Config {
    pub fn prepare(&mut self, web: bool) -> Result<()> {
        if web {
            ensure!(
                self.tools_dir.is_empty()
                    && self.workdir.is_empty()
                    && self.custom_cmd.is_empty()
                    && self.models_dir.is_empty()
                    && !self.dry_run
                    && self.engine != "custom",
                "Opção exclusiva do terminal"
            );
        }
        ensure!(
            matches!(
                self.engine.as_str(),
                "repixel" | "realesrgan" | "lanczos" | "custom"
            ),
            "Motor inválido"
        );
        ensure!(
            matches!(self.deinterlace.as_str(), "auto" | "off" | "on" | "bob")
                && matches!(self.interp_engine.as_str(), "ffmpeg" | "rife" | "rife-cpu"),
            "Filtro inválido"
        );
        ensure!(
            matches!(
                self.codec.as_str(),
                "libx264" | "libx265" | "h264_nvenc" | "hevc_nvenc"
            ) && matches!(self.audio.as_str(), "copy" | "aac" | "none"),
            "Codec inválido"
        );
        ensure!(
            self.audio_clean == 0 || self.audio == "aac",
            "Limpeza requer AAC"
        );
        ensure!(
            self.crf <= 51
                && self.sharpen <= 3
                && self.audio_clean <= 3
                && self.denoise <= 5
                && self.interp <= 4
                && self.scale <= 4
                && self.target_height <= 16384
                && self.segment_sec <= 86400
                && (0.01..=10000.).contains(&self.tmp_budget_gb),
            "Valor fora dos limites"
        );
        for s in [&self.model, &self.interp_model, &self.preset] {
            ensure!(
                s.starts_with(|x: char| x.is_ascii_alphanumeric())
                    && s.bytes()
                        .all(|x| x.is_ascii_alphanumeric() || b"_-. ".contains(&x)),
                "Nome inválido"
            )
        }
        ensure!(
            self.gpu == "auto" || self.gpu.split(',').all(|x| x.parse::<u16>().is_ok()),
            "GPU inválida"
        );
        ensure!(
            self.threads.split(':').count() == 3
                && self
                    .threads
                    .split(':')
                    .all(|x| matches!(x.parse::<u8>(), Ok(1..=128))),
            "Threads inválidas"
        );
        ensure!(self.faces<=100 && (self.faces==0 || (self.engine=="repixel"&&!self.vectorize)),"Rostos exige RePixel e intensidade de 0 a 100"); if self.engine == "repixel" {
            ensure!(
                matches!(
                    self.model.as_str(),
                    "general" | "art" | "photo" | "web-photo" | "text" | "fine-detail"
                ),
                "Modelo inválido para RePixel"
            )
        }
        if self.engine == "custom" {
            ensure!(
                self.custom_cmd.contains("{in}") && self.custom_cmd.contains("{out}"),
                "Use {0} e {1}",
                "{in}",
                "{out}"
            )
        }
        let i = fs::canonicalize(&self.input).context("Entrada não encontrada")?;
        ensure!(i.is_file(), "Escolha um arquivo");
        let o = if self.output.is_empty() {
            i.with_file_name(format!(
                "{}_restaurado.mp4",
                i.file_stem().unwrap().to_string_lossy()
            ))
        } else {
            std::path::absolute(&self.output)?
        };
        ensure!(
            matches!(ext(&o), "mp4" | "mov" | "mkv" | "m4v"),
            "Use MP4, MKV, MOV ou M4V"
        );
        let o =
            fs::canonicalize(o.parent().context("Pasta inválida")?)?.join(o.file_name().unwrap());
        ensure!(
            i != o && (!o.exists() || self.overwrite) && !o.is_symlink(),
            "Saída já existe ou coincide com a entrada"
        );
        self.input = strp(&i);
        self.output = strp(&o);
        Ok(())
    }
}
