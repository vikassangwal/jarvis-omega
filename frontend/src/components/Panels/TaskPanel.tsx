import { useState, useMemo } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { Plus, CheckSquare, Square, ChevronDown, MoreVertical, Trash2, Edit, Flag, Calendar, Clock, Filter, Search, Kanban, List } from 'lucide-react'

interface Task {
  id: string
  title: string
  description?: string
  status: 'pending' | 'in_progress' | 'completed' | 'blocked'
  priority: 'low' | 'medium' | 'high' | 'urgent'
  goalId?: string
  projectId?: string
  dueDate?: number
  createdAt: number
  updatedAt: number
  tags: string[]
  estimatedDuration: number
  actualDuration: number
}

const STATUS_CONFIG = {
  pending: { label: 'Backlog', color: 'text-vega-accent/60', bg: 'bg-vega-accent/10', icon: Square },
  in_progress: { label: 'In Progress', color: 'text-vega-gold', bg: 'bg-vega-gold/10', icon: 'Loader2' },
  completed: { label: 'Done', color: 'text-vega-green', bg: 'bg-vega-green/10', icon: CheckSquare },
  blocked: { label: 'Blocked', color: 'text-vega-red', bg: 'bg-vega-red/10', icon: AlertTriangle },
}

const PRIORITY_CONFIG = {
  low: { label: 'Low', color: 'text-vega-accent/60', bg: 'bg-vega-accent/10' },
  medium: { label: 'Medium', color: 'text-vega-gold', bg: 'bg-vega-gold/10' },
  high: { label: 'High', color: 'text-vega-orange', bg: 'bg-vega-orange/10' },
  urgent: { label: 'Urgent', color: 'text-vega-red', bg: 'bg-vega-red/10' },
}

export function TaskPanel() {
  const { tasks, addTask, updateTask, completeTask, deleteTask } = useVegaStore(
    (state) => ({ tasks: state.tasks, addTask: state.addTask, updateTask: state.updateTask, completeTask: state.completeTask, deleteTask: state.deleteTask })
  )
  const [viewMode, setViewMode] = useState<'kanban' | 'list'>('kanban')
  const [filterStatus, setFilterStatus] = useState<string | null>(null)
  const [filterPriority, setFilterPriority] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [editingTask, setEditingTask] = useState<Task | null>(null)
  const [newTaskTitle, setNewTaskTitle] = useState('')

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
      if (a.dueDate && b.dueDate) return a.dueDate - b.dueDate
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
      groups[task.status].push(task)
    })
    return groups
  }, [filteredTasks])

  const handleCreateTask = () => {
    if (!newTaskTitle.trim()) return
    // Would dispatch to store: addTask({ title: newTaskTitle, ... })
    setNewTaskTitle('')
  }

  const handleTaskClick = (task: Task) => {
    setEditingTask(task)
  }

  const handleStatusChange = (taskId: string, newStatus: Task['status']) => {
    // updateTask(taskId, { status: newStatus })
  }

  const handlePriorityChange = (taskId: string, priority: Task['priority']) => {
    // updateTask(taskId, { priority })
  }

  const handleDelete = (taskId: string) => {
    if (confirm('Delete this task?')) {
      // deleteTask(taskId)
    }
  }

  const formatDate = (timestamp: number) => {
    return new Date(timestamp).toLocaleDateString()
  }

  const formatTimeAgo = (timestamp: number) => {
    const diff = Date.now() - timestamp
    const days = Math.floor(timestamp / 86400000)
    if (days > 0) return `${days}d ago`
    const hours = Math.floor(timestamp / 3600000)
    if (hours > 0) return `${hours}h ago`
    const mins = Math.floor(timestamp / 60000)
    return `${mins}m ago`
  }

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-gold/20">
            <Kanban className="w-5 h-5 text-vega-gold" />
          </div>
          <div>
            <h3 className="panel-title">Tasks</h3>
            <p className="text-xs text-vega-accent/60">{tasks.length} tasks</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={filterStatus || 'all'}
            onChange={(e) => setFilterStatus(e.target.value === 'all' ? null : e.target.value)}
            className="input-primary text-xs py-1 px-2"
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
            className="input-primary text-xs py-1 px-2"
          >
            <option value="all">All Priority</option>
            <option value="urgent">Urgent</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <div className="relative">
            <Search className="absolute left-2 top-1/2 -translate-y-1/2 w-4 h-4 text-vega-accent/40" />
            <input
              type="text"
              placeholder="Search tasks..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-8 pr-8 py-1.5 text-xs bg-vega-bg/80 backdrop-blur-sm border border-vega-border/50 rounded-lg text-white placeholder-vega-accent/30 focus:outline-none focus:ring-2 focus:ring-vega-accent/50 w-48"
            />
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
            onClick={() => setEditingTask({ id: '', title: '', status: 'pending', priority: 'medium' })}
            className="btn-primary px-3 py-1.5 text-xs"
          >
            <Plus className="w-4 h-4 mr-1" /> New Task
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-hidden">
        {viewMode === 'kanban' ? (
          <KanbanBoard />
        ) : (
          <TaskList />
        )}
      </div>

      {/* New Task Modal */}
      {editingTask && (
        <TaskModal
          task={editingTask}
          onClose={() => setEditingTask(null)}
          onSave={(updates) => {
            // updateTask(editingTask.id, updates)
            setEditingTask(null)
          }}
        />
      )}

      {newTaskTitle && (
        <div className="fixed bottom-4 right-4 z-50 animate-slide-up">
          <div className="glass-panel p-4 w-80 max-w-md">
            <h4 className="font-medium mb-2">New Task</h4>
            <input
              type="text"
              value={newTaskTitle}
              onChange={(e) => setNewTaskTitle(e.target.value)}
              placeholder="Task title..."
              className="w-full input-primary mb-3"
              autoFocus
            />
            <div className="flex gap-2 justify-end">
              <button onClick={() => setNewTaskTitle('')} className="btn-secondary text-sm px-3 py-1">Cancel</button>
              <button onClick={handleCreateTask} className="btn-primary text-sm px-3 py-1">Create</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// =============================================================================
// KANBAN BOARD
// =============================================================================

function KanbanBoard() {
  const statuses: Array<{ key: Task['status']; label: string; icon: any }> = [
    { key: 'pending', label: 'Backlog', icon: Square },
    { key: 'in_progress', label: 'In Progress', icon: Loader2 },
    { key: 'completed', label: 'Done', icon: CheckSquare },
    { key: 'blocked', label: 'Blocked', icon: AlertTriangle },
  ]

  return (
    <div className="flex-1 overflow-x-auto pb-4 px-4">
      <div className="flex gap-4 min-w-max h-full">
        {statuses.map(({ key, label, icon: Icon }) => {
          const tasks = groupedTasks[key] || []
          const config = STATUS_CONFIG[key as Task['status']]
          return (
            <div key={key} className="flex-1 min-w-[280px] max-w-[320px] flex flex-col">
              <div className="flex items-center justify-between px-3 py-2 rounded-t-lg bg-vega-panel/50 border-b border-vega-border/50">
                <div className="flex items-center gap-2">
                  <config.icon className="w-4 h-4" style={{ color: config.color }} />
                  <span className="font-medium text-sm">{label}</span>
                  <span className="px-2 py-0.5 rounded-full text-xs bg-vega-bg/50 text-vega-accent/80">
                    {groupedTasks[key]?.length || 0}
                  </span>
                </div>
              </div>
              <div className="flex-1 overflow-y-auto space-y-2 p-3 min-h-[400px]">
                {groupedTasks[key]?.map((task) => (
                  <TaskCard key={task.id} task={task} onClick={() => setEditingTask(task)} />
                )}.length === 0 ? (
                  <div className="text-center py-8 text-vega-accent/30 text-xs">
                    Drop tasks here
                  </div>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

// =============================================================================
// TASK CARD
// =============================================================================

function TaskCard({ task, onClick }: { task: Task; onClick: () => void }) {
  const config = STATUS_CONFIG[task.status]
  const priorityConfig = PRIORITY_CONFIG[task.priority]

  return (
    <div
      onClick={onClick}
      className="group relative bg-vega-panel/50 backdrop-blur-sm border border-vega-border/50 rounded-xl p-3 transition-all duration-200 hover:border-vega-accent/50 hover:shadow-lg hover:shadow-vega-accent/10 cursor-pointer animate-slide-up"
    >
      <div className="flex items-start justify-between gap-2 mb-2">
        <span className={`px-2 py-0.5 rounded text-xs font-medium ${PRIORITY_CONFIG[task.priority].bg} ${PRIORITY_CONFIG[task.priority].color}`}>
          {PRIORITY_CONFIG[task.priority].label}
        </span>
        {task.dueDate && (
          <span className="text-xs text-vega-accent/60 flex items-center gap-1">
            <Calendar className="w-3 h-3" />
            {formatDate(task.dueDate)}
          </span>
        )}
      </div>
      <h4 className="font-medium text-white truncate">{task.title}</h4>
      {task.description && (
        <p className="text-sm text-vega-accent/50 line-clamp-2 mt-1">{task.description}</p>
      )}
      <div className="flex items-center gap-2 mt-3 pt-2 border-t border-vega-border/50">
        {task.tags.slice(0, 3).map((tag) => (
          <span key={tag} className="px-2 py-0.5 text-xs bg-vega-accent/10 text-vega-accent/70 rounded-full">
            {tag}
          </span>
        ))}
        {task.tags.length > 3 && (
          <span className="text-xs text-vega-accent/40">+{task.tags.length - 3}</span>
        )}
      </div>
      <div className="absolute top-2 right-2 opacity-0 group-hover:opacity-100 transition-opacity">
        <button onClick={(e) => { e.stopPropagation(); /* edit */ }} className="p-1 rounded hover:bg-vega-accent/20 text-vega-accent/60">
          <Edit className="w-3 h-3" />
        </button>
        <button onClick={(e) => { e.stopPropagation(); /* delete */ }} className="p-1 rounded hover:bg-vega-red/20 text-vega-red/60">
          <Trash2 className="w-3 h-3" />
        </button>
      </div>
    </div>
  )
}

// =============================================================================
// TASK LIST VIEW
// =============================================================================

function TaskList() {
  return (
    <div className="flex-1 overflow-y-auto p-4 space-y-2">
      {filteredTasks.map((task) => (
        <TaskCard key={task.id} task={task} onClick={() => setEditingTask(task)} />
      ))}
    </div>
  )
}

// =============================================================================
// TASK MODAL
// =============================================================================

function TaskModal({ task, onClose, onSave }: { task: Task; onClose: () => void; onSave: (updates: Partial<Task>) => void }) {
  const [formData, setFormData] = useState({
    title: task.title,
    description: task.description,
    status: task.status,
    priority: task.priority,
    dueDate: task.dueDate ? new Date(task.dueDate).toISOString().split('T')[0] : '',
    tags: task.tags.join(', '),
  })

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
      <div className="bg-vega-panel rounded-2xl p-6 w-full max-w-2xl max-h-[90vh] overflow-y-auto animate-slide-up">
        <div className="flex items-center justify-between mb-6">
          <h3 className="text-lg font-semibold">Edit Task</h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent">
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
                onChange={(e) => setFormData({ ...formData, dueDate: e.target.value ? new Date(e.target.value).getTime() : undefined })}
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

          <div className="flex gap-3 pt-4 border-t border-vega-border/50">
            <button onClick={onClose} className="btn-secondary flex-1">Cancel</button>
            <button onClick={() => { onSave(formData); onClose() }} className="btn-primary flex-1">
              Save Changes
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// =============================================================================
// TASK LIST VIEW
// =============================================================================

function TaskList() {
  return (
    <div className="flex-1 overflow-y-auto p-4 space-y-2">
      {filteredTasks.map((task) => (
        <TaskCard key={task.id} task={task} onClick={() => setEditingTask(task)} />
      ))}
    </div>
  )
}

// =============================================================================
// EXPORTS
// =============================================================================

__all__ = [
  "TaskPanel",
  "Task",
  "TaskStatus",
  "Priority",
]