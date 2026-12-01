/**
 * JARVIS OMEGA - Agents View Provider
 * Sidebar view for managing and monitoring agents
 */

import * as vscode from 'vscode';
import { JarvisExtension, AgentStatus } from '../extension';

export class AgentsViewProvider implements vscode.TreeDataProvider<AgentItem> {
    private _onDidChangeTreeData: vscode.EventEmitter<AgentItem | undefined | null | void> = new vscode.EventEmitter<AgentItem | undefined | null | void>();
    readonly onDidChangeTreeData: vscode.Event<AgentItem | undefined | null | void> = this._onDidChangeTreeData.event;

    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    refresh(): void {
        this._onDidChangeTreeData.fire();
    }

    getTreeItem(element: AgentItem): vscode.TreeItem {
        return element;
    }

    getChildren(element?: AgentItem): Thenable<AgentItem[]> {
        if (!element) {
            return Promise.resolve(this.getAgentItems());
        }
        return Promise.resolve([]);
    }

    private getAgentItems(): AgentItem[] {
        const agents = this.extension['agents'] || new Map();
        return Array.from(agents.entries()).map(([name, status]) => new AgentItem(name, status, this.extension));
    }
}

class AgentItem extends vscode.TreeItem {
    constructor(
        public readonly name: string,
        public readonly status: AgentStatus,
        private extension: JarvisExtension
    ) {
        super(name, vscode.TreeItemCollapsibleState.Collapsed);

        this.tooltip = `${name}: ${status.status} ${status.currentTask ? `- ${status.currentTask}` : ''}`;
        this.description = status.currentTask || '';

        // Set icon based on status
        switch (status.status) {
            case 'idle':
                this.iconPath = new vscode.ThemeIcon('circle-outline');
                break;
            case 'running':
                this.iconPath = new vscode.ThemeIcon('sync~spin');
                break;
            case 'completed':
                this.iconPath = new vscode.ThemeIcon('check');
                break;
            case 'failed':
                this.iconPath = new vscode.ThemeIcon('error');
                break;
            case 'waiting':
                this.iconPath = new vscode.ThemeIcon('clock');
                break;
        }

        // Progress bar for running agents
        if (status.status === 'running' && status.progress !== undefined) {
            this.description += ` (${Math.round(status.progress)}%)`;
        }

        // Context menu
        this.contextValue = 'agent';

        // Command
        this.command = {
            command: 'jarvis-omega.agents.select',
            title: 'Select Agent',
            arguments: [name]
        };
    }
}

export function registerAgentCommands(context: vscode.ExtensionContext, extension: JarvisExtension): void {
    context.subscriptions.push(
        vscode.commands.registerCommand('jarvis-omega.agents.select', (agentName: string) => {
            extension.selectAgent(agentName);
        }),

        vscode.commands.registerCommand('jarvis-omega.agents.stop', (agentName: string) => {
            extension.stopAgent(agentName);
        }),

        vscode.commands.registerCommand('jarvis-omega.agents.run', async () => {
            const agents = Array.from(extension['agents'].keys());
            const selected = await vscode.window.showQuickPick(agents, { placeHolder: 'Select agent to run' });
            if (selected) {
                const task = await vscode.window.showInputBox({ placeHolder: 'Enter task for agent' });
                if (task) {
                    await extension.runAgent({ agent: selected, task });
                }
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.agents.refresh', () => {
            // Refresh is automatic via WebSocket
        })
    );
}