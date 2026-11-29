// JARVIS OMEGA - STT Engine
// Speech-to-Text engine with support for multiple backends

use std::sync::Arc;
use tokio::sync::Mutex;
use std::time::Duration;
use tracing::{info, warn, error, debug};
use serde::{Deserialize, Serialize};
use bytes::Bytes;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TranscriptionResult {
    pub text: String,
    pub language: String,
    pub confidence: f32,
    pub duration_ms: u64,
    pub is_final: bool,
    pub segments: Option<Vec<TranscriptionSegment>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TranscriptionSegment {
    pub start_ms: u64,
    pub end_ms: u64,
    pub text: String,
    pub confidence: f32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum STTEngineType {
    FasterWhisper,
    WhisperCpp,
    OpenAIWhisper,
    Vosk,
    Deepgram,
    AzureSpeech,
    GoogleCloudSpeech,
}

pub struct STTEngine {
    engine_type: STTEngineType,
    model_path: Option<String>,
    model: Option<Arc<dyn STTModel>>,
    config: STTConfig,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct STTConfig {
    pub engine_type: STTEngineType,
    pub model_path: Option<String>,
    pub model_size: String,
    pub language: Option<String>,
    pub language_detection: bool,
    pub beam_size: usize,
    pub best_of: usize,
    pub temperature: f32,
    pub word_timestamps: bool,
    pub vad_filter: bool,
    pub vad_threshold: f32,
    pub device: String,
    pub compute_type: String,
    pub num_workers: usize,
}

impl Default for STTConfig {
    fn default() -> Self {
        Self {
            engine_type: STTEngineType::FasterWhisper,
            model_path: None,
            model_size: "large-v3".to_string(),
            language: None,
            language_detection: true,
            beam_size: 5,
            best_of: 5,
            temperature: 0.0,
            word_timestamps: true,
            vad_filter: true,
            vad_threshold: 0.5,
            device: "auto".to_string(),
            compute_type: "float16".to_string(),
            num_workers: 4,
        }
    }
}

#[async_trait::async_trait]
pub trait STTModel: Send + Sync {
    async fn transcribe(&self, audio: &[u8]) -> Result<TranscriptionResult, Box<dyn std::error::Error + Send + Sync>>;
    async fn transcribe_streaming(&self, audio: &[u8]) -> Result<Vec<TranscriptionResult>, Box<dyn std::error::Error + Send + Sync>>;
    fn get_supported_languages(&self) -> Vec<String>;
    fn get_model_info(&self) -> ModelInfo;
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModelInfo {
    pub name: String,
    pub version: String,
    pub languages: Vec<String>,
    pub sample_rate: u32,
}

pub struct STTEngine {
    engine_type: STTEngineType,
    model: Option<Arc<dyn STTModel>>,
    config: STTConfig,
    is_initialized: bool,
}

impl STTEngine {
    pub fn new(config: STTConfig) -> Result<Self, Box<dyn std::error::Error + Send + Sync>> {
        Ok(Self {
            engine_type: config.engine_type.clone(),
            model: None,
            config,
            is_initialized: false,
        })
    }

    pub async fn initialize(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        match self.config.engine_type {
            STTEngineType::FasterWhisper => {
                self.initialize_faster_whisper().await?;
            }
            STTEngineType::WhisperCpp => {
                self.initialize_whisper_cpp().await?;
            }
            STTEngineType::Vosk => {
                self.initialize_vosk().await?;
            }
            _ => {
                return Err("STT engine type not implemented".into());
            }
        }
        self.is_initialized = true;
        info!("STT Engine initialized: {:?}", self.engine_type);
        Ok(())
    }

    async fn initialize_faster_whisper(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "faster-whisper")]
        {
            use faster_whisper::WhisperModel;

            let model_path = self.config.model_path.clone()
                .unwrap_or_else(|| format!("models/whisper/{}", self.config.model_size));

            let model = WhisperModel::new(
                &model_path,
                Some(self.config.device.clone()),
                Some(self.config.compute_type.clone()),
                Some(self.config.num_workers),
            )?;

            self.model = Some(Arc::new(FasterWhisperModel { inner: model }));
            info!("Faster-Whisper model loaded: {}", self.config.model_size);
        }
        #[cfg(not(feature = "faster-whisper"))]
        {
            warn!("faster-whisper feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_whisper_cpp(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "whisper-cpp")]
        {
            use whisper_rs::{WhisperContext, WhisperContextParameters, SamplingStrategy};

            let model_path = self.config.model_path.clone()
                .unwrap_or_else(|| format!("models/ggml-{}.bin", self.config.model_size));

            let params = WhisperContextParameters::default()
                .with_gpu(true);

            let context = WhisperContext::new_with_params(&model_path, params)?;

            self.model = Some(Arc::new(WhisperCppModel { inner: context }));
            info!("Whisper.cpp model loaded");
        }
        #[cfg(not(feature = "whisper-cpp"))]
        {
            warn!("whisper-cpp feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_vosk(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "vosk")]
        {
            use vosk::{Model, Decoder};

            let model_path = self.config.model_path.clone()
                .unwrap_or_else(|| format!("models/vosk-model-{}", self.config.model_size));

            let model = Model::new(&model_path)?;
            let decoder = Decoder::new(&model, 16000.0)?;

            self.model = Some(Arc::new(VoskModel { model, decoder }));
            info!("Vosk model loaded");
        }
        #[cfg(not(feature = "vosk"))]
        {
            warn!("vosk feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_fallback(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        warn!("Using fallback STT engine - limited functionality");
        self.model = Some(Arc::new(FallbackSTTModel));
        Ok(())
    }

    pub async fn transcribe(&self, audio: &[u8]) -> Result<TranscriptionResult, Box<dyn std::error::Error + Send + Sync>> {
        if let Some(model) = &self.model {
            model.transcribe(audio).await
        } else {
            Err("STT model not initialized".into())
        }
    }

    pub async fn transcribe_streaming(&self, audio: &[u8]) -> Result<Vec<TranscriptionResult>, Box<dyn std::error::Error + Send + Sync>> {
        if let Some(model) = &self.model {
            model.transcribe_streaming(audio).await
        } else {
            Err("STT model not initialized".into())
        }
    }

    pub fn get_supported_languages(&self) -> Vec<String> {
        if let Some(model) = &self.model {
            model.get_supported_languages()
        } else {
            vec!["en".to_string(), "es".to_string(), "fr".to_string(), "de".to_string(), "zh".to_string(), "ja".to_string(), "ko".to_string(), "ru".to_string(), "ar".to_string(), "hi".to_string()]
        }
    }

    pub fn get_model_info(&self) -> ModelInfo {
        if let Some(model) = &self.model {
            model.get_model_info()
        } else {
            ModelInfo {
                name: "uninitialized".to_string(),
                version: "0.0.0".to_string(),
                languages: vec![],
                sample_rate: 16000,
            }
        }
    }
}

// Faster-Whisper implementation
#[cfg(feature = "faster-whisper")]
struct FasterWhisperModel {
    inner: faster_whisper::WhisperModel,
}

#[cfg(feature = "faster-whisper")]
#[async_trait::async_trait]
impl STTModel for FasterWhisperModel {
    async fn transcribe(&self, audio: &[u8]) -> Result<TranscriptionResult, Box<dyn std::error::Error + Send + Sync>> {
        // Convert audio to f32 samples
        let samples = crate::audio::bytes_to_f32_samples(audio)?;

        let segments = self.inner.transcribe(&samples, None)?;

        let mut text = String::new();
        let mut segments = Vec::new();
        let mut total_confidence = 0.0;
        let mut segment_count = 0;

        for segment in segments {
            text.push_str(&segment.text);
            segments.push(TranscriptionSegment {
                start_ms: (segment.start * 1000.0) as u64,
                end_ms: (segment.end * 1000.0) as u64,
                text: segment.text,
                confidence: segment.probability.unwrap_or(0.0),
            });
            total_confidence += segment.probability.unwrap_or(0.0);
            segment_count += 1;
        }

        let confidence = if segment_count > 0 { total_confidence / segment_count as f32 } else { 0.0 };

        Ok(TranscriptionResult {
            text: text.trim().to_string(),
            language: "auto".to_string(),
            confidence,
            duration_ms: 0,
            is_final: true,
            segments: Some(segments),
        })
    }

    async fn transcribe_streaming(&self, audio: &[u8]) -> Result<Vec<TranscriptionResult>, Box<dyn std::error::Error + Send + Sync>> {
        // For streaming, we process smaller chunks
        self.transcribe(audio).await.map(|r| vec![r])
    }

    fn get_supported_languages(&self) -> Vec<String> {
        vec!["en".to_string(), "es".to_string(), "fr".to_string(), "de".to_string(), "zh".to_string(), "ja".to_string(), "ko".to_string(), "ru".to_string(), "ar".to_string(), "hi".to_string()]
    }

    fn get_model_info(&self) -> ModelInfo {
        ModelInfo {
            name: "faster-whisper".to_string(),
            version: "1.0".to_string(),
            languages: self.get_supported_languages(),
            sample_rate: 16000,
        }
    }
}

// Whisper.cpp implementation
#[cfg(feature = "whisper-cpp")]
struct WhisperCppModel {
    inner: whisper_rs::WhisperContext,
}

#[cfg(feature = "whisper-cpp")]
#[async_trait::async_trait]
impl STTModel for WhisperCppModel {
    async fn transcribe(&self, audio: &[u8]) -> Result<TranscriptionResult, Box<dyn std::error::Error + Send + Sync>> {
        let samples = crate::audio::bytes_to_f32_samples(audio)?;
        let mut state = self.inner.create_state()?;

        let mut params = whisper_rs::FullParams::new(whisper_rs::SamplingStrategy::Greedy { best_of: 5 });
        params.set_language(Some("en"))?;
        params.set_translate(false);
        params.set_no_context(true);
        params.set_single_segment(false);
        params.set_print_special(false);
        params.set_print_progress(false);
        params.set_print_realtime(false);
        params.set_print_timestamps(true);

        self.inner.full(params, &audio)?;

        let mut text = String::new();
        let mut segments = Vec::new();
        let n_segments = self.inner.full_n_segments()?;

        for i in 0..n_segments {
            let segment_text = self.inner.get_segment_text(i)?;
            text.push_str(&segment_text);

            let start = self.inner.get_segment_t0(i)? as u64 * 10;
            let end = self.inner.get_segment_t1(i)? as u64 * 10;

            segments.push(TranscriptionSegment {
                start_ms: start,
                end_ms: end,
                text: segment_text,
                confidence: 0.9,
            });
        }

        Ok(TranscriptionResult {
            text: text.trim().to_string(),
            language: "en".to_string(),
            confidence: 0.9,
            duration_ms: 0,
            is_final: true,
            segments: Some(segments),
        })
    }

    async fn transcribe_streaming(&self, audio: &[u8]) -> Result<Vec<TranscriptionResult>, Box<dyn std::error::Error + Send + Sync>> {
        self.transcribe(audio).await.map(|r| vec![r])
    }

    fn get_supported_languages(&self) -> Vec<String> {
        vec!["en".to_string(), "es".to_string(), "fr".to_string(), "de".to_string(), "zh".to_string(), "ja".to_string(), "ko".to_string(), "ru".to_string(), "ar".to_string(), "hi".to_string()]
    }

    fn get_model_info(&self) -> ModelInfo {
        ModelInfo {
            name: "whisper.cpp".to_string(),
            version: "1.0".to_string(),
            languages: self.get_supported_languages(),
            sample_rate: 16000,
        }
    }
}

// Vosk implementation
#[cfg(feature = "vosk")]
struct VoskModel {
    model: vosk::Model,
    decoder: vosk::Decoder,
}

#[cfg(feature = "vosk")]
#[async_trait::async_trait]
impl STTModel for VoskModel {
    async fn transcribe(&self, audio: &[u8]) -> Result<TranscriptionResult, Box<dyn std::error::Error + Send + Sync>> {
        let mut decoder = self.decoder.clone();
        decoder.accept_waveform(audio)?;

        let result = decoder.final_result()?;
        let result_json: serde_json::Value = serde_json::from_str(&result)?;

        let text = result_json["text"].as_str().unwrap_or("").to_string();

        Ok(TranscriptionResult {
            text: text.trim().to_string(),
            language: "en".to_string(),
            confidence: 0.8,
            duration_ms: 0,
            is_final: true,
            segments: None,
        })
    }

    async fn transcribe_streaming(&self, audio: &[u8]) -> Result<Vec<TranscriptionResult>, Box<dyn std::error::Error + Send + Sync>> {
        self.transcribe(audio).await.map(|r| vec![r])
    }

    fn get_supported_languages(&self) -> Vec<String> {
        vec!["en".to_string()]
    }

    fn get_model_info(&self) -> ModelInfo {
        ModelInfo {
            name: "vosk".to_string(),
            version: "1.0".to_string(),
            languages: self.get_supported_languages(),
            sample_rate: 16000,
        }
    }
}

// Fallback STT model
struct FallbackSTTModel;

#[async_trait::async_trait]
impl STTModel for FallbackSTTModel {
    async fn transcribe(&self, audio: &[u8]) -> Result<TranscriptionResult, Box<dyn std::error::Error + Send + Sync>> {
        // Simple energy-based detection
        let energy = audio.iter().map(|&b| (b as f32 - 128.0).powi(2)).sum::<f32>() / audio.len() as f32;

        if energy > 1000.0 {
            Ok(TranscriptionResult {
                text: "[Audio detected - STT engine not available]".to_string(),
                language: "en".to_string(),
                confidence: 0.5,
                duration_ms: 0,
                is_final: true,
                segments: None,
            })
        } else {
            Ok(TranscriptionResult {
                text: "".to_string(),
                language: "en".to_string(),
                confidence: 0.0,
                duration_ms: 0,
                is_final: true,
                segments: None,
            })
        }
    }

    async fn transcribe_streaming(&self, audio: &[u8]) -> Result<Vec<TranscriptionResult>, Box<dyn std::error::Error + Send + Sync>> {
        self.transcribe(audio).await.map(|r| vec![r])
    }

    fn get_supported_languages(&self) -> Vec<String> {
        vec!["en".to_string()]
    }

    fn get_model_info(&self) -> ModelInfo {
        ModelInfo {
            name: "fallback".to_string(),
            version: "1.0".to_string(),
            languages: vec!["en".to_string()],
            sample_rate: 16000,
        }
    }
}