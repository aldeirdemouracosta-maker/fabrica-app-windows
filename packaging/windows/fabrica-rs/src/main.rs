#![cfg_attr(windows, windows_subsystem = "windows")]
mod desktop;
mod lab;
fn main() -> eframe::Result<()> {
    if std::env::var_os("FABRICA_WINDOW_TEST").is_some() {
        std::panic::set_hook(Box::new(|info| {
            let _ = std::fs::write("ada-window-error.log", info.to_string());
        }));
    }
    let result = run();
    if let Err(error) = &result {
        if std::env::var_os("FABRICA_WINDOW_TEST").is_some() {
            let _ = std::fs::write("ada-window-error.log", format!("{error:?}"));
        }
    }
    result
}

fn run() -> eframe::Result<()> {
    let opts = eframe::NativeOptions {
        viewport: eframe::egui::ViewportBuilder::default()
            .with_inner_size([1520., 880.])
            .with_min_inner_size([1024., 640.]),
        ..Default::default()
    };
    eframe::run_native(
        "Fábrica • Windows x64",
        opts,
        Box::new(|cc| {
            cc.egui_ctx.set_zoom_factor(1.0);
            Ok(Box::new(desktop::Studio::new()))
        }),
    )
}
