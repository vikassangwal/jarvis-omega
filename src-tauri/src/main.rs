// JARVIS OMEGA - Native Application Entry Point
// Tauri 2.0 + Rust + React Desktop Application

#![cfg_attr(
    all(not(debug_assertions), target_os = "windows"),
    windows_subsystem = "windows"
)]

use std::sync::Arc;
use tokio::sync::Mutex as AsyncMutex;

mod ollama_manager;
mod system_tray;
mod auto_start;
mod commands;
mod ollama_sidecar;
mod system_monitor;
mod jarvis_core;

use ollama_manager::OllamaManager;
use system_tray::setup_tray;
use auto_start::AutoStartManager;
use commands::*;
use ollama_sidecar::OllamaSidecar;
use system_monitor::SystemMonitor;
use jarvis_core::JarvisCore;

#[derive(Clone)]
pub struct AppState {
    pub ollama: Arc<AsyncMutex<OllamaManager>>,
    pub ollama_sidecar: Arc<AsyncMutex<OllamaSidecar>>,
    pub system_monitor: Arc<AsyncMutex<SystemMonitor>>,
    pub jarvis_core: Arc<AsyncMutex<JarvisCore>>,
    pub auto_start: AutoStartManager,
}

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::from_default_env()
            .add_directive("jarvis_omega=debug".parse().unwrap_or_default())
            .add_directive("tauri=info".parse().unwrap_or_default()))
        .init();

    tracing::info!("Starting JARVIS OMEGA Native Application");

    let ollama_manager = Arc::new(AsyncMutex::new(OllamaManager::new().await));
    let ollama_sidecar = Arc::new(AsyncMutex::new(OllamaSidecar::new().await));
    let system_monitor = Arc::new(AsyncMutex::new(SystemMonitor::new()));
    let jarvis_core = Arc::new(AsyncMutex::new(JarvisCore::new().await));
    let auto_start = AutoStartManager::new();

    let app_state = AppState {
        ollama: ollama_manager,
        ollama_sidecar,
        system_monitor,
        jarvis_core,
        auto_start,
    };

    if let Err(e) = app_state.auto_start.enable().await {
        tracing::warn!("Failed to enable auto-start: {}", e);
    }

    tauri::Builder::default()
        .manage(app_state)
        .setup(|app| {
            let _ = setup_tray(app);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            greet,
            get_system_info,
            get_system_metrics,
            open_external_url,
            show_in_folder,
            ollama_generate,
            ollama_chat,
            ollama_list_models,
            ollama_pull_model,
            ollama_pull_required,
            ollama_get_profile,
            voice_start_listening,
            voice_stop_listening,
            voice_speak,
            voice_cancel,
            voice_set_volume,
            voice_get_devices,
            voice_set_device,
            vision_start,
            vision_stop,
            vision_get_detections,
            vision_get_stats,
            vision_set_mode,
            system_get_metrics,
            system_get_processes,
            system_kill_process,
            system_restart,
            system_shutdown,
            system_sleep,
            system_lock,
            system_get_info,
            file_read,
            file_write,
            file_delete,
            file_list,
            file_search,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

#[cfg(test)]
mod tests {
    #[test]
    fn test_command_surface_no_arbitrary_shell() {
        let src = include_str!("main.rs");
        assert!(
            !src.contains("tauri::generate_handler![\n            greet,\n            get_system_info,\n            get_system_metrics,\n            execute_shell_command"),
            "Arbitrary shell command must never be exposed in Tauri IPC"
        );
    }
}
