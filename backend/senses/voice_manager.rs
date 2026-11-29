// JARVIS OMEGA - Voice Manager
// Unified voice pipeline with streaming STT, LLM, and TTS for instant response

use std::sync::Arc;
use tokio::sync::Mutex;
use std::time::Duration;
use tokio::sync::mpsc;
use bytes::Bytes;
use tracing::{info, warn, error, debug};
use serde::{Deserialize, Serialize};
use futures::{Stream, StreamExt};

use crate::senses::stt_engine::{STTEngine, TranscriptionResult, STTEngineType};
use crate::senses::tts_engine::{TTSEngine, TTSResult, TTSEngineType, VoiceProfile};
use crate::senses::voice_streaming::{StreamingVoicePipeline, StreamingVoiceConfig, StreamingVoicePipelineBuilder, StreamingVoiceOutput, VoiceState};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VoiceConfig {
    pub sample_rate: u32,
    pub channels: u16,
    pub chunk_size: usize,
    pub vad_threshold: f32,
    pub wake_word: String,
    pub wake_word_threshold: f32,
    pub clap_detection: bool,
    pub clap_threshold: f32,
    pub vad_enabled: bool,
    pub vad_sensitivity: f32,
    pub language: String,
    pub voice_provider: String,
    pub voice_id: String,
    voice_speed: f32,
    voice_pitch: f32,
    voice_volume: f32,
}

impl Default for VoiceConfig {
    fn default() -> Self {
        Self {
            sample_rate: 16000,
            channels: 1,
            chunk_size: 1024,
            vad_threshold: 0.5,
            wake_word: "hey jarvis".to_string(),
            wake_word_threshold: 0.7,
            clap_detection: true,
            clap_threshold: 0.8,
            vad_enabled: true,
            vad_sensitivity: 0.5,
            language: "en-US".to_string(),
            voice_provider: "edge".to_string(),
            voice_id: "en-US-AriaNeural".to_string(),
            voice_speed: 1.0,
            voice_pitch: 0.0,
            voice_volume: 1.0,
        }
    }
}

pub struct VoiceManager {
    config: VoiceConfig,
    streaming_pipeline: Option<StreamingVoicePipeline>,
    stt_engine: Arc<Mutex<Option<STTEngine>>>,
    tts_engine: Arc<Mutex<Option<TTSEngine>>>,
    vad_state: Arc<Mutex<VADState>>,
    state: Arc<Mutex<VoiceManagerState>>,
    wake_word_detector: Option<WakeWordDetector>,
    clap_detector: ClapDetector,
    audio_buffer: Arc<Mutex<Vec<u8>>>,
    stats: Arc<Mutex<VoiceManagerStats>>,
}

#[derive(Debug, Clone, Default)]
struct VADState {
    is_speaking: bool,
    silence_frames: u32,
    speech_frames: u32,
    last_voice_time: Option<std::time::Instant>,
    accumulated_audio: Vec<u8>,
}

#[derive(Debug, Clone, Default)]
struct VoiceManagerState {
    is_listening: bool,
    is_speaking: bool,
    is_processing: bool,
    wake_word_active: bool,
    current_transcription: String,
    last_wake_time: Option<std::time::Instant>,
    voice_volume: f32,
}

#[derive(Debug, Clone, Default)]
struct VoiceManagerStats {
    total_commands: u64,
    successful_commands: u64,
    failed_commands: u64,
    avg_response_time_ms: u64,
    wake_word_detections: u64,
    clap_detections: u64,
}

pub struct WakeWordDetector {
    model_path: String,
    sensitivity: f32,
    keywords: Vec<String>,
    is_active: bool,
}

impl WakeWordDetector {
    pub fn new(model_path: String, sensitivity: f32, keywords: Vec<String>) -> Self {
        Self {
            model_path,
            sensitivity,
            keywords,
            is_active: false,
        }
    }

    pub async fn start(&mut self) -> Result<(), Box<dyn std::error::Error>> {
        self.is_active = true;
        Ok(())
    }

    pub async fn stop(&mut self) {
        self.is_active = false;
    }

    pub async fn detect(&self, audio: &[u8]) -> Result<Option<String>, Box<dyn std::error::Error>> {
        if !self.is_active {
            return Ok(None);
        }
        // Simulate wake word detection
        Ok(None)
    }
}

struct ClapDetector {
    threshold: f32,
    last_clap_time: Option<std::time::Instant>,
    clap_count: u32,
}

impl ClapDetector {
    fn new(threshold: f32) -> Self {
        Self {
            threshold,
            last_clap_time: None,
            clap_count: 0,
        }
    }

    fn detect(&mut self, audio: &[u8]) -> bool {
        let rms = Self::calculate_rms(audio);
        if rms > 0.5 {
            let now = std::time::Instant::now();
            if let Some(last) = self.last_clap_time {
                if now.duration_since(last).as_millis() < 1000 {
                    self.clap_count += 1;
                    if self.clap_count >= 2 {
                        self.clap_count = 0;
                        return true;
                    }
                } else {
                    self.clap_count = 1;
                }
                self.last_clap_time = Some(now);
            }
            false
        }

    fn calculate_rms(data: &[u8]) -> f32 {
        if data.is_empty() {
            return 0.0;
        }
        let sum: f32 = data.iter().map(|&b| (b as f32 - 128.0).powi(2)).sum();
        (sum / data.len() as f32).sqrt()
    }
}

struct VoiceManagerState {
    is_listening: bool,
    is_speaking: bool,
    is_processing: bool,
    wake_word_active: bool,
    current_transcription: String,
    last_wake_time: Option<std::time::Instant>,
    voice_volume: f32,
}

#[derive(Debug, Clone, Default)]
struct VoiceManagerStats {
    total_commands: u64,
    successful_commands: u64,
    failed_commands: u64,
    avg_response_time_ms: u64,
    wake_word_detections: u64,
    clap_detections: u64,
}

pub struct VoiceManager {
    config: VoiceConfig,
    streaming_pipeline: Option<StreamingVoicePipeline>,
    stt_engine: Arc<Mutex<Option<STTEngine>>>,
    tts_engine: Arc<Mutex<Option<TTSEngine>>>,
    vad_state: Arc<Mutex<VADState>>,
    state: Arc<Mutex<VoiceManagerState>>,
    wake_word_detector: Option<WakeWordDetector>,
    clap_detector: ClapDetector,
    audio_buffer: Arc<Mutex<Vec<u8>>>,
    stats: Arc<Mutex<VoiceManagerStats>>,
    wake_word_callback: Arc<Mutex<Option<Box<dyn Fn(String) + Send + Sync>>>>,
    command_callback: Arc<Mutex<Option<Box<dyn Fn(String) + Send + Sync>>>>,
}

impl VoiceManager {
    pub fn new(config: VoiceConfig) -> Self {
        Self {
            config,
            streaming_pipeline: None,
            stt_engine: Arc::new(Mutex::new(None)),
            tts_engine: Arc::new(Mutex::new(None)),
            vad_state: Arc::new(Mutex::new(VADState::default())),
            state: Arc::new(Mutex::new(VoiceManagerState::default())),
            wake_word_detector: None,
            clap_detector: ClapDetector::new(0.8),
            audio_buffer: Arc::new(Mutex::new(Vec::new())),
            stats: Arc::new(Mutex::new(VoiceManagerStats::default())),
            wake_word_callback: Arc::new(Mutex::new(None)),
            command_callback: Arc::new(Mutex::new(None)),
        }
    }

    pub async fn initialize(&mut self) -> Result<(), Box<dyn std::error::Error>> {
        // Initialize STT engine
        let mut stt_lock = self.stt_engine.lock().await;
        *stt_lock = Some(STTEngine::new().await?);

        // Initialize TTS engine
        let mut tts_lock = self.tts_engine.lock().await;
        *tts_lock = Some(TTSEngine::new().await?);

        // Initialize wake word detector
        if !self.config.wake_word.is_empty() {
            self.wake_word_detector = Some(WakeWordDetector::new(
                format!("models/wake_word_{}.onnx", self.config.wake_word),
                self.config.wake_word_threshold,
                vec![self.config.wake_word.clone()],
            ));
            self.wake_word_detector.as_mut().unwrap().start().await?;
        }

        // Initialize streaming pipeline
        self.streaming_pipeline = Some(
            StreamingVoicePipelineBuilder::new()
                .sample_rate(self.config.sample_rate)
                .chunk_duration_ms(50)
                .vad_threshold(self.config.vad_threshold)
                .stt_language(self.config.language.clone())
                .tts_voice_id(self.config.voice_id.clone())
                .tts_speed(self.config.voice_speed)
                .tts_pitch(self.config.voice_pitch)
                .enable_barge_in(true)
                .silence_timeout_ms(1500)
                .build()
                .await?
        );

        info!("VoiceManager initialized with streaming pipeline");
        Ok(())
    }

    pub async fn start_listening(&self) -> Result<(), Box<dyn std::error::Error>> {
        let mut state = self.state.lock().await;
        if state.is_listening {
            return Ok(());
        }
        state.is_listening = true;
        state.wake_word_active = true;

        // Start audio capture
        self.start_audio_capture().await?;

        info!("VoiceManager: Started listening");
        Ok(())
    }

    pub async fn stop_listening(&self) {
        let mut state = self.state.lock().await;
        state.is_listening = false;
        state.wake_word_active = false;
        info!("VoiceManager: Stopped listening");
    }

    async fn start_audio_capture(&self) -> Result<(), Box<dyn std::error::Error>> {
        // Audio capture would be implemented here
        // Using CPAL or similar for cross-platform audio capture
        Ok(())
    }

    pub async fn process_audio(&self, audio_data: &[u8]) -> Result<Vec<StreamingVoiceOutput>, Box<dyn std::error::Error>> {
        let mut results = Vec::new();

        // Check for wake word
        if let Some(detector) = &self.wake_word_detector {
            if let Ok(Some(wake_word)) = detector.detect(audio_data).await {
                self.handle_wake_word(&wake_word).await?;
                return Ok(vec![]);
            }
        }

        // Check for clap
        if self.config.clap_detection {
            let mut clap_detector = ClapDetector::new(0.8);
            if clap_detector.detect(audio_data) {
                self.handle_clap().await?;
                return Ok(vec![]);
            }
        }

        // Process through streaming pipeline if listening
        let is_listening = self.state.lock().await.is_listening;
        if is_listening {
            if let Some(pipeline) = &self.streaming_pipeline {
                let outputs = pipeline.process_audio_stream(audio_data).await?;
                return Ok(outputs);
            }
        }

        Ok(Vec::new())
    }

    async fn handle_wake_word(&self, wake_word: &str) -> Result<(), Box<dyn std::error::Error>> {
        let mut state = self.state.lock().await;
        state.wake_word_active = true;
        state.last_wake_time = Some(std::time::Instant::now());

        // Trigger wake word callback
        if let Some(callback) = self.wake_word_callback.lock().await.as_ref() {
            callback(wake_word.to_string());
        }

        // Update stats
        let mut stats = self.stats.lock().await;
        stats.wake_word_detections += 1;

        info!("Wake word detected: {}", wake_word);
        Ok(())
    }

    async fn handle_clap(&self) -> Result<(), Box<dyn std::error::Error>> {
        let mut stats = self.stats.lock().await;
        stats.clap_detections += 1;

        info!("Double clap detected");
        Ok(())
    }

    pub async fn speak(&self, text: &str, voice_id: Option<String>) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
        let voice_id = voice_id.unwrap_or_else(|| self.config.voice_id.clone());

        let tts_engine = self.tts_engine.lock().await;
        if let Some(engine) = tts_engine.as_ref() {
            let result = engine.synthesize(text, voice_id).await?;
            Ok(result.audio)
        } else {
            Err("TTS engine not initialized".into())
        }
    }

    pub async fn speak_streaming(&self, text: &str, voice_id: Option<String>)
        -> Result<mpsc::Receiver<StreamingTTSChunk>, Box<dyn std::error::Error>> {
        if let Some(pipeline) = &self.streaming_pipeline {
            pipeline.synthesize_streaming(text, voice_id).await
        } else {
            Err("Streaming pipeline not initialized".into())
        }
    }

    pub async fn process_command(&self, command: &str) -> Result<String, Box<dyn std::error::Error>> {
        let mut state = self.state.lock().await;
        state.is_processing = true;

        let start = std::time::Instant::now();

        // Process through LLM
        let response = self.process_with_llm(command).await?;

        let elapsed = start.elapsed().as_millis() as u64;

        // Update stats
        let mut stats = self.stats.lock().await;
        stats.total_commands += 1;
        stats.successful_commands += 1;
        stats.avg_response_time_ms = (stats.avg_response_time_ms + elapsed) / 2;

        state.is_processing = false;
        Ok(response)
    }

    async fn process_with_llm(&self, command: &str) -> Result<String, Box<dyn std::error::Error>> {
        // This would integrate with the LLM through the orchestrator
        // For now, return a placeholder
        Ok(format!("Processing: {}", command))
    }

    pub async fn set_wake_word_callback(&self, callback: Box<dyn Fn(String) + Send + Sync>) {
        *self.wake_word_callback.lock().await = Some(callback);
    }

    pub async fn set_command_callback(&self, callback: Box<dyn Fn(String) + Send + Sync>) {
        *self.command_callback.lock().await = Some(callback);
    }

    pub fn get_stats(&self) -> VoiceManagerStats {
        self.stats.lock().blocking().clone()
    }

    pub fn get_state(&self) -> VoiceManagerState {
        self.state.lock().blocking().clone()
    }

    pub fn is_listening(&self) -> bool {
        self.state.lock().blocking().is_listening
    }

    pub fn is_speaking(&self) -> bool {
        self.state.lock().blocking().is_speaking
    }

    pub fn set_volume(&self, volume: f32) {
        let mut state = self.state.lock().await;
        state.voice_volume = volume.clamp(0.0, 1.0);
    }
}

impl Default for VoiceManager {
    fn default() -> Self {
        Self::new(VoiceConfig::default())
    }
}