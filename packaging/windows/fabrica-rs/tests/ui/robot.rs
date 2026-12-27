// Drive the actual egui widgets without moving the user's system pointer.
use super::Studio;
use eframe::egui::{self, Context, Event, PointerButton, Pos2, RawInput, Rect, Shape};

struct Robot {
    app: Studio,
    ctx: Context,
    screen: Rect,
}

impl Robot {
    fn frame(&mut self, events: Vec<Event>) -> egui::FullOutput {
        let input = RawInput {
            screen_rect: Some(self.screen),
            events,
            ..Default::default()
        };
        self.ctx.run(input, |ctx| self.app.draw(ctx))
    }

    fn click(&mut self, label: &str) {
        self.frame(vec![]);
        let output = self.frame(vec![]);
        let pos = output
            .shapes
            .iter()
            .find_map(|s| {
                if let Shape::Text(t) = &s.shape {
                    let pos = t.pos + t.galley.size() * 0.5;
                    if t.galley.text().trim() == label
                        && s.clip_rect.contains(pos)
                        && self.screen.contains(pos)
                    {
                        return Some(pos);
                    }
                }
                None
            })
            .unwrap_or_else(|| panic!("Control {label} not visible on {:?}", self.screen));
        self.frame(vec![Event::PointerMoved(pos)]);
        for pressed in [true, false] {
            self.frame(vec![Event::PointerButton {
                pos,
                button: PointerButton::Primary,
                pressed,
                modifiers: Default::default(),
            }]);
        }
    }
}

#[test]
fn ada_controls() {
    for (w, h) in [(1520., 880.), (1366., 768.), (1024., 640.)] {
        let mut r = Robot {
            app: Studio::new(),
            ctx: Context::default(),
            screen: Rect::from_min_size(Pos2::ZERO, egui::vec2(w, h)),
        };
        r.click("☀  Tema");
        assert!(r.app.light);
        for (button, expected) in [
            ("Explicar código", "Explique"),
            ("Corrigir erros", "Corrija"),
            ("Gerar interface", "Crie"),
        ] {
            r.click(button);
            assert!(r.app.goal.starts_with(expected));
            assert!(r.app.job.is_none());
        }
        r.click("⚙  Configuração");
        assert!(r.app.settings);
        r.click("Ollama");
        assert_eq!(r.app.port, 11434);
        r.click("LM Studio");
        assert_eq!(r.app.port, 1234);
        r.click("llama.cpp");
        assert_eq!(r.app.port, 8080);
    }
}

#[test]
fn review_apply_and_undo() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("exemplo.rs");
    std::fs::write(&path, "antes").unwrap();
    let mut r = Robot {
        app: Studio::new(),
        ctx: Context::default(),
        screen: Rect::from_min_size(Pos2::ZERO, egui::vec2(1366., 768.)),
    };
    r.app.open(dir.path().to_owned());
    r.click("📄   exemplo.rs");
    assert_eq!(r.app.old, "antes");
    r.app.draft = "depois".into();
    r.click("Revisar diferenças");
    assert_eq!(std::fs::read_to_string(&path).unwrap(), "antes");
    r.click("Descartar");
    assert_eq!(r.app.draft, "antes");
    r.app.draft = "depois".into();
    r.click("Revisar diferenças");
    r.click("Confirmar e aplicar");
    assert_eq!(std::fs::read_to_string(&path).unwrap(), "depois");
    r.click("↺    Desfazer");
    assert_eq!(std::fs::read_to_string(&path).unwrap(), "antes");
}

#[test]
fn laboratory_opens_without_dispatching() {
    let mut r = Robot {
        app: Studio::new(),
        ctx: Context::default(),
        screen: Rect::from_min_size(Pos2::ZERO, egui::vec2(1366.,768.)),
    };
    r.click("Laboratório");
    assert!(r.app.lab.open);
    r.click("Midscene");
    r.click("Solicitar execução");
    r.click("Cancelar");
    r.click("VirtualBox");
    r.click("Iniciar VM");
    r.click("GitHub Actions");
    r.click("Solicitar execução");
    r.click("Cancelar");
}
