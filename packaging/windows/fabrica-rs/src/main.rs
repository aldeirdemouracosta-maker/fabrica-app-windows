#![cfg_attr(windows, windows_subsystem = "windows")]
mod desktop;
fn main() -> eframe::Result<()> {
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
