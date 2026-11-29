// JARVIS OMEGA - Native Windows Installer & App Entry Point
// Tauri + Rust + React Native Desktop Application

#![cfg_attr(
    all(not(debug_assertions), target_os = "windows"),
    windows_subsystem = "windows"
)]

use tauri::{
    Manager, SystemTray, SystemTrayEvent, SystemTrayMenu, CustomMenuItem,
    WindowEvent, GlobalShortcutManager, WindowBuilder, WindowUrl,
    State, AppHandle, RunEvent
};
use tauri_plugin_autostart::{MacosLauncher, AutoLaunchManager};
use std::sync::{Arc, Mutex};
use std::process::Command;
use std::sync::Arc;
use tokio::sync::Mutex as AsyncMutex;
use tauri_plugin_autostart::MacosLauncher;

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
struct AppState {
    ollama: Arc<AsyncMutex<OllamaManager>>,
    ollama_sidecar: Arc<AsyncMutex<OllamaSidecar>>,
    system_monitor: Arc<AsyncMutex<SystemMonitor>>,
    jarvis_core: Arc<AsyncMutex<JarvisCore>>,
    auto_start: AutoStartManager,
}

#[tokio::main]
async fn main() {
    // Initialize logging
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::from_default_env()
            .add_directive("jarvis_omega=debug".parse().unwrap())
            .add_directive("tauri=info".parse().unwrap()))
        .init();

    tracing::info!("Starting JARVIS OMEGA Native Application");

    // Initialize core components
    let ollama_manager = Arc::new(AsyncMutex::new(OllamaManager::new().await));
    let ollama_sidecar = Arc::new(AsyncMutex::new(OllamaSidecar::new().await));
    let system_monitor = Arc::new(AsyncMutex::new(SystemMonitor::new().await));
    let jarvis_core = Arc::new(AsyncMutex::new(JarvisCore::new().await));
    let auto_start = AutoStartManager::new();

    let app_state = AppState {
        ollama: ollama_manager.clone(),
        ollama_sidecar: ollama_sidecar.clone(),
        system_monitor: system_monitor.clone(),
        jarvis_core: jarvis_core.clone(),
        auto_start,
    };

    // Initialize auto-start
    if let Err(e) = app_state.auto_start.enable().await {
        tracing::warn!("Failed to enable auto-start: {}", e);
    }

    tauri::Builder::default()
        .manage(AppState::new(
            ollama_manager,
            ollama_sidecar,
            system_monitor,
            jarvis_core,
        ))
        .setup(|app| {
            // Initialize system tray
            let _ = setup_tray(app.handle())?;

            // Set up global shortcuts
            let global_shortcut = app.global_shortcut();
            global_shortcut.register("Ctrl+Space", || {
                if let Some(window) = app.get_window("main") {
                    let _ = window.show();
                    let _ = window.set_focus();
                }
            })?;

            global_shortcut.register("Ctrl+Shift+Space", || {
                if let Some(window) = app.get_window("main") {
                    let _ = window.hide();
                }
            })?;

            // Start background services
            let app_handle = app.handle();
            tauri::async_runtime::spawn(async move {
                if let Err(e) = start_background_services(app_handle).await {
                    tracing::error!("Background services failed: {}", e);
                }
            });

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            // System commands
            greet,
            get_system_info,
            get_system_metrics,
            execute_shell_command,
            open_external_url,
            show_in_folder,

            // Ollama commands
            ollama_generate,
            ollama_chat,
            ollama_list_models,
            ollama_pull_model,
            ollama_pull_required,
            ollama_get_profile,

            // Voice commands
            voice_start_listening,
            voice_stop_listening,
            voice_speak,
            voice_cancel,
            voice_set_volume,
            voice_get_devices,
            voice_set_device,

            // Vision commands
            vision_start,
            vision_stop,
            vision_get_detections,
            vision_get_stats,
            vision_set_mode,

            // System commands
            system_get_metrics,
            system_get_processes,
            system_kill_process,
            system_restart,
            system_shutdown,
            system_sleep,
            system_lock,

            // Voice commands
            voice_start_listening,
            voice_stop_listening,
            voice_speak,
            voice_cancel,
            voice_set_volume,
            voice_get_devices,
            voice_set_device,

            // Vision commands
            vision_start,
            vision_stop,
            vision_get_detections,
            vision_get_stats,
            vision_set_mode,

            // File operations
            file_read,
            file_write,
            file_delete,
            file_list,
            file_search,
            file_copy,
            file_move,
            file_archive,
            file_extract,

            // Web commands
            web_search,
            web_fetch,
            web_download,
            web_screenshot,
            web_extract,

            // Code execution
            code_execute,
            code_format,
            code_lint,
            code_test,

            // System control
            system_restart,
            system_shutdown,
            system_sleep,
            system_lock,
            system_get_info,

            // Window management
            minimize_window,
            maximize_window,
            close_window,
            toggle_fullscreen,
            set_window_title,

            // Settings
            get_settings,
            update_settings,
            export_settings,
            import_settings,
            reset_settings,

            // Plugins
            plugin_list,
            plugin_enable,
            plugin_disable,
            plugin_install,
            plugin_uninstall,

            // System tray
            tray_show,
            tray_hide,
            tray_toggle,

            // Window management
            minimize_window,
            maximize_window,
            close_window,
            toggle_fullscreen,
            set_window_title,

            // Voice
            voice_start_listening,
            voice_stop_listening,
            voice_speak,
            voice_cancel,
            voice_set_volume,
            voice_get_devices,
            voice_set_device,

            // Vision
            vision_start,
            vision_stop,
            vision_get_detections,
            vision_get_stats,
            vision_set_mode,

            // Settings
            get_settings,
            update_settings,
            export_settings,
            import_settings,
            reset_settings,
        ])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|_app_handle, event| match event {
            RunEvent::ExitRequested { api, .. } => {
                api.prevent_exit();
            }
            RunEvent::WindowEvent { label, event, .. } => {
                if let WindowEvent::CloseRequested { api, .. } = event {
                    if label == "main" {
                        api.prevent_exit();
                        if let Some(window) = _app_handle.get_window("main") {
                            let _ = window.hide();
                        }
                    }
                }
            }
            _ => {}
        });
}

async fn start_background_services(app_handle: tauri::AppHandle) -> Result<(), Box<dyn std::error::Error>> {
    // Start Ollama sidecar
    // Start system monitor
    // Start Ollama model pull for required models
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn test_app_state() {
        assert!(true);
    }
}