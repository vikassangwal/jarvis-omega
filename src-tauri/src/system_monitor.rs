// JARVIS OMEGA - System Monitor
// Real-time system metrics collection

use std::sync::Arc;
use tokio::sync::Mutex;
use std::time::Duration;
use tokio::time::interval;
use sysinfo::{Disks, Networks, System};
use serde::{Serialize, Deserialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SystemMetrics {
    pub cpu_percent: f32,
    pub cpu_per_core: Vec<f32>,
    pub cpu_freq_mhz: f64,
    pub load_avg: [f32; 3],
    pub memory_total: u64,
    pub memory_available: u64,
    pub memory_used: u64,
    pub memory_percent: f32,
    pub swap_percent: f32,
    pub disk_total: u64,
    pub disk_used: u64,
    pub disk_free: u64,
    pub disk_percent: f32,
    pub disk_io_read_mb: f64,
    pub disk_io_write_mb: f64,
    pub net_bytes_sent: u64,
    pub net_bytes_recv: u64,
    pub net_packets_sent: u64,
    pub net_packets_recv: u64,
    pub net_errors: u64,
    pub net_drop: u64,
    pub interfaces: HashMap<String, InterfaceInfo>,
    pub battery_percent: Option<f32>,
    pub battery_plugged: Option<bool>,
    pub battery_time_left: Option<u64>,
    pub process_count: usize,
    pub top_processes: Vec<ProcessInfo>,
    pub gpu_percent: Option<f32>,
    pub gpu_memory_percent: Option<f32>,
    pub gpu_temp_c: Option<f32>,
    pub custom_metrics: HashMap<String, f32>,
    pub timestamp: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct InterfaceInfo {
    pub name: String,
    pub addresses: Vec<IpAddress>,
    pub is_up: bool,
    pub speed: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IpAddress {
    pub family: String,
    pub address: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProcessInfo {
    pub pid: u32,
    pub name: String,
    pub username: String,
    pub cpu_percent: f32,
    pub memory_percent: f32,
    pub memory_bytes: u64,
    pub status: String,
    pub started: u64,
    pub cmdline: Vec<String>,
}

pub struct SystemMonitor {
    system: Arc<Mutex<System>>,
    update_interval: Duration,
    history: Arc<Mutex<Vec<SystemMetrics>>>,
    max_history: usize,
    running: Arc<Mutex<bool>>,
}

impl SystemMonitor {
    pub fn new() -> Self {
        let mut system = System::new_all();
        system.refresh_all();

        Self {
            system: Arc::new(Mutex::new(system)),
            update_interval: Duration::from_secs(2),
            history: Arc::new(Mutex::new(Vec::new())),
            max_history: 300,
            running: Arc::new(Mutex::new(false)),
        }
    }

    pub async fn start(&self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        let mut running = self.running.lock().await;
        if *running {
            return Ok(());
        }
        *running = true;

        let system = self.system.clone();
        let history = self.history.clone();
        let interval_duration = self.update_interval;
        let max_history = self.max_history;
        let running_clone = self.running.clone();

        tokio::spawn(async move {
            let mut ticker = interval(interval_duration);
            while *running_clone.lock().await {
                ticker.tick().await;

                let mut sys = system.lock().await;
                sys.refresh_all();

                let metrics = Self::collect_metrics(&sys).await;

                let mut hist = history.lock().await;
                hist.push(metrics);
                let len = hist.len();
                if len > max_history {
                    hist.drain(0..(len - max_history));
                }
            }
        });

        tracing::info!("System monitor started");
        Ok(())
    }

    pub async fn stop(&self) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        let mut running = self.running.lock().await;
        *running = false;
        Ok(())
    }

    async fn collect_metrics(sys: &System) -> SystemMetrics {
        let cpu_percent = sys.global_cpu_info().cpu_usage();
        let cpu_per_core: Vec<f32> = sys.cpus().iter().map(|c| c.cpu_usage()).collect();
        let cpu_freq = sys.cpus().first().map(|c| c.frequency() as f64).unwrap_or(0.0);

        let memory_total = sys.total_memory();
        let memory_available = sys.available_memory();
        let memory_used = sys.used_memory();
        let memory_percent = if memory_total > 0 {
            (memory_used as f32 / memory_total as f32) * 100.0
        } else {
            0.0
        };

        let swap_total = sys.total_swap();
        let swap_used = sys.used_swap();
        let swap_percent = if swap_total > 0 {
            (swap_used as f32 / swap_total as f32) * 100.0
        } else {
            0.0
        };

        let process_count = sys.processes().len();
        let mut top_processes: Vec<ProcessInfo> = sys.processes()
            .iter()
            .take(10)
            .map(|(pid, proc)| ProcessInfo {
                pid: pid.as_u32(),
                name: proc.name().to_string(),
                username: String::new(),
                cpu_percent: proc.cpu_usage(),
                memory_percent: if memory_total > 0 {
                    (proc.memory() as f32 / memory_total as f32) * 100.0
                } else {
                    0.0
                },
                memory_bytes: proc.memory(),
                status: format!("{:?}", proc.status()),
                started: proc.start_time(),
                cmdline: proc.cmd().to_vec(),
            })
            .collect();
        top_processes.sort_by(|a, b| b.cpu_percent.partial_cmp(&a.cpu_percent).unwrap_or(std::cmp::Ordering::Equal));

        let disks = Disks::new_with_refreshed_list();
        let (mut disk_total, mut disk_free) = (0u64, 0u64);
        for disk in disks.list() {
            disk_total = disk_total.saturating_add(disk.total_space());
            disk_free = disk_free.saturating_add(disk.available_space());
        }
        let disk_used = disk_total.saturating_sub(disk_free);
        let disk_percent = if disk_total > 0 {
            (disk_used as f32 / disk_total as f32) * 100.0
        } else {
            0.0
        };

        let networks = Networks::new_with_refreshed_list();
        let (mut net_bytes_sent, mut net_bytes_recv, mut net_packets_sent, mut net_packets_recv, mut net_errors) =
            (0u64, 0u64, 0u64, 0u64, 0u64);
        for (_name, data) in networks.list() {
            net_bytes_sent = net_bytes_sent.saturating_add(data.total_transmitted());
            net_bytes_recv = net_bytes_recv.saturating_add(data.total_received());
            net_packets_sent = net_packets_sent.saturating_add(data.total_packets_transmitted());
            net_packets_recv = net_packets_recv.saturating_add(data.total_packets_received());
            net_errors = net_errors
                .saturating_add(data.total_errors_on_received())
                .saturating_add(data.total_errors_on_transmitted());
        }

        SystemMetrics {
            cpu_percent,
            cpu_per_core,
            cpu_freq_mhz: cpu_freq,
            load_avg: [0.0, 0.0, 0.0],
            memory_total,
            memory_available,
            memory_used,
            memory_percent,
            swap_percent,
            disk_total,
            disk_used,
            disk_free,
            disk_percent,
            disk_io_read_mb: 0.0,
            disk_io_write_mb: 0.0,
            net_bytes_sent,
            net_bytes_recv,
            net_packets_sent,
            net_packets_recv,
            net_errors,
            net_drop: 0,
            interfaces: HashMap::new(),
            battery_percent: None,
            battery_plugged: None,
            battery_time_left: None,
            process_count,
            top_processes,
            gpu_percent: None,
            gpu_memory_percent: None,
            gpu_temp_c: None,
            custom_metrics: HashMap::new(),
            timestamp: std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_secs(),
        }
    }

    pub async fn get_current(&self) -> SystemMetrics {
        let sys = self.system.lock().await;
        Self::collect_metrics(&sys).await
    }

    pub async fn get_history(&self, limit: usize) -> Vec<SystemMetrics> {
        let history = self.history.lock().await;
        history.iter().rev().take(limit).cloned().collect()
    }
}

impl Default for SystemMonitor {
    fn default() -> Self {
        Self::new()
    }
}
