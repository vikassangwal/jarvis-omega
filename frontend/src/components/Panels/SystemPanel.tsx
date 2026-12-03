import { useState, useEffect, useRef } from 'react'
import { useVegaStore, type SystemMetrics } from '@stores/vegaStore'
import { getRamPressureInfo } from '@utils/api'
import { Cpu, HardDrive, MemoryStick, Wifi, Battery, Zap, TrendingUp, TrendingDown, Minimize, Maximize } from 'lucide-react'

function MetricCard({
  label,
  value,
  unit = '',
  icon: Icon,
  color = 'text-vega-accent',
  trend,
}: {
  label: string
  value: string | number
  unit?: string
  icon: React.ReactNode
  color?: string
  trend?: 'up' | 'down' | 'stable'
}) {
  return (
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
          <span className={color}>{Icon}</span>
          {trend && (
            <span className={`text-xs font-mono ${trend === 'up' ? 'text-vega-green' : trend === 'down' ? 'text-vega-red' : 'text-vega-accent/50'}`}>
              {trend === 'up' ? <TrendingUp className="w-3 h-3" /> : trend === 'down' ? <TrendingDown className="w-3 h-3" /> : null}
            </span>
          )}
        </div>
      </div>
    </div>
  )
}

export function SystemPanel() {
  const { systemMetrics: storeMetrics, updateSystemMetrics } = useVegaStore((state) => ({
    systemMetrics: state.systemMetrics,
    updateSystemMetrics: state.updateSystemMetrics,
  }))
  const systemMetrics = storeMetrics || getEmptyMetrics()
  const [expandedSections, setExpandedSections] = useState<Record<string, boolean>>({
    cpu: true,
    memory: true,
    disk: true,
    network: true,
    gpu: true,
    battery: true,
    processes: false,
  })
  const prevSampleRef = useRef<SystemMetrics | null>(null)
  const [trends, setTrends] = useState<Record<'cpu' | 'memory' | 'disk' | 'gpu', 'up' | 'down' | 'stable'>>({
    cpu: 'stable',
    memory: 'stable',
    disk: 'stable',
    gpu: 'stable',
  })
  const [netRates, setNetRates] = useState<{ down: number; up: number }>({ down: 0, up: 0 })

  useEffect(() => {
    let cancelled = false
    const isTauri = Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__)
    const sysUrl = isTauri ? 'http://127.0.0.1:8080/api/v1/system' : '/api/v1/system'

    fetch(sysUrl)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (cancelled || !data || typeof data !== 'object') return
        const rawTs = data.timestamp
        const ts = typeof rawTs === 'number' ? (rawTs < 1e12 ? rawTs * 1000 : rawTs) : Date.now()
        const cpu = data.cpu_percent ?? 0
        const memory = data.memory_percent ?? 0
        const disk = data.disk_percent ?? 0
        updateSystemMetrics({
          ...data,
          cpu,
          memory,
          disk,
          network: {
            up: data.net_bytes_sent ?? 0,
            down: data.net_bytes_recv ?? 0,
          },
          battery:
            data.battery_percent != null
              ? { level: data.battery_percent, charging: Boolean(data.battery_plugged) }
              : undefined,
          timestamp: ts,
        })
      })
      .catch(() => {})

    return () => {
      cancelled = true
    }
  }, [updateSystemMetrics])

  useEffect(() => {
    if (!storeMetrics) return
    const prev = prevSampleRef.current
    if (prev && storeMetrics.timestamp !== prev.timestamp) {
      setTrends({
        cpu: computeTrend(storeMetrics.cpu_percent ?? storeMetrics.cpu, prev.cpu_percent ?? prev.cpu),
        memory: computeTrend(storeMetrics.memory_percent ?? storeMetrics.memory, prev.memory_percent ?? prev.memory),
        disk: computeTrend(storeMetrics.disk_percent ?? storeMetrics.disk, prev.disk_percent ?? prev.disk),
        gpu: computeTrend(storeMetrics.gpu_percent ?? null, prev.gpu_percent ?? null),
      })

      const dtSec = (storeMetrics.timestamp - prev.timestamp) / 1000
      if (dtSec > 0) {
        const rxDiff = (storeMetrics.net_bytes_recv ?? 0) - (prev.net_bytes_recv ?? 0)
        const txDiff = (storeMetrics.net_bytes_sent ?? 0) - (prev.net_bytes_sent ?? 0)
        setNetRates({
          down: rxDiff >= 0 ? rxDiff / dtSec : 0,
          up: txDiff >= 0 ? txDiff / dtSec : 0,
        })
      }
    }
    prevSampleRef.current = storeMetrics
  }, [storeMetrics])

  const getTrend = (metric: 'cpu' | 'memory' | 'disk' | 'gpu'): 'up' | 'down' | 'stable' => trends[metric]
  const freqParts = formatFreq(systemMetrics.cpu_freq_mhz || 0).split(' ')
  const ramPressure = getRamPressureInfo(systemMetrics.memory_percent)

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-accent/20">
            <Cpu className="w-5 h-5 text-vega-accent" />
          </div>
          <div>
            <h3 className="panel-title">System</h3>
            <p className="text-xs text-vega-accent/60">Real-time monitoring</p>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <span
            className={`px-2 py-0.5 text-[10px] font-mono rounded border ${ramPressure.badgeClass}`}
            title={ramPressure.summary}
          >
            {ramPressure.statusLabel}
          </span>
          <span className="px-2 py-1 text-xs font-mono bg-vega-bg/50 text-vega-accent/60 rounded">
            {storeMetrics ? 'LIVE' : 'STANDBY'}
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
                  value={freqParts[0]}
                  unit={freqParts[1]}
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
              </div>

              {systemMetrics?.cpu_per_core && systemMetrics.cpu_per_core.length > 0 && (
                <div className="space-y-2">
                  <h5 className="text-xs text-vega-accent/60 uppercase tracking-wider mb-2">Per Core Usage</h5>
                  <div className="grid grid-cols-4 gap-2">
                    {systemMetrics.cpu_per_core.map((usage, i) => (
                      <div key={i} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span className="text-vega-accent/60">Core {i}</span>
                          <span className="font-mono text-white">{usage.toFixed(1)}%</span>
                        </div>
                        <div className="h-1.5 bg-vega-border/50 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-gradient-to-r from-vega-accent to-vega-gold transition-all duration-300"
                            style={{ width: `${Math.min(usage, 100)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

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
                <div className={`p-2.5 rounded-lg border text-xs ${ramPressure.badgeClass}`}>
                  <div className="flex items-center justify-between gap-2 font-mono font-semibold">
                    <span>RAM PRESSURE: {ramPressure.statusLabel}</span>
                    <span>{ramPressure.percent.toFixed(1)}%</span>
                  </div>
                  <p className="mt-1 text-[11px] opacity-90">{ramPressure.summary}</p>
                </div>

                <div className="grid grid-cols-2 gap-3">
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

                {Boolean(systemMetrics.swap_percent && systemMetrics.swap_percent > 0) && (
                  <div className="text-xs text-vega-accent/60">
                    Swap: {systemMetrics.swap_percent?.toFixed(1)}%
                  </div>
                )}
              </div>
            )}
          </section>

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
                <div className="grid grid-cols-2 gap-3">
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
            </section>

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
                  <div className="grid grid-cols-2 gap-3">
                    <MetricCard
                      label="Download"
                      value={`${formatBytes(netRates.down)}/s`}
                      icon={<Wifi className="w-4 h-4" />}
                      color="text-vega-green"
                    />
                    <MetricCard
                      label="Upload"
                      value={`${formatBytes(netRates.up)}/s`}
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
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* GPU Section */}
            {systemMetrics.gpu_percent !== undefined && systemMetrics.gpu_percent !== null && (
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
            {systemMetrics.battery_percent !== null && systemMetrics.battery_percent !== undefined && (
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
                        {systemMetrics.top_processes?.slice(0, 10).map((proc) => {
                          const procStatus = proc.status || 'running'
                          return (
                            <tr key={proc.pid} className="border-b border-vega-border/30 hover:bg-vega-panel/30">
                              <td className="px-3 py-2 font-mono text-vega-accent/70">{proc.pid}</td>
                              <td className="px-3 py-2 max-w-[200px] truncate">{proc.name}</td>
                              <td className="px-3 py-2 text-right font-mono">{proc.cpu_percent?.toFixed(1) || 0}%</td>
                              <td className="px-3 py-2 text-right">{proc.memory_percent?.toFixed(1) || 0}%</td>
                              <td className="px-3 py-2">
                                <span className={`px-2 py-0.5 rounded text-xs ${
                                  procStatus === 'running' ? 'bg-vega-green/20 text-vega-green' :
                                  procStatus === 'sleeping' ? 'bg-vega-accent/20 text-vega-accent' :
                                  'bg-vega-amber/20 text-vega-amber'
                                }`}>
                                  {procStatus}
                                </span>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </section>
          </div>
        </div>
  )
}

// Helper functions
function getEmptyMetrics(): SystemMetrics {
  return {
    cpu: 0, memory: 0, disk: 0, network: { up: 0, down: 0 }, timestamp: 0,
    cpu_percent: 0, cpu_per_core: [], cpu_freq_mhz: 0, load_avg: [0, 0, 0],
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
  if (!bytes || bytes <= 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB']
  const i = Math.min(sizes.length - 1, Math.floor(Math.log(bytes) / Math.log(k)))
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

function computeTrend(current: number | null | undefined, previous: number | null | undefined): 'up' | 'down' | 'stable' {
  if (typeof current !== 'number' || typeof previous !== 'number') return 'stable'
  const delta = current - previous
  if (delta > 0.2) return 'up'
  if (delta < -0.2) return 'down'
  return 'stable'
}

export default SystemPanel