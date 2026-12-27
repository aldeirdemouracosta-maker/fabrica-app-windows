use eframe::egui::{self, Color32, RichText, ScrollArea, TextEdit};
use fabrica::*;
use std::{
    path::PathBuf,
    sync::mpsc::{self, Receiver},
    thread,
};
const MINT: Color32 = Color32::from_rgb(100, 226, 192);
#[derive(Default)]
pub struct Studio {
    lab: crate::lab::Lab,
    home: bool,
    settings: bool,
    help: bool,
    light: bool,
    confirm: bool,
    ada: Option<egui::TextureHandle>,
    tool: Option<(bool, Receiver<Res<String>>)>,
    report: String,
    tab: usize,
    connected: Option<u16>,
    root: PathBuf,
    files: Vec<PathBuf>,
    filter: String,
    file: PathBuf,
    old: String,
    draft: String,
    review: Option<String>,
    history: Vec<(PathBuf, String, String)>,
    goal: String,
    answer: String,
    status: String,
    port: u16,
    model: String,
    job: Option<(bool, Receiver<Res<String>>)>,
}
impl Studio {
    pub fn new() -> Self {
        Self {
            home: true,
            port: 8080,
            model: "auto".into(),
            status: "Abra uma pasta para começar.".into(),
            ..Default::default()
        }
    }
    fn apply(&mut self) {
        match replace(&self.root, &self.file, &self.old, &self.draft) {
            Ok(()) => {
                self.history
                    .push((self.file.clone(), self.old.clone(), self.draft.clone()));
                self.report.clear();
                self.old.clone_from(&self.draft);
                self.review = None;
                self.status = "Alteração gravada. Você pode desfazer nesta sessão.".into()
            }
            Err(e) => self.status = e,
        }
    }
    fn undo(&mut self) {
        if let Some((file, a, b)) = self.history.last() {
            match replace(&self.root, file, b, a) {
                Ok(()) => {
                    if self.file == *file {
                        self.old.clone_from(a);
                        self.draft.clone_from(a)
                    }
                    self.report.clear();
                    self.history.pop();
                    self.status = "Alteração desfeita.".into()
                }
                Err(e) => self.status = e,
            }
        }
    }
    fn send(&mut self, edit: bool, ctx: &egui::Context) {
        let (tx, rx) = mpsc::channel();
        self.job = Some((edit, rx));
        self.answer.clear();
        let (port, m, g, c, ctx) = (
            self.port,
            self.model.clone(),
            self.goal.clone(),
            self.old.clone(),
            ctx.clone(),
        );
        thread::spawn(move || {
            let _ = tx.send(ask(port, &m, &g, &c, edit));
            ctx.request_repaint();
        });
        self.status = "Consultando o servidor local…".into()
    }
}
impl eframe::App for Studio {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        self.draw(ctx)
    }
}
impl Studio {
    fn draw(&mut self, ctx: &egui::Context) {
        if let Some((edit, rx)) = &self.job {
            if let Ok(result) = rx.try_recv() {
                self.connected = result.is_ok().then_some(self.port);
                match result {
                    Ok(v) if *edit => {
                        self.status = if self.old == v {
                            "Nenhuma mudança.".into()
                        } else {
                            self.home = false;
                            self.review = Some(diff(&self.old, &v));
                            self.draft = v;
                            "Revise a proposta antes de aplicar. Testes não executados.".into()
                        }
                    }
                    Ok(v) => {
                        self.answer = v;
                        self.status = "Resposta recebida.".into()
                    }
                    Err(e) => self.status = e,
                }
                self.job = None
            }
        }
        if let Some((zip, rx)) = &self.tool {
            if let Ok(r) = rx.try_recv() {
                let zip = *zip;
                self.tool = None;
                match r {
                    Ok(v) if zip => self.open(v.into()),
                    Ok(v) => {
                        self.report = v;
                        self.status = "Execução encerrada. Veja o relatório.".into();
                        self.tab = 1
                    }
                    Err(e) => self.status = e,
                }
            }
        }
        let idle = self.job.is_none() && self.tool.is_none();
        let clean = idle && self.draft == self.old && self.review.is_none();
        let selected = !self.file.as_os_str().is_empty();
        let loaded = !self.root.as_os_str().is_empty();
        let mut visuals = if self.light {
            egui::Visuals::light()
        } else {
            egui::Visuals::dark()
        };
        if !self.light {
            visuals.panel_fill = rgb(26, 36, 46);
            visuals.window_fill = rgb(35, 48, 61);
            visuals.extreme_bg_color = rgb(17, 28, 37);
            visuals.widgets.inactive.bg_fill = rgb(43, 60, 72);
            visuals.widgets.inactive.weak_bg_fill = rgb(43, 60, 72);
            visuals.widgets.hovered.weak_bg_fill = rgb(10, 81, 130);
            visuals.override_text_color = Some(rgb(218, 235, 248));
            visuals.selection.bg_fill = rgb(7, 89, 151);
            visuals.widgets.noninteractive.bg_stroke = egui::Stroke::new(1.0_f32, rgb(73, 94, 106));
        }
        ctx.set_visuals(visuals);
        self.lab.show(ctx);
        let accent = if self.light {
            rgb(0, 95, 145)
        } else {
            rgb(97, 225, 255)
        };
        let tex = self
            .ada
            .get_or_insert_with(|| {
                let im = image::load_from_memory(include_bytes!(
                    "../../../../fabrica-go/frontend/dist/img/ada.jpg"
                ))
                .unwrap()
                .to_rgba8();
                ctx.load_texture(
                    "ada",
                    egui::ColorImage::from_rgba_unmultiplied(
                        [im.width() as usize, im.height() as usize],
                        im.as_raw(),
                    ),
                    Default::default(),
                )
            })
            .id();
        let online = self.connected == Some(self.port);
        egui::TopBottomPanel::top("top")
            .exact_height(62.)
            .show(ctx, |ui| {
                ui.horizontal_centered(|ui| {
                    ui.colored_label(accent, RichText::new("⚙").size(38.));
                    ui.vertical(|ui| {
                        ui.add_space(7.);
                        ui.label(
                            RichText::new("FÁBRICA - APP")
                                .size(23.)
                                .strong()
                                .color(accent),
                        );
                        ui.label(
                            RichText::new("LOCAL AI SOFTWARE ENGINEERING")
                                .size(10.)
                                .color(accent),
                        );
                    });
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui.button("  ?  Ajuda  ").clicked() {
                            self.help = true
                        }
                        if ui.button("  ⚙  Configuração  ").clicked() {
                            self.settings = true
                        }
                        if ui.button("  ☀  Tema  ").clicked() {
                            self.light = !self.light
                        }
                        ui.add_space(32.);
                        ui.colored_label(
                            if online { MINT } else { accent },
                            if online {
                                "●  IA LOCAL  ·  última resposta recebida"
                            } else {
                                "○  IA LOCAL  ·  sem confirmação"
                            },
                        );
                    });
                });
            });
        egui::TopBottomPanel::bottom("status")
            .min_height(30.)
            .show(ctx, |ui| {
                ui.add_space(5.);
                ui.horizontal_wrapped(|ui| {
                    ui.strong(
                        self.root
                            .file_name()
                            .map(|x| x.to_string_lossy().to_string())
                            .unwrap_or("Sem projeto".into()),
                    );
                    ui.separator();
                    ui.colored_label(accent, &self.status);
                });
            });
        egui::SidePanel::left("menu")
            .exact_width((ctx.screen_rect().width() * 0.133).clamp(142., 215.))
            .show(ctx, |ui| {
                ui.add_space(10.);
                ScrollArea::vertical().show(ui, |ui| {
                    for (i, label) in [
                        "🏠    Início",
                        "📂    Projeto",
                        "💡    IA local",
                        "➕    Novo projeto",
                        "⬇    Importar ZIP",
                        "▶    Execuções",
                        "↺    Desfazer",
                        "📝    Editor",
                        "☑    Testes",
                        "⚙    Configuração",
                        "Laboratório",
                        "•••    Mais opções",
                    ]
                    .iter()
                    .enumerate()
                    {
                        let enabled = match i {
                            0 | 1 | 3 | 4 => clean,
                            6 => clean && !self.history.is_empty(),
                            7 => selected,
                            8 => loaded && clean,
                            _ => true,
                        };
                        let active = (i == 0 && self.home) || (i == 7 && !self.home);
                        let b = egui::Button::new(RichText::new(*label).size(14.))
                            .frame(active)
                            .fill(if active {
                                rgb(27, 85, 101)
                            } else {
                                Color32::TRANSPARENT
                            })
                            .min_size(egui::vec2(ui.available_width(), 41.));
                        if ui.add_enabled(enabled, b).clicked() {
                            match i {
                                0 => self.home = true,
                                1 => self.pick(),
                                2 | 9 => self.settings = true,
                                3 => self.create(),
                                4 => self.import(ctx),
                                5 => self.tab = 1,
                                6 => self.undo(),
                                7 => self.home = false,
                                8 => self.confirm = true,
                                10 => self.lab.open = true,
                                _ => self.advanced(),
                            }
                        }
                    }
                });
            });
        egui::SidePanel::right("ada").exact_width((ctx.screen_rect().width()*0.223).clamp(250.,390.)).show(ctx,|ui|{
 ui.add_space(12.);ui.horizontal(|ui|{ui.colored_label(accent,"💬");ui.strong("ASSISTENTE IA   /   ADA");});ui.add_space(7.);ui.separator();
 ui.add_space(10.);ui.horizontal_top(|ui|{
 ui.add(egui::Image::new((tex,egui::vec2(54.,54.))).uv(egui::Rect::from_min_max(egui::pos2(0.,0.035),egui::pos2(0.44,0.475))).corner_radius(27.));
 ui.vertical(|ui|{ui.colored_label(accent,"Ada");ui.label("Olá! Posso explicar seu código, propor correções e ajudar com os testes. Por onde começamos?");});
 });
 ui.add_space(8.);
 let space=(ui.available_height()-260.).max(20.);
 ScrollArea::vertical().id_salt("response").max_height(space).auto_shrink([false,false]).show(ui,|ui|{ui.label(&self.answer);});
 ui.separator();
 ui.add(TextEdit::multiline(&mut self.goal).hint_text("Digite sua mensagem…").desired_rows(3));
 ui.horizontal(|ui|{
 if ui.add_enabled(clean,egui::Button::new("Enviar")).clicked(){self.send(false,ctx)}
 if ui.add_enabled(clean&&selected,egui::Button::new("Propor edição")).clicked(){self.send(true,ctx)}
 if self.job.is_some()&&ui.button("Ignorar").clicked(){self.job=None;self.status="Resposta ignorada. A geração pode continuar no servidor.".into()}
 });
 ui.small("O pedido e o arquivo aberto vão ao servidor local. Confira os dados antes de enviar.");
 ui.separator();ui.colored_label(accent,"AÇÕES DA ASSISTENTE");
 for (label,msg) in [("Corrigir erros","Corrija os erros neste arquivo mantendo o comportamento previsto."),("Explicar código","Explique este arquivo em português e aponte riscos."),("Gerar interface","Crie uma interface acessível neste arquivo.")]{if ui.add_sized([ui.available_width(),25.],egui::Button::new(label)).clicked(){self.goal=msg.into()}}
 if ui.add_enabled(loaded&&clean,egui::Button::new("▶  Executar testes")).clicked(){self.confirm=true}
 });
        egui::TopBottomPanel::bottom("dash")
            .resizable(true)
            .min_height((ctx.screen_rect().height() * 0.22).min(215.))
            .default_height((ctx.screen_rect().height() * 0.29).max(138.))
            .show(ctx, |ui| {
                ui.columns(2, |cols| {
                    let ui = &mut cols[0];
                    ui.horizontal(|ui| {
                        ui.colored_label(accent, "📂  Projeto");
                        ui.add(
                            TextEdit::singleline(&mut self.filter)
                                .hint_text("Filtrar arquivos")
                                .desired_width(120.),
                        );
                        if ui
                            .add_enabled(clean && loaded, egui::Button::new("↻"))
                            .clicked()
                        {
                            match scan(&self.root) {
                                Ok(v) => self.files = v,
                                Err(e) => self.status = e,
                            }
                        }
                    });
                    ui.separator();
                    ScrollArea::both().id_salt("files").show(ui, |ui| {
                        if !loaded {
                            ui.weak("Abra uma pasta para listar os arquivos.");
                        }
                        ui.add_enabled_ui(clean, |ui| {
                            let filter = self.filter.to_lowercase();
                            for f in &self.files {
                                let name = f.to_string_lossy();
                                if !name.to_lowercase().contains(&filter) {
                                    continue;
                                }
                                if ui
                                    .selectable_label(self.file == *f, format!("  📄   {name}"))
                                    .clicked()
                                {
                                    match read(&self.root, f) {
                                        Ok(s) => {
                                            self.home = false;
                                            self.old = s.clone();
                                            self.draft = s;
                                            self.file = f.clone();
                                            self.answer.clear();
                                            self.status = "Arquivo aberto.".into()
                                        }
                                        Err(e) => self.status = e,
                                    }
                                }
                            }
                        });
                    });
                    let ui = &mut cols[1];
                    ui.horizontal(|ui| {
                        for (i, name) in
                            ["Resumo", "Testes", "Diff", "Histórico"].iter().enumerate()
                        {
                            ui.selectable_value(&mut self.tab, i, *name);
                        }
                    });
                    ui.separator();
                    ScrollArea::vertical()
                        .id_salt("log")
                        .show(ui, |ui| match self.tab {
                            0 => {
                                ui.colored_label(accent, "DIAGNÓSTICO DO PROJETO");
                                ui.label(format!("Arquivos listados     {}", self.files.len()));
                                ui.label(format!(
                                    "Alterações nesta sessão     {}",
                                    self.history.len()
                                ));
                                ui.label(format!("Servidor local     127.0.0.1:{}", self.port));
                                ui.label(if self.tool.is_some() {
                                    "Processando…"
                                } else if self.report.is_empty() {
                                    "Testes ainda não executados"
                                } else {
                                    "Consulte a última execução na aba Testes"
                                });
                            }
                            1 => {
                                ui.monospace(if self.report.is_empty() {
                                    "Sem relatório de execução."
                                } else {
                                    &self.report
                                });
                            }
                            2 => {
                                ui.monospace(
                                    self.review.as_deref().unwrap_or("Sem proposta em revisão."),
                                );
                            }
                            _ => {
                                for (f, _, _) in self.history.iter().rev() {
                                    ui.label(f.to_string_lossy());
                                }
                            }
                        });
                });
            });
        egui::Window::new("IA local • Configuração")
            .open(&mut self.settings)
            .show(ctx, |ui| {
                ui.add_enabled_ui(idle, |ui| {
                    ui.horizontal(|ui| {
                        ui.label("127.0.0.1");
                        ui.add(egui::DragValue::new(&mut self.port).range(1..=65535));
                    });
                    ui.horizontal(|ui| {
                        for (n, p) in [("llama.cpp", 8080), ("Ollama", 11434), ("LM Studio", 1234)]
                        {
                            ui.selectable_value(&mut self.port, p, n);
                        }
                    });
                    ui.label("Modelo");
                    ui.text_edit_singleline(&mut self.model);
                });
            });
        egui::Window::new("Ajuda").open(&mut self.help).show(ctx,|ui|{ui.label("Abra um projeto e escolha um arquivo na lista inferior. A Ada usa um servidor local compatível com /v1. Revise o diff antes de aplicar. Desfazer vale para a sessão atual. Mais opções abre o agente em Go em outra janela.");});
        if self.confirm {
            egui::Window::new("Confirmar testes").collapsible(false).show(ctx,|ui|{
 ui.label("Execute só projetos confiáveis. A cópia temporária não isola o computador nem a rede.");
 ui.label(self.root.display().to_string());
 if ui.add_enabled(clean&&loaded,egui::Button::new("Executar na cópia")).clicked(){self.confirm=false;self.start(vec!["test".into(),self.root.clone()],false,ctx)}
 if ui.button("Cancelar").clicked(){self.confirm=false}
 });
        }
        egui::CentralPanel::default().show(ctx, |ui| {
            if self.home || self.file.as_os_str().is_empty() {
                let r = ui.available_rect_before_wrap();
                background(ui, r);
                ui.add_space(r.height() * 0.21);
                ui.vertical_centered(|ui| {
                    ui.label(
                        RichText::new("BEM-VINDO À FÁBRICA - APP")
                            .strong()
                            .size((r.width() / 20.).clamp(20., 42.))
                            .color(Color32::WHITE),
                    );
                    ui.add_space(5.);
                    ui.label(
                        RichText::new("SUA FÁBRICA LOCAL DE APLICATIVOS POR IA")
                            .size((r.width() / 34.).clamp(12., 21.))
                            .color(rgb(89, 228, 253)),
                    );
                    ui.add_space(r.height() * 0.09);
                    ui.label(
                        RichText::new(
                            "Abra seu projeto, revise o código com a Ada e execute os testes.",
                        )
                        .size((r.width() / 50.).clamp(13., 18.))
                        .color(Color32::WHITE),
                    );
                    ui.add_space(r.height() * 0.095);
                    ui.horizontal(|ui| {
                        let pad = ((r.width() - 545.) * 0.34).clamp(6., 150.);
                        let w = (r.width() - 2. * pad - 16.) / 3.;
                        ui.add_space(pad);
                        for (i, name) in ["IMPORTAR ZIP", "ABRIR PROJETO", "NOVO PROJETO"]
                            .iter()
                            .enumerate()
                        {
                            if metal_button(ui, i, name, w, clean) {
                                match i {
                                    0 => self.import(ctx),
                                    1 => self.pick(),
                                    _ => self.create(),
                                }
                            }
                        }
                    });
                });
                return;
            }
            ui.strong(self.file.to_string_lossy());
            ui.separator();
            ui.horizontal(|ui| {
                if self.review.is_some() {
                    if ui.button("Confirmar e aplicar").clicked() {
                        self.apply()
                    }
                    if ui.button("Voltar ao editor").clicked() {
                        self.review = None
                    }
                } else if ui
                    .add_enabled(
                        idle && self.old != self.draft,
                        egui::Button::new("Revisar diferenças"),
                    )
                    .clicked()
                {
                    self.review = Some(diff(&self.old, &self.draft))
                }
                if ui
                    .add_enabled(
                        idle && self.old != self.draft,
                        egui::Button::new("Descartar"),
                    )
                    .clicked()
                {
                    self.review = None;
                    self.draft.clone_from(&self.old);
                    self.status = "Proposta descartada.".into()
                }
            });
            ScrollArea::both().id_salt(&self.file).show(ui, |ui| {
                if let Some(patch) = &self.review {
                    for line in patch.lines() {
                        ui.label(RichText::new(line).monospace().color(
                            match line.as_bytes().first() {
                                Some(b'+') => MINT,
                                Some(b'-') => Color32::LIGHT_RED,
                                Some(b'@') => Color32::LIGHT_BLUE,
                                _ => Color32::LIGHT_GRAY,
                            },
                        ));
                    }
                } else {
                    ui.add_enabled(
                        idle,
                        TextEdit::multiline(&mut self.draft)
                            .code_editor()
                            .desired_width(f32::INFINITY)
                            .desired_rows(36)
                            .id_salt(&self.file),
                    );
                }
            });
        });
    }
}
fn rgb(r: u8, g: u8, b: u8) -> Color32 {
    Color32::from_rgb(r, g, b)
}
fn background(ui: &egui::Ui, r: egui::Rect) {
    let mut mesh = egui::Mesh::default();
    for j in 0..=40 {
        for i in 0..=40 {
            let (x, y) = (i as f32 / 40., j as f32 / 40.);
            let k = ((1. - (x - 0.5).abs() * 2.).max(0.)
                * (1. - 0.6 * y)
                * (1. - (y - 0.1).abs() * 0.75)
                * 90.) as u8;
            mesh.colored_vertex(
                r.min + egui::vec2(r.width() * x, r.height() * y),
                rgb(14 + k / 6, 24 + k / 3, 32 + k / 2),
            );
            if i > 0 && j > 0 {
                let n = j * 41 + i;
                mesh.add_triangle(n - 42, n - 1, n);
                mesh.add_triangle(n - 42, n, n - 41);
            }
        }
    }
    let p = ui.painter_at(r);
    p.add(egui::Shape::mesh(mesh));
    use egui::{pos2, vec2, Stroke};
    for i in 0..32 {
        let d = i as f32 * 50.;
        let grid = Stroke::new(0.7_f32, rgb(35, 52, 62));
        p.line_segment(
            [r.left_top() + vec2(d, 0.), r.left_bottom() + vec2(d, 0.)],
            grid,
        );
        p.line_segment(
            [r.left_top() + vec2(0., d), r.right_top() + vec2(0., d)],
            grid,
        );
    }
    for sign in [-1., 1.] {
        let corner = if sign < 0. {
            r.right_top()
        } else {
            r.left_bottom()
        };
        let loc = |x: f32, y: f32| corner + vec2(x * sign, -y * sign);
        for i in 0..5 {
            let d = i as f32;
            let line = Stroke::new(1.5_f32, rgb(33, 63, 75));
            let end = loc(135. + 15. * d, 22. + 12. * d);
            p.add(egui::Shape::line(
                vec![
                    loc(0., 63. + 12. * d),
                    loc(55. + d * 8., 63. + 12. * d),
                    loc(96. + d * 8., 22. + 12. * d),
                    end,
                ],
                line,
            ));
            p.circle_stroke(end, 3., line);
        }
        let x = corner.x + sign * 2.;
        p.line_segment(
            [pos2(x, r.center().y - 31.), pos2(x, r.center().y + 31.)],
            Stroke::new(3.0_f32, rgb(71, 217, 246)),
        );
    }
    let a = r.min
        + vec2(
            r.width() * 0.19,
            r.height() * 0.21
                + (r.width() / 20.).clamp(20., 42.) * 1.2
                + (r.width() / 34.).clamp(12., 21.) * 1.2
                + 17.,
        );
    p.line_segment(
        [a, a + vec2(r.width() * 0.62, 0.)],
        Stroke::new(1.0_f32, rgb(54, 117, 138)),
    );
    p.line_segment(
        [a, a + vec2(r.width() * 0.10, 0.)],
        Stroke::new(3.0_f32, rgb(71, 224, 247)),
    );
}
fn metal_button(ui: &mut egui::Ui, i: usize, name: &str, w: f32, enabled: bool) -> bool {
    use egui::{pos2, vec2, Stroke};
    let (r, response) = ui.allocate_exact_size(vec2(w, 56.), egui::Sense::click());
    let light = [rgb(68, 227, 255), rgb(255, 184, 65), rgb(255, 97, 163)][i];
    let p = ui.painter();
    let poly = |pad: f32, fill: Color32, edge: Color32| {
        let b = r.shrink(pad);
        let (l, t, h, z) = (b.left(), b.top(), b.right(), b.bottom());
        let n = 8. - pad * 0.5;
        p.add(egui::Shape::convex_polygon(
            vec![
                pos2(l + n, t),
                pos2(h - n, t),
                pos2(h, t + n),
                pos2(h, z - n),
                pos2(h - n, z),
                pos2(l + n, z),
                pos2(l, z - n),
                pos2(l, t + n),
            ],
            fill,
            Stroke::new(1.0_f32, edge),
        ));
    };
    poly(0., rgb(57, 72, 82), rgb(116, 135, 146));
    poly(3., rgb(14, 22, 31), rgb(31, 41, 51));
    poly(
        6.,
        if enabled && response.hovered() {
            rgb(57, 84, 102)
        } else {
            rgb(35, 51, 63)
        },
        light.gamma_multiply(0.65),
    );
    for y in [r.top() + 3., r.bottom() - 3.] {
        for (size, k) in [(9.0_f32, 0.08), (5., 0.18), (2.5, 1.)] {
            p.line_segment(
                [
                    pos2(r.center().x - w * 0.22, y),
                    pos2(r.center().x + w * 0.22, y),
                ],
                Stroke::new(size, light.gamma_multiply(k)),
            );
        }
    }
    let fs = (w / 13.).clamp(10., 16.);
    let logo = if w > 155. {
        ["⬇", "📂", "➕"][i]
    } else {
        ""
    };
    if !logo.is_empty() {
        p.text(
            r.left_center() + vec2(w * 0.13, 0.),
            egui::Align2::CENTER_CENTER,
            logo,
            egui::FontId::proportional(18.),
            light,
        );
    }
    p.text(
        r.center() + vec2(if logo.is_empty() { 0. } else { 10. }, 0.),
        egui::Align2::CENTER_CENTER,
        name,
        egui::FontId::proportional(fs),
        if enabled {
            Color32::WHITE
        } else {
            Color32::GRAY
        },
    );
    enabled
        && response
            .on_hover_cursor(egui::CursorIcon::PointingHand)
            .clicked()
}
impl Studio {
    fn open(&mut self, p: PathBuf) {
        match scan(&p) {
            Ok(v) => {
                self.root = p;
                self.files = v;
                self.history.clear();
                self.report.clear();
                self.file.clear();
                self.old.clear();
                self.draft.clear();
                self.filter.clear();
                self.answer.clear();
                self.goal.clear();
                self.home = true;
                self.confirm = false;
                self.status = "Selecione um arquivo na lista inferior.".into()
            }
            Err(e) => self.status = e,
        }
    }
    fn pick(&mut self) {
        if let Some(p) = rfd::FileDialog::new().pick_folder() {
            self.open(p)
        }
    }
    fn create(&mut self) {
        if let Some(p) = rfd::FileDialog::new()
            .set_title("Escolha a pasta que receberá o novo projeto")
            .pick_folder()
        {
            let p = p.join("Novo-Projeto");
            match std::fs::create_dir(&p)
                .and_then(|_| std::fs::write(p.join("README.md"), "# Novo projeto\n"))
            {
                Ok(()) => self.open(p),
                Err(e) => self.status = e.to_string(),
            }
        }
    }
    fn import(&mut self, ctx: &egui::Context) {
        if let Some(zip) = rfd::FileDialog::new()
            .add_filter("Projeto ZIP", &["zip"])
            .pick_file()
        {
            if let Some(p) = rfd::FileDialog::new()
                .set_title("Destino da importação")
                .pick_folder()
            {
                self.start(vec!["zip".into(), zip, p], true, ctx)
            }
        }
    }
    fn advanced(&mut self) {
        if let Err(e) = std::env::current_exe()
            .and_then(|p| std::process::Command::new(p.with_file_name("Fabrica-Go.exe")).spawn())
        {
            self.status = e.to_string()
        }
    }
    fn start(&mut self, args: Vec<PathBuf>, zip: bool, ctx: &egui::Context) {
        let (tx, rx) = mpsc::channel();
        self.tool = Some((zip, rx));
        self.status = "Processando…".into();
        let ctx = ctx.clone();
        thread::spawn(move || {
            let r = std::env::current_exe()
                .and_then(|p| {
                    let mut c = std::process::Command::new(p.with_file_name("AdaTools.exe"));
                    #[cfg(windows)]
                    {
                        use std::os::windows::process::CommandExt;
                        c.creation_flags(0x08000000);
                    }
                    c.args(args).output()
                })
                .map_err(|e| e.to_string())
                .and_then(|o| {
                    if o.status.success() {
                        Ok(String::from_utf8_lossy(&o.stdout).into_owned())
                    } else {
                        Err(String::from_utf8_lossy(&o.stderr).into_owned())
                    }
                });
            let _ = tx.send(r);
            ctx.request_repaint();
        });
    }
}

#[cfg(test)]
#[path = "../tests/ui/robot.rs"]
mod robot;
