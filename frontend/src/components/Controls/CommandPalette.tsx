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

export function CommandPalette() {
  const { isOpen, closePalette, setPanelOpen, setListening, setTheme, theme, hudVisible, setHUDVisible, clearMessages } = useVegaStore(
    (state) => ({
      isOpen: state.isCommandPaletteOpen,
      closePalette: state.closeCommandPalette,
      setPanelOpen: state.setPanelOpen,
      setListening: state.setListening,
      setTheme: state.setTheme,
      theme: state.theme,
      hudVisible: state.hudVisible,
      setHUDVisible: state.setHUDVisible,
      clearMessages: state.clearMessages,
    })
  )
  const { updateSettings } = useSettingsStore()
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [searchHistory, setSearchHistory] = useState<string[]>([])
  const inputRef = useRef<HTMLInputElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLDivElement>(null)

  // Command definitions
  const allCommands = useMemo((): Command[] => [
    // System
    { id: 'system.info', title: 'System Information', description: 'Show detailed system metrics', category: 'System', keywords: ['system', 'info', 'stats', 'cpu', 'memory', 'disk'], icon: Monitor, shortcut: 'Ctrl+I', action: () => { /* dispatch system info */ }, tags: ['system', 'monitor'] },
    { id: 'system.restart', title: 'Restart System', description: 'Restart the computer', category: 'System', keywords: ['restart', 'reboot', 'reset'], icon: RotateCcw, shortcut: 'Ctrl+Shift+R', action: () => { /* restart */ }, tags: ['system', 'power'] },
    { id: 'system.sleep', title: 'Sleep', description: 'Put system to sleep', category: 'System', keywords: ['sleep', 'suspend', 'hibernate'], icon: Moon, shortcut: 'Ctrl+Shift+S', action: () => { /* sleep */ }, tags: ['system', 'power'] },
    { id: 'system.shutdown', title: 'Shutdown', description: 'Shutdown the computer', category: 'System', keywords: ['shutdown', 'power off', 'turn off'], icon: Power, shortcut: 'Ctrl+Shift+Q', action: () => { /* shutdown */ }, tags: ['system', 'power'] },
    { id: 'system.lock', title: 'Lock Screen', description: 'Lock the screen', category: 'System', keywords: ['lock', 'lock screen'], icon: Lock, shortcut: 'Ctrl+L', action: () => { /* lock */ }, tags: ['system', 'security'] },

    // Voice
    { id: 'voice.listen', title: 'Start Listening', description: 'Activate voice recognition', category: 'Voice', keywords: ['listen', 'voice', 'mic', 'hear'], icon: Mic, shortcut: 'Ctrl+Space', action: () => { /* start listening */ }, tags: ['voice', 'input'] },
    { id: 'voice.stop', title: 'Stop Listening', description: 'Stop voice recognition', category: 'Voice', keywords: ['stop listening', 'mute'], icon: MicOff, shortcut: 'Ctrl+Shift+Space', action: () => { /* stop listening */ }, tags: ['voice', 'input'] },
    { id: 'voice.speak', title: 'Speak Text', description: 'Convert text to speech', category: 'Voice', keywords: ['speak', 'tts', 'say', 'read'], icon: Volume2, shortcut: 'Ctrl+Shift+T', action: () => { /* speak */ }, tags: ['voice', 'tts'] },
    { id: 'voice.mute', title: 'Mute Output', description: 'Mute audio output', category: 'Voice', keywords: ['mute', 'silence', 'quiet'], icon: VolumeX, shortcut: 'Ctrl+M', action: () => { /* mute */ }, tags: ['voice', 'audio'] },
    { id: 'voice.settings', title: 'Voice Settings', description: 'Open voice settings', category: 'Voice', keywords: ['voice settings', 'microphone', 'wake word'], icon: Settings, shortcut: 'Ctrl+Shift+V', action: () => { /* open voice settings */ }, tags: ['voice', 'settings'] },

    // Apps & Files
    { id: 'app.open', title: 'Open Application', description: 'Launch an application', category: 'Apps', keywords: ['open', 'launch', 'start', 'run'], icon: Monitor, shortcut: 'Ctrl+O', action: () => { /* open app picker */ }, tags: ['apps', 'launch'] },
    { id: 'file.open', title: 'Open File', description: 'Open a file or folder', category: 'Files', keywords: ['open file', 'open folder'], icon: FolderOpen, shortcut: 'Ctrl+O', action: () => { /* open file dialog */ }, tags: ['files', 'open'] },
    { id: 'file.save', title: 'Save File', description: 'Save current file', category: 'Files', keywords: ['save', 'write'], icon: Save, shortcut: 'Ctrl+S', action: () => { /* save */ }, tags: ['files', 'save'] },
    { id: 'file.new', title: 'New File', description: 'Create new file', category: 'Files', keywords: ['new file', 'create file'], icon: FilePlus, shortcut: 'Ctrl+N', action: () => { /* new file */ }, tags: ['files', 'create'] },

    // Code
    { id: 'code.run', title: 'Run Code', description: 'Execute code snippet', category: 'Code', keywords: ['run', 'execute', 'python', 'javascript', 'code'], icon: Play, shortcut: 'Ctrl+Enter', action: () => { /* run code */ }, tags: ['code', 'execute'] },
    { id: 'code.format', title: 'Format Code', description: 'Format selected code', category: 'Code', keywords: ['format', 'prettier', 'beautify'], icon: Code, shortcut: 'Shift+Alt+F', action: () => { /* format */ }, tags: ['code', 'format'] },
    { id: 'code.lint', title: 'Lint Code', description: 'Lint current file', category: 'Code', keywords: ['lint', 'eslint', 'check'], icon: Search, shortcut: 'Ctrl+Shift+L', action: () => { /* lint */ }, tags: ['code', 'lint'] },
    { id: 'code.git', title: 'Git Status', description: 'Show git status', category: 'Code', keywords: ['git', 'status', 'diff'], icon: GitBranch, shortcut: 'Ctrl+G', action: () => { /* git status */ }, tags: ['code', 'git'] },

    // Browser
    { id: 'browser.open', title: 'Open URL', description: 'Open URL in browser', category: 'Browser', keywords: ['open url', 'browse', 'website'], icon: Globe, shortcut: 'Ctrl+U', action: () => { /* open url dialog */ }, tags: ['browser', 'web'] },
    { id: 'browser.search', title: 'Web Search', description: 'Search the web', category: 'Browser', keywords: ['search', 'google', 'find'], icon: Search, shortcut: 'Ctrl+K', action: () => { /* search */ }, tags: ['browser', 'search'] },
    { id: 'browser.history', title: 'Browser History', description: 'Show browsing history', category: 'Browser', keywords: ['history', 'visited'], icon: Clock, shortcut: 'Ctrl+H', action: () => { /* history */ }, tags: ['browser', 'history'] },
    { id: 'browser.bookmarks', title: 'Bookmarks', description: 'Manage bookmarks', category: 'Browser', keywords: ['bookmarks', 'favorites', 'saved'], icon: Bookmark, shortcut: 'Ctrl+Shift+B', action: () => { /* bookmarks */ }, tags: ['browser', 'bookmarks'] },

    // AI & AI Tools
    { id: 'ai.chat', title: 'AI Chat', description: 'Chat with AI assistant', category: 'AI', keywords: ['chat', 'ai', 'assistant', 'ask'], icon: MessageSquare, shortcut: 'Ctrl+Shift+C', action: () => { /* open chat */ }, tags: ['ai', 'chat'] },
    { id: 'ai.generate.image', title: 'Generate Image', description: 'Create image from text', category: 'AI', keywords: ['generate image', 'create image', 'dalle', 'midjourney'], icon: Image, shortcut: 'Ctrl+Shift+I', action: () => { /* generate image */ }, tags: ['ai', 'image', 'creative'] },
    { id: 'ai.generate.video', title: 'Generate Video', description: 'Create video from text', category: 'AI', keywords: ['generate video', 'create video', 'video ai'], icon: Video, shortcut: 'Ctrl+Shift+V', action: () => { /* generate video */ }, tags: ['ai', 'video', 'creative'] },
    { id: 'ai.generate.code', title: 'Generate Code', description: 'Generate code from description', category: 'AI', keywords: ['generate code', 'write code', 'code generation'], icon: Code, shortcut: 'Ctrl+Shift+G', action: () => { /* generate code */ }, tags: ['ai', 'code', 'creative'] },
    { id: 'ai.analyze', title: 'Analyze File', description: 'Analyze selected file', category: 'AI', keywords: ['analyze', 'review', 'explain'], icon: FileSearch, shortcut: 'Ctrl+Shift+A', action: () => { /* analyze */ }, tags: ['ai', 'analyze'] },
    { id: 'ai.summarize', title: 'Summarize', description: 'Summarize text or document', category: 'AI', keywords: ['summarize', 'summary', 'tldr'], icon: FileText, shortcut: 'Ctrl+Shift+S', action: () => { /* summarize */ }, tags: ['ai', 'summarize'] },

    // Productivity
    { id: 'task.create', title: 'Create Task', description: 'Create a new task', category: 'Productivity', keywords: ['task', 'todo', 'create'], icon: PlusSquare, shortcut: 'Ctrl+T', action: () => { /* create task */ }, tags: ['productivity', 'tasks'] },
    { id: 'task.list', title: 'Task List', description: 'Show task list', category: 'Productivity', keywords: ['tasks', 'todos', 'list'], icon: ListTodo, shortcut: 'Ctrl+Shift+T', action: () => { /* show tasks */ }, tags: ['productivity', 'tasks'] },
    { id: 'calendar.show', title: 'Calendar', description: 'Show calendar', category: 'Productivity', keywords: ['calendar', 'schedule', 'events'], icon: Calendar, shortcut: 'Ctrl+Shift+C', action: () => { /* show calendar */ }, tags: ['productivity', 'calendar'] },
    { id: 'notes.open', title: 'Notes', description: 'Open notes', category: 'Productivity', keywords: ['notes', 'memos', 'scratchpad'], icon: FileText, shortcut: 'Ctrl+N', action: () => { /* open notes */ }, tags: ['productivity', 'notes'] },

    // Media
    { id: 'media.play', title: 'Play Music', description: 'Play music', category: 'Media', keywords: ['play', 'music', 'song'], icon: Play, shortcut: 'Ctrl+P', action: () => { /* play */ }, tags: ['media', 'music'] },
    { id: 'media.pause', title: 'Pause', description: 'Pause playback', category: 'Media', keywords: ['pause', 'stop'], icon: Pause, shortcut: 'Space', action: () => { /* pause */ }, tags: ['media', 'control'] },
    { id: 'media.next', title: 'Next Track', description: 'Skip to next', category: 'Media', keywords: ['next', 'skip'], icon: SkipForward, shortcut: 'Ctrl+Right', action: () => { /* next */ }, tags: ['media', 'control'] },
    { id: 'media.prev', title: 'Previous Track', description: 'Go to previous', category: 'Media', keywords: ['previous', 'back'], icon: SkipBack, shortcut: 'Ctrl+Left', action: () => { /* previous */ }, tags: ['media', 'control'] },
    { id: 'media.volume', title: 'Volume Control', description: 'Adjust volume', category: 'Media', keywords: ['volume', 'sound', 'audio'], icon: Volume2, shortcut: 'Ctrl+Shift+V', action: () => { /* volume panel */ }, tags: ['media', 'volume'] },

    // Settings & UI
    { id: 'settings.open', title: 'Settings', description: 'Open settings', category: 'Settings', keywords: ['settings', 'preferences', 'config'], icon: Settings, shortcut: 'Ctrl+Comma', action: () => { setPanelOpen('settings', true) }, tags: ['settings', 'preferences'] },
    { id: 'settings.theme', title: 'Toggle Theme', description: 'Toggle dark/light theme', category: 'Settings', keywords: ['theme', 'dark mode', 'light mode'], icon: Sun, shortcut: 'Ctrl+Shift+T', action: () => { const next = theme === 'dark' ? 'light' : 'dark'; setTheme(next); updateSettings({ theme: next }) }, tags: ['settings', 'theme'] },
    { id: 'hud.toggle', title: 'Toggle 3D HUD', description: 'Show or hide 3D holographic HUD', category: 'View', keywords: ['hud', '3d', 'canvas', 'toggle'], icon: Monitor, action: () => { setHUDVisible(!hudVisible) }, tags: ['hud', 'view'] },
    { id: 'chat.clear', title: 'Clear Chat History', description: 'Clear all messages in chat panel', category: 'AI', keywords: ['clear', 'chat', 'reset'], icon: MessageSquare, action: () => { clearMessages() }, tags: ['ai', 'chat'] },
    { id: 'voice.listen.toggle', title: 'Toggle Voice Listening', description: 'Start or stop voice input', category: 'Voice', keywords: ['voice', 'mic', 'listen'], icon: Mic, action: () => { setListening(true) }, tags: ['voice', 'input'] },

    // Help
    { id: 'help.shortcuts', title: 'Keyboard Shortcuts', description: 'Show all keyboard shortcuts', category: 'Help', keywords: ['shortcuts', 'hotkeys', 'keys'], icon: HelpCircle, shortcut: 'Ctrl+/', action: () => { /* show shortcuts */ }, tags: ['help', 'shortcuts'] },
    { id: 'help.docs', title: 'Documentation', description: 'Open documentation', category: 'Help', keywords: ['docs', 'documentation', 'manual'], icon: BookOpen, shortcut: 'F1', action: () => { /* open docs */ }, tags: ['help', 'docs'] },
    { id: 'help.about', title: 'About VEGA', description: 'Show version info', category: 'Help', keywords: ['about', 'version', 'info'], icon: Info, action: () => { /* about */ }, tags: ['help', 'about'] },

    // Fun
    { id: 'fun.fortune', title: 'Fortune Cookie', description: 'Get a random fortune', category: 'Fun', keywords: ['fortune', 'quote', 'random'], icon: Sparkles, action: () => { /* fortune */ }, tags: ['fun', 'entertainment'] },
  ], [])

  const filteredCommands = useMemo(() => {
    if (!query.trim()) {
      const recent = allCommands.filter(cmd => searchHistory.includes(cmd.id))
      const rest = allCommands.filter(cmd => !searchHistory.includes(cmd.id))
      return [...recent, ...rest].slice(0, 20)
    }

    const queryLower = query.toLowerCase()
    return allCommands
      .map(cmd => {
        const searchText = `${cmd.title} ${cmd.description} ${cmd.category} ${cmd.keywords.join(' ')} ${cmd.shortcut || ''}`.toLowerCase()
        const matchScore = calculateMatchScore(queryLower, searchText)
        return { ...cmd, matchScore }
      })
      .filter(cmd => cmd.matchScore > 0)
      .sort((a, b) => b.matchScore - a.matchScore)
      .slice(0, 20)
  }, [allCommands, query, searchHistory])

  function escapeRegExp(str: string): string {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  }

  function calculateMatchScore(query: string, text: string): number {
    if (!query) return 0
    const queryWords = query.split(' ').filter(Boolean)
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

  // Fuzzy matching helper
  function similarity(a: string, b: string): number {
    const longer = a.length > b.length ? a : b
    const shorter = a.length > b.length ? b : a
    const longerLength = longer.length
    if (longerLength === 0) return 1.0
    return (longerLength - editDistance(longer, shorter)) / longerLength
  }

  function editDistance(a: string, b: string): number {
    const matrix = Array(b.length + 1).fill(null).map(() => Array(a.length + 1).fill(0))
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

  const executeCommand = useCallback((command: Command) => {
    try {
      command.action()
      setSearchHistory(prev => [command.id, ...prev.filter(id => id !== command.id)].slice(0, 50))
      closePalette()
    } catch (error) {
      console.error('Command execution failed:', error)
    }
  }, [closePalette])

  const handleKeyDown = useCallback((e: React.KeyboardEvent | KeyboardEvent) => {
    switch (e.key) {
      case 'ArrowDown':
        e.preventDefault()
        setSelectedIndex(i => Math.min(i + 1, Math.max(0, filteredCommands.length - 1)))
        break
      case 'ArrowUp':
        e.preventDefault()
        setSelectedIndex(i => Math.max(i - 1, 0))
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
  }, [filteredCommands, selectedIndex, executeCommand, closePalette])

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setQuery(e.target.value)
    setSelectedIndex(0)
  }

  // Focus input on open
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

  // Close on outside click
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
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-16 pointer-events-none" role="dialog" aria-modal="true" aria-label="Command Palette">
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
              <div role="listbox" aria-label="Commands">
                {filteredCommands.map((command, index) => (
                  <button
                    key={command.id}
                    role="option"
                    aria-selected={selectedIndex === index}
                    onClick={() => executeCommand(command)}
                    onMouseEnter={() => setSelectedIndex(index)}
                    className={`group flex items-center gap-3 px-3 py-2.5 rounded-lg transition-colors ${
                      selectedIndex === index
                        ? 'bg-vega-accent/10 border-l-2 border-vega-accent'
                        : 'hover:bg-vega-panel/50'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0 flex-1">
                      <div className="p-1.5 rounded-lg bg-vega-accent/10 text-vega-accent">
                        <command.icon className="w-5 h-5" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="font-medium text-white truncate">{command.title}</p>
                        <p className="text-xs text-vega-accent/50 truncate">{command.description}</p>
                      </div>
                      <div className="flex items-center gap-2 text-xs text-vega-accent/50">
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
                    {command.tags && command.tags.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-1">
                        {command.tags.slice(0, 3).map((tag, i) => (
                          <span key={i} className="px-1.5 py-0.5 rounded text-xs bg-vega-accent/10 text-vega-accent/60">
                            {tag}
                          </span>
                        ))}
                        {command.tags.length > 3 && (
                          <span className="text-xs text-vega-accent/40">+{command.tags.length - 3} more</span>
                        )}
                      </div>
                    )}
                  </button>
                ))}
              </div>
            )}

            {/* Footer */}
            <div className="px-4 py-3 border-t border-vega-border/50 flex items-center justify-between">
              <div className="flex items-center gap-4 text-xs text-vega-accent/50">
                <kbd className="px-1.5 py-0.5 rounded bg-vega-bg/50 text-vega-accent/60 border border-vega-border/50 font-mono">
                  Ctrl+K
                </kbd>
                <span>Open Palette</span>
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
                {query && <span>â€¢ {query}</span>}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default CommandPalette
