// JARVIS OMEGA - System Monitor
// Real-time system metrics collection

use std::sync::Arc;
use tokio::sync::Mutex;
use std::time::Duration;
use tokio::time::interval;
use sysinfo::{System, SystemExt, CpuExt, DiskExt, NetworkExt, ProcessExt, ComponentExt};
use serde::{Serialize, Deserialize};
use std::collections::HashMap;
use std::sync::Arc as StdArc;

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
            history: Arc<Mutex::new(Vec::new())>,
            max_history: 300, // 10 minutes at 2s interval
            running: Arc<Mutex::new(false)),
        }
    }

    pub async fn start(&self) -> Result<(), Box<dyn std::error::Error>> {
        let mut running = self.running.lock().await;
        if *running {
            return Ok(());
        }
        *running = true;

        let system = self.system.clone();
        let history = self.history.clone();
        let interval = self.update_interval;
        let max_history = self.max_history;
        let running = self.running.clone();

        tokio::spawn(async move {
            let mut interval = interval(self.update_interval);
            while *running.lock().await {
                interval.tick().await;

                let mut sys = system.lock().await;
                sys.refresh_all();

                let metrics = Self::collect_metrics(&sys).await;

                let mut history = history.lock().await;
                history.push(metrics);
                if history.len() > max_history {
                    history.drain(0..history.len() - max_history);
                }
            }
        });

        tracing::info!("System monitor started");
        Ok(())
    }

    pub async fn stop(&self) -> Result<(), Box<dyn std::error::Error>> {
        let mut running = self.running.lock().await;
        *running = false;
        Ok(())
    }

    async fn collect_metrics(sys: &System) -> SystemMetrics {
        // CPU
        let cpu_percent = sys.global_cpu_usage();
        let cpu_per_core = sys.cpus().iter().map(|c| c.cpu_usage()).collect();
        let cpu_freq = sys.cpus().first().map(|c| c.frequency() as f64).unwrap_or(0.0);
        let load_avg = sys.load_average();

        // Memory
        let memory_total = sys.total_memory();
        let memory_available = sys.available_memory();
        let memory_used = sys.used_memory();
        let memory_percent = (memory_used as f32 / memory_total as f32) * 100.0;
        let swap_total = sys.total_swap();
        let swap_used = sys.used_swap();
        let swap_percent = if swap_total > 0 {
            (swap_used as f32 / swap_total as f32) * 100.0
        } else { 0.0 };

        // Disk
        let mut disk_total = 0;
        let mut disk_used = 0;
        for disk in sys.disks() {
            disk_total += disk.total_space();
            disk_used += disk.total_space() - disk.available_space();
        }
        let disk_free = disk_total - disk_used;
        let disk_percent = if disk_total > 0 {
            (disk_used as f32 / disk_total as f32) * 100.0
        } else { 0.0 };

        // Network
        let networks = sys.networks();
        let net_bytes_sent: u64 = networks.values().map(|n| n.transmitted).sum();
        let net_bytes_recv: u64 = networks.values().map(|n| n.received).sum();
        let net_packets_sent: u64 = networks.values().map(|n| n.packets_sent).sum();
        let net_packets_recv: u64 = networks.values().map(|n| n.packets_received).sum();
        let net_errors: u64 = networks.values().map(|n| n.errors).sum();
        let net_drop: u64 = networks.values().map(|n| n.dropped).sum();

        let mut interfaces = HashMap::new();
        for (name, data) in networks {
            let mut addresses = Vec::new();
            for addr in &data.ip_networks {
                addresses.push(IpAddress {
                    family: format!("{:?}", addr.family()),
                    address: addr.addr.to_string(),
                });
            }
            interfaces.insert(name, InterfaceInfo {
                name,
                addresses,
                is_up: true,
                speed: 0,
                bytes_sent: data.transmitted,
                bytes_recv: data.received,
                packets_sent: data.packets_sent,
                packets_recv: data.packets_received,
            });
        }

        // Battery
        let battery = sys.battery();
        let battery_percent = battery.as_ref().map(|b| b.remaining_capacity() as f32 / b.full_capacity() as f32 * 100.0);
        let battery_plugged = battery.as_ref().map(|b| b.state() == sysinfo::BatteryState::Charging);
        let battery_time_left = battery.as_ref().and_then(|b| b.time_remaining());

        // Processes
        let process_count = sys.processes().len();
        let mut top_processes = Vec::new();
        let mut processes: Vec<_> = sys.processes().values().collect();
        top_processes.sort_by(|a, b| b.cpu_usage().partial_cmp(&a.cpu_usage()).unwrap());
        for proc in top_processes.into_iter().take(10) {
            top_processes.push(ProcessInfo {
                pid: proc.pid().as_u32(),
                name: proc.name().to_string(),
                username: proc.user_id().map(|u| u.to_string()).unwrap_or_default(),
                cpu_percent: proc.cpu_usage(),
                memory_percent: proc.memory() as f32 / sys.total_memory() as f32 * 100.0,
                status: format!("{:?}", proc.status()),
                started: proc.start_time(),
                cmdline: proc.cmd().to_vec(),
            });
        }

        // GPU (placeholder - would need nvidia-smi or similar)
        let gpu_percent = None;
        let gpu_memory_percent = None;
        let gpu_temp_c = None;

        SystemMetrics {
            cpu_percent: sys.global_cpu_usage(),
            cpu_per_core,
            cpu_freq_mhz: cpu_freq,
            load_avg: load_avg,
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
            net_errors: 0,
            net_drop: 0,
            interfaces,
            battery_percent,
            battery_plugged,
            battery_time_left,
            process_count,
            top_processes,
            gpu_percent,
            gpu_memory_percent,
            gpu_temp_c,
            custom_metrics: HashMap::new(),
            timestamp: std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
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

    pub async fn get_stats(&self) -> SystemMonitorStats {
        let history = self.history.lock().await;
        SystemMonitorStats {
            running: *self.running.lock().await,
            history_length: history.len(),
            max_history: self.max_history,
            update_interval_secs: self.update_interval.as_secs(),
        }
    }

    pub async fn health_check(&self) -> SystemMonitorHealth {
        let sys = self.system.lock().await;
        let metrics = Self::collect_metrics(&sys).await;

        SystemMonitorHealth {
            healthy: true,
            cpu_percent: metrics.cpu_percent,
            memory_percent: metrics.memory_percent,
            disk_percent: metrics.disk_percent,
            gpu_temp_c: metrics.gpu_temp_c,
            battery_percent: metrics.battery_percent,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SystemMonitorStats {
    pub running: bool,
    pub history_length: usize,
    pub max_history: usize,
    pub update_interval_secs: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SystemMonitorHealth {
    pub healthy: bool,
    pub cpu_percent: f32,
    pub memory_percent: f32,
    pub disk_percent: f32,
    pub gpu_temp_c: Option<f32>,
    pub battery_percent: Option<f32>,
}

#[cfg(test)]
mod tests {
    #[tokio::test]
    async fn test_system_monitor() {
        let monitor = SystemMonitor::new();
        assert!(monitor.start().await.is_ok());
        let metrics = monitor.get_current().await;
        assert!(metrics.cpu_percent >= 0.0);
        assert!(metrics.memory_percent >= 0.0);
        assert!(monitor.stop().await.is_ok());
    }
}