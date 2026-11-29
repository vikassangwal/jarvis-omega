// JARVIS OMEGA - Ollama Manager
// Manages local Ollama LLM instance and model interactions

use std::process::{Command, Stdio};
use std::sync::Arc;
use tokio::sync::Mutex;
use std::process::Stdio as StdStdio;
use tokio::process::Command as TokioCommand;
use tokio::io::{AsyncBufReadExt, BufReader};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::time::Duration;
use tokio::time::timeout;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct OllamaModel {
    pub name: String,
    pub modified_at: String,
    pub size: u64,
    pub digest: String,
    pub details: Option<ModelDetails>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModelDetails {
    pub format: String,
    pub family: String,
    pub families: Vec<String>,
    pub parameter_size: String,
    quantization_level: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GenerateRequest {
    model: String,
    prompt: String,
    stream: bool,
    options: Option<GenerateOptions>,
    system: Option<String>,
    template: Option<String>,
    context: Option<Vec<i32>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GenerateOptions {
    temperature: Option<f32>,
    top_p: Option<f32>,
    top_k: Option<i32>,
    num_predict: Option<i32>,
    stop: Option<Vec<String>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GenerateResponse {
    model: String,
    created_at: String,
    response: String,
    done: bool,
    context: Option<Vec<i32>>,
    total_duration: u64,
    load_duration: u64,
    prompt_eval_count: i32,
    eval_count: i32,
    eval_duration: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChatRequest {
    model: String,
    messages: Vec<ChatMessage>,
    stream: bool,
    options: Option<GenerateOptions>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChatMessage {
    role: String,
    content: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChatResponse {
    model: String,
    created_at: String,
    message: ChatMessage,
    done: bool,
    total_duration: u64,
    load_duration: u64,
    prompt_eval_count: i32,
    eval_count: i32,
    eval_duration: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModelInfo {
    name: String,
    size: u64,
    digest: String,
    details: Option<ModelDetails>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModelDetails {
    format: String,
    family: String,
    families: Vec<String>,
    parameter_size: String,
    quantization_level: String,
}

pub struct OllamaManager {
    base_url: String,
    client: reqwest::Client,
    models: Vec<OllamaModel>,
    default_model: String,
    reasoning_model: String,
}

impl OllamaManager {
    pub async fn new() -> Self {
        let base_url = std::env::var("OLLAMA_HOST").unwrap_or_else(|_| "http://localhost:11434".to_string());
        let client = reqwest::Client::builder()
            .timeout(Duration::from_secs(120))
            .build()
            .unwrap();

        let mut manager = Self {
            base_url,
            client,
            models: Vec::new(),
            default_model: "llama3.3:latest".to_string(),
            reasoning_model: "deepseek-r1:latest".to_string(),
        };

        // Try to load models on startup
        let _ = manager.refresh_models().await;

        manager
    }

    pub async fn is_running(&self) -> bool {
        let url = format!("{}/api/tags", self.base_url);
        match self.client.get(&url).timeout(Duration::from_secs(5)).send().await {
            Ok(resp) => resp.status().is_success(),
            Err(_) => false,
        }
    }

    pub async fn refresh_models(&mut self) -> Result<(), Box<dyn std::error::Error>> {
        let url = format!("{}/api/tags", self.base_url);
        let resp = self.client.get(&url).send().await?;

        if resp.status().is_success() {
            let data: serde_json::Value = resp.json().await?;
            if let Some(models) = data["models"].as_array() {
                self.models = models.iter()
                    .filter_map(|m| serde_json::from_value(m.clone()).ok())
                    .collect();
            }
        }
        Ok(())
    }

    pub async fn list_models(&self) -> Vec<OllamaModel> {
        self.models.clone()
    }

    pub async fn pull_model(&self, model_name: &str) -> Result<(), Box<dyn std::error::Error>> {
        let url = format!("{}/api/pull", self.base_url);
        let body = serde_json::json!({ "name": model_name });

        let resp = self.client.post(&url)
            .json(&body)
            .timeout(Duration::from_secs(600))
            .send()
            .await?;

        if !resp.status().is_success() {
            let err = resp.text().await?;
            return Err(format!("Failed to pull model: {}", err).into());
        }

        // Refresh models after pull
        self.refresh_models().await?;
        Ok(())
    }

    pub async fn delete_model(&self, model_name: &str) -> Result<(), Box<dyn std::error::Error>> {
        let url = format!("{}/api/delete", self.base_url);
        let body = serde_json::json!({ "name": model_name });

        let resp = self.client.delete(&url)
            .json(&body)
            .send()
            .await?;

        if resp.status().is_success() {
            self.refresh_models().await?;
            Ok(())
        } else {
            let err = resp.text().await?;
            Err(format!("Failed to delete model: {}", err).into())
        }
    }

    pub async fn generate(&self, request: GenerateRequest) -> Result<GenerateResponse, Box<dyn std::error::Error>> {
        let url = format!("{}/api/generate", self.base_url);
        let resp = self.client.post(&url)
            .json(&request)
            .timeout(Duration::from_secs(120))
            .send()
            .await?;

        if resp.status().is_success() {
            let response: GenerateResponse = resp.json().await?;
            Ok(response)
        } else {
            let err = resp.text().await?;
            Err(format!("Generation failed: {}", err).into())
        }
    }

    pub async fn generate_stream(&self, request: GenerateRequest) -> Result<tokio::sync::mpsc::Receiver<GenerateResponse>, Box<dyn std::error::Error>> {
        let url = format!("{}/api/generate", self.base_url);
        let mut request = request.clone();
        request.stream = true;

        let (tx, rx) = tokio::sync::mpsc::channel(100);
        let client = self.client.clone();
        let url = url.clone();

        tokio::spawn(async move {
            let mut request_builder = client.post(&url).json(&request);
            let resp = client.post(&url).json(&request).timeout(Duration::from_secs(300)).send().await;

            match resp {
                Ok(resp) => {
                    let mut stream = resp.bytes_stream();
                    while let Some(chunk) = stream.next().await {
                        match chunk {
                            Ok(bytes) => {
                                let text = String::from_utf8_lossy(&bytes);
                                for line in text.lines() {
                                    if let Ok(response) = serde_json::from_str::<GenerateResponse>(line) {
                                        if tx.send(response).await.is_err() {
                                            break;
                                        }
                                    }
                                }
                            }
                            Err(e) => {
                                tracing::error!("Stream error: {}", e);
                            }
                        }
                    }
                });

        Ok(rx)
    }

    pub async fn chat(&self, request: ChatRequest) -> Result<ChatResponse, Box<dyn std::error::Error>> {
        let url = format!("{}/api/chat", self.base_url);
        let resp = self.client.post(&url)
            .json(&request)
            .timeout(Duration::from_secs(120))
            .send()
            .await?;

        if resp.status().is_success() {
            let response: ChatResponse = resp.json().await?;
            Ok(response)
        } else {
            let err = resp.text().await?;
            Err(format!("Chat failed: {}", err).into())
        }
    }

    pub async fn chat_stream(&self, request: ChatRequest) -> Result<tokio::sync::mpsc::Receiver<ChatResponse>, Box<dyn std::error::Error>> {
        let url = format!("{}/api/chat", self.base_url);
        let mut request = request.clone();
        request.stream = true;

        let (tx, rx) = tokio::sync::mpsc::channel(100);
        let client = self.client.clone();
        let url = url.clone();

        tokio::spawn(async move {
            let mut request_builder = client.post(&url).json(&request);
            let resp = client.post(&url).json(&request).timeout(Duration::from_secs(300)).send().await;

            match resp {
                Ok(resp) => {
                    let mut stream = resp.bytes_stream();
                    while let Some(chunk) = stream.next().await {
                        match chunk {
                            Ok(bytes) => {
                                let text = String::from_utf8_lossy(&bytes);
                                for line in text.lines() {
                                    if let Ok(response) = serde_json::from_str::<ChatResponse>(line) {
                                        if tx.send(response).await.is_err() {
                                            break;
                                        }
                                    }
                                }
                            }
                            Err(e) => {
                                tracing::error!("Stream error: {}", e);
                            }
                        }
                    }
                });

        Ok(rx)
    }

    pub async fn get_model_info(&self, model_name: &str) -> Result<OllamaModel, Box<dyn std::error::Error>> {
        let url = format!("{}/api/show", self.base_url);
        let body = serde_json::json!({ "name": model_name });

        let resp = self.client.post(&url).json(&body).send().await?;

        if resp.status().is_success() {
            let model: OllamaModel = resp.json().await?;
            Ok(model)
        } else {
            Err("Model not found".into())
        }
    }

    pub async fn generate_embeddings(&self, model: &str, prompt: &str) -> Result<Vec<f32>, Box<dyn std::error::Error>> {
        let url = format!("{}/api/embeddings", self.base_url);
        let body = serde_json::json!({
            "model": model,
            "prompt": prompt
        });

        let resp = self.client.post(&url).json(&body).send().await?;

        if resp.status().is_success() {
            let data: serde_json::Value = resp.json().await?;
            if let Some(embedding) = data["embedding"].as_array() {
                let embeddings: Vec<f32> = embedding.iter()
                    .filter_map(|v| v.as_f64().map(|f| f as f32))
                    .collect();
                Ok(embeddings)
            } else {
                Err("No embedding in response".into())
            }
        } else {
            Err("Failed to generate embeddings".into())
        }
    }

    pub fn get_default_model(&self) -> &str {
        &self.default_model
    }

    pub fn get_reasoning_model(&self) -> &str {
        &self.reasoning_model
    }

    pub fn get_models(&self) -> Vec<OllamaModel> {
        self.models.clone()
    }

    pub async fn ensure_model(&self, model: &str) -> Result<(), Box<dyn std::error::Error>> {
        if !self.models.iter().any(|m| m.name == model) {
            self.pull_model(model).await?;
        }
        Ok(())
    }
}

impl Default for OllamaManager {
    fn default() -> Self {
        // This is just for type inference, actual initialization is async
        unimplemented!("Use OllamaManager::new().await instead")
    }
}