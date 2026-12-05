// JARVIS OMEGA - Tauri Commands
// Tauri command handlers for the native application

use tauri::State;
use crate::ollama_manager::{GenerateRequest, GenerateResponse, ChatRequest, ChatResponse, OllamaModel};
use crate::system_monitor::{SystemMetrics, ProcessInfo};
use crate::AppState;

#[derive(serde::Serialize, serde::Deserialize)]
pub struct SystemInfo {
    pub cpu_percent: f32,
    pub memory_percent: f32,
    pub disk_percent: f32,
    pub network_up: u64,
    pub network_down: u64,
    pub gpu_usage: Option<f32>,
    pub gpu_memory: Option<f32>,
    pub gpu_temp: Option<f32>,
    pub battery_level: Option<f32>,
    pub battery_charging: Option<bool>,
}

#[derive(serde::Serialize, serde::Deserialize)]
pub struct AudioDevice {
    pub id: String,
    pub name: String,
    pub is_default: bool,
}

#[derive(serde::Deserialize)]
pub struct SpeakOptions {
    pub emotion: Option<String>,
    pub priority: Option<i32>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct VisionDetection {
    pub label: String,
    pub confidence: f32,
    pub box_coordinates: Vec<f32>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct VisionStats {
    #[serde(rename = "totalDetections")]
    pub total_detections: u32,
    #[serde(rename = "objectsDetected")]
    pub objects_detected: u32,
    #[serde(rename = "facesRecognized")]
    pub faces_recognized: u32,
    #[serde(rename = "gesturesDetected")]
    pub gestures_detected: u32,
    pub fps: f32,
    pub latency: f32,
}

#[derive(serde::Serialize, serde::Deserialize)]
pub struct FileEntry {
    pub name: String,
    pub path: String,
    pub is_dir: bool,
    pub size: u64,
    pub modified: Option<u64>,
}

#[tauri::command]
pub async fn greet(name: &str) -> Result<String, String> {
    Ok(format!("Hello, {}! Welcome to JARVIS OMEGA", name))
}

#[tauri::command]
pub async fn get_system_info(state: State<'_, AppState>) -> Result<SystemInfo, String> {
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

#[tauri::command]
pub async fn get_system_metrics(state: State<'_, AppState>) -> Result<SystemMetrics, String> {
    let monitor = state.system_monitor.lock().await;
    let metrics = monitor.get_current().await;
    Ok(metrics)
}

fn jarvis_workspace_root() -> Result<std::path::PathBuf, String> {
    let home = std::env::var_os("USERPROFILE")
        .or_else(|| std::env::var_os("HOME"))
        .map(std::path::PathBuf::from)
        .ok_or_else(|| "Unable to determine user home directory".to_string())?;
    let ws = home.join(".vega").join("workspace");
    if !ws.exists() {
        std::fs::create_dir_all(&ws).map_err(|e| format!("Workspace init failed: {}", e))?;
    }
    std::fs::canonicalize(&ws).map_err(|e| format!("Workspace canonicalize failed: {}", e))
}

pub fn canonicalize_workspace_path(raw: &str, must_exist: bool) -> Result<std::path::PathBuf, String> {
    if raw.trim().is_empty() || raw.contains('\0') {
        return Err("Invalid empty or malformed filesystem path".to_string());
    }
    let root = jarvis_workspace_root()?;
    let rel_or_abs = std::path::Path::new(raw);
    for comp in rel_or_abs.components() {
        if matches!(comp, std::path::Component::ParentDir) {
            return Err("Directory traversal ('..') is forbidden".to_string());
        }
    }
    let candidate = if rel_or_abs.is_absolute() {
        rel_or_abs.to_path_buf()
    } else {
        root.join(rel_or_abs)
    };
    if must_exist || candidate.exists() {
        let canon = std::fs::canonicalize(&candidate)
            .map_err(|e| format!("Path not accessible: {}", e))?;
        if !canon.starts_with(&root) {
            return Err("Path escapes authorized workspace".to_string());
        }
        return Ok(canon);
    }
    let parent = candidate
        .parent()
        .ok_or_else(|| "Target must have a parent directory".to_string())?;
    if !parent.exists() {
        std::fs::create_dir_all(parent).map_err(|e| format!("Parent init failed: {}", e))?;
    }
    let canon_parent = std::fs::canonicalize(parent)
        .map_err(|e| format!("Parent canonicalize failed: {}", e))?;
    if !canon_parent.starts_with(&root) {
        return Err("Target directory escapes authorized workspace".to_string());
    }
    let file_name = candidate
        .file_name()
        .ok_or_else(|| "Invalid filename".to_string())?;
    Ok(canon_parent.join(file_name))
}

pub fn validate_external_url(raw: &str) -> Result<String, String> {
    if raw.chars().any(|c| matches!(c, '\r' | '\n' | '\0' | '"' | '\'' | '`' | '&' | '|' | ';')) {
        return Err("URL contains forbidden control or shell characters".to_string());
    }
    let parsed = url::Url::parse(raw).map_err(|e| format!("Invalid URL: {}", e))?;
    match parsed.scheme() {
        "http" | "https" => {}
        other => return Err(format!("Disallowed URL scheme: {}", other)),
    }
    if !parsed.username().is_empty() || parsed.password().is_some() {
        return Err("Embedded credentials in URL are forbidden".to_string());
    }
    let host = parsed
        .host_str()
        .ok_or_else(|| "URL must include a hostname".to_string())?
        .to_ascii_lowercase();
    if matches!(
        host.as_str(),
        "localhost" | "127.0.0.1" | "::1" | "metadata" | "metadata.google.internal" | "169.254.169.254"
    ) || host.ends_with(".local")
        || host.ends_with(".internal")
        || host.ends_with(".localhost")
    {
        return Err(format!("Restricted internal/metadata host blocked: {}", host));
    }
    if let Ok(ip) = host.trim_matches(['[', ']']).parse::<std::net::IpAddr>() {
        let is_restricted = match ip {
            std::net::IpAddr::V4(v4) => {
                v4.is_loopback() || v4.is_private() || v4.is_link_local() || v4.is_unspecified() || v4.is_multicast()
            }
            std::net::IpAddr::V6(v6) => v6.is_loopback() || v6.is_unspecified() || v6.is_multicast(),
        };
        if is_restricted {
            return Err(format!("Restricted IP destination blocked: {}", ip));
        }
    }
    Ok(parsed.to_string())
}

#[tauri::command]
pub async fn open_external_url(url: String) -> Result<(), String> {
    let validated_url = validate_external_url(&url)?;

    #[cfg(target_os = "windows")]
    {
        let _ = std::process::Command::new("rundll32.exe")
            .args(["url.dll,FileProtocolHandler", &validated_url])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("open")
            .arg(&validated_url)
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        let _ = std::process::Command::new("xdg-open")
            .arg(&validated_url)
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn show_in_folder(path: String) -> Result<(), String> {
    let resolved = canonicalize_workspace_path(&path, true)?;
    let safe_path = resolved.to_string_lossy().to_string();

    #[cfg(target_os = "windows")]
    {
        let _ = std::process::Command::new("explorer")
            .args(["/select,", &safe_path])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("open")
            .args(["-R", &safe_path])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        let _ = std::process::Command::new("xdg-open")
            .arg(&safe_path)
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

// =============================================================================
// OLLAMA COMMANDS
// =============================================================================

#[tauri::command]
pub async fn ollama_generate(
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
    }).await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn ollama_chat(
    state: State<'_, AppState>,
    model: String,
    messages: Vec<crate::ollama_manager::ChatMessage>,
    stream: bool,
) -> Result<ChatResponse, String> {
    let manager = state.ollama.lock().await;
    manager.chat(ChatRequest {
        model: Some(model),
        messages,
        stream: Some(stream),
        ..Default::default()
    }).await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn ollama_list_models(state: State<'_, AppState>) -> Result<Vec<OllamaModel>, String> {
    let manager = state.ollama.lock().await;
    Ok(manager.models.clone())
}

#[tauri::command]
pub async fn ollama_pull_model(state: State<'_, AppState>, model: String) -> Result<(), String> {
    let mut manager = state.ollama.lock().await;
    manager.pull_model(&model).await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn ollama_pull_required(state: State<'_, AppState>) -> Result<(), String> {
    let mut manager = state.ollama.lock().await;
    manager.pull_required_models().await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn ollama_get_profile(state: State<'_, AppState>, model: String) -> Result<OllamaModel, String> {
    let manager = state.ollama.lock().await;
    manager.get_model_info(&model).await.map_err(|e| e.to_string())
}

// =============================================================================
// VOICE COMMANDS
// =============================================================================

#[tauri::command]
pub async fn voice_start_listening() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub async fn voice_stop_listening() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub async fn voice_speak(_text: String, _options: Option<SpeakOptions>) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub async fn voice_cancel() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub async fn voice_set_volume(_volume: f32) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub async fn voice_get_devices() -> Result<Vec<AudioDevice>, String> {
    Ok(vec![])
}

#[tauri::command]
pub async fn voice_set_device(_device_id: String) -> Result<(), String> {
    Ok(())
}

// =============================================================================
// VISION COMMANDS
// =============================================================================

#[tauri::command]
pub async fn vision_start() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub async fn vision_stop() -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub async fn vision_get_detections() -> Result<Vec<VisionDetection>, String> {
    Ok(vec![])
}

#[tauri::command]
pub async fn vision_get_stats() -> Result<VisionStats, String> {
    Ok(VisionStats {
        total_detections: 0,
        objects_detected: 0,
        faces_recognized: 0,
        gestures_detected: 0,
        fps: 0.0,
        latency: 0.0,
    })
}

#[tauri::command]
pub async fn vision_set_mode(_mode: String) -> Result<(), String> {
    Ok(())
}

// =============================================================================
// SYSTEM COMMANDS
// =============================================================================

#[tauri::command]
pub async fn system_get_metrics(state: State<'_, AppState>) -> Result<SystemMetrics, String> {
    let monitor = state.system_monitor.lock().await;
    Ok(monitor.get_current().await)
}

#[tauri::command]
pub async fn system_get_processes(state: State<'_, AppState>) -> Result<Vec<ProcessInfo>, String> {
    let monitor = state.system_monitor.lock().await;
    let metrics = monitor.get_current().await;
    Ok(metrics.top_processes)
}

#[tauri::command]
pub async fn system_kill_process(pid: u32, confirmed: Option<bool>) -> Result<(), String> {
    if confirmed != Some(true) {
        return Err("Explicit user confirmation (confirmed: true) required to terminate a process".to_string());
    }
    if pid <= 4 || pid == std::process::id() {
        return Err(format!("Protected system or self PID {} cannot be terminated", pid));
    }
    #[cfg(target_os = "windows")]
    {
        let _ = std::process::Command::new("taskkill")
            .args(["/PID", &pid.to_string(), "/F"])
            .output()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = std::process::Command::new("kill")
            .args(["-9", &pid.to_string()])
            .output()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn system_restart(confirmed: Option<bool>) -> Result<(), String> {
    if confirmed != Some(true) {
        return Err("Explicit user confirmation (confirmed: true) required to restart system".to_string());
    }
    #[cfg(target_os = "windows")]
    {
        let _ = std::process::Command::new("shutdown")
            .args(["/r", "/t", "0"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("shutdown")
            .args(["-r", "now"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        let _ = std::process::Command::new("systemctl")
            .args(["reboot"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn system_shutdown(confirmed: Option<bool>) -> Result<(), String> {
    if confirmed != Some(true) {
        return Err("Explicit user confirmation (confirmed: true) required to shut down system".to_string());
    }
    #[cfg(target_os = "windows")]
    {
        let _ = std::process::Command::new("shutdown")
            .args(["/s", "/t", "0"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("shutdown")
            .args(["-h", "now"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        let _ = std::process::Command::new("systemctl")
            .args(["poweroff"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn system_sleep(confirmed: Option<bool>) -> Result<(), String> {
    if confirmed != Some(true) {
        return Err("Explicit user confirmation (confirmed: true) required to sleep system".to_string());
    }
    #[cfg(target_os = "windows")]
    {
        let _ = std::process::Command::new("rundll32.exe")
            .args(["powrprof.dll,SetSuspendState", "0,1,0"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("pmset")
            .args(["sleepnow"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        let _ = std::process::Command::new("systemctl")
            .args(["suspend"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn system_lock(confirmed: Option<bool>) -> Result<(), String> {
    if confirmed != Some(true) {
        return Err("Explicit user confirmation (confirmed: true) required to lock workstation".to_string());
    }
    #[cfg(target_os = "windows")]
    {
        let _ = std::process::Command::new("rundll32.exe")
            .args(["user32.dll,LockWorkStation"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("pmset")
            .args(["displaysleepnow"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "linux")]
    {
        let _ = std::process::Command::new("loginctl")
            .args(["lock-session"])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[derive(serde::Serialize)]
pub struct HostSystemInfo {
    pub os: String,
    pub arch: String,
    pub hostname: String,
    pub kernel: String,
    pub uptime: u64,
}

#[tauri::command]
pub async fn system_get_info() -> Result<HostSystemInfo, String> {
    Ok(HostSystemInfo {
        os: std::env::consts::OS.to_string(),
        arch: std::env::consts::ARCH.to_string(),
        hostname: std::env::var("COMPUTERNAME").or_else(|_| std::env::var("HOSTNAME")).unwrap_or_else(|_| "localhost".to_string()),
        kernel: std::env::consts::OS.to_string(),
        uptime: sysinfo::System::uptime(),
    })
}

// =============================================================================
// FILE OPERATIONS
// =============================================================================

#[tauri::command]
pub async fn file_read(path: String) -> Result<String, String> {
    let resolved = canonicalize_workspace_path(&path, true)?;
    tokio::fs::read_to_string(&resolved).await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn file_write(path: String, content: String) -> Result<(), String> {
    let resolved = canonicalize_workspace_path(&path, false)?;
    tokio::fs::write(&resolved, content).await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn file_delete(path: String) -> Result<(), String> {
    let resolved = canonicalize_workspace_path(&path, true)?;
    tokio::fs::remove_file(&resolved).await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn file_list(path: String) -> Result<Vec<FileEntry>, String> {
    let resolved = canonicalize_workspace_path(&path, true)?;
    let mut entries = Vec::new();
    let mut dir = tokio::fs::read_dir(&resolved).await.map_err(|e| e.to_string())?;
    while let Some(entry) = dir.next_entry().await.map_err(|e| e.to_string())? {
        let entry_path = entry.path();
        let metadata = entry.metadata().await.map_err(|e| e.to_string())?;
        entries.push(FileEntry {
            name: entry.file_name().to_string_lossy().to_string(),
            path: entry_path.to_string_lossy().to_string(),
            is_dir: metadata.is_dir(),
            size: metadata.len(),
            modified: metadata.modified().ok().map(|t| t.duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_secs()),
        });
    }
    Ok(entries)
}

#[tauri::command]
pub async fn file_search(path: String, query: String) -> Result<Vec<FileEntry>, String> {
    let resolved = canonicalize_workspace_path(&path, true)?;
    let mut results = Vec::new();
    fn search_dir(dir: &std::path::Path, query: &str, results: &mut Vec<FileEntry>) -> Result<(), String> {
        if let Ok(entries) = std::fs::read_dir(dir) {
            for entry in entries.flatten() {
                let entry_path = entry.path();
                let name = entry.file_name().to_string_lossy().to_string();
                if name.to_lowercase().contains(&query.to_lowercase()) {
                    if let Ok(metadata) = entry.metadata() {
                        results.push(FileEntry {
                            name,
                            path: entry_path.to_string_lossy().to_string(),
                            is_dir: metadata.is_dir(),
                            size: metadata.len(),
                            modified: metadata.modified().ok().map(|t| t.duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_secs()),
                        });
                    }
                }
                if entry_path.is_dir() && !entry_path.is_symlink() {
                    let _ = search_dir(&entry_path, query, results);
                }
            }
        }
        Ok(())
    }
    let _ = search_dir(&resolved, &query, &mut results);
    Ok(results)
}

#[cfg(test)]
mod security_tests {
    use super::*;

    #[test]
    fn blocks_unsafe_external_urls() {
        assert!(validate_external_url("file:///etc/passwd").is_err());
        assert!(validate_external_url("http://169.254.169.254/latest/meta-data").is_err());
        assert!(validate_external_url("http://127.0.0.1:8080/admin").is_err());
        assert!(validate_external_url("https://example.com&calc.exe").is_err());
        assert!(validate_external_url("https://docs.rs/tauri").is_ok());
    }

    #[test]
    fn blocks_parent_traversal_paths() {
        assert!(canonicalize_workspace_path("../../etc/passwd", false).is_err());
        assert!(canonicalize_workspace_path("bad\0file.txt", false).is_err());
    }
}
