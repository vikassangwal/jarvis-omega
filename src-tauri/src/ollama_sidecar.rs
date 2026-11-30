// JARVIS OMEGA - Ollama Sidecar Manager
// Manages Ollama as a sidecar process with automatic lifecycle management

use std::process::{Command, Stdio};
use std::sync::Arc;
use tokio::sync::Mutex;
use std::process::Stdio as StdStdio;
use tokio::process::Command as TokioCommand;
use tokio::io::{AsyncBufReadExt, BufReader};
use std::sync::Arc as StdArc;
use std::time::Duration;
use tokio::time::{sleep, timeout};
use std::path::PathBuf;
use std::env;

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct OllamaConfig {
    pub host: String,
    pub port: u16,
    pub models_path: Option<String>,
    pub gpu_enabled: bool,
    pub num_parallel: u32,
    pub num_gpu_layers: i32,
    pub max_loaded_models: u32,
    pub flash_attention: bool,
    pub kv_cache_type: String,
}

impl Default for OllamaConfig {
    fn default() -> Self {
        Self {
            host: "127.0.0.1".to_string(),
            port: 11434,
            models_path: None,
            gpu_enabled: true,
            num_parallel: 4,
            num_gpu_layers: -1,
            max_loaded_models: 3,
            flash_attention: true,
            kv_cache_type: "fp16".to_string(),
        }
    }
}

pub struct OllamaSidecar {
    config: OllamaConfig,
    process: Arc<Mutex<Option<tokio::process::Child>>>,
    is_running: Arc<Mutex<bool>>,
    start_time: Arc<Mutex<Option<std::time::Instant>>>,
    logs: Arc<Mutex<Vec<String>>>,
    restart_count: Arc<Mutex<u32>>,
    max_restarts: u32,
    health_check_interval: Duration,
}

impl OllamaSidecar {
    pub async fn new() -> Self {
        let config = OllamaConfig {
            host: std::env::var("OLLAMA_HOST").unwrap_or_else(|_| "127.0.0.1".to_string()),
            port: std::env::var("OLLAMA_PORT").unwrap_or_else(|_| "11434".to_string()).parse().unwrap_or(11434),
            models_path: std::env::var("OLLAMA_MODELS").ok(),
            gpu_enabled: std::env::var("OLLAMA_GPU").unwrap_or_else(|_| "true".to_string()).parse().unwrap_or(true),
            num_parallel: std::env::var("OLLAMA_NUM_PARALLEL").unwrap_or_else(|_| "4".to_string()).parse().unwrap_or(4),
            num_gpu_layers: std::env::var("OLLAMA_NUM_GPU_LAYERS").unwrap_or_else(|_| "-1".to_string()).parse().unwrap_or(-1),
            max_loaded_models: std::env::var("OLLAMA_MAX_LOADED").unwrap_or_else(|_| "3".to_string()).parse().unwrap_or(3),
            flash_attention: std::env::var("OLLAMA_FLASH_ATTENTION").unwrap_or_else(|_| "true".to_string()).parse().unwrap_or(true),
            kv_cache_type: std::env::var("OLLAMA_KV_CACHE_TYPE").unwrap_or_else(|_| "fp16".to_string()),
        };

        Self {
            config,
            process: Arc::new(Mutex::new(None)),
            is_running: Arc::new(Mutex::new(false)),
            start_time: Arc::new(Mutex::new(None)),
            logs: Arc::new(Mutex::new(Vec::new())),
            restart_count: Arc::new(Mutex::new(0)),
            max_restarts: 5,
            health_check_interval: Duration::from_secs(10),
        }
    }

    pub async fn start(&self) -> Result<(), Box<dyn std::error::Error>> {
        let mut is_running = self.is_running.lock().await;
        if *is_running {
            return Ok(());
        }

        tracing::info!("Starting Ollama sidecar...");

        // Check if ollama binary exists
        let ollama_path = self.find_ollama_binary().await?;

        let default_models = std::env::var("HOME")
            .or_else(|_| std::env::var("USERPROFILE"))
            .map(|h| std::path::PathBuf::from(h).join(".ollama").to_string_lossy().to_string())
            .unwrap_or_else(|_| ".ollama".to_string());

        // Build command
        let mut cmd = Command::new(&ollama_path);
        cmd.arg("serve")
            .env("OLLAMA_HOST", format!("{}:{}", self.config.host, self.config.port))
            .env("OLLAMA_MODELS", self.config.models_path.clone().unwrap_or(default_models))
            .env("OLLAMA_NUM_PARALLEL", self.config.num_parallel.to_string())
            .env("OLLAMA_NUM_GPU_LAYERS", self.config.num_gpu_layers.to_string())
            .env("OLLAMA_MAX_LOADED_MODELS", self.config.max_loaded_models.to_string())
            .env("OLLAMA_FLASH_ATTENTION", self.config.flash_attention.to_string())
            .env("OLLAMA_KV_CACHE_TYPE", self.config.kv_cache_type.clone())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .stdin(Stdio::null());

        if self.config.gpu_enabled {
            cmd.env("CUDA_VISIBLE_DEVICES", "0");
        }

        let mut child = TokioCommand::from(cmd)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .stdin(Stdio::null())
            .spawn()?;

        // Store process handle
        {
            let mut process_lock = self.process.lock().await;
            *process_lock = Some(child);
        }

        *self.is_running.lock().await = true;
        *self.start_time.lock().await = Some(std::time::Instant::now());
        *self.restart_count.lock().await = 0;

        // Start log capture
        self.start_log_capture().await;

        // Start health check
        self.start_health_check().await;

        tracing::info!("Ollama sidecar started on {}:{}", self.config.host, self.config.port);
        Ok(())
    }

    async fn find_ollama_binary(&self) -> Result<String, Box<dyn std::error::Error>> {
        // Check common locations
        let possible_paths = vec![
            "ollama", // In PATH
            "/usr/local/bin/ollama",
            "/opt/homebrew/bin/ollama",
            "C:\\Program Files\\Ollama\\ollama.exe",
            "C:\\Users\\%USERNAME%\\AppData\\Local\\Programs\\Ollama\\ollama.exe",
        ];

        for path in possible_paths {
            let expanded = if path.contains("%USERNAME%") {
                path.replace("%USERNAME%", &std::env::var("USERNAME").unwrap_or_default())
            } else {
                path.to_string()
            };

            if let Ok(output) = Command::new(&expanded).arg("version").output() {
                if output.status.success() {
                    return Ok(expanded);
                }
            }
        }

        // Check in PATH
        if let Ok(output) = Command::new("ollama").arg("version").output() {
            if output.status.success() {
                return Ok("ollama".to_string());
            }
        }

        Err("Ollama binary not found. Please install Ollama first.".into())
    }

    async fn start_log_capture(&self) {
        let mut process_lock = self.process.lock().await;
        if let Some(child) = process_lock.as_mut() {
            let stdout = child.stdout.take();
            let stderr = child.stderr.take();

            if let Some(stdout) = stdout {
                let logs = self.logs.clone();
                tokio::spawn(async move {
                    let mut reader = BufReader::new(stdout);
                    let mut line = String::new();
                    while reader.read_line(&mut line).await.is_ok() {
                        if !line.is_empty() {
                            let mut logs = logs.lock().await;
                            logs.push(format!("[STDOUT] {}", line.trim()));
                            if logs.len() > 1000 {
                                logs.drain(0..100);
                            }
                        }
                        line.clear();
                    }
                });
            }

            if let Some(stderr) = stderr {
                let logs = self.logs.clone();
                tokio::spawn(async move {
                    let mut reader = BufReader::new(stderr);
                    let mut line = String::new();
                    while reader.read_line(&mut line).await.is_ok() {
                        if !line.is_empty() {
                            let mut logs = logs.lock().await;
                            logs.push(format!("[STDERR] {}", line.trim()));
                            if logs.len() > 1000 {
                                logs.drain(0..100);
                            }
                        }
                        line.clear();
                    }
                });
            }
        }
    }

    async fn start_health_check(&self) {
        let is_running = self.is_running.clone();
        let health_check_interval = self.health_check_interval;
        let process = self.process.clone();
        let restart_count = self.restart_count.clone();
        let max_restarts = self.max_restarts;
        let config = self.config.clone();

        tokio::spawn(async move {
            let mut interval = tokio::time::interval(health_check_interval);

            loop {
                interval.tick().await;

                let running = *is_running.lock().await;
                if !running {
                    break;
                }

                // Check if process is still alive
                let mut process_lock = process.lock().await;
                if let Some(child) = process_lock.as_mut() {
                    match child.try_wait() {
                        Ok(Some(status)) => {
                            tracing::warn!("Ollama process exited with status: {}", status);
                            *is_running.lock().await = false;

                            // Attempt restart
                            let mut count = restart_count.lock().await;
                            if *count < max_restarts {
                                *count += 1;
                                tracing::warn!("Attempting to restart Ollama (attempt {}/{})", *count, max_restarts);
                                // Restart logic would go here
                            } else {
                                tracing::error!("Max restarts reached for Ollama sidecar");
                            }
                        }
                        Ok(None) => {
                            // Process still running, check health via HTTP
                            drop(process_lock);
                            if let Err(e) = Self::check_health_static(&config).await {
                                tracing::warn!("Ollama health check failed: {}", e);
                            }
                        }
                        Err(e) => {
                            tracing::error!("Error checking process: {}", e);
                        }
                    }
                }
            }
        });
    }

    async fn check_health_static(config: &OllamaConfig) -> Result<(), Box<dyn std::error::Error>> {
        let client = reqwest::Client::new();
        let url = format!("http://{}:{}/api/tags", config.host, config.port);

        match timeout(Duration::from_secs(5), client.get(&url).send()).await {
            Ok(Ok(resp)) if resp.status().is_success() => Ok(()),
            Ok(Ok(resp)) => Err(format!("HTTP {}", resp.status()).into()),
            Ok(Err(e)) => Err(e.into()),
            Err(_) => Err("Health check timeout".into()),
        }
    }

    pub async fn stop(&self) -> Result<(), Box<dyn std::error::Error>> {
        let mut is_running = self.is_running.lock().await;
        if !*is_running {
            return Ok(());
        }

        *is_running = false;

        let mut process_lock = self.process.lock().await;
        if let Some(mut child) = process_lock.take() {
            // Try graceful shutdown
            child.kill().await?;

            // Wait for process to exit
            let _ = tokio::time::timeout(Duration::from_secs(10), child.wait()).await;
        }

        *self.is_running.lock().await = false;
        tracing::info!("Ollama sidecar stopped");
        Ok(())
    }

    pub async fn restart(&self) -> Result<(), Box<dyn std::error::Error>> {
        self.stop().await?;
        sleep(Duration::from_secs(2)).await;
        self.start().await
    }

    pub async fn is_healthy(&self) -> bool {
        if !*self.is_running.lock().await {
            return false;
        }

        let client = reqwest::Client::new();
        let url = format!("http://{}:{}/api/tags", self.config.host, self.config.port);

        match timeout(Duration::from_secs(5), client.get(&url).send()).await {
            Ok(Ok(resp)) => resp.status().is_success(),
            _ => false,
        }
    }

    pub async fn get_logs(&self, limit: Option<usize>) -> Vec<String> {
        let logs = self.logs.lock().await;
        let limit = limit.unwrap_or(100);
        logs.iter().rev().take(limit).cloned().collect()
    }

    pub async fn get_stats(&self) -> OllamaSidecarStats {
        let is_running = *self.is_running.lock().await;
        let restart_count = *self.restart_count.lock().await;
        let start_time = *self.start_time.lock().await;
        let log_count = self.logs.lock().await.len();

        let uptime = start_time.map(|t| t.elapsed()).unwrap_or_default();

        OllamaSidecarStats {
            is_running,
            uptime: uptime.as_secs(),
            restart_count,
            log_count,
            config: self.config.clone(),
        }
    }

    pub async fn pull_model(&self, model: &str) -> Result<(), Box<dyn std::error::Error>> {
        let client = reqwest::Client::new();
        let url = format!("http://{}:{}/api/pull", self.config.host, self.config.port);

        let body = serde_json::json!({ "name": model });

        let resp = client.post(&url)
            .json(&body)
            .timeout(Duration::from_secs(600))
            .send()
            .await?;

        if !resp.status().is_success() {
            return Err("Failed to pull model".into());
        }

        Ok(())
    }

    pub async fn list_models(&self) -> Result<Vec<OllamaModelInfo>, Box<dyn std::error::Error>> {
        let client = reqwest::Client::new();
        let url = format!("http://{}:{}/api/tags", self.config.host, self.config.port);

        let resp = client.get(&url).send().await?;

        if !resp.status().is_success() {
            return Err("Failed to list models".into());
        }

        let data: serde_json::Value = resp.json().await?;
        let models = data["models"].as_array()
            .unwrap_or(&vec![])
            .iter()
            .filter_map(|m| serde_json::from_value(m.clone()).ok())
            .collect();

        Ok(models)
    }
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct OllamaModelInfo {
    pub name: String,
    pub size: u64,
    pub digest: String,
    pub modified_at: String,
    pub details: Option<ModelDetails>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct ModelDetails {
    pub format: String,
    pub family: String,
    pub families: Vec<String>,
    pub parameter_size: String,
    pub quantization_level: String,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct OllamaSidecarStats {
    pub is_running: bool,
    pub uptime: u64,
    pub restart_count: u32,
    pub log_count: usize,
    pub config: OllamaConfig,
}

impl Default for OllamaSidecar {
    fn default() -> Self {
        // This is just for type inference
        unimplemented!("Use OllamaSidecar::new().await instead")
    }
}

impl Drop for OllamaSidecar {
    fn drop(&mut self) {
        // Try to stop gracefully
        if let Ok(mut running) = self.is_running.try_lock() {
            if *running {
                if let Ok(mut process) = self.process.try_lock() {
                    if let Some(mut child) = process.take() {
                        let _ = child.start_kill();
                    }
                }
            }
        }
    }
}