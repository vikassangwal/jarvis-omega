// JARVIS OMEGA - Ollama Manager
// Manages local Ollama LLM instance and model interactions

use std::time::Duration;
use serde::{Deserialize, Serialize};
use futures_util::StreamExt;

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
    pub quantization_level: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct GenerateRequest {
    pub model: Option<String>,
    pub prompt: String,
    pub stream: Option<bool>,
    pub options: Option<GenerateOptions>,
    pub system: Option<String>,
    pub template: Option<String>,
    pub context: Option<Vec<i32>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GenerateOptions {
    pub temperature: Option<f32>,
    pub top_p: Option<f32>,
    pub top_k: Option<i32>,
    pub num_predict: Option<i32>,
    pub stop: Option<Vec<String>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GenerateResponse {
    pub model: String,
    pub created_at: String,
    pub response: String,
    pub done: bool,
    pub context: Option<Vec<i32>>,
    pub total_duration: Option<u64>,
    pub load_duration: Option<u64>,
    pub prompt_eval_count: Option<i32>,
    pub eval_count: Option<i32>,
    pub eval_duration: Option<u64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ChatRequest {
    pub model: Option<String>,
    pub messages: Vec<ChatMessage>,
    pub stream: Option<bool>,
    pub options: Option<GenerateOptions>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChatMessage {
    pub role: String,
    pub content: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChatResponse {
    pub model: String,
    pub created_at: String,
    pub message: ChatMessage,
    pub done: bool,
    pub total_duration: Option<u64>,
    pub load_duration: Option<u64>,
    pub prompt_eval_count: Option<i32>,
    pub eval_count: Option<i32>,
    pub eval_duration: Option<u64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModelInfo {
    pub name: String,
    pub size: u64,
    pub digest: String,
    pub details: Option<ModelDetails>,
}

pub struct OllamaManager {
    base_url: String,
    client: reqwest::Client,
    pub models: Vec<OllamaModel>,
    default_model: String,
    reasoning_model: String,
}

impl OllamaManager {
    pub async fn new() -> Self {
        let base_url = std::env::var("OLLAMA_HOST").unwrap_or_else(|_| "http://localhost:11434".to_string());
        let client = reqwest::Client::builder()
            .timeout(Duration::from_secs(120))
            .build()
            .unwrap_or_default();

        let mut manager = Self {
            base_url,
            client,
            models: Vec::new(),
            default_model: "llama3.3:latest".to_string(),
            reasoning_model: "deepseek-r1:latest".to_string(),
        };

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

    pub async fn refresh_models(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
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

    pub fn list_models(&self) -> Vec<OllamaModel> {
        self.models.clone()
    }

    pub async fn pull_model(&mut self, model_name: &str) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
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

        let _ = self.refresh_models().await;
        Ok(())
    }

    pub async fn pull_required_models(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        let default_m = self.default_model.clone();
        let reasoning_m = self.reasoning_model.clone();
        let _ = self.ensure_model(&default_m).await;
        let _ = self.ensure_model(&reasoning_m).await;
        Ok(())
    }

    pub async fn delete_model(&mut self, model_name: &str) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        let url = format!("{}/api/delete", self.base_url);
        let body = serde_json::json!({ "name": model_name });

        let resp = self.client.delete(&url)
            .json(&body)
            .send()
            .await?;

        if resp.status().is_success() {
            let _ = self.refresh_models().await;
            Ok(())
        } else {
            let err = resp.text().await?;
            Err(format!("Failed to delete model: {}", err).into())
        }
    }

    pub async fn generate(&self, request: GenerateRequest) -> Result<GenerateResponse, Box<dyn std::error::Error + Send + Sync>> {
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

    pub async fn generate_stream(&self, request: GenerateRequest) -> Result<tokio::sync::mpsc::Receiver<GenerateResponse>, Box<dyn std::error::Error + Send + Sync>> {
        let url = format!("{}/api/generate", self.base_url);
        let mut request = request;
        request.stream = Some(true);

        let (tx, rx) = tokio::sync::mpsc::channel(100);
        let client = self.client.clone();

        tokio::spawn(async move {
            if let Ok(resp) = client.post(&url).json(&request).timeout(Duration::from_secs(300)).send().await {
                let mut stream = resp.bytes_stream();
                while let Some(chunk) = stream.next().await {
                    if let Ok(bytes) = chunk {
                        let text = String::from_utf8_lossy(&bytes);
                        for line in text.lines() {
                            if let Ok(response) = serde_json::from_str::<GenerateResponse>(line) {
                                if tx.send(response).await.is_err() {
                                    break;
                                }
                            }
                        }
                    }
                }
            }
        });

        Ok(rx)
    }

    pub async fn chat(&self, request: ChatRequest) -> Result<ChatResponse, Box<dyn std::error::Error + Send + Sync>> {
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

    pub async fn chat_stream(&self, request: ChatRequest) -> Result<tokio::sync::mpsc::Receiver<ChatResponse>, Box<dyn std::error::Error + Send + Sync>> {
        let url = format!("{}/api/chat", self.base_url);
        let mut request = request;
        request.stream = Some(true);

        let (tx, rx) = tokio::sync::mpsc::channel(100);
        let client = self.client.clone();

        tokio::spawn(async move {
            if let Ok(resp) = client.post(&url).json(&request).timeout(Duration::from_secs(300)).send().await {
                let mut stream = resp.bytes_stream();
                while let Some(chunk) = stream.next().await {
                    if let Ok(bytes) = chunk {
                        let text = String::from_utf8_lossy(&bytes);
                        for line in text.lines() {
                            if let Ok(response) = serde_json::from_str::<ChatResponse>(line) {
                                if tx.send(response).await.is_err() {
                                    break;
                                }
                            }
                        }
                    }
                }
            }
        });

        Ok(rx)
    }

    pub async fn get_model_info(&self, model_name: &str) -> Result<OllamaModel, Box<dyn std::error::Error + Send + Sync>> {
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

    pub async fn generate_embeddings(&self, model: &str, prompt: &str) -> Result<Vec<f32>, Box<dyn std::error::Error + Send + Sync>> {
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

    pub async fn ensure_model(&mut self, model: &str) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        if !self.models.iter().any(|m| m.name == model) {
            self.pull_model(model).await?;
        }
        Ok(())
    }
}
