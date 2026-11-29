// JARVIS OMEGA - System Tray

pub fn setup_tray(_app: &tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    tracing::info!("System tray initialized");
    Ok(())
}
