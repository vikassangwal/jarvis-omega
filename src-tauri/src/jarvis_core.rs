// JARVIS OMEGA - Core Orchestrator
// Coordinates Jarvis subsystems

use std::sync::Arc;
use tokio::sync::{Mutex, broadcast};
use serde::{Deserialize, Serialize};
use chrono::{DateTime, Utc};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct JarvisConfig {
    pub name: String,
    pub version: String,
    pub language: String,
    pub timezone: String,
    pub voice_enabled: bool,
    pub vision_enabled: bool,
    pub screen_reading_enabled: bool,
    pub gesture_enabled: bool,
    pub proactive_enabled: bool,
    pub auto_start: bool,
    pub sentry_mode: bool,
    pub local_only_mode: bool,
}

impl Default for JarvisConfig {
    fn default() -> Self {
        Self {
            name: "JARVIS OMEGA".to_string(),
            version: "1.0.0".to_string(),
            language: "en-US".to_string(),
            timezone: "UTC".to_string(),
            voice_enabled: true,
            vision_enabled: true,
            screen_reading_enabled: true,
            gesture_enabled: true,
            proactive_enabled: true,
            auto_start: true,
            sentry_mode: false,
            local_only_mode: false,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct JarvisState {
    pub status: JarvisStatus,
    pub current_mode: JarvisMode,
    pub active_tasks: Vec<TaskInfo>,
    pub uptime_seconds: u64,
    pub last_interaction: DateTime<Utc>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub enum JarvisStatus {
    Initializing,
    Ready,
    Listening,
    Processing,
    Speaking,
    Sleeping,
    Error,
    Maintenance,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub enum JarvisMode {
    Normal,
    Sentry,
    Focus,
    Creative,
    Learning,
    Maintenance,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TaskInfo {
    pub id: String,
    pub title: String,
    pub description: String,
    pub status: TaskStatus,
    pub priority: TaskPriority,
    pub assigned_agent: Option<String>,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
    pub progress: f32,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub enum TaskStatus {
    Pending,
    InProgress,
    Completed,
    Failed,
    Cancelled,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub enum TaskPriority {
    Low,
    Medium,
    High,
    Critical,
}

pub struct JarvisCore {
    pub config: JarvisConfig,
    pub state: Arc<Mutex<JarvisState>>,
    pub event_tx: broadcast::Sender<String>,
}

impl JarvisCore {
    pub async fn new() -> Self {
        let (event_tx, _) = broadcast::channel(100);
        Self {
            config: JarvisConfig::default(),
            state: Arc::new(Mutex::new(JarvisState {
                status: JarvisStatus::Ready,
                current_mode: JarvisMode::Normal,
                active_tasks: Vec::new(),
                uptime_seconds: 0,
                last_interaction: Utc::now(),
            })),
            event_tx,
        }
    }

    pub async fn initialize(&self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        tracing::info!("JARVIS Core initialized successfully");
        Ok(())
    }

    pub async fn shutdown(&self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        tracing::info!("Shutting down JARVIS Core...");
        Ok(())
    }
}

impl Default for JarvisCore {
    fn default() -> Self {
        let (event_tx, _) = broadcast::channel(100);
        Self {
            config: JarvisConfig::default(),
            state: Arc::new(Mutex::new(JarvisState {
                status: JarvisStatus::Ready,
                current_mode: JarvisMode::Normal,
                active_tasks: Vec::new(),
                uptime_seconds: 0,
                last_interaction: Utc::now(),
            })),
            event_tx,
        }
    }
}
