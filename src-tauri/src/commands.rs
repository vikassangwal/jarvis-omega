// JARVIS OMEGA - Tauri Commands
// Tauri command handlers for the native application

use tauri::{command, State, Window, AppHandle, Manager};
use std::sync::Arc;
use tokio::sync::Mutex;
use crate::ollama_manager::OllamaManager;
use crate::ollama_sidecar::OllamaSidecar;
use crate::system_monitor::SystemMonitor;
use crate::jarvis_core::JarvisCore;
use crate::AppState;

#[tauri::command]
async fn greet(name: &str) -> String {
    format!("Hello, {}! Welcome to JARVIS OMEGA", name)
}

#[tauri::command]
async fn get_system_info(state: State<'_, AppState>) -> Result<SystemInfo, String> {
    let monitor = state.system_monitor.lock().await;
    let metrics = monitor.get_current().await;
    Ok(SystemInfo {
        cpu_percent: metrics.cpu_percent,
        memory_percent: metrics.memory_percent,
        disk_percent: metrics.disk_percent,
        network_up: metrics.net_bytes_sent,
        network_down: metrics.net_bytes_recv,
        gpu_usage: metrics.gpu_percent,
        gpu_memory: metrics.gpu_memory_percent,
        gpu_temp: metrics.gpu_temp_c,
        battery_level: metrics.battery_percent,
        battery_charging: metrics.battery_plugged,
    })
}

#[derive(serde::Serialize)]
struct SystemInfo {
    cpu_percent: f32,
    memory_percent: f32,
    disk_percent: f32,
    network_up: u64,
    network_down: u64,
    gpu_usage: Option<f32>,
    gpu_memory: Option<f32>,
    gpu_temp: Option<f32>,
    battery_level: Option<f32>,
    battery_charging: Option<bool>,
}

#[tauri::command]
async fn get_system_metrics(state: State<'_, AppState>) -> Result<SystemMetrics, String> {
    let monitor = state.system_monitor.lock().await;
    let metrics = monitor.get_current().await;
    Ok(metrics)
}

#[tauri::command]
async fn execute_shell_command(command: String, args: Vec<String>) -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        let output = std::process::Command::new("cmd")
            .args(["/C", &command])
            .args(args)
            .output()
            .map_err(|e| e.to_string())?;
        Ok(String::from_utf8_lossy(&output.stdout).to_string())
    }
    #[cfg(not(target_os = "windows"))]
    {
        let output = std::process::Command::new("sh")
            .arg("-c")
            .arg(&command)
            .args(args)
            .output()
            .map_err(|e| e.to_string())?;
        Ok(String::from_utf8_lossy(&output.stdout).to_string())
    }
}

#[tauri::command]
async fn open_external_url(url: String) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("cmd")
            .args(["/C", "start", &url])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("open")
            .arg(&url)
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        std::process::Command::new("xdg-open")
            .arg(&url)
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn show_in_folder(path: String) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("explorer")
            .args(["/select,", &path])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("open")
            .args(["-R", &path])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        std::process::Command::new("xdg-open")
            .arg(&path)
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

// =============================================================================
// OLLAMA COMMANDS
// =============================================================================

#[tauri::command]
async fn ollama_generate(
    state: State<'_, AppState>,
    model: String,
    prompt: String,
    stream: bool,
) -> Result<GenerateResponse, String> {
    let manager = state.ollama.lock().await;
    manager.generate(GenerateRequest {
        model: Some(model),
        prompt,
        stream: Some(stream),
        ..Default::default()
    }).await
}

#[tauri::command]
async fn ollama_chat(
    state: State<'_, AppState>,
    model: String,
    messages: Vec<ChatMessage>,
    stream: bool,
) -> Result<ChatResponse, String> {
    let manager = state.ollama.lock().await;
    manager.chat(ChatRequest {
        model: Some(model),
        messages,
        stream: Some(stream),
        ..Default::default()
    }).await
}

#[tauri::command]
async fn ollama_list_models(state: State<'_, AppState>) -> Result<Vec<OllamaModel>, String> {
    let manager = state.ollama.lock().await;
    Ok(manager.models.clone())
}

#[tauri::command]
async fn ollama_pull_model(state: State<'_, AppState>, model: String) -> Result<(), String> {
    let manager = state.ollama.lock().await;
    manager.pull_model(&model).await
}

#[tauri::command]
async fn ollama_pull_required(state: State<'_, AppState>) -> Result<(), String> {
    let manager = state.ollama.lock().await;
    manager.pull_required_models().await
}

#[tauri::command]
async fn ollama_get_profile(state: State<'_, AppState>, model: String) -> Result<OllamaModel, String> {
    let manager = state.ollama.lock().await;
    manager.get_model_info(&model).await
}

// =============================================================================
// VOICE COMMANDS
// =============================================================================

#[tauri::command]
async fn voice_start_listening(state: State<'_, AppState>) -> Result<(), String> {
    // Would trigger voice manager to start listening
    Ok(())
}

#[tauri::command]
async fn voice_stop_listening(state: State<'_, AppState>) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_speak(
    state: State<'_, AppState>,
    text: String,
    options: Option<SpeakOptions>,
) -> Result<(), String> {
    // Would use TTS engine
    Ok(())
}

#[derive(serde::Deserialize)]
struct SpeakOptions {
    emotion: Option<String>,
    priority: Option<i32>,
}

#[tauri::command]
async fn voice_cancel(state: State<'_, AppState>) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_set_volume(state: State<'_, AppState>, volume: f32) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_get_devices() -> Result<Vec<AudioDevice>, String> {
    Ok(vec![])
}

#[derive(serde::Serialize)]
struct AudioDevice {
    id: String,
    name: String,
    is_default: bool,
}

#[tauri::command]
async fn voice_set_device(device_id: String) -> Result<(), String> {
    Ok(())
}

// =============================================================================
// VISION COMMANDS
// =============================================================================

#[tauri::command]
async fn vision_start(state: State<'_, AppState>) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn vision_stop(state: State<'_, AppState>) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn vision_get_detections(state: State<'_, AppState>) -> Result<Vec<VisionDetection>, String> {
    Ok(vec![])
}

#[tauri::command]
async fn vision_get_stats(state: State<'_, AppState>) -> Result<VisionStats, String> {
    Ok(VisionStats {
        totalDetections: 0,
        objectsDetected: 0,
        facesRecognized: 0,
        gesturesDetected: 0,
        fps: 0.0,
        latency: 0.0,
    })
}

#[tauri::command]
async fn vision_set_mode(mode: String) -> Result<(), String> {
    Ok(())
}

// =============================================================================
// SYSTEM COMMANDS
// =============================================================================

#[tauri::command]
async fn system_get_metrics(state: State<'_, AppState>) -> Result<SystemMetrics, String> {
    let monitor = state.system_monitor.lock().await;
    Ok(monitor.get_current().await)
}

#[tauri::command]
async fn system_get_processes(state: State<'_, AppState>) -> Result<Vec<ProcessInfo>, String> {
    let monitor = state.system_monitor.lock().await;
    let metrics = monitor.get_current().await;
    Ok(metrics.top_processes)
}

#[tauri::command]
async fn system_kill_process(pid: u32) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("taskkill")
            .args(["/PID", &pid.to_string(), "/F"])
            .output()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        std::process::Command::new("kill")
            .args(["-9", &pid.to_string()])
            .output()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn system_restart() -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("shutdown")
            .args(["/r", "/t", "0"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("shutdown")
            .args(["-r", "now"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        std::process::Command::new("systemctl")
            .args(["reboot"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn system_shutdown() -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("shutdown")
            .args(["/s", "/t", "0"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("shutdown")
            .args(["-h", "now"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        std::process::Command::new("systemctl")
            .args(["poweroff"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn system_sleep() -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("rundll32.exe")
            .args(["powrprof.dll,SetSuspendState", "0,1,0"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("pmset")
            .args(["sleepnow"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        std::process::Command::new("systemctl")
            .args(["suspend"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn system_lock() -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("rundll32.exe")
            .args(["user32.dll,LockWorkStation"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("pmset")
            .args(["displaysleepnow"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        std::process::Command::new("loginctl")
            .args(["lock-session"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn system_get_info() -> Result<SystemInfo, String> {
    Ok(SystemInfo {
        os: std::env::consts::OS.to_string(),
        arch: std::env::consts::ARCH.to_string(),
        hostname: hostname::get().unwrap_or_default().to_string_lossy().to_string(),
        kernel: std::env::consts::OS.to_string(),
        uptime: std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_secs(),
    })
}

#[derive(serde::Serialize)]
struct SystemInfo {
    os: String,
    arch: String,
    hostname: String,
    kernel: String,
    uptime: u64,
}

// =============================================================================
// VOICE COMMANDS
// =============================================================================

#[tauri::command]
async fn voice_start_listening() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_stop_listening() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_speak(text: String, options: Option<SpeakOptions>) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_cancel() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_set_volume(volume: f32) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn voice_get_devices() -> Result<Vec<AudioDevice>, String> {
    Ok(vec![])
}

#[derive(serde::Serialize)]
struct AudioDevice {
    id: String,
    name: String,
    is_default: bool,
}

#[tauri::command]
async fn voice_set_device(device_id: String) -> Result<(), String> {
    Ok(())
}

#[derive(serde::Deserialize)]
struct SpeakOptions {
    emotion: Option<String>,
    priority: Option<i32>,
}

// =============================================================================
// VISION COMMANDS
// =============================================================================

#[tauri::command]
async fn vision_start() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn vision_stop() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
async fn vision_get_detections() -> Result<Vec<VisionDetection>, String> {
    Ok(vec![])
}

#[tauri::command]
async fn vision_get_stats() -> Result<VisionStats, String> {
    Ok(VisionStats {
        totalDetections: 0,
        objectsDetected: 0,
        facesRecognized: 0,
        gesturesDetected: 0,
        fps: 0.0,
        latency: 0.0,
    })
}

#[tauri::command]
async fn vision_set_mode(mode: String) -> Result<(), String> {
    Ok(())
}

// =============================================================================
// FILE OPERATIONS
// =============================================================================

#[tauri::command]
async fn file_read(path: String) -> Result<String, String> {
    std::fs::read_to_string(&path).map_err(|e| e.to_string())
}

#[tauri::command]
async fn file_write(path: String, content: String) -> Result<(), String> {
    std::fs::write(&path, content).map_err(|e| e.to_string())
}

#[tauri::command]
async fn file_delete(path: String) -> Result<(), String> {
    std::fs::remove_file(&path).map_err(|e| e.to_string())
}

#[tauri::command]
async fn file_list(path: String) -> Result<Vec<FileEntry>, String> {
    let mut entries = Vec::new();
    for entry in std::fs::read_dir(&path).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let path = entry.path();
        let metadata = entry.metadata().map_err(|e| e.to_string())?;
        entries.push(FileEntry {
            name: entry.file_name().to_string_lossy().to_string(),
            path: path.to_string_lossy().to_string(),
            is_dir: metadata.is_dir(),
            size: metadata.len(),
            modified: metadata.modified().ok().map(|t| t.duration_since(std::time::UNIX_EPOCH).unwrap().as_secs()),
        });
    }
    Ok(entries)
}

#[tauri::command]
async fn file_search(path: String, query: String) -> Result<Vec<FileEntry>, String> {
    let mut results = Vec::new();
    fn search_dir(dir: &std::path::Path, query: &str, results: &mut Vec<FileEntry>) -> Result<(), String> {
        for entry in std::fs::read_dir(dir).map_err(|e| e.to_string())? {
            let entry = entry.map_err(|e| e.to_string())?;
            let path = entry.path();
            let name = entry.file_name().to_string_lossy().to_string();
            if name.to_lowercase().contains(&query.to_lowercase()) {
                let metadata = entry.metadata().map_err(|e| e.to_string())?;
                results.push(FileEntry {
                    name,
                    path: path.to_string_lossy().to_string(),
                    is_dir: metadata.is_dir(),
                    size: metadata.len(),
                    modified: metadata.modified().ok().map(|t| t.duration_since(std::time::UNIX_EPOCH).unwrap().as_secs()),
                });
            }
            if path.is_dir() {
                search_dir(&path, query, results)?;
            }
        }
        Ok(())
    }
    search_dir(std::path::Path::new(&path), &query, &mut results)?;
    Ok(results)
}

#[derive(serde::Serialize)]
struct FileEntry {
    name: String,
    path: String,
    is_dir: bool,
    size: u64,
    modified: Option<u64>,
}