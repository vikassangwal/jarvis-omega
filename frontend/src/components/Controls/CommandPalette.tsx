/*
JARVIS OMEGA - Command Palette
==============================
Fuzzy-search command interface with keyboard navigation.
*/
import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'
import {
  Search, X, Code, FileText, Image, Video, Settings, HelpCircle,
  Sparkles, Globe, Mic, MicOff, Volume2, VolumeX, Palette, Monitor, RotateCcw,
  Moon, Power, Lock, FolderOpen, Save, FilePlus, Play, GitBranch, Clock, Bookmark,
  MessageSquare, FileSearch, PlusSquare, ListTodo, Calendar, Pause, SkipForward,
  SkipBack, Sun, BookOpen, Info,
} from 'lucide-react'

interface Command {
  id: string
  title: string
  description: string
  category: string
  keywords: string[]
  icon: any
  action: () => void | Promise<void>
  shortcut?: string
  tags?: string[]
}

const API_BASE =
  typeof window !== 'undefined' &&
  ((window as any).__TAURI__ !== undefined || (window as any).__TAURI_INTERNALS__ !== undefined)
    ? 'http://127.0.0.1:8080'
    : ''

const FORTUNES = [
  'Sometimes you have to run before you can walk. — Tony Stark',
  'Clean abstractions today prevent midnight debugging tomorrow.',
  'Latency is temporary; deterministic state is forever.',
  'An ounce of telemetry is worth a pound of guesswork.',
  'Every great autonomous system starts with a single well-typed contract.',
]

function dispatchQuickPrompt(prompt: string) {
  const store = useVegaStore.getState()
  store.setPanelOpen('chat', true)
  window.dispatchEvent(new CustomEvent('jarvis:quick-prompt', { detail: { prompt } }))
  setTimeout(() => {
    const chatBox = document.querySelector<HTMLTextAreaElement>('textarea')
    chatBox?.focus()
  }, 50)
}

function openSettingsTab(tab: 'general' | 'voice' | 'vision' | 'system' | 'inference' | 'about') {
  useVegaStore.getState().setPanelOpen('settings', true)
  window.dispatchEvent(new CustomEvent('jarvis:open-settings-tab', { detail: { tab } }))
}

function exportChatHistory() {
  const store = useVegaStore.getState()
  if (store.messages.length === 0) {
    store.addNotification({
      type: 'info',
      title: 'Nothing to Export',
      message: 'Chat history is currently empty.',
    })
    return
  }

  const blob = new Blob([JSON.stringify(store.messages, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `jarvis-chat-${new Date().toISOString().slice(0, 19).replace(/:/g, '-')}.json`
  link.click()
  URL.revokeObjectURL(url)

  store.addNotification({
    type: 'success',
    title: 'Chat Exported',
    message: `Saved ${store.messages.length} message(s) to JSON.`,
  })
}

async function fetchSystemInfoNotification() {
  const store = useVegaStore.getState()
  try {
    const resp = await fetch(`${API_BASE}/api/v1/system`)
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
    const data = await resp.json()

    store.updateSystemMetrics({
      ...data,
      cpu: data.cpu_percent ?? 0,
      memory: data.memory_percent ?? 0,
      disk: data.disk_percent ?? 0,
      network: {
        up: data.net_bytes_sent ?? 0,
        down: data.net_bytes_recv ?? 0,
      },
      battery:
        data.battery_percent != null
          ? { level: data.battery_percent, charging: Boolean(data.battery_plugged) }
          : undefined,
      timestamp: data.timestamp ?? Date.now(),
    })

    const cpu = typeof data.cpu_percent === 'number' ? `${data.cpu_percent.toFixed(1)}%` : 'N/A'
    const mem = typeof data.memory_percent === 'number' ? `${data.memory_percent.toFixed(1)}%` : 'N/A'
    const disk = typeof data.disk_percent === 'number' ? `${data.disk_percent.toFixed(1)}%` : 'N/A'
    const procs = typeof data.process_count === 'number' ? data.process_count : 'N/A'

    store.addNotification({
      type: 'info',
      title: 'System Information',
      message: `CPU: ${cpu} • Memory: ${mem} • Disk: ${disk} • Processes: ${procs}`,
    })
  } catch (err) {
    store.addNotification({
      type: 'error',
      title: 'System Info Unavailable',
      message: err instanceof Error ? err.message : 'Unable to reach /api/v1/system.',
    })
  }
}

export function CommandPalette() {
  const { isOpen, closePalette } = useVegaStore((state) => ({
    isOpen: state.isCommandPaletteOpen,
    closePalette: state.closeCommandPalette,
  }))
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [searchHistory, setSearchHistory] = useState<string[]>([])
  const inputRef = useRef<HTMLInputElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLDivElement>(null)

  // Command definitions (read fresh state via getState() to avoid stale closures)
  const allCommands = useMemo((): Command[] => [
    // System
    {
      id: 'system.info',
      title: 'System Information',
      description: 'Show detailed system metrics',
      category: 'System',
      keywords: ['system', 'info', 'stats', 'cpu', 'memory', 'disk'],
      icon: Monitor,
      shortcut: 'Ctrl+I',
      action: () => fetchSystemInfoNotification(),
      tags: ['system', 'monitor'],
    },
    {
      id: 'system.restart',
      title: 'Restart System',
      description: 'Ask JARVIS to prepare system restart',
      category: 'System',
      keywords: ['restart', 'reboot', 'reset'],
      icon: RotateCcw,
      shortcut: 'Ctrl+Shift+R',
      action: () => dispatchQuickPrompt('Prepare to restart the computer (ask for confirmation before executing).'),
      tags: ['system', 'power'],
    },
    {
      id: 'system.sleep',
      title: 'Sleep',
      description: 'Put system to sleep',
      category: 'System',
      keywords: ['sleep', 'suspend', 'hibernate'],
      icon: Moon,
      shortcut: 'Ctrl+Shift+S',
      action: () => dispatchQuickPrompt('Put the system to sleep.'),
      tags: ['system', 'power'],
    },
    {
      id: 'system.shutdown',
      title: 'Shutdown',
      description: 'Ask JARVIS to prepare system shutdown',
      category: 'System',
      keywords: ['shutdown', 'power off', 'turn off'],
      icon: Power,
      shortcut: 'Ctrl+Shift+Q',
      action: () => dispatchQuickPrompt('Prepare to shut down the computer (ask for confirmation before executing).'),
      tags: ['system', 'power'],
    },
    {
      id: 'system.lock',
      title: 'Lock Screen',
      description: 'Lock the screen',
      category: 'System',
      keywords: ['lock', 'lock screen'],
      icon: Lock,
      shortcut: 'Ctrl+L',
      action: () => dispatchQuickPrompt('Lock the workstation screen.'),
      tags: ['system', 'security'],
    },

    // Voice
    {
      id: 'voice.listen',
      title: 'Start Listening',
      description: 'Activate voice recognition',
      category: 'Voice',
      keywords: ['listen', 'voice', 'mic', 'hear'],
      icon: Mic,
      shortcut: 'Ctrl+Space',
      action: () => {
        window.dispatchEvent(new CustomEvent('jarvis:voice-start'))
      },
      tags: ['voice', 'input'],
    },
    {
      id: 'voice.stop',
      title: 'Stop Listening',
      description: 'Stop voice recognition and speech',
      category: 'Voice',
      keywords: ['stop listening', 'mute'],
      icon: MicOff,
      shortcut: 'Ctrl+Shift+Space',
      action: () => {
        window.dispatchEvent(new CustomEvent('jarvis:voice-stop'))
      },
      tags: ['voice', 'input'],
    },
    {
      id: 'voice.speak',
      title: 'Speak Text',
      description: 'Speak status confirmation via TTS',
      category: 'Voice',
      keywords: ['speak', 'tts', 'say', 'read'],
      icon: Volume2,
      shortcut: 'Ctrl+Shift+T',
      action: () => {
        window.dispatchEvent(
          new CustomEvent('jarvis:voice-speak', {
            detail: { text: 'JARVIS OMEGA voice synthesis is active and standing by.' },
          })
        )
      },
      tags: ['voice', 'tts'],
    },
    {
      id: 'voice.mute',
      title: 'Mute Output',
      description: 'Mute audio output',
      category: 'Voice',
      keywords: ['mute', 'silence', 'quiet'],
      icon: VolumeX,
      shortcut: 'Ctrl+M',
      action: () => {
        useSettingsStore.getState().updateSettings({ voiceVolume: 0 })
        useVegaStore.getState().setVoiceVolume(0)
        window.dispatchEvent(new CustomEvent('jarvis:voice-stop'))
        useVegaStore.getState().addNotification({
          type: 'info',
          title: 'Audio Muted',
          message: 'Voice output volume set to 0%.',
        })
      },
      tags: ['voice', 'audio'],
    },
    {
      id: 'voice.settings',
      title: 'Voice Settings',
      description: 'Open voice settings',
      category: 'Voice',
      keywords: ['voice settings', 'microphone', 'wake word'],
      icon: Settings,
      shortcut: 'Ctrl+Shift+V',
      action: () => openSettingsTab('voice'),
      tags: ['voice', 'settings'],
    },

    // Apps & Files
    {
      id: 'app.open',
      title: 'Open Application',
      description: 'Launch an application via JARVIS',
      category: 'Apps',
      keywords: ['open', 'launch', 'start', 'run'],
      icon: Monitor,
      shortcut: 'Ctrl+O',
      action: () => dispatchQuickPrompt('Open application: '),
      tags: ['apps', 'launch'],
    },
    {
      id: 'file.open',
      title: 'Open File',
      description: 'Inspect or open a file in workspace',
      category: 'Files',
      keywords: ['open file', 'open folder'],
      icon: FolderOpen,
      shortcut: 'Ctrl+O',
      action: () => dispatchQuickPrompt('Read file at path: '),
      tags: ['files', 'open'],
    },
    {
      id: 'file.save',
      title: 'Save Chat Transcript',
      description: 'Download current conversation as JSON',
      category: 'Files',
      keywords: ['save', 'write', 'export'],
      icon: Save,
      shortcut: 'Ctrl+S',
      action: () => exportChatHistory(),
      tags: ['files', 'save'],
    },
    {
      id: 'file.new',
      title: 'New File',
      description: 'Ask JARVIS to create a new file',
      category: 'Files',
      keywords: ['new file', 'create file'],
      icon: FilePlus,
      shortcut: 'Ctrl+N',
      action: () => dispatchQuickPrompt('Create a new file named '),
      tags: ['files', 'create'],
    },

    // Code
    {
      id: 'code.run',
      title: 'Run Code',
      description: 'Ask JARVIS to execute a code snippet or command',
      category: 'Code',
      keywords: ['run', 'execute', 'python', 'javascript', 'code'],
      icon: Play,
      shortcut: 'Ctrl+Enter',
      action: () => dispatchQuickPrompt('Run this command or script: '),
      tags: ['code', 'execute'],
    },
    {
      id: 'code.format',
      title: 'Format Code',
      description: 'Ask JARVIS to format a code snippet',
      category: 'Code',
      keywords: ['format', 'prettier', 'beautify'],
      icon: Code,
      shortcut: 'Shift+Alt+F',
      action: () => dispatchQuickPrompt('Format and clean up the following code:\n'),
      tags: ['code', 'format'],
    },
    {
      id: 'code.lint',
      title: 'Lint Code',
      description: 'Check code for bugs and lint issues',
      category: 'Code',
      keywords: ['lint', 'eslint', 'check'],
      icon: Search,
      shortcut: 'Ctrl+Shift+L',
      action: () => dispatchQuickPrompt('Lint and review this code for potential issues:\n'),
      tags: ['code', 'lint'],
    },
    {
      id: 'code.git',
      title: 'Git Status',
      description: 'Check git repository status',
      category: 'Code',
      keywords: ['git', 'status', 'diff'],
      icon: GitBranch,
      shortcut: 'Ctrl+G',
      action: () => dispatchQuickPrompt('Check git status and recent changes in the current repository.'),
      tags: ['code', 'git'],
    },

    // Browser
    {
      id: 'browser.open',
      title: 'Open URL',
      description: 'Open or fetch a URL via JARVIS',
      category: 'Browser',
      keywords: ['open url', 'browse', 'website'],
      icon: Globe,
      shortcut: 'Ctrl+U',
      action: () => dispatchQuickPrompt('Open and inspect this URL: https://'),
      tags: ['browser', 'web'],
    },
    {
      id: 'browser.search',
      title: 'Web Search',
      description: 'Search the web via JARVIS Researcher',
      category: 'Browser',
      keywords: ['search', 'google', 'find'],
      icon: Search,
      shortcut: 'Ctrl+K',
      action: () => dispatchQuickPrompt('Search the web for: '),
      tags: ['browser', 'search'],
    },
    {
      id: 'browser.history',
      title: 'Browser History',
      description: 'Ask JARVIS about recent web lookups',
      category: 'Browser',
      keywords: ['history', 'visited'],
      icon: Clock,
      shortcut: 'Ctrl+H',
      action: () => dispatchQuickPrompt('Search memory for recently visited URLs and web lookups.'),
      tags: ['browser', 'history'],
    },
    {
      id: 'browser.bookmarks',
      title: 'Bookmarks',
      description: 'Search saved bookmarks in memory',
      category: 'Browser',
      keywords: ['bookmarks', 'favorites', 'saved'],
      icon: Bookmark,
      shortcut: 'Ctrl+Shift+B',
      action: () => dispatchQuickPrompt('List my saved bookmarks and reference links.'),
      tags: ['browser', 'bookmarks'],
    },

    // AI & AI Tools
    {
      id: 'ai.chat',
      title: 'AI Chat',
      description: 'Focus AI assistant chat',
      category: 'AI',
      keywords: ['chat', 'ai', 'assistant', 'ask'],
      icon: MessageSquare,
      shortcut: 'Ctrl+Shift+C',
      action: () => {
        useVegaStore.getState().setPanelOpen('chat', true)
        setTimeout(() => document.querySelector<HTMLTextAreaElement>('textarea')?.focus(), 50)
      },
      tags: ['ai', 'chat'],
    },
    {
      id: 'ai.generate.image',
      title: 'Generate Image',
      description: 'Create image from text',
      category: 'AI',
      keywords: ['generate image', 'create image', 'dalle', 'midjourney'],
      icon: Image,
      shortcut: 'Ctrl+Shift+I',
      action: () => dispatchQuickPrompt('Generate an image of: '),
      tags: ['ai', 'image', 'creative'],
    },
    {
      id: 'ai.generate.video',
      title: 'Generate Video',
      description: 'Create video from text',
      category: 'AI',
      keywords: ['generate video', 'create video', 'video ai'],
      icon: Video,
      shortcut: 'Ctrl+Shift+V',
      action: () => dispatchQuickPrompt('Create a video concept and storyboard for: '),
      tags: ['ai', 'video', 'creative'],
    },
    {
      id: 'ai.generate.code',
      title: 'Generate Code',
      description: 'Generate code from description',
      category: 'AI',
      keywords: ['generate code', 'write code', 'code generation'],
      icon: Code,
      shortcut: 'Ctrl+Shift+G',
      action: () => dispatchQuickPrompt('Write clean, production-ready code for: '),
      tags: ['ai', 'code', 'creative'],
    },
    {
      id: 'ai.analyze',
      title: 'Analyze File',
      description: 'Analyze a file or data snippet',
      category: 'AI',
      keywords: ['analyze', 'review', 'explain'],
      icon: FileSearch,
      shortcut: 'Ctrl+Shift+A',
      action: () => dispatchQuickPrompt('Analyze this file or snippet:\n'),
      tags: ['ai', 'analyze'],
    },
    {
      id: 'ai.summarize',
      title: 'Summarize',
      description: 'Summarize text or document',
      category: 'AI',
      keywords: ['summarize', 'summary', 'tldr'],
      icon: FileText,
      shortcut: 'Ctrl+Shift+S',
      action: () => dispatchQuickPrompt('Summarize the following text concisely:\n'),
      tags: ['ai', 'summarize'],
    },

    // Productivity
    {
      id: 'task.create',
      title: 'Create Task',
      description: 'Create a new task in Task Panel',
      category: 'Productivity',
      keywords: ['task', 'todo', 'create'],
      icon: PlusSquare,
      shortcut: 'Ctrl+T',
      action: () => {
        useVegaStore.getState().setPanelOpen('tasks', true)
        dispatchQuickPrompt('Create a task: ')
      },
      tags: ['productivity', 'tasks'],
    },
    {
      id: 'task.list',
      title: 'Task List',
      description: 'Show task list summary',
      category: 'Productivity',
      keywords: ['tasks', 'todos', 'list'],
      icon: ListTodo,
      shortcut: 'Ctrl+Shift+T',
      action: () => {
        const store = useVegaStore.getState()
        store.setPanelOpen('tasks', true)
        store.addNotification({
          type: 'info',
          title: 'Task Queue',
          message: `${store.tasks.length} task(s) currently loaded in workspace.`,
        })
      },
      tags: ['productivity', 'tasks'],
    },
    {
      id: 'calendar.show',
      title: 'Calendar',
      description: 'View upcoming schedule via JARVIS',
      category: 'Productivity',
      keywords: ['calendar', 'schedule', 'events'],
      icon: Calendar,
      shortcut: 'Ctrl+Shift+C',
      action: () => dispatchQuickPrompt('Show my schedule and upcoming tasks for today.'),
      tags: ['productivity', 'calendar'],
    },
    {
      id: 'notes.open',
      title: 'Notes',
      description: 'Create or search notes in memory',
      category: 'Productivity',
      keywords: ['notes', 'memos', 'scratchpad'],
      icon: FileText,
      shortcut: 'Ctrl+N',
      action: () => dispatchQuickPrompt('Save a note to memory: '),
      tags: ['productivity', 'notes'],
    },

    // Media
    {
      id: 'media.play',
      title: 'Play Music',
      description: 'Play media via JARVIS media tool',
      category: 'Media',
      keywords: ['play', 'music', 'song'],
      icon: Play,
      shortcut: 'Ctrl+P',
      action: () => dispatchQuickPrompt('Play media or music.'),
      tags: ['media', 'music'],
    },
    {
      id: 'media.pause',
      title: 'Pause',
      description: 'Pause active media or voice playback',
      category: 'Media',
      keywords: ['pause', 'stop'],
      icon: Pause,
      shortcut: 'Space',
      action: () => {
        window.dispatchEvent(new CustomEvent('jarvis:voice-stop'))
        dispatchQuickPrompt('Pause current media playback.')
      },
      tags: ['media', 'control'],
    },
    {
      id: 'media.next',
      title: 'Next Track',
      description: 'Skip to next track',
      category: 'Media',
      keywords: ['next', 'skip'],
      icon: SkipForward,
      shortcut: 'Ctrl+Right',
      action: () => dispatchQuickPrompt('Skip to the next media track.'),
      tags: ['media', 'control'],
    },
    {
      id: 'media.prev',
      title: 'Previous Track',
      description: 'Go to previous track',
      category: 'Media',
      keywords: ['previous', 'back'],
      icon: SkipBack,
      shortcut: 'Ctrl+Left',
      action: () => dispatchQuickPrompt('Go back to the previous media track.'),
      tags: ['media', 'control'],
    },
    {
      id: 'media.volume',
      title: 'Volume Control',
      description: 'Open Voice & Audio settings',
      category: 'Media',
      keywords: ['volume', 'sound', 'audio'],
      icon: Volume2,
      shortcut: 'Ctrl+Shift+V',
      action: () => openSettingsTab('voice'),
      tags: ['media', 'volume'],
    },

    // Settings & UI
    {
      id: 'settings.open',
      title: 'Settings',
      description: 'Open settings modal',
      category: 'Settings',
      keywords: ['settings', 'preferences', 'config'],
      icon: Settings,
      shortcut: 'Ctrl+Comma',
      action: () => {
        useVegaStore.getState().setPanelOpen('settings', true)
      },
      tags: ['settings', 'preferences'],
    },
    {
      id: 'settings.theme',
      title: 'Toggle Theme',
      description: 'Toggle dark/light theme',
      category: 'Settings',
      keywords: ['theme', 'dark mode', 'light mode'],
      icon: Sun,
      shortcut: 'Ctrl+Shift+T',
      action: () => {
        const store = useVegaStore.getState()
        const next = store.theme === 'dark' ? 'light' : 'dark'
        store.setTheme(next)
        useSettingsStore.getState().updateSettings({ theme: next })
      },
      tags: ['settings', 'theme'],
    },
    {
      id: 'hud.toggle',
      title: 'Toggle 3D HUD',
      description: 'Show or hide 3D holographic HUD',
      category: 'View',
      keywords: ['hud', '3d', 'canvas', 'toggle'],
      icon: Monitor,
      action: () => {
        const store = useVegaStore.getState()
        store.setHUDVisible(!store.hudVisible)
      },
      tags: ['hud', 'view'],
    },
    {
      id: 'chat.clear',
      title: 'Clear Chat History',
      description: 'Clear all messages in chat panel',
      category: 'AI',
      keywords: ['clear', 'chat', 'reset'],
      icon: MessageSquare,
      action: () => {
        const store = useVegaStore.getState()
        store.clearMessages()
        store.addNotification({
          type: 'info',
          title: 'Chat Cleared',
          message: 'All conversation messages were cleared.',
        })
      },
      tags: ['ai', 'chat'],
    },
    {
      id: 'voice.listen.toggle',
      title: 'Toggle Voice Listening',
      description: 'Start or stop voice input',
      category: 'Voice',
      keywords: ['voice', 'mic', 'listen'],
      icon: Mic,
      action: () => {
        window.dispatchEvent(new CustomEvent('jarvis:voice-toggle'))
      },
      tags: ['voice', 'input'],
    },

    // Help
    {
      id: 'help.shortcuts',
      title: 'Keyboard Shortcuts',
      description: 'Show all keyboard shortcuts',
      category: 'Help',
      keywords: ['shortcuts', 'hotkeys', 'keys'],
      icon: HelpCircle,
      shortcut: 'Ctrl+/',
      action: () => {
        useVegaStore.getState().addNotification({
          type: 'info',
          title: 'Keyboard Shortcuts',
          message: 'Ctrl+K: Command Palette • Ctrl+,: Settings • Enter: Send/Execute • Shift+Enter: New Line • Esc: Close',
        })
      },
      tags: ['help', 'shortcuts'],
    },
    {
      id: 'help.docs',
      title: 'Documentation',
      description: 'Show quick usage guide',
      category: 'Help',
      keywords: ['docs', 'documentation', 'manual'],
      icon: BookOpen,
      shortcut: 'F1',
      action: () => {
        useVegaStore.getState().addNotification({
          type: 'info',
          title: 'JARVIS OMEGA Guide',
          message: 'Use Ctrl+K for quick commands, Voice Button for speech, Vision Panel for camera/screen analysis, and Settings → Inference / APIs to configure LLMs.',
        })
      },
      tags: ['help', 'docs'],
    },
    {
      id: 'help.about',
      title: 'About VEGA',
      description: 'Show version and system credits',
      category: 'Help',
      keywords: ['about', 'version', 'info'],
      icon: Info,
      action: () => openSettingsTab('about'),
      tags: ['help', 'about'],
    },

    // Fun
    {
      id: 'fun.fortune',
      title: 'Fortune Cookie',
      description: 'Get a random engineering fortune',
      category: 'Fun',
      keywords: ['fortune', 'quote', 'random'],
      icon: Sparkles,
      action: () => {
        const fortune = FORTUNES[Math.floor(Math.random() * FORTUNES.length)]
        useVegaStore.getState().addNotification({
          type: 'info',
          title: 'Fortune Cookie',
          message: fortune,
        })
      },
      tags: ['fun', 'entertainment'],
    },
  ], [])

  const filteredCommands = useMemo(() => {
    const escapeRegExp = (str: string): string =>
      str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

    const editDistance = (a: string, b: string): number => {
      const matrix = Array(b.length + 1)
        .fill(null)
        .map(() => Array(a.length + 1).fill(0))
      for (let i = 0; i <= a.length; i++) matrix[0][i] = i
      for (let j = 0; j <= b.length; j++) matrix[j][0] = j
      for (let j = 1; j <= b.length; j++) {
        for (let i = 1; i <= a.length; i++) {
          if (b[j - 1] === a[i - 1]) matrix[j][i] = matrix[j - 1][i - 1]
          else matrix[j][i] = Math.min(matrix[j - 1][i - 1] + 1, matrix[j][i - 1] + 1, matrix[j - 1][i] + 1)
        }
      }
      return matrix[b.length][a.length]
    }

    const similarity = (a: string, b: string): number => {
      const longer = a.length > b.length ? a : b
      const shorter = a.length > b.length ? b : a
      const longerLength = longer.length
      if (longerLength === 0) return 1.0
      return (longerLength - editDistance(longer, shorter)) / longerLength
    }

    const calculateMatchScore = (q: string, text: string): number => {
      if (!q) return 0
      const queryWords = q.split(' ').filter(Boolean)
      let score = 0
      for (const word of queryWords) {
        if (text.startsWith(word)) {
          score += 12
        } else if (new RegExp(`\\b${escapeRegExp(word)}\\b`, 'i').test(text)) {
          score += 10
        } else if (text.includes(word)) {
          score += 5
        } else if (similarity(word, text) > 0.6) {
          score += 1
        }
      }
      return score
    }

    if (!query.trim()) {
      const recent = allCommands.filter((cmd) => searchHistory.includes(cmd.id))
      const rest = allCommands.filter((cmd) => !searchHistory.includes(cmd.id))
      return [...recent, ...rest].slice(0, 20)
    }

    const queryLower = query.toLowerCase()
    return allCommands
      .map((cmd) => {
        const searchText = `${cmd.title} ${cmd.description} ${cmd.category} ${cmd.keywords.join(' ')} ${cmd.shortcut || ''}`.toLowerCase()
        const matchScore = calculateMatchScore(queryLower, searchText)
        return { ...cmd, matchScore }
      })
      .filter((cmd) => cmd.matchScore > 0)
      .sort((a, b) => b.matchScore - a.matchScore)
      .slice(0, 20)
  }, [allCommands, query, searchHistory])

  const executeCommand = useCallback(
    (command: Command) => {
      try {
        void Promise.resolve(command.action()).catch((error) => {
          console.error('Async command execution failed:', error)
        })
        setSearchHistory((prev) => [command.id, ...prev.filter((id) => id !== command.id)].slice(0, 50))
        closePalette()
      } catch (error) {
        console.error('Command execution failed:', error)
      }
    },
    [closePalette]
  )

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent | KeyboardEvent) => {
      switch (e.key) {
        case 'ArrowDown':
          e.preventDefault()
          setSelectedIndex((i) => Math.min(i + 1, Math.max(0, filteredCommands.length - 1)))
          break
        case 'ArrowUp':
          e.preventDefault()
          setSelectedIndex((i) => Math.max(i - 1, 0))
          break
        case 'Enter':
          e.preventDefault()
          if (filteredCommands[selectedIndex]) {
            executeCommand(filteredCommands[selectedIndex])
          }
          break
        case 'Escape':
          closePalette()
          break
        case 'Tab':
          e.preventDefault()
          if (filteredCommands[selectedIndex]) {
            const cmd = filteredCommands[selectedIndex]
            if (cmd.shortcut && navigator.clipboard) {
              navigator.clipboard.writeText(cmd.shortcut).catch(() => {})
            }
          }
          break
      }
    },
    [filteredCommands, selectedIndex, executeCommand, closePalette]
  )

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setQuery(e.target.value)
    setSelectedIndex(0)
  }

  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 50)
      setQuery('')
      setSelectedIndex(0)
    } else {
      setQuery('')
      setSelectedIndex(0)
    }
  }, [isOpen])

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        closePalette()
      }
    }
    const handleDocKeyDown = (e: KeyboardEvent) => handleKeyDown(e)
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside)
      document.addEventListener('keydown', handleDocKeyDown)
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleDocKeyDown)
    }
  }, [isOpen, closePalette, handleKeyDown])

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-16 px-4 bg-black/50 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Command Palette"
    >
      <div ref={containerRef} className="pointer-events-auto w-full max-w-2xl animate-slide-down">
        {/* Input */}
        <div className="bg-vega-panel/95 backdrop-blur-xl rounded-2xl border border-vega-border/50 shadow-2xl shadow-vega-accent/10 overflow-hidden">
          <div className="flex items-center gap-3 px-4 py-3 border-b border-vega-border/50">
            <div className="flex items-center gap-2 text-vega-accent/60">
              <Palette className="w-5 h-5" />
              <span className="font-medium">Command Palette</span>
            </div>
            <div className="flex-1" />
            <kbd className="px-2 py-0.5 rounded text-xs bg-vega-bg/50 text-vega-accent/60 border border-vega-border/50 font-mono">
              Ctrl+K
            </kbd>
          </div>

          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-vega-accent/50" />
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={handleInputChange}
              placeholder="Type a command or search..."
              className="w-full pl-10 pr-10 py-3 bg-vega-bg/50 backdrop-blur-sm border-none focus:outline-none focus:ring-2 focus:ring-vega-accent/50 text-white placeholder-vega-accent/40 text-base"
              autoComplete="off"
              spellCheck={false}
              autoCorrect="off"
              autoCapitalize="off"
            />
            {query && (
              <button
                onClick={() => setQuery('')}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 rounded hover:bg-vega-panel text-vega-accent/60 hover:text-vega-accent transition-colors"
                aria-label="Clear search"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Results */}
          <div
            ref={listRef}
            className="max-h-[60vh] overflow-y-auto custom-scrollbar"
            role="listbox"
            aria-label="Commands"
          >
            {filteredCommands.length === 0 ? (
              <div className="px-4 py-8 text-center text-vega-accent/40">
                <Search className="w-8 h-8 mx-auto mb-2 opacity-50" />
                <p className="text-sm">No commands found</p>
                <p className="text-xs text-vega-accent/40 mt-1">Try different keywords</p>
              </div>
            ) : (
              <div className="p-1.5 space-y-1">
                {filteredCommands.map((command, index) => (
                  <button
                    key={command.id}
                    role="option"
                    aria-selected={selectedIndex === index}
                    onClick={() => executeCommand(command)}
                    onMouseEnter={() => setSelectedIndex(index)}
                    className={`w-full text-left group flex flex-col gap-1 px-3 py-2.5 rounded-lg transition-colors ${
                      selectedIndex === index
                        ? 'bg-vega-accent/10 border-l-2 border-vega-accent'
                        : 'hover:bg-vega-panel/50'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0 w-full">
                      <div className="p-1.5 rounded-lg bg-vega-accent/10 text-vega-accent shrink-0">
                        <command.icon className="w-5 h-5" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="font-medium text-white truncate">{command.title}</p>
                        <p className="text-xs text-vega-accent/50 truncate">{command.description}</p>
                      </div>
                      <div className="flex items-center gap-2 text-xs text-vega-accent/50 shrink-0">
                        <span className="px-2 py-0.5 rounded bg-vega-panel/50 text-vega-accent/70 text-xs uppercase tracking-wider">
                          {command.category}
                        </span>
                        {command.shortcut && (
                          <kbd className="px-1.5 py-0.5 rounded bg-vega-bg/50 text-vega-accent/60 border border-vega-border/50 font-mono text-xs">
                            {command.shortcut}
                          </kbd>
                        )}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            )}

            {/* Footer */}
            <div className="px-4 py-3 border-t border-vega-border/50 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-3 text-xs text-vega-accent/50">
                <kbd className="px-1.5 py-0.5 rounded bg-vega-bg/50 text-vega-accent/60 border border-vega-border/50 font-mono">
                  Ctrl+K
                </kbd>
                <span>Open</span>
                <kbd className="px-1.5 py-0.5 rounded bg-vega-bg/50 text-vega-accent/60 border border-vega-border/50 font-mono">
                  Enter
                </kbd>
                <span>Execute</span>
                <kbd className="px-1.5 py-0.5 rounded bg-vega-bg/50 text-vega-accent/60 border border-vega-border/50 font-mono">
                  Esc
                </kbd>
                <span>Close</span>
              </div>
              <div className="flex items-center gap-2 text-xs text-vega-accent/50">
                <span>{filteredCommands.length} commands</span>
                {query && <span>• {query}</span>}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default CommandPalette
