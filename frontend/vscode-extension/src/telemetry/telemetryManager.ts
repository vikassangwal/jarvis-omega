/**
 * JARVIS OMEGA - Telemetry Manager
 * Tracks token usage, costs, and performance metrics
 */

import * as vscode from 'vscode';
import { JarvisExtension } from '../extension';

export interface TokenUsage {
    input: number;
    output: number;
    total: number;
    cost: number;
}

export interface SessionMetrics {
    sessionId: string;
    startTime: number;
    endTime?: number;
    totalTokens: TokenUsage;
    toolCalls: number;
    agentsRun: number;
    tasksCompleted: number;
    tasksFailed: number;
    checkpointsCreated: number;
}

export class TelemetryManager {
    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;
    private currentSession: SessionMetrics | null = null;
    private statusBarItem: vscode.StatusBarItem;
    private usageHistory: TokenUsage[] = [];

    // Model pricing (per 1M tokens)
    private readonly MODEL_PRICING: Record<string, { input: number; output: number }> = {
        'llama3.3:latest': { input: 0, output: 0 },
        'deepseek-r1:latest': { input: 0, output: 0 },
        'qwen2.5-coder:latest': { input: 0, output: 0 },
        'phi3.5:latest': { input: 0, output: 0 },
        'mistral-nemo:latest': { input: 0, output: 0 },
        'gpt-4o': { input: 5.00, output: 15.00 },
        'gpt-4o-mini': { input: 0.15, output: 0.60 },
        'gpt-4-turbo': { input: 10.00, output: 30.00 },
        'claude-3-5-sonnet-20241022': { input: 3.00, output: 15.00 },
        'claude-3-5-haiku-20241022': { input: 1.00, output: 5.00 },
        'claude-3-opus-20240229': { input: 15.00, output: 75.00 },
    };

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;

        // Create status bar item
        this.statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 99);
        this.statusBarItem.command = 'jarvis-omega.telemetry.showDetails';
        this.context.subscriptions.push(this.statusBarItem);

        // Load history
        this.loadHistory();

        // Register command
        this.context.subscriptions.push(
            vscode.commands.registerCommand('jarvis-omega.telemetry.showDetails', () => this.showDetails())
        );
    }

    startSession(): void {
        this.currentSession = {
            sessionId: `session_${Date.now()}`,
            startTime: Date.now(),
            totalTokens: { input: 0, output: 0, total: 0, cost: 0 },
            toolCalls: 0,
            agentsRun: 0,
            tasksCompleted: 0,
            tasksFailed: 0,
            checkpointsCreated: 0
        };
    }

    endSession(): void {
        if (this.currentSession) {
            this.currentSession.endTime = Date.now();
            this.saveSession(this.currentSession);
            this.currentSession = null;
        }
    }

    updateUsage(usage: TokenUsage): void {
        if (this.currentSession) {
            this.currentSession.totalTokens = usage;
        }
        this.updateStatusBar(usage);
    }

    incrementToolCalls(): void {
        if (this.currentSession) {
            this.currentSession.toolCalls++;
        }
    }

    incrementAgentsRun(): void {
        if (this.currentSession) {
            this.currentSession.agentsRun++;
        }
    }

    incrementTasksCompleted(): void {
        if (this.currentSession) {
            this.currentSession.tasksCompleted++;
        }
    }

    incrementTasksFailed(): void {
        if (this.currentSession) {
            this.currentSession.tasksFailed++;
        }
    }

    incrementCheckpointsCreated(): void {
        if (this.currentSession) {
            this.currentSession.checkpointsCreated++;
        }
    }

    private updateStatusBar(usage: TokenUsage): void {
        const config = this.extension['config'];
        if (!config.showTokenUsage) {
            this.statusBarItem.hide();
            return;
        }

        const totalK = (usage.total / 1000).toFixed(1);
        const costStr = usage.cost > 0 ? ` • $${usage.cost.toFixed(4)}` : '';

        this.statusBarItem.text = `$(pulse) ${totalK}K tokens${costStr}`;
        this.statusBarItem.tooltip = `Token Usage: ${usage.input.toLocaleString()} in / ${usage.output.toLocaleString()} out • Total: ${usage.total.toLocaleString()} • Cost: $${usage.cost.toFixed(6)}`;
        this.statusBarItem.show();
    }

    private calculateCost(model: string, inputTokens: number, outputTokens: number): number {
        const pricing = this.MODEL_PRICING[model] || { input: 0, output: 0 };
        return (inputTokens / 1_000_000) * pricing.input + (outputTokens / 1_000_000) * pricing.output;
    }

    private loadHistory(): void {
        this.usageHistory = this.context.globalState.get<TokenUsage[]>('jarvis.telemetry.history', []);
    }

    private saveSession(session: SessionMetrics): void {
        const sessions = this.context.globalState.get<SessionMetrics[]>('jarvis.telemetry.sessions', []);
        sessions.push(session);
        // Keep last 100 sessions
        if (sessions.length > 100) {
            sessions.shift();
        }
        this.context.globalState.update('jarvis.telemetry.sessions', sessions);
    }

    private saveHistory(): void {
        this.context.globalState.update('jarvis.telemetry.history', this.usageHistory);
    }

    async showDetails(): Promise<void> {
        const sessions = this.context.globalState.get<SessionMetrics[]>('jarvis.telemetry.sessions', []);

        const panel = vscode.window.createWebviewPanel(
            'jarvisTelemetry',
            'JARVIS OMEGA - Telemetry',
            vscode.ViewColumn.One,
            { enableScripts: true }
        );

        panel.webview.html = this.getTelemetryHtml(sessions);
    }

    private getTelemetryHtml(sessions: SessionMetrics[]): string {
        // Calculate totals
        const totalTokens = sessions.reduce((sum, s) => sum + s.totalTokens.total, 0);
        const totalCost = sessions.reduce((sum, s) => sum + s.totalTokens.cost, 0);
        const totalToolCalls = sessions.reduce((sum, s) => sum + s.toolCalls, 0);
        const totalTasks = sessions.reduce((sum, s) => sum + s.tasksCompleted + s.tasksFailed, 0);
        const successRate = totalTasks > 0
            ? sessions.reduce((sum, s) => sum + s.tasksCompleted, 0) / totalTasks * 100
            : 0;

        // Recent sessions (last 10)
        const recent = sessions.slice(-10).reverse();

        return `<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; padding: 20px; color: var(--vscode-foreground); background: var(--vscode-editor-background); max-width: 1000px; margin: 0 auto; }
        .header { margin-bottom: 32px; }
        .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 32px; }
        .stat { padding: 20px; background: var(--vscode-editor-background); border: 1px solid var(--vscode-panel-border); border-radius: 8px; }
        .stat-label { font-size: 12px; color: var(--vscode-descriptionForeground); text-transform: uppercase; margin-bottom: 4px; }
        .stat-value { font-size: 28px; font-weight: 600; }
        .stat-value.cost { color: #F14C4C; }
        .stat-value.success { color: #4EC9B0; }
        table { width: 100%; border-collapse: collapse; margin-top: 16px; }
        th, td { padding: 12px; text-align: left; border-bottom: 1px solid var(--vscode-panel-border); }
        th { font-weight: 600; color: var(--vscode-descriptionForeground); font-size: 12px; text-transform: uppercase; }
        tr:hover { background: var(--vscode-list-hoverBackground); }
        .session-id { font-family: monospace; font-size: 12px; }
        .duration { color: var(--vscode-descriptionForeground); }
    </style>
</head>
<body>
    <div class="header">
        <h1>Telemetry Dashboard</h1>
        <p style="color: var(--vscode-descriptionForeground);">Token usage, costs, and performance metrics</p>
    </div>

    <div class="stats">
        <div class="stat">
            <div class="stat-label">Total Tokens</div>
            <div class="stat-value">${(totalTokens / 1000).toFixed(1)}K</div>
        </div>
        <div class="stat">
            <div class="stat-label">Total Cost</div>
            <div class="stat-value cost">$${totalCost.toFixed(4)}</div>
        </div>
        <div class="stat">
            <div class="stat-label">Tool Calls</div>
            <div class="stat-value">${totalToolCalls.toLocaleString()}</div>
        </div>
        <div class="stat">
            <div class="stat-label">Success Rate</div>
            <div class="stat-value success">${successRate.toFixed(1)}%</div>
        </div>
        <div class="stat">
            <div class="stat-label">Sessions</div>
            <div class="stat-value">${sessions.length}</div>
        </div>
        <div class="stat">
            <div class="stat-label">Checkpoints</div>
            <div class="stat-value">${sessions.reduce((sum, s) => sum + s.checkpointsCreated, 0)}</div>
        </div>
    </div>

    <h2>Recent Sessions</h2>
    <table>
        <thead>
            <tr>
                <th>Session ID</th>
                <th>Date</th>
                <th>Duration</th>
                <th>Tokens</th>
                <th>Cost</th>
                <th>Tools</th>
                <th>Agents</th>
                <th>Tasks</th>
                <th>Checkpoints</th>
            </tr>
        </thead>
        <tbody>
            ${recent.map(s => `
                <tr>
                    <td class="session-id">${s.sessionId}</td>
                    <td>${new Date(s.startTime).toLocaleString()}</td>
                    <td class="duration">${s.endTime ? ((s.endTime - s.startTime) / 1000 / 60).toFixed(1) + 'm' : 'Active'}</td>
                    <td>${(s.totalTokens.total / 1000).toFixed(1)}K</td>
                    <td>$${s.totalTokens.cost.toFixed(4)}</td>
                    <td>${s.toolCalls}</td>
                    <td>${s.agentsRun}</td>
                    <td>${s.tasksCompleted}/${s.tasksCompleted + s.tasksFailed}</td>
                    <td>${s.checkpointsCreated}</td>
                </tr>
            `).join('')}
        </tbody>
    </table>
</body>
</html>`;
    }
}