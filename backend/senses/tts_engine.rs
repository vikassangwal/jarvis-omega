// JARVIS OMEGA - TTS Engine
// Text-to-Speech engine with support for multiple backends

use std::sync::Arc;
use tokio::sync::Mutex;
use std::time::Duration;
use tracing::{info, warn, error, debug};
use serde::{Deserialize, Serialize};
use bytes::Bytes;
use futures::{Stream, StreamExt};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TTSResult {
    pub audio: Vec<u8>,
    pub sample_rate: u32,
    pub channels: u16,
    pub format: String,
    pub duration_ms: u64,
    pub is_final: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VoiceProfile {
    pub id: String,
    pub name: String,
    pub language: String,
    pub gender: String,
    pub style: String,
    pub sample_rate: u32,
    pub is_premium: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum TTSEngineType {
    EdgeTTS,
    CoquiTTS,
    ElevenLabs,
    OpenAITTS,
    PiperTTS,
    CoquiXTTS,
    SystemTTS,
    PyTTSx3,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TTSConfig {
    pub engine_type: TTSEngineType,
    pub default_voice: String,
    pub sample_rate: u32,
    pub default_speed: f32,
    pub default_pitch: f32,
    pub default_volume: f32,
    pub streaming: bool,
    pub chunk_size: usize,
    pub api_key: Option<String>,
    pub voice_cloning: bool,
}

impl Default for TTSConfig {
    fn default() -> Self {
        Self {
            engine_type: TTSEngineType::EdgeTTS,
            default_voice: "en-US-AriaNeural".to_string(),
            sample_rate: 24000,
            default_speed: 1.0,
            default_pitch: 0.0,
            default_volume: 1.0,
            streaming: true,
            chunk_size: 4096,
            api_key: None,
            voice_cloning: false,
        }
    }
}

#[async_trait::async_trait]
pub trait TTSModel: Send + Sync {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>;
    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>>;
    fn get_available_voices(&self) -> Vec<VoiceProfile>;
    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile>;
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TTSConfig {
    pub engine_type: TTSEngineType,
    pub default_voice: String,
    pub sample_rate: u32,
    pub default_speed: f32,
    pub default_pitch: f32,
    pub default_volume: f32,
    pub streaming: bool,
    pub chunk_size: usize,
    pub api_key: Option<String>,
    pub voice_cloning: bool,
}

pub struct TTSEngine {
    engine_type: TTSEngineType,
    model: Option<Arc<dyn TTSModel>>,
    config: TTSConfig,
    is_initialized: bool,
}

impl TTSEngine {
    pub fn new(config: TTSConfig) -> Result<Self, Box<dyn std::error::Error + Send + Sync>> {
        Ok(Self {
            engine_type: config.engine_type.clone(),
            model: None,
            config,
            is_initialized: false,
        })
    }

    pub async fn initialize(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        match self.config.engine_type {
            TTSEngineType::EdgeTTS => {
                self.initialize_edge_tts().await?;
            }
            TTSEngineType::CoquiTTS => {
                self.initialize_coqui_tts().await?;
            }
            TTSEngineType::ElevenLabs => {
                self.initialize_elevenlabs().await?;
            }
            TTSEngineType::OpenAITTS => {
                self.initialize_openai_tts().await?;
            }
            TTSEngineType::PiperTTS => {
                self.initialize_piper_tts().await?;
            }
            TTSEngineType::CoquiXTTS => {
                self.initialize_coqui_xtts().await?;
            }
            TTSEngineType::SystemTTS => {
                self.initialize_system_tts().await?;
            }
            TTSEngineType::PyTTSx3 => {
                self.initialize_pyttsx3().await?;
            }
            _ => {
                return Err("TTS engine type not implemented".into());
            }
        }
        self.is_initialized = true;
        info!("TTS Engine initialized: {:?}", self.engine_type);
        Ok(())
    }

    async fn initialize_edge_tts(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "edge-tts")]
        {
            use edge_tts::{Communicate, Voice};

            let communicate = Communicate::new();
            let voices = Voice::list().await?;

            self.model = Some(Arc::new(EdgeTTSModel { voices }));
            info!("Edge TTS initialized with {} voices", voices.len());
        }
        #[cfg(not(feature = "edge-tts"))]
        {
            warn!("edge-tts feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_coqui_tts(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "coqui-tts")]
        {
            use coqui_tts::TTS;

            let tts = TTS::new("tts_models/multilingual/multi-dataset/xtts_v2")?;
            self.model = Some(Arc::new(CoquiTTSModel { inner: tts }));
            info!("Coqui TTS initialized");
        }
        #[cfg(not(feature = "coqui-tts"))]
        {
            warn!("coqui-tts feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_elevenlabs(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        if let Some(api_key) = &self.config.api_key {
            #[cfg(feature = "elevenlabs")]
            {
                use elevenlabs::ElevenLabsClient;

                let client = ElevenLabsClient::new(&self.config.api_key.as_ref().unwrap());
                let voices = client.get_voices().await?;

                self.model = Some(Arc::new(ElevenLabsModel { client, voices }));
                info!("ElevenLabs TTS initialized with {} voices", voices.len());
            }
            #[cfg(not(feature = "elevenlabs"))]
            {
                warn!("elevenlabs feature not enabled, using fallback");
                self.initialize_fallback().await?;
            }
        } else {
            warn!("ElevenLabs API key not provided");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_openai_tts(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        if let Some(api_key) = &self.config.api_key {
            #[cfg(feature = "openai-tts")]
            {
                use openai::Client;

                let client = Client::new(api_key);
                let voices = vec![
                    "alloy", "echo", "fable", "onyx", "nova", "shimmer"
                ].into_iter().map(|v| VoiceProfile {
                    id: v.to_string(),
                    name: v.to_string(),
                    language: "en".to_string(),
                    gender: "neutral".to_string(),
                    style: "natural".to_string(),
                    sample_rate: 24000,
                    is_premium: true,
                }).collect();

                self.model = Some(Arc::new(OpenAITTSModel { client, voices }));
                info!("OpenAI TTS initialized");
            }
            #[cfg(not(feature = "openai-tts"))]
            {
                warn!("openai-tts feature not enabled, using fallback");
                self.initialize_fallback().await?;
            }
        } else {
            warn!("OpenAI API key not provided");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_piper_tts(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "piper-tts")]
        {
            use piper_tts::Piper;

            let piper = Piper::new("en_US-lessac-medium")?;
            self.model = Some(Arc::new(PiperTTSModel { inner: piper }));
            info!("Piper TTS initialized");
        }
        #[cfg(not(feature = "piper-tts"))]
        {
            warn!("piper-tts feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_coqui_xtts(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "coqui-xtts")]
        {
            use coqui_xtts::XTTS;

            let xtts = XTTS::new("tts_models/multilingual/multi-dataset/xtts_v2")?;
            self.model = Some(Arc::new(CoquiXTTSModel { inner: xtts }));
            info!("Coqui XTTS initialized with voice cloning support");
        }
        #[cfg(not(feature = "coqui-xtts"))]
        {
            warn!("coqui-xtts feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_system_tts(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(target_os = "windows")]
        {
            use windows::Media::SpeechSynthesis::SpeechSynthesizer;
            let synth = SpeechSynthesizer::new()?;
            let voices = synth.get_voices().await?;
            self.model = Some(Arc::new(WindowsTTSModel { inner: synth, voices }));
            info!("Windows TTS initialized");
        }
        #[cfg(target_os = "macos")]
        {
            use avfoundation::AVSpeechSynthesizer;
            let synth = AVSpeechSynthesizer::new();
            let voices = AVSpeechSynthesisVoice::speech_voices();
            self.model = Some(Arc::new(MacOSTTSModel { inner: synth, voices }));
            info!("macOS TTS initialized");
        }
        #[cfg(target_os = "linux")]
        {
            use speech_dispatcher::SpeechDispatcher;
            let sd = SpeechDispatcher::new()?;
            let voices = sd.list_synthesis_voices()?;
            self.model = Some(Arc::new(LinuxTTSModel { inner: sd, voices }));
            info!("Linux Speech Dispatcher TTS initialized");
        }
        #[cfg(not(any(target_os = "windows", target_os = "macos", target_os = "linux")))]
        {
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_pyttsx3(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        #[cfg(feature = "pyttsx3")]
        {
            use pyttsx3::Engine;

            let engine = Engine::new()?;
            let voices = engine.get_voices()?;
            self.model = Some(Arc::new(PyTTSx3Model { engine, voices }));
            info!("pyttsx3 TTS initialized");
        }
        #[cfg(not(feature = "pyttsx3"))]
        {
            warn!("pyttsx3 feature not enabled, using fallback");
            self.initialize_fallback().await?;
        }
        Ok(())
    }

    async fn initialize_fallback(&mut self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        warn!("Using fallback TTS - limited functionality");
        self.model = Some(Arc::new(FallbackTTSModel));
        Ok(())
    }

    pub async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        if let Some(model) = &self.model {
            model.synthesize(text, voice_id).await
        } else {
            Err("TTS model not initialized".into())
        }
    }

    pub async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        if let Some(model) = &self.model {
            model.synthesize_streaming(text, voice_id).await
        } else {
            Err("TTS model not initialized".into())
        }
    }

    pub fn get_available_voices(&self) -> Vec<VoiceProfile> {
        if let Some(model) = &self.model {
            model.get_available_voices()
        } else {
            vec![]
        }
    }

    pub fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        if let Some(model) = &self.model {
            model.get_voice_info(voice_id)
        } else {
            None
        }
    }
}

// Edge TTS Implementation
#[cfg(feature = "edge-tts")]
struct EdgeTTSModel {
    voices: Vec<edge_tts::Voice>,
}

#[cfg(feature = "edge-tts")]
#[async_trait::async_trait]
impl TTSModel for EdgeTTSModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        let voice = self.voices.iter().find(|v| v.short_name == voice_id)
            .ok_or_else(|| format!("Voice not found: {}", voice_id))?;

        let communicate = edge_tts::Communicate::new(text, voice_id);
        let mut audio_data = Vec::new();

        let mut stream = communicate.stream();
        while let Some(chunk) = stream.next().await {
            if let Ok(data) = chunk {
                audio_data.extend_from_slice(&data);
            }
        }

        Ok(TTSResult {
            audio,
            sample_rate: 24000,
            channels: 1,
            format: "mp3".to_string(),
            duration_ms: 0,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        let voice = self.voices.iter().find(|v| v.short_name == voice_id)
            .ok_or_else(|| format!("Voice not found: {}", voice_id))?;

        let communicate = edge_tts::Communicate::new(text, voice_id);
        let stream = communicate.stream();

        let stream = stream.map(|chunk| {
            chunk.map(|data| TTSResult {
                audio: data,
                sample_rate: 24000,
                channels: 1,
                format: "mp3".to_string(),
                duration_ms: 0,
                is_final: false,
            })
        });

        Ok(Box::new(stream))
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        self.voices.iter().map(|v| VoiceProfile {
            id: v.short_name.clone(),
            name: v.name.clone(),
            language: v.locale.clone(),
            gender: v.gender.clone(),
            style: "neural".to_string(),
            sample_rate: 24000,
            is_premium: false,
        }).collect()
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        self.voices.iter().find(|v| v.short_name == voice_id)
            .map(|v| VoiceProfile {
                id: v.short_name.clone(),
                name: v.name.clone(),
                language: v.locale.clone(),
                gender: v.gender.clone(),
                style: "neural".to_string(),
                sample_rate: 24000,
                is_premium: false,
            })
    }
}

// Coqui TTS Implementation
#[cfg(feature = "coqui-tts")]
struct CoquiTTSModel {
    inner: coqui_tts::TTS,
}

#[cfg(feature = "coqui-tts")]
#[async_trait::async_trait]
impl TTSModel for CoquiTTSModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        let audio = self.inner.tts(text, voice_id).await?;
        Ok(TTSResult {
            audio,
            sample_rate: 22050,
            channels: 1,
            format: "wav".to_string(),
            duration_ms: 0,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        let stream = self.inner.tts_stream(text, voice_id).await?;
        Ok(Box::new(stream))
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        vec![]
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        None
    }
}

// ElevenLabs Implementation
#[cfg(feature = "elevenlabs")]
struct ElevenLabsModel {
    client: elevenlabs::ElevenLabsClient,
    voices: Vec<elevenlabs::Voice>,
}

#[cfg(feature = "elevenlabs")]
#[async_trait::async_trait]
impl TTSModel for ElevenLabsModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        let audio = self.client.text_to_speech(voice_id, text).await?;
        Ok(TTSResult {
            audio,
            sample_rate: 22050,
            channels: 1,
            format: "mp3".to_string(),
            duration_ms: 0,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        let stream = self.client.text_to_speech_stream(voice_id, text).await?;
        Ok(Box::new(stream))
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        self.voices.iter().map(|v| VoiceProfile {
            id: v.voice_id.clone(),
            name: v.name.clone(),
            language: "en".to_string(),
            gender: "neutral".to_string(),
            style: "neural".to_string(),
            sample_rate: 22050,
            is_premium: true,
        }).collect()
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        self.voices.iter().find(|v| v.voice_id == voice_id)
            .map(|v| VoiceProfile {
                id: v.voice_id.clone(),
                name: v.name.clone(),
                language: "en".to_string(),
                gender: "neutral".to_string(),
                style: "neural".to_string(),
                sample_rate: 22050,
                is_premium: true,
            })
    }
}

// Coqui XTTS Implementation
#[cfg(feature = "coqui-xtts")]
struct CoquiXTTSModel {
    inner: coqui_xtts::XTTS,
}

#[cfg(feature = "coqui-xtts")]
#[async_trait::async_trait]
impl TTSModel for CoquiXTTSModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        let audio = self.inner.tts(text, voice_id).await?;
        Ok(TTSResult {
            audio,
            sample_rate: 24000,
            channels: 1,
            format: "wav".to_string(),
            duration_ms: 0,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        let stream = self.inner.tts_stream(text, voice_id).await?;
        Ok(Box::new(stream))
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        vec![]
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        None
    }
}

// Piper TTS Implementation
#[cfg(feature = "piper-tts")]
struct PiperTTSModel {
    inner: piper_tts::Piper,
}

#[cfg(feature = "piper-tts")]
#[async_trait::async_trait]
impl TTSModel for PiperTTSModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        let audio = self.inner.synthesize(text, voice_id).await?;
        Ok(TTSResult {
            audio,
            sample_rate: 22050,
            channels: 1,
            format: "wav".to_string(),
            duration_ms: 0,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        let stream = self.inner.synthesize_stream(text, voice_id).await?;
        Ok(Box::new(stream))
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        self.inner.get_voices().into_iter().map(|v| VoiceProfile {
            id: v.id,
            name: v.name,
            language: v.language,
            gender: v.gender,
            style: "neural".to_string(),
            sample_rate: v.sample_rate,
            is_premium: false,
        }).collect()
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        self.inner.get_voice(voice_id).map(|v| VoiceProfile {
            id: v.id,
            name: v.name,
            language: v.language,
            gender: v.gender,
            style: "neural".to_string(),
            sample_rate: v.sample_rate,
            is_premium: false,
        })
    }
}

// OpenAI TTS Implementation
#[cfg(feature = "openai-tts")]
struct OpenAITTSModel {
    client: openai::Client,
    voices: Vec<VoiceProfile>,
}

#[cfg(feature = "openai-tts")]
#[async_trait::async_trait]
impl TTSModel for OpenAITTSModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        let audio = self.client.audio().speech()
            .model("tts-1-hd")
            .voice(voice_id)
            .input(text)
            .response_format("mp3")
            .send()
            .await?;

        Ok(TTSResult {
            audio: audio.bytes().await?,
            sample_rate: 24000,
            channels: 1,
            format: "mp3".to_string(),
            duration_ms: 0,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        let stream = self.client.audio().speech_stream()
            .model("tts-1-hd")
            .voice(voice_id)
            .input(text)
            .response_format("mp3")
            .send()
            .await?;

        Ok(Box::new(stream))
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        self.voices.clone()
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        self.voices.iter().find(|v| v.id == voice_id).cloned()
    }
}

// System TTS (Windows/macOS/Linux)
#[cfg(target_os = "windows")]
struct WindowsTTSModel {
    inner: windows::Media::SpeechSynthesis::SpeechSynthesizer,
    voices: Vec<VoiceProfile>,
}

#[cfg(target_os = "windows")]
#[async_trait::async_trait]
impl TTSModel for WindowsTTSModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        let stream = self.inner.synthesize_text_to_stream_async(text).await?;
        let buffer = stream.read_buffer().await?;
        let audio = buffer.as_slice().to_vec();

        Ok(TTSResult {
            audio,
            sample_rate: 22050,
            channels: 1,
            format: "wav".to_string(),
            duration_ms: 0,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        // Windows TTS streaming not fully implemented
        Err("Streaming not supported for Windows TTS".into())
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        self.voices.clone()
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        self.voices.iter().find(|v| v.id == voice_id).cloned()
    }
}

// Fallback TTS Model
struct FallbackTTSModel;

#[async_trait::async_trait]
impl TTSModel for FallbackTTSModel {
    async fn synthesize(&self, text: &str, voice_id: &str) -> Result<TTSResult, Box<dyn std::error::Error + Send + Sync>> {
        // Generate a simple sine wave as fallback
        let duration = text.len() as u32 * 50;
        let sample_rate = 22050;
        let samples = (duration * sample_rate / 1000) as usize;
        let mut audio = Vec::with_capacity(samples * 2);

        for i in 0..samples {
            let t = i as f32 / sample_rate as f32;
            let freq = 440.0; // A4
            let sample = (2.0 * std::f32::consts::PI * freq * t).sin() * 0.3;
            let sample_i16 = (sample * 32767.0) as i16;
            audio.extend_from_slice(&sample_i16.to_le_bytes());
        }

        Ok(TTSResult {
            audio,
            sample_rate: 22050,
            channels: 1,
            format: "wav".to_string(),
            duration_ms: 1000,
            is_final: true,
        })
    }

    async fn synthesize_streaming(&self, text: &str, voice_id: &str) -> Result<Box<dyn Stream<Item = Result<TTSResult, Box<dyn std::error::Error + Send + Sync>>> + Send>, Box<dyn std::error::Error + Send + Sync>> {
        Err("Streaming not supported in fallback TTS".into())
    }

    fn get_available_voices(&self) -> Vec<VoiceProfile> {
        vec![VoiceProfile {
            id: "fallback".to_string(),
            name: "Fallback".to_string(),
            language: "en".to_string(),
            gender: "neutral".to_string(),
            style: "basic".to_string(),
            sample_rate: 22050,
            is_premium: false,
        }]
    }

    fn get_voice_info(&self, voice_id: &str) -> Option<VoiceProfile> {
        if voice_id == "fallback" {
            Some(VoiceProfile {
                id: "fallback".to_string(),
                name: "Fallback".to_string(),
                language: "en".to_string(),
                gender: "neutral".to_string(),
                style: "basic".to_string(),
                sample_rate: 22050,
                is_premium: false,
            })
        } else {
            None
        }
    }
}

// Audio utilities
mod audio {
    use bytes::Bytes;

    pub fn bytes_to_f32_samples(data: &[u8]) -> Result<Vec<f32>, Box<dyn std::error::Error + Send + Sync>> {
        if data.len() % 2 != 0 {
            return Err("Audio data length must be even".into());
        }

        let samples: Vec<f32> = data
            .chunks_exact(2)
            .map(|chunk| {
                let sample = i16::from_le_bytes([chunk[0], chunk[1]]);
                sample as f32 / 32768.0
            })
            .collect();
        Ok(samples)
    }

    pub fn f32_samples_to_bytes(samples: &[f32]) -> Vec<u8> {
        let mut bytes = Vec::with_capacity(samples.len() * 2);
        for &sample in samples {
            let sample = (sample.clamp(-1.0, 1.0) * 32767.0) as i16;
            bytes.extend_from_slice(&sample.to_le_bytes());
        }
        bytes
    }
}