// JARVIS OMEGA - Voice Streaming Pipeline
// Ultra-low latency voice pipeline with streaming STT, LLM, and TTS
// Designed for instant response like human conversation

use std::sync::Arc;
use tokio::sync::{mpsc, Mutex};
use std::time::{Duration, Instant};
use bytes::Bytes;
use serde::{Deserialize, Serialize};
use tracing::{info, warn, error, debug};
use std::pin::Pin;
use futures::{Stream, StreamExt};

use crate::senses::stt_engine::{STTEngine, TranscriptionResult, STTEngineType};
use crate::senses::tts_engine::{TTSEngine, TTSResult, TTSEngineType, VoiceProfile};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AudioChunk {
    pub data: Vec<u8>,
    pub sample_rate: u32,
    pub channels: u16,
    pub timestamp: u64,
    pub is_final: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StreamingTranscription {
    pub text: String,
    pub is_final: bool,
    pub confidence: f32,
    pub language: String,
    pub processing_time_ms: u64,
    pub chunk_index: u32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StreamingTTSChunk {
    pub audio_data: Vec<u8>,
    pub sample_rate: u32,
    pub channels: u16,
    pub is_final: bool,
    pub chunk_index: u32,
    pub text_segment: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StreamingVoiceConfig {
    pub sample_rate: u32,
    pub chunk_duration_ms: u32,
    pub vad_threshold: f32,
    pub stt_language: String,
    pub tts_voice_id: String,
    pub tts_speed: f32,
    pub tts_pitch: f32,
    pub enable_barge_in: bool,
    pub silence_timeout_ms: u32,
    pub max_chunk_duration_ms: u32,
}

impl Default for StreamingVoiceConfig {
    fn default() -> Self {
        Self {
            sample_rate: 16000,
            chunk_duration_ms: 50,
            vad_threshold: 0.5,
            stt_language: "en".to_string(),
            tts_voice_id: "en-US-AriaNeural".to_string(),
            tts_speed: 1.0,
            tts_pitch: 0.0,
            enable_barge_in: true,
            silence_timeout_ms: 1500,
            max_chunk_duration_ms: 5000,
        }
    }
}

pub struct StreamingVoicePipeline {
    config: StreamingVoiceConfig,
    stt_engine: Arc<Mutex<Option<STTEngine>>>,
    tts_engine: Arc<Mutex<Option<TTSEngine>>>,
    vad_state: Arc<Mutex<VADState>>,
    audio_buffer: Arc<Mutex<Vec<u8>>>,
    processing_state: Arc<Mutex<ProcessingState>>,
    stats: Arc<Mutex<PipelineStats>>,
}

#[derive(Debug, Clone, Default)]
struct VADState {
    is_speaking: bool,
    silence_frames: u32,
    speech_frames: u32,
    last_voice_time: Option<Instant>,
    accumulated_audio: Vec<u8>,
}

#[derive(Debug, Clone, Default)]
struct ProcessingState {
    is_listening: bool,
    is_processing: bool,
    is_speaking: bool,
    current_transcription: String,
    pending_tts: Vec<String>,
    current_chunk_index: u32,
}

#[derive(Debug, Clone, Default)]
struct PipelineStats {
    total_chunks_processed: u64,
    total_stt_time_ms: u64,
    total_llm_time_ms: u64,
    total_tts_time_ms: u64,
    total_latency_ms: u64,
    chunks_processed: u64,
    errors: u64,
}

impl StreamingVoicePipeline {
    pub fn new(config: StreamingVoiceConfig) -> Self {
        Self {
            config,
            stt_engine: Arc::new(Mutex::new(None)),
            tts_engine: Arc::new(Mutex::new(None)),
            vad_state: Arc::new(Mutex::new(VADState::default())),
            audio_buffer: Arc::new(Mutex::new(Vec::new())),
            processing_state: Arc::new(Mutex::new(ProcessingState::default())),
            stats: Arc::new(Mutex::new(PipelineStats::default())),
        }
    }

    pub async fn initialize(&mut self) -> Result<(), Box<dyn std::error::Error>> {
        // Initialize STT engine
        let mut stt_lock = self.stt_engine.lock().await;
        *stt_lock = Some(STTEngine::new().await?);

        // Initialize TTS engine
        let mut tts_lock = self.tts_engine.lock().await;
        *tts_lock = Some(TTSEngine::new().await?);

        info!("Streaming voice pipeline initialized");
        Ok(())
    }

    pub async fn process_audio_stream(&self, audio_stream: impl Stream<Item = AudioChunk> + Send + 'static)
        -> Pin<Box<dyn Stream<Item = Result<StreamingVoiceOutput, Box<dyn std::error::Error>>> + Send>> {

        let (tx, rx) = mpsc::channel(100);

        let config = self.config.clone();
        let stt_engine = self.stt_engine.clone();
        let tts_engine = self.tts_engine.clone();
        let vad_state = self.vad_state.clone();
        let audio_buffer = self.audio_buffer.clone();
        let processing_state = self.processing_state.clone();
        let stats = self.stats.clone();

        tokio::spawn(async move {
            let mut audio_stream = Box::pin(audio_stream);
            let mut chunk_index = 0u32;

            while let Some(chunk) = audio_stream.next().await {
                let start_time = Instant::now();

                // Process VAD
                let vad_result = Self::process_vad(&chunk, &vad_state, &config).await;

                if vad_result.is_speech {
                    // Accumulate audio for STT
                    let mut buffer = audio_buffer.lock().await;
                    buffer.extend_from_slice(&chunk.data);

                    // Process in chunks
                    if buffer.len() >= (config.sample_rate as usize * config.chunk_duration_ms as usize / 1000) * 2 {
                        let audio_data = std::mem::take(&mut *buffer);

                        // Streaming STT
                        let stt_start = Instant::now();
                        if let Some(stt_engine) = stt_engine.lock().await.as_ref() {
                            match stt_engine.transcribe_streaming(&audio_data).await {
                                Ok(transcription) => {
                                    let stt_time = start_time.elapsed().as_millis() as u64;

                                    // Update stats
                                    {
                                        let mut stats_lock = stats.lock().await;
                                        stats_lock.total_stt_time_ms += stt_time;
                                        stats_lock.chunks_processed += 1;
                                    }

                                    // Send transcription
                                    let output = StreamingVoiceOutput::Transcription(StreamingTranscription {
                                        text: transcription.text,
                                        is_final: transcription.is_final,
                                        confidence: transcription.confidence,
                                        language: config.stt_language.clone(),
                                        processing_time_ms: stt_time,
                                        chunk_index,
                                    });

                                    if tx.send(Ok(output)).await.is_err() {
                                        break;
                                    }
                                }
                            }
                        }
                    }

                    // Check for silence timeout
                    if let Some(last_voice) = vad_state.lock().await.last_voice_time {
                        if last_voice.elapsed().as_millis() > config.silence_timeout_ms as u128 {
                            // Trigger end of utterance processing
                            let mut state = processing_state.lock().await;
                            if state.is_listening {
                                state.is_listening = false;
                                // Process accumulated audio
                            }
                        }
                    }
                }

                chunk_index += 1;
            }
        });

        Box::pin(rx)
    }

    async fn process_vad(chunk: &AudioChunk, vad_state: &Arc<Mutex<VADState>>, config: &StreamingVoiceConfig) -> VADResult {
        let mut state = vad_state.lock().await;
        let mut result = VADResult::default();

        // Simple energy-based VAD
        let rms = Self::calculate_rms(&chunk.data);
        let threshold = config.vad_threshold;

        if rms > threshold {
            result.is_speech = true;
            state.speech_frames += 1;
            state.silence_frames = 0;
            state.last_voice_time = Some(Instant::now());

            if !state.is_speaking && state.speech_frames > 3 {
                state.is_speaking = true;
                result.speech_started = true;
            }
        } else {
            result.is_speech = false;
            state.silence_frames += 1;
            state.speech_frames = 0;

            if state.is_speaking && state.silence_frames > 10 {
                state.is_speaking = false;
                result.speech_ended = true;
            }
        }

        result.rms = rms;
        result
    }

    fn calculate_rms(data: &[u8]) -> f32 {
        if data.is_empty() {
            return 0.0;
        }

        // Convert bytes to i16 samples
        let samples: Vec<i16> = data.chunks_exact(2)
            .map(|chunk| i16::from_le_bytes([chunk[0], chunk[1]]))
            .collect();

        if samples.is_empty() {
            return 0.0;
        }

        let sum_squares: f64 = samples.iter()
            .map(|&s| (s as f64).powi(2))
            .sum();

        (sum_squares / samples.len() as f64).sqrt() as f32 / 32768.0
    }

    pub async fn synthesize_streaming(&self, text: &str, voice_id: Option<String>)
        -> Result<Pin<Box<dyn Stream<Item = Result<StreamingTTSChunk, Box<dyn std::error::Error>>> + Send>>, Box<dyn std::error::Error>> {

        let (tx, rx) = mpsc::channel(50);

        let tts_engine = self.tts_engine.clone();
        let config = self.config.clone();
        let voice_id = voice_id.unwrap_or_else(|| self.config.tts_voice_id.clone());

        tokio::spawn(async move {
            if let Some(tts_engine) = tts_engine.lock().await.as_ref() {
                let mut chunk_index = 0;

                // Use streaming TTS if available
                let mut chunk_stream = tts_engine.synthesize_streaming(text, voice_id).await;

                while let Some(chunk_result) = chunk_stream.next().await {
                    match chunk_result {
                        Ok(tts_result) => {
                            let chunk = StreamingTTSChunk {
                                audio_data: tts_result.audio,
                                sample_rate: tts_result.sample_rate,
                                channels: 1,
                                is_final: tts_result.is_final,
                                chunk_index,
                                text_segment: "".to_string(), // Would be filled with actual text segment
                            };

                            if tx.send(Ok(chunk)).await.is_err() {
                                break;
                            }
                            chunk_index += 1;
                        }
                        Err(e) => {
                            let _ = tx.send(Err(e.into())).await;
                            break;
                        }
                    }
                }
            }
        });

        Ok(Box::pin(rx))
    }

    pub async fn speak(&self, text: &str, voice_id: Option<String>) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
        if let Some(tts_engine) = self.tts_engine.lock().await.as_ref() {
            let voice_id = voice_id.unwrap_or_else(|| self.config.tts_voice_id.clone());
            let result = tts_engine.synthesize(text, voice_id).await?;
            Ok(result.audio)
        } else {
            Err("TTS engine not initialized".into())
        }
    }

    pub async fn transcribe(&self, audio: &[u8]) -> Result<TranscriptionResult, Box<dyn std::error::Error>> {
        if let Some(stt_engine) = self.stt_engine.lock().await.as_ref() {
            stt_engine.transcribe(audio).await
        } else {
            Err("STT engine not initialized".into())
        }
    }

    pub fn get_stats(&self) -> PipelineStats {
        self.stats.lock().blocking().clone()
    }

    pub fn is_processing(&self) -> bool {
        self.processing_state.lock().blocking().is_processing
    }

    pub fn is_listening(&self) -> bool {
        self.processing_state.lock().blocking().is_listening
    }

    pub fn is_speaking(&self) -> bool {
        self.processing_state.lock().blocking().is_speaking
    }
}

#[derive(Debug, Clone, Default)]
struct VADResult {
    is_speech: bool,
    speech_started: bool,
    speech_ended: bool,
    rms: f32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "type")]
pub enum StreamingVoiceOutput {
    Transcription(StreamingTranscription),
    TTSChunk(StreamingTTSChunk),
    VoiceStateChange(VoiceState),
    Error(String),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VoiceState {
    is_listening: bool,
    is_processing: bool,
    is_speaking: bool,
}

pub struct StreamingVoicePipelineBuilder {
    config: StreamingVoiceConfig,
}

impl StreamingVoicePipelineBuilder {
    pub fn new() -> Self {
        Self {
            config: StreamingVoiceConfig::default(),
        }
    }

    pub fn sample_rate(mut self, rate: u32) -> Self {
        self.config.sample_rate = rate;
        self
    }

    pub fn chunk_duration_ms(mut self, ms: u32) -> Self {
        self.config.chunk_duration_ms = ms;
        self
    }

    pub fn vad_threshold(mut self, threshold: f32) -> Self {
        self.config.vad_threshold = threshold;
        self
    }

    pub fn stt_language(mut self, lang: String) -> Self {
        self.config.stt_language = lang;
        self
    }

    pub fn tts_voice_id(mut self, voice: String) -> Self {
        self.config.tts_voice_id = voice;
        self
    }

    pub fn tts_speed(mut self, speed: f32) -> Self {
        self.config.tts_speed = speed;
        self
    }

    pub fn enable_barge_in(mut self, enable: bool) -> Self {
        self.config.enable_barge_in = enable;
        self
    }

    pub fn silence_timeout_ms(mut self, ms: u32) -> Self {
        self.config.silence_timeout_ms = ms;
        self
    }

    pub async fn build(self) -> Result<StreamingVoicePipeline, Box<dyn std::error::Error>> {
        let mut pipeline = StreamingVoicePipeline::new(self.config);
        pipeline.initialize().await?;
        Ok(pipeline)
    }
}