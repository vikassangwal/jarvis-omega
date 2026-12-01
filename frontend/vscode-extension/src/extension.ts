/**
 * JARVIS OMEGA - VS Code Extension Entry Point
 * Main activation and command registration
 */

import * as vscode from 'vscode';
import { WebSocket } from 'ws';
import { v4 as uuidv4 } from 'uuid';

import { ChatViewProvider } from './sidebar/chatView';
import { AgentsViewProvider } from './sidebar/agentsView';
import { ToolsViewProvider } from './sidebar/toolsView';
import { MemoryViewProvider } from './sidebar/memoryView';
import { CheckpointsViewProvider } from './sidebar/checkpointsView';
import { TerminalViewProvider } from './sidebar/terminalView';
import { MarketplaceViewProvider } from './sidebar/marketplaceView';
import { DiffProvider } from './diff/diffProvider';
import { CheckpointManager } from './checkpoints/checkpointManager';
import { SettingsManager } from './settings/settingsManager';
import { TelemetryManager } from './telemetry/telemetryManager';
import { VoiceManager } from './voice/voiceManager';

export interface JarvisConfig {
    backendUrl: string;
    wsUrl: string;
    modelRouting: Record<string, string>;
    tokenBudget: number;
    voiceEnabled: boolean;
    wakeWord: string;
    autoSave: boolean;
    checkpointInterval: number;
    showTokenUsage: boolean;
    githubIntegration: boolean;
    githubToken: string;
}

export interface AgentStatus {
    name: string;
    status: 'idle' | 'running' | 'completed' | 'failed' | 'waiting';
    currentTask?: string;
    progress?: number;
}

export interface ToolCall {
    id: string;
    tool: string;
    input: any;
    output?: any;
    status: 'pending' | 'running' | 'completed' | 'failed';
    startTime: number;
    endTime?: number;
}

export interface ChatMessage {
    id: string;
    role: 'user' | 'assistant' | 'system' | 'tool';
    content: string;
    timestamp: number;
    toolCalls?: ToolCall[];
    metadata?: Record<string, any>;
}

export interface Checkpoint {
    id: string;
    timestamp: number;
    description: string;
    files: string[];
    state: any;
    tokenUsage: {
        input: number;
        output: number;
        total: number;
        cost: number;
    };
}

export class JarvisExtension {
    private context: vscode.ExtensionContext;
    private config: JarvisConfig;
    private ws: WebSocket | null = null;
    private reconnectAttempts = 0;
    private maxReconnectAttempts = 5;
    private reconnectDelay = 2000;

    // Providers
    private chatProvider: ChatViewProvider;
    private agentsProvider: AgentsViewProvider;
    private toolsProvider: ToolsViewProvider;
    private memoryProvider: MemoryViewProvider;
    private checkpointsProvider: CheckpointsViewProvider;
    public terminalProvider: TerminalViewProvider;
    private marketplaceProvider: MarketplaceViewProvider;

    // Managers
    public diffProvider: DiffProvider;
    private checkpointManager: CheckpointManager;
    private settingsManager: SettingsManager;
    private telemetryManager: TelemetryManager;
    private voiceManager: VoiceManager;

    // Status bar & timers
    private statusBarItem: vscode.StatusBarItem;
    private usageBarItem: vscode.StatusBarItem;
    private intervals: NodeJS.Timeout[] = [];
    private reconnectTimer: NodeJS.Timeout | null = null;

    // State
    private agents: Map<string, AgentStatus> = new Map();
    private tools: Map<string, ToolCall> = new Map();
    private chatHistory: ChatMessage[] = [];
    private checkpoints: Checkpoint[] = [];
    private activeTaskId: string | null = null;
    private tokenUsage = { input: 0, output: 0, total: 0, cost: 0 };

    constructor(context: vscode.ExtensionContext) {
        this.context = context;
        this.config = this.loadConfig();

        // Initialize providers
        this.chatProvider = new ChatViewProvider(context, this);
        this.agentsProvider = new AgentsViewProvider(context, this);
        this.toolsProvider = new ToolsViewProvider(context, this);
        this.memoryProvider = new MemoryViewProvider(context, this);
        this.checkpointsProvider = new CheckpointsViewProvider(context, this);
        this.terminalProvider = new TerminalViewProvider(context, this);
        this.marketplaceProvider = new MarketplaceViewProvider(context);

        // Initialize managers
        this.diffProvider = new DiffProvider(context, this);
        this.checkpointManager = new CheckpointManager(context, this);
        this.settingsManager = new SettingsManager(context, this);
        this.telemetryManager = new TelemetryManager(context, this);
        this.voiceManager = new VoiceManager(context, this);

        // Initialize status bar items once
        this.statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
        this.usageBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 99);
        this.context.subscriptions.push(this.statusBarItem, this.usageBarItem);

        // Register views
        this.registerViews();
        vscode.commands.executeCommand('setContext', 'jarvis-omega.active', true);

        // Register commands
        this.registerCommands();

        // Register event listeners
        this.registerEventListeners();

        // Connect to backend
        this.connect();

        // Load persisted state
        this.loadState();

        // Start periodic tasks
        this.startPeriodicTasks();

        console.log('JARVIS OMEGA extension activated');
    }

    public loadConfig(): JarvisConfig {
        const config = vscode.workspace.getConfiguration('jarvis-omega');
        return {
            backendUrl: config.get('backendUrl', 'http://localhost:8080'),
            wsUrl: config.get('wsUrl', 'ws://localhost:8080/ws'),
            modelRouting: config.get('modelRouting', {
                chat: 'llama3.3:latest',
                code: 'qwen2.5-coder:latest',
                reasoning: 'deepseek-r1:latest',
                fast: 'phi3.5:latest'
            }),
            tokenBudget: config.get('tokenBudget', 100000),
            voiceEnabled: config.get('voiceEnabled', true),
            wakeWord: config.get('wakeWord', 'Hey Jarvis'),
            autoSave: config.get('autoSave', true),
            checkpointInterval: config.get('checkpointInterval', 5),
            showTokenUsage: config.get('showTokenUsage', true),
            githubIntegration: config.get('githubIntegration', true),
            githubToken: config.get('githubToken', '')
        };
    }

    private registerViews(): void {
        // Register tree view providers
        this.context.subscriptions.push(
            vscode.window.registerTreeDataProvider('jarvis-omega.chat', this.chatProvider),
            vscode.window.registerTreeDataProvider('jarvis-omega.agents', this.agentsProvider),
            vscode.window.registerTreeDataProvider('jarvis-omega.tools', this.toolsProvider),
            vscode.window.registerTreeDataProvider('jarvis-omega.memory', this.memoryProvider),
            vscode.window.registerTreeDataProvider('jarvis-omega.checkpoints', this.checkpointsProvider),
            vscode.window.registerTreeDataProvider('jarvis-omega.terminal', this.terminalProvider)
        );

        // Register webview providers
        this.context.subscriptions.push(
            vscode.window.registerWebviewViewProvider(MarketplaceViewProvider.viewType, this.marketplaceProvider)
        );

        // Register diff provider
        this.context.subscriptions.push(
            vscode.workspace.registerTextDocumentContentProvider('jarvis-diff', this.diffProvider)
        );
    }

    private registerCommands(): void {
        const commands = [
            // Core commands
            vscode.commands.registerCommand('jarvis-omega.start', () => this.start()),
            vscode.commands.registerCommand('jarvis-omega.stop', () => this.stop()),
            vscode.commands.registerCommand('jarvis-omega.toggleSidebar', () => this.toggleSidebar()),
            vscode.commands.registerCommand('jarvis-omega.newChat', () => this.newChat()),
            vscode.commands.registerCommand('jarvis-omega.voiceCommand', () => this.voiceCommand()),
            vscode.commands.registerCommand('jarvis-omega.openSettings', () => this.openSettings()),
            vscode.commands.registerCommand('jarvis-omega.showCheckpoints', () => this.showCheckpoints()),
            vscode.commands.registerCommand('jarvis-omega.runAgent', (args) => this.runAgent(args)),
            vscode.commands.registerCommand('jarvis-omega.executeTool', (args) => this.executeTool(args)),

            // Chat commands
            vscode.commands.registerCommand('jarvis-omega.chat.sendMessage', (message) => this.sendMessage(message)),
            vscode.commands.registerCommand('jarvis-omega.chat.clear', () => this.clearChat()),
            vscode.commands.registerCommand('jarvis-omega.chat.export', () => this.exportChat()),

            // Agent commands
            vscode.commands.registerCommand('jarvis-omega.agents.select', (agent) => this.selectAgent(agent)),
            vscode.commands.registerCommand('jarvis-omega.agents.stop', (agent) => this.stopAgent(agent)),

            // Tool commands
            vscode.commands.registerCommand('jarvis-omega.tools.execute', (tool) => this.executeTool(tool)),
            vscode.commands.registerCommand('jarvis-omega.tools.configure', (tool) => this.configureTool(tool)),

            // Checkpoint commands
            vscode.commands.registerCommand('jarvis-omega.checkpoints.create', (desc) => this.createCheckpoint(desc)),
            vscode.commands.registerCommand('jarvis-omega.checkpoints.restore', (checkpoint) => this.restoreCheckpoint(checkpoint)),
            vscode.commands.registerCommand('jarvis-omega.checkpoints.delete', (checkpoint) => this.deleteCheckpoint(checkpoint)),
            vscode.commands.registerCommand('jarvis-omega.checkpoints.export', (checkpoint) => this.exportCheckpoint(checkpoint)),

            // Diff commands
            vscode.commands.registerCommand('jarvis-omega.diff.show', (file) => this.showDiff(file)),
            vscode.commands.registerCommand('jarvis-omega.diff.accept', (file) => this.acceptDiff(file)),
            vscode.commands.registerCommand('jarvis-omega.diff.reject', (file) => this.rejectDiff(file)),

            // Terminal commands
            vscode.commands.registerCommand('jarvis-omega.terminal.send', (command) => this.sendTerminalCommand(command)),
            vscode.commands.registerCommand('jarvis-omega.terminal.clear', () => this.clearTerminal()),

            // Voice commands
            vscode.commands.registerCommand('jarvis-omega.voice.startListening', () => this.voiceManager.startListening()),
            vscode.commands.registerCommand('jarvis-omega.voice.stopListening', () => this.voiceManager.stopListening()),
            vscode.commands.registerCommand('jarvis-omega.voice.setWakeWord', (word) => this.voiceManager.setWakeWord(word))
        ];

        this.context.subscriptions.push(...commands);
    }

    private registerEventListeners(): void {
        // Configuration changes
        this.context.subscriptions.push(
            vscode.workspace.onDidChangeConfiguration(e => {
                if (e.affectsConfiguration('jarvis-omega')) {
                    this.config = this.loadConfig();
                    this.onConfigChanged();
                }
            })
        );

        // Text document changes (for auto-checkpoint)
        this.context.subscriptions.push(
            vscode.workspace.onDidChangeTextDocument(e => {
                if (this.config.autoSave) {
                    this.checkpointManager.maybeCreateCheckpoint(e.document);
                }
            })
        );

        // Editor changes
        this.context.subscriptions.push(
            vscode.window.onDidChangeActiveTextEditor(editor => {
                if (editor) {
                    this.terminalProvider.setWorkingDirectory(editor.document.uri.fsPath);
                }
            })
        );
    }

    private connect(): void {
        if (this.ws) {
            this.ws.close();
        }

        try {
            this.ws = new WebSocket(this.config.wsUrl);

            this.ws.onopen = () => {
                console.log('Connected to JARVIS OMEGA backend');
                this.reconnectAttempts = 0;
                this.updateStatusBar('connected');
                this.authenticate();
            };

            this.ws.onmessage = (event) => {
                this.handleMessage(JSON.parse(event.data));
            };

            this.ws.onclose = () => {
                console.log('Disconnected from backend');
                this.updateStatusBar('disconnected');
                this.scheduleReconnect();
            };

            this.ws.onerror = (error) => {
                console.error('WebSocket error:', error);
            };
        } catch (error) {
            console.error('Failed to connect:', error);
            this.scheduleReconnect();
        }
    }

    private scheduleReconnect(): void {
        if (this.reconnectAttempts < this.maxReconnectAttempts) {
            this.reconnectAttempts++;
            const delay = this.reconnectDelay * Math.pow(2, this.reconnectAttempts - 1);
            setTimeout(() => this.connect(), delay);
        } else {
            vscode.window.showErrorMessage('JARVIS OMEGA: Failed to connect to backend after multiple attempts');
        }
    }

    private authenticate(): void {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify({
                type: 'auth',
                token: this.config.githubToken,
                client: 'vscode',
                version: '1.0.0'
            }));
        }
    }

    private handleMessage(message: any): void {
        switch (message.type) {
            case 'agent_status':
                this.updateAgentStatus(message.data);
                break;
            case 'tool_call':
                this.handleToolCall(message.data);
                break;
            case 'chat_message':
                this.addChatMessage(message.data);
                break;
            case 'checkpoint_created':
                this.addCheckpoint(message.data);
                break;
            case 'token_usage':
                this.updateTokenUsage(message.data);
                break;
            case 'task_started':
                this.onTaskStarted(message.data);
                break;
            case 'task_completed':
                this.onTaskCompleted(message.data);
                break;
            case 'task_failed':
                this.onTaskFailed(message.data);
                break;
            case 'voice_command':
                this.onVoiceCommand(message.data);
                break;
            case 'file_change':
                this.onFileChange(message.data);
                break;
            case 'terminal_output':
                this.terminalProvider.appendOutput(message.data);
                break;
            case 'error':
                this.showError(message.data);
                break;
        }
    }

    public send(type: string, data: any): void {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify({ type, data, id: uuidv4() }));
        }
    }

    // Public API methods

    async start(): Promise<void> {
        this.send('start', { config: this.config });
        vscode.window.showInformationMessage('JARVIS OMEGA started');
    }

    async stop(): Promise<void> {
        this.send('stop', {});
        vscode.window.showInformationMessage('JARVIS OMEGA stopped');
    }

    toggleSidebar(): void {
        vscode.commands.executeCommand('workbench.view.extension.jarvis-omega');
    }

    newChat(): void {
        this.chatHistory = [];
        this.chatProvider.refresh();
        this.send('chat_new', {});
    }

    async sendMessage(message: string): Promise<void> {
        const msg: ChatMessage = {
            id: uuidv4(),
            role: 'user',
            content: message,
            timestamp: Date.now()
        };
        this.chatHistory.push(msg);
        this.chatProvider.refresh();
        this.send('chat_message', { message });
    }

    async runAgent(args: any): Promise<void> {
        const agentName = args?.agent || await this.selectAgentPrompt();
        if (!agentName) return;

        const task = args?.task || await this.getTaskPrompt();
        if (!task) return;

        this.send('run_agent', { agent: agentName, task, context: this.getContext() });
    }

    async executeTool(args: any): Promise<void> {
        const toolName = args?.tool || await this.selectToolPrompt();
        if (!toolName) return;

        const input = args?.input || await this.getToolInputPrompt(toolName);
        if (!input) return;

        const toolCall: ToolCall = {
            id: uuidv4(),
            tool: toolName,
            input,
            status: 'pending',
            startTime: Date.now()
        };
        this.tools.set(toolCall.id, toolCall);
        this.toolsProvider.refresh();

        this.send('execute_tool', { tool: toolName, input, callId: toolCall.id });
    }

    // Event handlers

    private updateAgentStatus(data: any): void {
        this.agents.set(data.name, data);
        this.agentsProvider.refresh();
    }

    private handleToolCall(data: any): void {
        const toolCall = this.tools.get(data.callId);
        if (toolCall) {
            toolCall.status = data.status;
            toolCall.output = data.output;
            toolCall.endTime = data.endTime;
            this.toolsProvider.refresh();
        }
    }

    private addChatMessage(data: any): void {
        const msg: ChatMessage = {
            id: data.id || uuidv4(),
            role: data.role,
            content: data.content,
            timestamp: data.timestamp || Date.now(),
            toolCalls: data.toolCalls,
            metadata: data.metadata
        };
        this.chatHistory.push(msg);
        this.chatProvider.refresh();
    }

    private addCheckpoint(data: any): void {
        const checkpoint: Checkpoint = {
            id: data.id,
            timestamp: data.timestamp,
            description: data.description,
            files: data.files,
            state: data.state,
            tokenUsage: data.tokenUsage
        };
        this.checkpoints.push(checkpoint);
        this.checkpointsProvider.refresh();
    }

    private updateTokenUsage(data: any): void {
        this.tokenUsage = {
            input: this.tokenUsage.input + (data.input || 0),
            output: this.tokenUsage.output + (data.output || 0),
            total: this.tokenUsage.total + (data.total || 0),
            cost: this.tokenUsage.cost + (data.cost || 0)
        };
        this.telemetryManager.updateUsage(this.tokenUsage);
        this.updateStatusBarUsage();
    }

    private onTaskStarted(data: any): void {
        this.activeTaskId = data.taskId;
        this.updateStatusBar('running');
    }

    private onTaskCompleted(data: any): void {
        this.activeTaskId = null;
        this.updateStatusBar('connected');
        vscode.window.showInformationMessage(`Task completed: ${data.description}`);
    }

    private onTaskFailed(data: any): void {
        this.activeTaskId = null;
        this.updateStatusBar('error');
        vscode.window.showErrorMessage(`Task failed: ${data.error}`);
    }

    private onVoiceCommand(data: any): void {
        this.voiceManager.onCommand(data);
    }

    private onFileChange(data: any): void {
        // Handle file changes from backend
        if (data?.file) {
            this.checkpointManager.maybeCreateCheckpoint({ fileName: String(data.file) } as vscode.TextDocument);
        }
    }

    // UI helpers

    private updateStatusBar(status: 'connected' | 'disconnected' | 'running' | 'error'): void {
        this.statusBarItem.text = `$(sync~spin) JARVIS: ${status}`;
        this.statusBarItem.tooltip = 'JARVIS OMEGA Status';
        this.statusBarItem.show();
    }

    private updateStatusBarUsage(): void {
        if (this.config.showTokenUsage) {
            this.usageBarItem.text = `$(pulse) ${this.formatTokens(this.tokenUsage.total)} tokens • $${this.tokenUsage.cost.toFixed(4)}`;
            this.usageBarItem.tooltip = 'Token Usage';
            this.usageBarItem.show();
        } else {
            this.usageBarItem.hide();
        }
    }

    private formatTokens(tokens: number): string {
        if (tokens >= 1000000) return `${(tokens / 1000000).toFixed(1)}M`;
        if (tokens >= 1000) return `${(tokens / 1000).toFixed(1)}K`;
        return tokens.toString();
    }

    private async selectAgentPrompt(): Promise<string | undefined> {
        const agents = Array.from(this.agents.keys());
        return vscode.window.showQuickPick(agents, { placeHolder: 'Select agent' });
    }

    private async getTaskPrompt(): Promise<string | undefined> {
        return vscode.window.showInputBox({ placeHolder: 'Enter task description' });
    }

    private async selectToolPrompt(): Promise<string | undefined> {
        const tools = Array.from(this.tools.keys());
        return vscode.window.showQuickPick(tools, { placeHolder: 'Select tool' });
    }

    private async getToolInputPrompt(tool: string): Promise<any> {
        const input = await vscode.window.showInputBox({
            placeHolder: `Enter input for ${tool} (JSON)`
        });
        try {
            return input ? JSON.parse(input) : {};
        } catch {
            return { input };
        }
    }

    private getContext(): any {
        const editor = vscode.window.activeTextEditor;
        return {
            workspace: vscode.workspace.workspaceFolders?.[0]?.uri.fsPath,
            activeFile: editor?.document.uri.fsPath,
            selection: editor?.selection ? {
                start: editor.selection.start,
                end: editor.selection.end,
                text: editor.document.getText(editor.selection)
            } : null,
            language: editor?.document.languageId
        };
    }

    private onConfigChanged(): void {
        this.config = this.loadConfig();
        this.settingsManager.updateConfig(this.config);
        this.reconnect();
    }

    private reconnect(): void {
        this.reconnectAttempts = 0;
        this.connect();
    }

    // State persistence

    private loadState(): void {
        // Load chat history, checkpoints, etc. from global state
        const chatHistory = this.context.globalState.get<ChatMessage[]>('jarvis.chatHistory', []);
        this.chatHistory = chatHistory;

        const checkpoints = this.context.globalState.get<Checkpoint[]>('jarvis.checkpoints', []);
        this.checkpoints = checkpoints;

        const tokenUsage = this.context.globalState.get('jarvis.tokenUsage', { input: 0, output: 0, total: 0, cost: 0 });
        this.tokenUsage = tokenUsage;

        this.chatProvider.refresh();
        this.checkpointsProvider.refresh();
        this.updateStatusBarUsage();
    }

    private saveState(): void {
        this.context.globalState.update('jarvis.chatHistory', this.chatHistory);
        this.context.globalState.update('jarvis.checkpoints', this.checkpoints);
        this.context.globalState.update('jarvis.tokenUsage', this.tokenUsage);
    }

    private startPeriodicTasks(): void {
        // Save state periodically
        this.intervals.push(setInterval(() => this.saveState(), 30000));

        // Create periodic checkpoints
        this.intervals.push(setInterval(() => {
            if (this.config.autoSave && this.activeTaskId) {
                this.createCheckpoint('Auto-checkpoint');
            }
        }, this.config.checkpointInterval * 60000));

        // Send heartbeat
        this.intervals.push(setInterval(() => {
            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                this.ws.send(JSON.stringify({ type: 'ping' }));
            }
        }, 10000));
    }

    // Chat, Agent, Tool & Checkpoint helpers

    public clearChat(): void {
        this.chatHistory = [];
        this.chatProvider.refresh();
        this.send('chat_clear', {});
    }

    public async exportChat(): Promise<void> {
        const uri = await vscode.window.showSaveDialog({ filters: { JSON: ['json'] } });
        if (uri) {
            await vscode.workspace.fs.writeFile(uri, Buffer.from(JSON.stringify(this.chatHistory, null, 2)));
        }
    }

    public selectAgent(agent: string): void {
        this.send('agent_select', { agent });
    }

    public stopAgent(agent: string): void {
        this.send('agent_stop', { agent });
    }

    public async configureTool(tool: string): Promise<void> {
        const cfg = await vscode.window.showInputBox({ placeHolder: `Configuration JSON for ${tool}` });
        if (cfg) {
            this.send('tool_configure', { tool, config: cfg });
        }
    }

    public showCheckpoints(): void {
        vscode.commands.executeCommand('jarvis-omega.checkpoints.focus');
    }

    public exportCheckpoint(checkpoint: Checkpoint): void {
        this.send('checkpoint_export', { checkpointId: checkpoint?.id });
    }

    // Checkpoint management

    async createCheckpoint(description?: string): Promise<void> {
        this.send('create_checkpoint', { description: description || 'Manual checkpoint' });
    }

    async restoreCheckpoint(checkpoint: Checkpoint): Promise<void> {
        this.send('restore_checkpoint', { checkpointId: checkpoint.id });
    }

    async deleteCheckpoint(checkpoint: Checkpoint): Promise<void> {
        this.checkpoints = this.checkpoints.filter(c => c.id !== checkpoint.id);
        this.checkpointsProvider.refresh();
        this.send('delete_checkpoint', { checkpointId: checkpoint.id });
    }

    async showDiff(file: string): Promise<void> {
        this.diffProvider.showDiff(file);
    }

    async acceptDiff(file: string): Promise<void> {
        this.diffProvider.acceptDiff(file);
    }

    async rejectDiff(file: string): Promise<void> {
        this.diffProvider.rejectDiff(file);
    }

    // Terminal

    async sendTerminalCommand(command: string): Promise<void> {
        this.terminalProvider.sendCommand(command);
        this.send('terminal_command', { command });
    }

    async clearTerminal(): Promise<void> {
        this.terminalProvider.clear();
    }

    // Voice

    async voiceCommand(): Promise<void> {
        if (this.config.voiceEnabled) {
            await this.voiceManager.startListening();
        }
    }

    // Settings

    async openSettings(): Promise<void> {
        this.settingsManager.open();
    }

    // Error handling

    private showError(data: any): void {
        vscode.window.showErrorMessage(`JARVIS OMEGA: ${data.message}`);
    }

    // Cleanup

    dispose(): void {
        this.saveState();
        for (const timer of this.intervals) {
            clearInterval(timer);
        }
        this.intervals = [];
        if (this.reconnectTimer) {
            clearTimeout(this.reconnectTimer);
            this.reconnectTimer = null;
        }
        if (this.ws) {
            this.ws.close();
            this.ws = null;
        }
    }
}

// Export activation function
export function activate(context: vscode.ExtensionContext): void {
    const extension = new JarvisExtension(context);
    context.subscriptions.push({ dispose: () => extension.dispose() });
}

export function deactivate(): void {
    // Cleanup on deactivation
}