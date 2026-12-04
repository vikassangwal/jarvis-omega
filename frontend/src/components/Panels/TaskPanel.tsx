import { useState, useMemo, useEffect, useCallback } from 'react'
import { useVegaStore, type Task } from '@stores/vegaStore'
import { Plus, CheckSquare, Square, Trash2, Edit, Calendar, Search, Kanban, List, AlertTriangle, Loader2, X, Play } from 'lucide-react'

const getApiBase = () =>
  typeof window !== 'undefined' &&
  Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__)
    ? 'http://127.0.0.1:8080'
    : ''

const formatDate = (timestamp: number | string) => new Date(timestamp).toLocaleDateString()

const VALID_STATUSES = new Set<Task['status']>(['pending', 'in_progress', 'completed', 'failed', 'blocked'])
const VALID_PRIORITIES = new Set<Task['priority']>(['low', 'medium', 'high', 'urgent'])

function normalizeTask(raw: any): Task {
  let status: Task['status'] = 'pending'
  if (raw?.status === 'todo') status = 'pending'
  else if (raw?.status === 'done') status = 'completed'
  else if (VALID_STATUSES.has(raw?.status)) status = raw.status

  const priority: Task['priority'] = VALID_PRIORITIES.has(raw?.priority) ? raw.priority : 'medium'

  return {
    id: String(raw?.id || crypto.randomUUID()),
    title: String(raw?.title || 'Untitled Task'),
    description: typeof raw?.description === 'string' ? raw.description : '',
    status,
    priority,
    agent: raw?.agent,
    assignee: raw?.assignee,
    dueDate: raw?.dueDate ?? undefined,
    tags: Array.isArray(raw?.tags) ? raw.tags : [],
    createdAt: typeof raw?.createdAt === 'number' ? raw.createdAt : Date.now(),
    updatedAt: typeof raw?.updatedAt === 'number' ? raw.updatedAt : Date.now(),
    progress: typeof raw?.progress === 'number' ? raw.progress : undefined,
    agentResult: typeof raw?.agentResult === 'string' ? raw.agentResult : null,
  }
}

const STATUS_CONFIG: Record<Task['status'], { label: string; color: string; bg: string; icon: any }> = {
  pending: { label: 'Backlog', color: 'text-vega-accent/60', bg: 'bg-vega-accent/10', icon: Square },
  in_progress: { label: 'In Progress', color: 'text-vega-gold', bg: 'bg-vega-gold/10', icon: Loader2 },
  completed: { label: 'Done', color: 'text-vega-green', bg: 'bg-vega-green/10', icon: CheckSquare },
  blocked: { label: 'Blocked', color: 'text-vega-red', bg: 'bg-vega-red/10', icon: AlertTriangle },
  failed: { label: 'Failed', color: 'text-vega-red', bg: 'bg-vega-red/10', icon: AlertTriangle },
}

const PRIORITY_CONFIG = {
  low: { label: 'Low', color: 'text-vega-accent/60', bg: 'bg-vega-accent/10' },
  medium: { label: 'Medium', color: 'text-vega-gold', bg: 'bg-vega-gold/10' },
  high: { label: 'High', color: 'text-vega-orange', bg: 'bg-vega-orange/10' },
  urgent: { label: 'Urgent', color: 'text-vega-red', bg: 'bg-vega-red/10' },
}

export function TaskPanel() {
  const { tasks, setTasks, addTask, updateTask, removeTask } = useVegaStore(
    (state) => ({
      tasks: state.tasks,
      setTasks: state.setTasks,
      addTask: state.addTask,
      updateTask: state.updateTask,
      removeTask: state.removeTask,
    })
  )
  const [viewMode, setViewMode] = useState<'kanban' | 'list'>('kanban')
  const [filterStatus, setFilterStatus] = useState<string | null>(null)
  const [filterPriority, setFilterPriority] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [editingTask, setEditingTask] = useState<Task | null>(null)
  const [runningIds, setRunningIds] = useState<Set<string>>(new Set())
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetch(`${getApiBase()}/api/v1/tasks`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (cancelled || !data || !Array.isArray(data.tasks)) return
        setTasks(data.tasks.map(normalizeTask))
      })
      .catch(() => {})

    return () => {
      cancelled = true
    }
  }, [setTasks])

  const filteredTasks = useMemo(() => {
    return tasks.filter(task => {
      if (filterStatus && task.status !== filterStatus) return false
      if (filterPriority && task.priority !== filterPriority) return false
      if (searchQuery && !task.title.toLowerCase().includes(searchQuery.toLowerCase())) return false
      return true
    }).sort((a, b) => {
      const priorityOrder = { urgent: 4, high: 3, medium: 2, low: 1 }
      if (priorityOrder[b.priority] !== priorityOrder[a.priority]) {
        return priorityOrder[b.priority] - priorityOrder[a.priority]
      }
      if (a.dueDate && b.dueDate) return new Date(a.dueDate).getTime() - new Date(b.dueDate).getTime()
      return b.createdAt - a.createdAt
    })
  }, [tasks, filterStatus, filterPriority, searchQuery])

  const groupedTasks = useMemo(() => {
    const groups: Record<string, Task[]> = {
      pending: [],
      in_progress: [],
      completed: [],
      blocked: [],
    }
    filteredTasks.forEach(task => {
      const bucket = groups[task.status] || groups.blocked
      bucket.push(task)
    })
    return groups
  }, [filteredTasks])

  const handleSaveTask = useCallback(async (updates: Partial<Task>) => {
    if (!editingTask) return
    setErrorMsg(null)
    const apiBase = getApiBase()

    try {
      if (editingTask.id) {
        const resp = await fetch(`${apiBase}/api/v1/tasks/${encodeURIComponent(editingTask.id)}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(updates),
        })
        const data = await resp.json().catch(() => null)
        if (!resp.ok) {
          throw new Error(data?.error || `Failed to update task (HTTP ${resp.status})`)
        }
        updateTask(editingTask.id, data?.task ? normalizeTask(data.task) : { ...updates, updatedAt: Date.now() })
      } else {
        const payload = {
          title: updates.title?.trim() || 'Untitled Task',
          description: updates.description || '',
          status: updates.status || 'pending',
          priority: updates.priority || 'medium',
          dueDate: updates.dueDate,
          tags: updates.tags || [],
        }
        const resp = await fetch(`${apiBase}/api/v1/tasks`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        })
        const data = await resp.json().catch(() => null)
        if (!resp.ok) {
          throw new Error(data?.error || `Failed to create task (HTTP ${resp.status})`)
        }
        const now = Date.now()
        addTask(
          data?.task
            ? normalizeTask(data.task)
            : normalizeTask({ ...payload, id: crypto.randomUUID(), createdAt: now, updatedAt: now })
        )
      }
      setEditingTask(null)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save task.')
    }
  }, [editingTask, addTask, updateTask])

  const handleStatusChange = useCallback(async (taskId: string, newStatus: Task['status']) => {
    const target = useVegaStore.getState().tasks.find((t) => t.id === taskId)
    if (!target || target.status === newStatus) return

    setErrorMsg(null)
    const prevStatus = target.status
    updateTask(taskId, { status: newStatus, updatedAt: Date.now() })

    try {
      const resp = await fetch(`${getApiBase()}/api/v1/tasks/${encodeURIComponent(taskId)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: newStatus }),
      })
      const data = await resp.json().catch(() => null)
      if (!resp.ok) {
        throw new Error(data?.error || `Failed to update status (HTTP ${resp.status})`)
      }
      if (data?.task) {
        updateTask(taskId, normalizeTask(data.task))
      }
    } catch (err) {
      updateTask(taskId, { status: prevStatus, updatedAt: Date.now() })
      setErrorMsg(err instanceof Error ? err.message : 'Failed to update task status.')
    }
  }, [updateTask])

  const handleDelete = useCallback(async (taskId: string) => {
    if (!confirm('Delete this task?')) return
    setErrorMsg(null)
    try {
      const resp = await fetch(`${getApiBase()}/api/v1/tasks/${encodeURIComponent(taskId)}`, {
        method: 'DELETE',
      })
      if (!resp.ok && resp.status !== 404) {
        const data = await resp.json().catch(() => null)
        throw new Error(data?.error || `Failed to delete task (HTTP ${resp.status})`)
      }
      removeTask(taskId)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to delete task.')
    }
  }, [removeTask])

  const handleExecute = useCallback(async (task: Task) => {
    if (runningIds.has(task.id)) return
    setErrorMsg(null)
    setRunningIds((prev) => new Set(prev).add(task.id))
    updateTask(task.id, { status: 'in_progress' })

    try {
      const resp = await fetch(`${getApiBase()}/api/v1/tasks/${encodeURIComponent(task.id)}/run`, {
        method: 'POST',
      })
      const data = await resp.json().catch(() => null)
      if (data?.task) {
        updateTask(task.id, normalizeTask(data.task))
      }
      if (!resp.ok) {
        throw new Error(data?.error || `Task execution failed (HTTP ${resp.status})`)
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to execute task.')
    } finally {
      setRunningIds((prev) => {
        const next = new Set(prev)
        next.delete(task.id)
        return next
      })
    }
  }, [runningIds, updateTask])

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header flex-col items-stretch gap-2">
        <div className="flex items-center justify-between gap-2 min-w-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="p-2 rounded-lg bg-vega-gold/20 shrink-0">
              <Kanban className="w-4 h-4 text-vega-gold" />
            </div>
            <div className="min-w-0">
              <h3 className="panel-title">Tasks</h3>
              <p className="text-xs text-vega-accent/60">{tasks.length} tasks</p>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <select
            value={filterStatus || 'all'}
            onChange={(e) => setFilterStatus(e.target.value === 'all' ? null : e.target.value)}
            className="input-primary text-xs py-1 px-2 min-w-0 flex-1"
          >
            <option value="all">All Status</option>
            <option value="pending">Backlog</option>
            <option value="in_progress">In Progress</option>
            <option value="completed">Completed</option>
            <option value="blocked">Blocked</option>
          </select>
          <select
            value={filterPriority || 'all'}
            onChange={(e) => setFilterPriority(e.target.value === 'all' ? null : e.target.value)}
            className="input-primary text-xs py-1 px-2 min-w-0 flex-1"
          >
            <option value="all">All Priority</option>
            <option value="urgent">Urgent</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <div className="relative flex-1 min-w-[120px] w-full">
            <Search className="absolute left-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-vega-accent/40" />
            <input
              type="text"
              placeholder="Search tasks..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-7 pr-2 py-1 text-xs bg-vega-bg/80 backdrop-blur-sm border border-vega-border/50 rounded-lg text-white placeholder-vega-accent/30 focus:outline-none focus:ring-2 focus:ring-vega-accent/50 w-full"
            />
          </div>
        </div>
      </div>

      {/* Toolbar */}
      <div className="flex items-center gap-2 px-4 py-2 border-b border-vega-border/50">
        <div className="flex items-center gap-2">
          <button
            onClick={() => setViewMode('kanban')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              viewMode === 'kanban'
                ? 'bg-vega-accent/20 text-vega-accent'
                : 'text-vega-accent/60 hover:bg-vega-panel/50'
            }`}
          >
            <Kanban className="w-4 h-4 mr-1" /> Board
          </button>
          <button
            onClick={() => setViewMode('list')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              viewMode === 'list'
                ? 'bg-vega-accent/20 text-vega-accent'
                : 'text-vega-accent/60 hover:bg-vega-panel/50'
            }`}
          >
            <List className="w-4 h-4 mr-1" /> List
          </button>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setEditingTask({
              id: '',
              title: '',
              status: 'pending',
              priority: 'medium',
              createdAt: Date.now(),
              updatedAt: Date.now(),
              tags: [],
            })}
            className="btn-primary px-3 py-1.5 text-xs"
          >
            <Plus className="w-4 h-4 mr-1" /> New Task
          </button>
        </div>
      </div>

      {/* Error Banner */}
      {errorMsg && (
        <div role="alert" className="mx-4 mt-2 px-3 py-2 rounded-lg bg-vega-red/15 border border-vega-red/40 text-vega-red text-xs flex items-center justify-between gap-2">
          <span className="truncate">{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="p-0.5 hover:bg-vega-red/20 rounded">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Content */}
      <div className="flex-1 overflow-hidden flex flex-col">
        {viewMode === 'kanban' ? (
          <KanbanBoard
            groupedTasks={groupedTasks}
            runningIds={runningIds}
            onEdit={setEditingTask}
            onDelete={handleDelete}
            onExecute={handleExecute}
            onStatusChange={handleStatusChange}
          />
        ) : (
          <TaskList
            tasks={filteredTasks}
            runningIds={runningIds}
            onEdit={setEditingTask}
            onDelete={handleDelete}
            onExecute={handleExecute}
          />
        )}
      </div>

      {/* Task Modal */}
      {editingTask && (
        <TaskModal
          task={editingTask}
          onClose={() => setEditingTask(null)}
          onSave={handleSaveTask}
        />
      )}
    </div>
  )
}

// =============================================================================
// KANBAN BOARD
// =============================================================================

function KanbanBoard({
  groupedTasks,
  runningIds,
  onEdit,
  onDelete,
  onExecute,
  onStatusChange,
}: {
  groupedTasks: Record<string, Task[]>
  runningIds: Set<string>
  onEdit: (task: Task) => void
  onDelete: (id: string) => void
  onExecute: (task: Task) => void
  onStatusChange: (taskId: string, status: Task['status']) => void
}) {
  const [dragOverStatus, setDragOverStatus] = useState<Task['status'] | null>(null)
  const statuses: Array<{ key: Task['status']; label: string }> = [
    { key: 'pending', label: 'Backlog' },
    { key: 'in_progress', label: 'In Progress' },
    { key: 'completed', label: 'Done' },
    { key: 'blocked', label: 'Blocked' },
  ]

  return (
    <div className="flex-1 overflow-x-auto pb-4 px-4">
      <div className="flex gap-4 min-w-max h-full">
        {statuses.map(({ key, label }) => {
          const tasks = groupedTasks[key] || []
          const config = STATUS_CONFIG[key]
          const isOver = dragOverStatus === key
          return (
            <div
              key={key}
              onDragOver={(e) => {
                e.preventDefault()
                e.dataTransfer.dropEffect = 'move'
                if (dragOverStatus !== key) setDragOverStatus(key)
              }}
              onDragLeave={() => {
                if (dragOverStatus === key) setDragOverStatus(null)
              }}
              onDrop={(e) => {
                e.preventDefault()
                setDragOverStatus(null)
                const taskId = e.dataTransfer.getData('text/plain')
                if (taskId) {
                  onStatusChange(taskId, key)
                }
              }}
              className={`flex-1 min-w-[280px] max-w-[320px] flex flex-col rounded-xl transition-colors ${
                isOver ? 'ring-2 ring-vega-accent/60 bg-vega-accent/5' : ''
              }`}
            >
              <div className="flex items-center justify-between px-3 py-2 rounded-t-lg bg-vega-panel/50 border-b border-vega-border/50">
                <div className="flex items-center gap-2">
                  <config.icon className={`w-4 h-4 ${config.color}`} />
                  <span className="font-medium text-sm">{label}</span>
                  <span className="px-2 py-0.5 rounded-full text-xs bg-vega-bg/50 text-vega-accent/80">
                    {tasks.length}
                  </span>
                </div>
              </div>
              <div className="flex-1 overflow-y-auto space-y-2 p-3 min-h-[400px]">
                {tasks.length === 0 ? (
                  <div className="text-center py-8 text-vega-accent/30 text-xs border border-dashed border-vega-border/30 rounded-xl">
                    Drop tasks here
                  </div>
                ) : (
                  tasks.map((task) => (
                    <TaskCard
                      key={task.id}
                      task={task}
                      isRunning={runningIds.has(task.id)}
                      onClick={() => onEdit(task)}
                      onEdit={onEdit}
                      onDelete={onDelete}
                      onExecute={onExecute}
                    />
                  ))
                )}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

// =============================================================================
// TASK CARD
// =============================================================================

function TaskCard({
  task,
  isRunning,
  onClick,
  onEdit,
  onDelete,
  onExecute,
}: {
  task: Task
  isRunning?: boolean
  onClick: () => void
  onEdit: (task: Task) => void
  onDelete?: (id: string) => void
  onExecute?: (task: Task) => void
}) {
  const priorityConfig = PRIORITY_CONFIG[task.priority]

  return (
    <div
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData('text/plain', task.id)
        e.dataTransfer.effectAllowed = 'move'
      }}
      onClick={onClick}
      className="group relative bg-vega-panel/50 backdrop-blur-sm border border-vega-border/50 rounded-xl p-3 transition-all duration-200 hover:border-vega-accent/50 hover:shadow-lg hover:shadow-vega-accent/10 cursor-pointer animate-slide-up"
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-2 mb-2">
        <span className={`px-2 py-0.5 rounded text-xs font-medium ${priorityConfig.bg} ${priorityConfig.color}`}>
          {priorityConfig.label}
        </span>
        {task.dueDate && (
          <span className="text-xs text-vega-accent/60 flex items-center gap-1 mr-12">
            <Calendar className="w-3 h-3" />
            {formatDate(task.dueDate)}
          </span>
        )}
      </div>
      <h4 className="font-medium text-white truncate">{task.title}</h4>
      {task.description && (
        <p className="text-sm text-vega-accent/50 line-clamp-2 mt-1">{task.description}</p>
      )}
      {task.agentResult && (
        <div className="mt-2 p-2 rounded-lg bg-vega-bg/60 border border-vega-border/40 text-xs text-vega-accent/80 line-clamp-3 whitespace-pre-wrap">
          {task.agentResult}
        </div>
      )}
      <div className="flex items-center justify-between gap-2 mt-3 pt-2 border-t border-vega-border/50">
        <div className="flex items-center gap-1.5 flex-wrap min-w-0">
          {(task.tags || []).slice(0, 3).map((tag) => (
            <span key={tag} className="px-2 py-0.5 text-xs bg-vega-accent/10 text-vega-accent/70 rounded-full">
              {tag}
            </span>
          ))}
          {(task.tags || []).length > 3 && (
            <span className="text-xs text-vega-accent/40">+{(task.tags || []).length - 3}</span>
          )}
        </div>
        {onExecute && (
          <button
            type="button"
            disabled={isRunning}
            onClick={(e) => {
              e.stopPropagation()
              onExecute(task)
            }}
            className="flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium bg-vega-accent/15 text-vega-accent hover:bg-vega-accent/25 transition-colors disabled:opacity-50 flex-shrink-0"
            title="Execute task with JARVIS"
          >
            {isRunning ? <Loader2 className="w-3 h-3 animate-spin" /> : <Play className="w-3 h-3" />}
            <span>{isRunning ? 'Running' : 'Execute'}</span>
          </button>
        )}
      </div>
      <div className="absolute top-2 right-2 opacity-0 group-hover:opacity-100 transition-opacity flex gap-1">
        <button
          type="button"
          onClick={(e) => { e.stopPropagation(); onEdit(task) }}
          className="p-1 rounded hover:bg-vega-accent/20 text-vega-accent/60"
          title="Edit task"
        >
          <Edit className="w-3 h-3" />
        </button>
        {onDelete && (
          <button
            type="button"
            onClick={(e) => { e.stopPropagation(); onDelete(task.id) }}
            className="p-1 rounded hover:bg-vega-red/20 text-vega-red/60"
            title="Delete task"
          >
            <Trash2 className="w-3 h-3" />
          </button>
        )}
      </div>
    </div>
  )
}

// =============================================================================
// TASK LIST VIEW
// =============================================================================

function TaskList({
  tasks,
  runningIds,
  onEdit,
  onDelete,
  onExecute,
}: {
  tasks: Task[]
  runningIds: Set<string>
  onEdit: (task: Task) => void
  onDelete: (id: string) => void
  onExecute: (task: Task) => void
}) {
  return (
    <div className="flex-1 overflow-y-auto p-4 space-y-2">
      {tasks.map((task) => (
        <TaskCard
          key={task.id}
          task={task}
          isRunning={runningIds.has(task.id)}
          onClick={() => onEdit(task)}
          onEdit={onEdit}
          onDelete={onDelete}
          onExecute={onExecute}
        />
      ))}
    </div>
  )
}

// =============================================================================
// TASK MODAL
// =============================================================================

function TaskModal({
  task,
  onClose,
  onSave,
}: {
  task: Task
  onClose: () => void
  onSave: (updates: Partial<Task>) => Promise<void> | void
}) {
  const isNew = !task.id
  const [saving, setSaving] = useState(false)
  const [formData, setFormData] = useState({
    title: task.title,
    description: task.description ?? '',
    status: task.status,
    priority: task.priority,
    dueDate: task.dueDate ? new Date(task.dueDate).toISOString().split('T')[0] : '',
    tags: (task.tags || []).join(', '),
  })

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
      <div className="bg-vega-panel rounded-2xl p-6 w-full max-w-2xl max-h-[90vh] overflow-y-auto animate-slide-up">
        <div className="flex items-center justify-between mb-6">
          <h3 className="text-lg font-semibold">{isNew ? 'New Task' : 'Edit Task'}</h3>
          <button type="button" onClick={onClose} className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="space-y-4">
          <div>
            <label className="block text-xs text-vega-accent/60 mb-1">Title</label>
            <input
              type="text"
              value={formData.title}
              onChange={(e) => setFormData({ ...formData, title: e.target.value })}
              className="w-full input-primary"
              placeholder="Enter task title..."
            />
          </div>
          <div>
            <label className="block text-xs text-vega-accent/60 mb-1">Description</label>
            <textarea
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              className="w-full input-primary min-h-[100px] resize-none"
              rows={4}
            />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-vega-accent/60 mb-1">Status</label>
              <select
                value={formData.status}
                onChange={(e) => setFormData({ ...formData, status: e.target.value as Task['status'] })}
                className="w-full input-primary"
              >
                {Object.entries(STATUS_CONFIG).map(([key, config]) => (
                  <option key={key} value={key}>{config.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-vega-accent/60 mb-1">Priority</label>
              <select
                value={formData.priority}
                onChange={(e) => setFormData({ ...formData, priority: e.target.value as Task['priority'] })}
                className="w-full input-primary"
              >
                {Object.entries(PRIORITY_CONFIG).map(([key, config]) => (
                  <option key={key} value={key}>{config.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-vega-accent/60 mb-1">Due Date</label>
              <input
                type="date"
                value={formData.dueDate}
                onChange={(e) => setFormData({ ...formData, dueDate: e.target.value })}
                className="w-full input-primary"
              />
            </div>
            <div>
              <label className="block text-xs text-vega-accent/60 mb-1">Tags (comma separated)</label>
              <input
                type="text"
                value={formData.tags}
                onChange={(e) => setFormData({ ...formData, tags: e.target.value })}
                className="w-full input-primary"
                placeholder="tag1, tag2, tag3"
              />
            </div>
          </div>

          {task.agentResult && (
            <div>
              <label className="block text-xs text-vega-accent/60 mb-1">Agent Result</label>
              <div className="p-3 rounded-lg bg-vega-bg/60 border border-vega-border/40 text-xs text-vega-accent/90 whitespace-pre-wrap max-h-40 overflow-y-auto">
                {task.agentResult}
              </div>
            </div>
          )}

          <div className="flex gap-3 pt-4 border-t border-vega-border/50">
            <button type="button" onClick={onClose} className="btn-secondary flex-1">Cancel</button>
            <button
              type="button"
              disabled={saving || !formData.title.trim()}
              onClick={async () => {
                setSaving(true)
                try {
                  await onSave({
                    title: formData.title,
                    description: formData.description,
                    status: formData.status,
                    priority: formData.priority,
                    dueDate: formData.dueDate ? new Date(formData.dueDate).getTime() : undefined,
                    tags: formData.tags.split(',').map((t) => t.trim()).filter(Boolean),
                  })
                } finally {
                  setSaving(false)
                }
              }}
              className="btn-primary flex-1 disabled:opacity-50"
            >
              {saving ? 'Saving...' : isNew ? 'Create Task' : 'Save Changes'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export default TaskPanel