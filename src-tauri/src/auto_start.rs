// JARVIS OMEGA - Auto Start Manager
// Manages automatic startup on system boot

use std::sync::Arc;
use tokio::sync::Mutex;
use std::process::Command;
#[cfg(target_os = "windows")]
use winreg::enums::*;
#[cfg(target_os = "windows")]
use winreg::RegKey;

#[derive(Clone)]
pub struct AutoStartManager {
    enabled: Arc<Mutex<bool>>,
}

impl AutoStartManager {
    pub fn new() -> Self {
        Self {
            enabled: Arc::new(Mutex::new(false)),
        }
    }

    pub async fn enable(&self) -> Result<(), Box<dyn std::error::Error>> {
        #[cfg(target_os = "windows")]
        {
            let hkcu = RegKey::predef(HKEY_CURRENT_USER);
            let (key, _) = hkcu.create_subkey(
                r"Software\Microsoft\Windows\CurrentVersion\Run"
            ).map_err(|e| format!("Failed to open registry key: {}", e))?;

            let exe_path = std::env::current_exe()
                .map_err(|e| format!("Failed to get executable path: {}", e))?
                .to_string_lossy()
                .to_string();

            key.set_value("JARVIS OMEGA", &exe_path)
                .map_err(|e| format!("Failed to set registry value: {}", e))?;

            *self.enabled.lock().await = true;
            tracing::info!("Auto-start enabled");
        }

        #[cfg(target_os = "macos")]
        {
            // macOS launch agent
            let plist_path = get_home_dir()
                .ok_or("Could not find home directory")?
                .join("Library/LaunchAgents/com.jarvis.omega.plist");

            let exe_path = std::env::current_exe()
                .map_err(|e| format!("Failed to get executable path: {}", e))?
                .to_string_lossy()
                .to_string();

            let plist_content = format!(r#"<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.jarvis.omega</string>
    <key>ProgramArguments</key>
    <array>
        <string>{}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>"#, exe_path);

            std::fs::write(&plist_path, plist_content)
                .map_err(|e| format!("Failed to write plist: {}", e))?;

            *self.enabled.lock().await = true;
            tracing::info!("Auto-start enabled on macOS");
        }

        #[cfg(target_os = "linux")]
        {
            let autostart_dir = get_home_dir()
                .ok_or("Could not find home directory")?
                .join(".config/autostart");

            std::fs::create_dir_all(&autostart_dir)
                .map_err(|e| format!("Failed to create autostart directory: {}", e))?;

            let exe_path = std::env::current_exe()
                .map_err(|e| format!("Failed to get executable path: {}", e))?
                .to_string_lossy()
                .to_string();

            let desktop_content = format!(r#"[Desktop Entry]
Type=Application
Name=JARVIS OMEGA
Exec={}
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
"#, exe_path);

            let desktop_path = autostart_dir.join("jarvis-omega.desktop");
            std::fs::write(&desktop_path, desktop_content)
                .map_err(|e| format!("Failed to write desktop file: {}", e))?;

            *self.enabled.lock().await = true;
            tracing::info!("Auto-start enabled on Linux");
        }

        Ok(())
    }

    pub async fn disable(&self) -> Result<(), Box<dyn std::error::Error>> {
        #[cfg(target_os = "windows")]
        {
            let hkcu = RegKey::predef(HKEY_CURRENT_USER);
            let key = hkcu.open_subkey_with_flags(
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                KEY_SET_VALUE,
            ).map_err(|e| format!("Failed to open registry key: {}", e))?;

            key.delete_value("JARVIS OMEGA")
                .map_err(|e| format!("Failed to delete registry value: {}", e))?;

            *self.enabled.lock().await = false;
            tracing::info!("Auto-start disabled");
        }

        #[cfg(target_os = "macos")]
        {
            let plist_path = get_home_dir()
                .ok_or("Could not find home directory")?
                .join("Library/LaunchAgents/com.jarvis.omega.plist");

            if plist_path.exists() {
                std::fs::remove_file(&plist_path)
                    .map_err(|e| format!("Failed to remove plist: {}", e))?;
            }

            *self.enabled.lock().await = false;
            tracing::info!("Auto-start disabled on macOS");
        }

        #[cfg(target_os = "linux")]
        {
            let desktop_path = get_home_dir()
                .ok_or("Could not find home directory")?
                .join(".config/autostart/jarvis-omega.desktop");

            if desktop_path.exists() {
                std::fs::remove_file(&desktop_path)
                    .map_err(|e| format!("Failed to remove desktop file: {}", e))?;
            }

            *self.enabled.lock().await = false;
            tracing::info!("Auto-start disabled on Linux");
        }

        Ok(())
    }

    pub async fn is_enabled(&self) -> bool {
        *self.enabled.lock().await
    }

    pub async fn toggle(&self) -> Result<bool, Box<dyn std::error::Error>> {
        let enabled = self.is_enabled().await;
        if enabled {
            self.disable().await?;
            Ok(false)
        } else {
            self.enable().await?;
            Ok(true)
        }
    }
}

fn get_home_dir() -> Option<std::path::PathBuf> {
    std::env::var("HOME")
        .or_else(|_| std::env::var("USERPROFILE"))
        .ok()
        .map(std::path::PathBuf::from)
}

impl Default for AutoStartManager {
    fn default() -> Self {
        Self::new()
    }
}