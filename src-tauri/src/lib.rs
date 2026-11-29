// JARVIS OMEGA - Tauri Library Entry Point
// Re-exports all modules for easy importing

pub mod auto_start;
pub mod commands;
pub mod ollama_manager;
pub mod ollama_sidecar;
pub mod system_monitor;
pub mod system_tray;
pub mod jarvis_core;

pub use auto_start::{AutoStartManager, AutoStartConfig};
pub use ollama_manager::{OllamaManager, OllamaConfig};
pub use ollama_sidecar::OllamaSidecar;
pub use system_monitor::{SystemMonitor, SystemMetrics};
pub use jarvis_core::JarvisCore;
pub use system_tray::{setup_tray, SystemTrayManager};

use tauri::Manager;
use std::sync::Arc;
use tokio::sync::Mutex as AsyncMutex;

#[derive(Clone)]
pub struct AppState {
    pub ollama: Arc<tokio::sync::Mutex<OllamaManager>>,
    pub ollama_sidecar: Arc<tokio::sync::Mutex<OllamaSidecar>>,
    pub system_monitor: Arc<tokio::sync::Mutex<SystemMonitor>>,
    pub jarvis_core: Arc<tokio::sync::Mutex<JarvisCore>>,
    pub auto_start: AutoStartManager,
}

impl AppState {
    pub fn new(
        ollama: Arc<tokio::sync::Mutex<OllamaManager>>,
        ollama_sidecar: Arc<tokio::sync::Mutex<OllamaSidecar>>,
        system_monitor: Arc<tokio::sync::Mutex<SystemMonitor>>,
        jarvis_core: Arc<tokio::sync::Mutex<JarvisCore>>,
        auto_start: AutoStartManager,
    ) -> Self {
        Self {
            ollama,
            ollama_sidecar,
            system_monitor,
            jarvis_core,
            auto_start,
        }
    }
}

pub async fn initialize_app_state() -> Result<AppState, Box<dyn std::error::Error>> {
    let ollama_manager = Arc::new(tokio::sync::Mutex::new(OllamaManager::new().await?));
    let ollama_sidecar = Arc::new(tokio::sync::Mutex::new(OllamaSidecar::new().await));
    let system_monitor = Arc::new(tokio::sync::Mutex::new(SystemMonitor::new().await?));
    let jarvis_core = Arc::new(tokio::sync::Mutex::new(JarvisCore::new().await));
    let auto_start = AutoStartManager::new();

    let app_state = AppState {
        ollama: ollama_manager.clone(),
        ollama_sidecar: ollama_sidecar.clone(),
        system_monitor: system_monitor.clone(),
        jarvis_core: jarvis_core.clone(),
        auto_start,
    };

    // Enable auto-start automatically
    if let Err(e) = app_state.auto_start.enable().await {
        tracing::warn!("Failed to enable auto-start: {}", e);
    }

    Ok(app_state)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn test_auto_start_enable_disable() {
        let manager = AutoStartManager::new();

        // Test enable
        assert!(manager.enable().await.is_ok());
        assert!(manager.is_enabled().await);

        // Test disable
        assert!(manager.disable().await.is_ok());
        assert!(!manager.is_enabled().await);

        // Test toggle
        assert!(manager.toggle().await.unwrap());
        assert!(manager.is_enabled().await);

        assert!(!manager.toggle().await.unwrap());
        assert!(!manager.is_enabled().await);
    }
}