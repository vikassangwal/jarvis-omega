import { useState, useEffect, useMemo } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'
import { Cpu, HardDrive, MemoryStick, Wifi, Battery, Zap, AlertTriangle, TrendingUp, TrendingDown, Minimize, Maximize } from 'lucide-react'

interface SystemMetrics {
  cpu_percent: number
  cpu_per_core: number[]
  cpu_freq_mhz: number
  load_avg: [number, number, number]
  memory_total: number
  memory_available: number
  memory_used: number
  memory_percent: number
  swap_percent: number
  disk_total: number
  disk_used: number
  disk_free: number
  disk_percent: number
  disk_io_read_mb: number
  disk_io_write_mb: number
  net_bytes_sent: number
  net_bytes_recv: number
  net_packets_sent: number
  net_packets_recv: number
  net_errors: number
  net_drop: number
  interfaces: Record<string, { addresses: Array<{ family: string; address: string }>; is_up: boolean; speed: number }>
  battery_percent: number | null
  battery_plugged: boolean | null
  battery_time_left: number | null
  process_count: number
  top_processes: Array<{ pid: number; name: string; username: string; cpu_percent: number; memory_percent: number; status: string; started: number; cmdline: string[] }>
  gpu_percent: number | null
  gpu_memory_percent: number | null
  gpu_temp_c: number | null
  custom_metrics: Record<string, number>
}

export function SystemPanel() {
  const { systemMetrics } = useVegaStore((state) => ({ systemMetrics: state.systemMetrics }))
  const { settings } = useSettingsStore()
  const [expandedSections, setExpandedSections] = useState<Record<string, boolean>>({
    cpu: true,
    memory: true,
    disk: true,
    network: true,
    gpu: true,
    battery: true,
    processes: false,
  })

  const metrics = useMemo(() => systemMetrics || getEmptyMetrics(), [systemMetrics])

  const formatBytes = (bytes: number) => {
    if (bytes === 0) return '0 B'
    const k = 1024
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  const formatFreq = (mhz: number) => {
    return mhz >= 1000 ? `${(mhz / 1000).toFixed(1)} GHz` : `${Math.round(mhz)} MHz`
  }

  const getUsageColor = (percent: number) => {
    if (percent >= 90) return 'text-vega-red'
    if (percent >= 75) return 'text-vega-amber'
    if (percent >= 50) return 'text-vega-gold'
    return 'text-vega-green'
  }

  const getUsageBg = (percent: number) => {
    if (percent >= 90) return 'bg-vega-red/20'
    if (percent >= 75) return 'bg-vega-amber/20'
    if (percent >= 50) return 'bg-vega-gold/20'
    return 'bg-vega-green/20'
  }

  const MetricCard = ({ label, value, unit = '', icon: Icon, color = 'text-vega-accent', trend }: {
    label: string
    value: string | number
    unit?: string
    icon: React.ReactNode
    color?: string
    trend?: 'up' | 'down' | 'stable'
  }) => (
    <div className="glass-panel p-4 rounded-xl">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <p className="text-xs text-vega-accent/60 uppercase tracking-wider mb-1">{label}</p>
          <div className="flex items-baseline gap-1">
            <span className="text-2xl font-mono font-semibold text-white">{value}</span>
            {unit && <span className="text-xs text-vega-accent/50">{unit}</span>}
          </div>
        </div>
        <div className="flex items-center gap-1">
          <span className={Icon} style={{ color }} />
          {trend && (
            <span className={`text-xs font-mono ${trend === 'up' ? 'text-vega-green' : trend === 'down' ? 'text-vega-red' : 'text-vega-accent/50'}`}>
              {trend === 'up' ? <TrendingUp className="w-3 h-3" /> : trend === 'down' ? <TrendingDown className="w-3 h-3" /> : null}
            </span>
          )}
        </div>
      </div>
    )

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-accent/20">
            <Cpu className="w-5 h-5 text-vega-accent" />
          </div>
          <div>
            <h3 className="panel-title">System</h3>
            <p className="text-xs text-vega-accent/60">Real-time monitoring</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="px-2 py-1 text-xs font-mono bg-vega-bg/50 text-vega-accent/60 rounded px-2 py-0.5">
            {systemMetrics ? 'LIVE' : 'OFFLINE'}
          </span>
        </div>
      </div>

      {/* Metrics Grid */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {/* CPU Section */}
        <section className="space-y-3">
          <div className="flex items-center justify-between mb-3">
            <h4 className="flex items-center gap-2 text-sm font-medium text-vega-accent">
              <Cpu className="w-4 h-4" />
              <span>CPU</span>
              <span className="px-2 py-0.5 rounded-full text-xs bg-vega-accent/20 text-vega-accent">
                {systemMetrics?.cpu_percent?.toFixed(1) || 0}%
              </span>
            </h4>
            <button
              onClick={() => setExpandedSections(s => ({ ...s, cpu: !s.cpu }))}
              className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60"
            >
              {expandedSections.cpu ? <Minimize className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
            </button>
          </div>

          {expandedSections.cpu && (
            <div className="space-y-3 animate-slide-up">
              <div className="grid grid-cols-2 gap-4">
                <MetricCard
                  label="Total Usage"
                  value={systemMetrics?.cpu_percent?.toFixed(1) || 0}
                  unit="%"
                  icon={<Cpu className="w-4 h-4" />}
                  color="text-vega-accent"
                  trend={getTrend('cpu')}
                />
                <MetricCard
                  label="Frequency"
                  value={systemMetrics?.cpu_freq_mhz ? `${(systemMetrics.cpu_freq_mhz / 1000).toFixed(1)}` : '0'}
                  unit="GHz"
                  icon={<Zap className="w-4 h-4" />}
                  color="text-vega-gold"
                />
                <MetricCard
                  label="Cores"
                  value={systemMetrics?.cpu_per_core?.length || 0}
                  unit="cores"
                  icon={<Cpu className="w-4 h-4" />}
                  color="text-vega-green"
                />
                <MetricCard
                  label="Frequency"
                  value={systemMetrics?.cpu_freq_mhz ? formatFreq(systemMetrics.cpu_freq_mhz) : '0'}
                  unit=""
                  icon={<Zap className="w-4 h-4" />}
                  color="text-vega-gold"
                />
              </div>

              {systemMetrics?.cpu_per_core && systemMetrics.cpu_per_core.length > 0 && (
                <div className="space-y-2">
                  <h5 className="text-xs text-vega-accent/60 uppercase tracking-wider mb-2">Per Core Usage</h5>
                  <div className="grid grid-cols-4 gap-2">
                    {systemMetrics.cpu_per_core.map((usage, i) => (
                      <div key={i} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span className="text-vega-accent/60">Core {i}</span>
                          <span className="font-mono text-white">{systemMetrics.cpu_per_core[i].toFixed(1)}%</span>
                        </div>
                        <div className="h-1.5 bg-vega-border/50 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-gradient-to-r from-vega-accent to-vega-gold transition-all duration-300"
                            style={{ width: `${Math.min(systemMetrics.cpu_per_core[i], 100)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Memory Section */}
          <section className="space-y-3">
            <div className="flex items-center justify-between mb-3">
              <h4 className="flex items-center gap-2 text-sm font-medium text-vega-accent">
                <MemoryStick className="w-4 h-4" />
                <span>Memory</span>
                <span className="px-2 py-0.5 rounded-full text-xs bg-vega-green/20 text-vega-green">
                  {systemMetrics?.memory_percent?.toFixed(1) || 0}%
                </span>
              </h4>
              <button
                onClick={() => setExpandedSections(s => ({ ...s, memory: !s.memory }))}
                className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60"
              >
                {expandedSections.memory ? <Minimize className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
              </button>
            </div>

            {expandedSections.memory && (
              <div className="space-y-3 animate-slide-up">
                <div className="grid grid-cols-4 gap-4">
                  <MetricCard
                    label="Total"
                    value={formatBytes(systemMetrics?.memory_total || 0)}
                    icon={<MemoryStick className="w-4 h-4" />}
                    color="text-vega-accent"
                  />
                  <MetricCard
                    label="Used"
                    value={formatBytes(systemMetrics?.memory_used || 0)}
                    icon={<MemoryStick className="w-4 h-4" />}
                    color="text-vega-gold"
                  />
                  <MetricCard
                    label="Available"
                    value={formatBytes(systemMetrics?.memory_available || 0)}
                    icon={<MemoryStick className="w-4 h-4" />}
                    color="text-vega-green"
                  />
                  <MetricCard
                    label="Usage"
                    value={systemMetrics?.memory_percent?.toFixed(1) || 0}
                    unit="%"
                    icon={<MemoryStick className="w-4 h-4" />}
                    color={getUsageColor(systemMetrics?.memory_percent || 0)}
                    trend={getTrend('memory')}
                  />
                </div>

                <div className="h-4 bg-vega-border/50 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-vega-green via-vega-gold to-vega-red transition-all duration-500"
                    style={{ width: `${systemMetrics?.memory_percent || 0}%` }}
                  />
                </div>

                {systemMetrics.swap_percent && systemMetrics.swap_percent > 0 && (
                  <div className="text-xs text-vega-accent/60">
                    Swap: {systemMetrics.swap_percent.toFixed(1)}%
                  </div>
                )}
              </div>
            )}

          {/* Disk Section */}
          <section className="space-y-3">
            <div className="flex items-center justify-between mb-3">
              <h4 className="flex items-center gap-2 text-sm font-medium text-vega-accent">
                <HardDrive className="w-4 h-4" />
                <span>Disk</span>
                <span className="px-2 py-0.5 rounded-full text-xs bg-vega-accent/20 text-vega-accent">
                  {systemMetrics?.disk_percent?.toFixed(1) || 0}%
                </span>
              </h4>
              <button
                onClick={() => setExpandedSections(s => ({ ...s, disk: !s.disk }))}
                className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60"
              >
                {expandedSections.disk ? <Minimize className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
              </button>
            </div>

            {expandedSections.disk && (
              <div className="space-y-3 animate-slide-up">
                <div className="grid grid-cols-4 gap-4">
                  <MetricCard
                    label="Total"
                    value={formatBytes(systemMetrics?.disk_total || 0)}
                    icon={<HardDrive className="w-4 h-4" />}
                    color="text-vega-accent"
                  />
                  <MetricCard
                    label="Used"
                    value={formatBytes(systemMetrics?.disk_used || 0)}
                    icon={<HardDrive className="w-4 h-4" />}
                    color="text-vega-gold"
                  />
                  <MetricCard
                    label="Free"
                    value={formatBytes(systemMetrics?.disk_free || 0)}
                    icon={<HardDrive className="w-4 h-4" />}
                    color="text-vega-green"
                  />
                  <MetricCard
                    label="Usage"
                    value={systemMetrics?.disk_percent?.toFixed(1) || 0}
                    unit="%"
                    icon={<HardDrive className="w-4 h-4" />}
                    color={getUsageColor(systemMetrics?.disk_percent || 0)}
                    trend={getTrend('disk')}
                  />
                </div>

                <div className="h-4 bg-vega-border/50 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-vega-green via-vega-gold to-vega-red transition-all duration-500"
                    style={{ width: `${systemMetrics?.disk_percent || 0}%` }}
                  />
                </div>
              </div>
            )}

            {/* Network Section */}
            <section className="space-y-3">
              <div className="flex items-center justify-between mb-3">
                <h4 className="flex items-center gap-2 text-sm font-medium text-vega-accent">
                  <Wifi className="w-4 h-4" />
                  <span>Network</span>
                  <span className="px-2 py-0.5 rounded-full text-xs bg-vega-accent/20 text-vega-accent">
                    {systemMetrics?.net_bytes_sent && systemMetrics.net_bytes_recv ? 'ACTIVE' : 'IDLE'}
                  </span>
                </h4>
                <button
                  onClick={() => setExpandedSections(s => ({ ...s, network: !s.network }))}
                  className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60"
                >
                  {expandedSections.network ? <Minimize className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
                </button>
              </div>

              {expandedSections.network && (
                <div className="space-y-3 animate-slide-up">
                  <div className="grid grid-cols-4 gap-4">
                    <MetricCard
                      label="Download"
                      value={formatBytes(systemMetrics?.net_bytes_recv || 0)}/s
                      icon={<Wifi className="w-4 h-4" />}
                      color="text-vega-green"
                    />
                    <MetricCard
                      label="Upload"
                      value={formatBytes(systemMetrics?.net_bytes_sent || 0)}/s
                      icon={<Wifi className="w-4 h-4" />}
                      color="text-vega-accent"
                    />
                    <MetricCard
                      label="Packets In"
                      value={systemMetrics?.net_packets_recv?.toLocaleString() || '0'}
                      icon={<Wifi className="w-4 h-4" />}
                      color="text-vega-accent"
                    />
                    <MetricCard
                      label="Packets Out"
                      value={systemMetrics?.net_packets_sent?.toLocaleString() || '0'}
                      icon={<Wifi className="w-4 h-4" />}
                      color="text-vega-accent"
                    />
                  </div>

                  {systemMetrics.interfaces && Object.keys(systemMetrics.interfaces).length > 0 && (
                    <div className="space-y-2">
                      <h5 className="text-xs text-vega-accent/60 uppercase tracking-wider mb-2">Interfaces</h5>
                      <div className="space-y-1 text-xs">
                        {Object.entries(systemMetrics.interfaces).map(([name, iface]) => (
                          <div key={name} className="flex items-center justify-between p-2 bg-vega-bg/50 rounded-lg">
                            <div className="flex items-center gap-2">
                              <span className={`w-2 h-2 rounded-full ${iface.is_up ? 'bg-vega-green' : 'bg-vega-red'}`} />
                              <span className="font-mono text-sm">{name}</span>
                              <span className="text-vega-accent/50">{iface.speed} Mbps</span>
                            </div>
                            <div className="flex items-center gap-2 text-xs text-vega-accent/50">
                              <span>↓ {formatBytes(iface.bytes_recv || 0)}/s</span>
                              <span>↑ {formatBytes(iface.bytes_sent || 0)}/s</span>
                            </div>
                          </div>
                        ))}
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* GPU Section */}
            {systemMetrics.gpu_percent !== undefined && (
              <section className="space-y-3">
                <div className="flex items-center justify-between mb-3">
                  <h4 className="flex items-center gap-2 text-sm font-medium text-vega-accent">
                    <Zap className="w-4 h-4" />
                    <span>GPU</span>
                    <span className="px-2 py-0.5 rounded-full text-xs bg-vega-amber/20 text-vega-amber">
                      {systemMetrics.gpu_percent?.toFixed(1) || 0}%
                    </span>
                  </h4>
                  <button
                    onClick={() => setExpandedSections(s => ({ ...s, gpu: !s.gpu }))}
                    className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60"
                  >
                    {expandedSections.gpu ? <Minimize className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
                  </button>
                </div>

                {expandedSections.gpu && (
                  <div className="space-y-3 animate-slide-up">
                    <div className="grid grid-cols-3 gap-4">
                      <MetricCard
                        label="GPU Usage"
                        value={systemMetrics.gpu_percent?.toFixed(1) || 0}
                        unit="%"
                        icon={<Zap className="w-4 h-4" />}
                        color="text-vega-amber"
                        trend={getTrend('gpu')}
                      />
                      <MetricCard
                        label="GPU Memory"
                        value={systemMetrics.gpu_memory_percent?.toFixed(1) || 0}
                        unit="%"
                        icon={<MemoryStick className="w-4 h-4" />}
                        color="text-vega-amber"
                      />
                      <MetricCard
                        label="Temperature"
                        value={systemMetrics.gpu_temp_c?.toFixed(1) || 0}
                        unit="°C"
                        icon={<Zap className="w-4 h-4" />}
                        color="text-vega-red"
                      />
                    </div>
                  </div>
                )}
              </section>
            )}

            {/* Battery Section */}
            {systemMetrics.battery_percent !== null && (
              <section className="space-y-3">
                <div className="flex items-center justify-between mb-3">
                  <h4 className="flex items-center gap-2 text-sm font-medium text-vega-accent">
                    <Battery className="w-4 h-4" />
                    <span>Battery</span>
                    <span className="px-2 py-0.5 rounded-full text-xs bg-vega-green/20 text-vega-green">
                      {systemMetrics.battery_plugged ? 'CHARGING' : 'BATTERY'}
                    </span>
                  </h4>
                  <button
                    onClick={() => setExpandedSections(s => ({ ...s, battery: !s.battery }))}
                    className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60"
                  >
                    {expandedSections.battery ? <Minimize className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
                  </button>
                </div>

                {expandedSections.battery && (
                  <div className="space-y-3 animate-slide-up">
                    <div className="flex items-center gap-4">
                      <div className="flex-1">
                        <div className="h-4 bg-vega-border/50 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-gradient-to-r from-vega-green via-vega-gold to-vega-red transition-all duration-500"
                            style={{ width: `${systemMetrics.battery_percent || 0}%` }}
                          />
                        </div>
                        <div className="text-right font-mono text-lg text-vega-accent">
                          {systemMetrics.battery_percent?.toFixed(1) || 0}%
                        </div>
                      </div>
                      <div className="text-sm text-vega-accent/60">
                        {systemMetrics.battery_plugged ? (
                          <span className="text-vega-green flex items-center gap-1">
                            <span className="w-3 h-3 rounded-full bg-vega-green" />
                            Charging
                          </span>
                        ) : (
                          <span className="flex items-center gap-1">
                            <span className="w-3 h-3 rounded-full bg-vega-accent" />
                            {systemMetrics.battery_time_left ? `${Math.floor(systemMetrics.battery_time_left / 60)}h ${systemMetrics.battery_time_left % 60}m left` : 'Calculating...'}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </section>
            )}

            {/* Processes Section */}
            <section className="space-y-3">
              <div className="flex items-center justify-between mb-3">
                <h4 className="flex items-center gap-2 text-sm font-medium text-vega-accent">
                  <Cpu className="w-4 h-4" />
                  <span>Top Processes</span>
                  <span className="px-2 py-0.5 rounded-full text-xs bg-vega-accent/20 text-vega-accent">
                    {systemMetrics?.process_count || 0} processes
                  </span>
                </h4>
                <button
                  onClick={() => setExpandedSections(s => ({ ...s, processes: !s.processes }))}
                  className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60"
                >
                  {expandedSections.processes ? <Minimize className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
                </button>
              </div>

              {expandedSections.processes && (
                <div className="animate-slide-up">
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-vega-border/50 text-vega-accent/60 text-xs uppercase tracking-wider">
                          <th className="px-3 py-2 text-left">PID</th>
                          <th className="px-3 py-2 text-left">Name</th>
                          <th className="px-3 py-2 text-right">CPU%</th>
                          <th className="px-3 py-2 text-right">MEM%</th>
                          <th className="px-3 py-2 text-left">Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {systemMetrics.top_processes?.slice(0, 10).map((proc, i) => (
                          <tr key={proc.pid} className="border-b border-vega-border/30 hover:bg-vega-panel/30">
                            <td className="px-3 py-2 font-mono text-vega-accent/70">{proc.pid}</td>
                            <td className="px-3 py-2 max-w-[200px] truncate">{proc.name}</td>
                            <td className="px-3 py-2 text-right font-mono">{proc.cpu_percent?.toFixed(1) || 0}%</td>
                            <td className="px-3 py-2 text-right">{proc.memory_percent?.toFixed(1) || 0}%</td>
                            <td className="px-3 py-2">
                              <span className={`px-2 py-0.5 rounded text-xs ${
                                proc.status === 'running' ? 'bg-vega-green/20 text-vega-green' :
                                proc.status === 'sleeping' ? 'bg-vega-accent/20 text-vega-accent' :
                                'bg-vega-amber/20 text-vega-amber'
                              }`}>
                                {proc.status}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}
            </section>
          </div>
        </div>
      </div>
    </div>
  )
}

// Helper functions
function getEmptyMetrics(): SystemMetrics {
  return {
    cpu_percent: 0, cpu_per_core: [], cpu_freq_mhz: 0, load_avg: [0,0,0],
    memory_total: 0, memory_available: 0, memory_used: 0, memory_percent: 0, swap_percent: 0,
    disk_total: 0, disk_used: 0, disk_free: 0, disk_percent: 0,
    disk_io_read_mb: 0, disk_io_write_mb: 0,
    net_bytes_sent: 0, net_bytes_recv: 0, net_packets_sent: 0, net_packets_recv: 0,
    net_errors: 0, net_drop: 0,
    interfaces: {},
    battery_percent: null, battery_plugged: null, battery_time_left: null,
    process_count: 0, top_processes: [],
    gpu_percent: null, gpu_memory_percent: null, gpu_temp_c: null,
    custom_metrics: {}
  }
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
}

function formatFreq(mhz: number): string {
  return mhz >= 1000 ? `${(mhz / 1000).toFixed(1)} GHz` : `${Math.round(mhz)} MHz`
}

function getUsageColor(percent: number): string {
  if (percent >= 90) return 'text-vega-red'
  if (percent >= 75) return 'text-vega-amber'
  if (percent >= 50) return 'text-vega-gold'
  return 'text-vega-green'
}

function getTrend(metric: string): 'up' | 'down' | 'stable' {
  // Would compare with previous values
  return 'stable'
}

function getTrend(metric: string): 'up' | 'down' | 'stable' {
  return 'stable'
}

__all__ = [
  "SystemPanel",
]