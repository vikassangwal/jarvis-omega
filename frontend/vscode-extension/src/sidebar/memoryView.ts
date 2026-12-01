/**
 * JARVIS OMEGA - Memory View Provider
 * Sidebar view for browsing and managing agent memory tiers
 */

import * as vscode from 'vscode';
import { JarvisExtension } from '../extension';

export class MemoryViewProvider implements vscode.TreeDataProvider<MemoryItem> {
    private _onDidChangeTreeData: vscode.EventEmitter<MemoryItem | undefined | null | void> = new vscode.EventEmitter<MemoryItem | undefined | null | void>();
    readonly onDidChangeTreeData: vscode.Event<MemoryItem | undefined | null | void> = this._onDidChangeTreeData.event;

    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    refresh(): void {
        this._onDidChangeTreeData.fire();
    }

    getTreeItem(element: MemoryItem): vscode.TreeItem {
        return element;
    }

    getChildren(element?: MemoryItem): Thenable<MemoryItem[]> {
        if (!element) {
            return Promise.resolve(this.getMemoryTiers());
        }
        if (element.tier) {
            return Promise.resolve(this.getTierItems(element.tier));
        }
        return Promise.resolve([]);
    }

    private getMemoryTiers(): MemoryItem[] {
        const tiers = [
            { id: 'short_term', name: 'Short-term (RAM)', icon: 'memory', description: 'Current conversation context' },
            { id: 'working', name: 'Working (Task)', icon: 'briefcase', description: 'Active task context' },
            { id: 'episodic', name: 'Episodic (Mem0)', icon: 'history', description: 'Past experiences & episodes' },
            { id: 'semantic', name: 'Semantic (ChromaDB)', icon: 'database', description: 'Vector embeddings & knowledge' },
            { id: 'graph', name: 'Graph (Neo4j)', icon: 'graph', description: 'Relationships & connections' },
            { id: 'procedural', name: 'Procedural (Skills)', icon: 'tools', description: 'Learned procedures & skills' },
            { id: 'reflective', name: 'Reflective (Self)', icon: 'lightbulb', description: 'Self-improvement & insights' }
        ];

        return tiers.map(t => new MemoryItem(t.id, t.name, t.icon, t.description, this.extension, true));
    }

    private getTierItems(tier: string): MemoryItem[] {
        // In a real implementation, this would fetch from backend
        // For now, return mock items
        const mockItems: Record<string, MemoryItem[]> = {
            short_term: [
                new MemoryItem('msg_1', 'User: "Fix the login bug"', 'comment', '2 min ago', this.extension),
                new MemoryItem('msg_2', 'Agent: "Analyzing login flow..."', 'robot', '1 min ago', this.extension),
            ],
            working: [
                new MemoryItem('task_1', 'Fix authentication bug', 'tasklist', 'In progress', this.extension),
                new MemoryItem('ctx_1', 'Auth module: src/auth/', 'folder', 'Active context', this.extension),
            ],
            episodic: [
                new MemoryItem('ep_1', 'Fixed payment processing bug', 'check', '3 days ago', this.extension),
                new MemoryItem('ep_2', 'Refactored user service', 'check', '1 week ago', this.extension),
            ],
            semantic: [
                new MemoryItem('vec_1', 'payment processing functions', 'search', '15 matches', this.extension),
                new MemoryItem('vec_2', 'authentication patterns', 'search', '8 matches', this.extension),
            ],
            graph: [
                new MemoryItem('rel_1', 'User → hasRole → Admin', 'graph', '5 connections', this.extension),
                new MemoryItem('rel_2', 'PaymentService → dependsOn → Stripe', 'graph', '3 connections', this.extension),
            ],
            procedural: [
                new MemoryItem('skill_1', 'create_rest_api', 'tool', 'Learned 2 days ago', this.extension),
                new MemoryItem('skill_2', 'write_unit_tests', 'tool', 'Learned 1 week ago', this.extension),
            ],
            reflective: [
                new MemoryItem('insight_1', 'Pattern: Always validate input early', 'lightbulb', 'High confidence', this.extension),
                new MemoryItem('insight_2', 'Improvement: Use connection pooling', 'lightbulb', 'Medium confidence', this.extension),
            ]
        };

        return mockItems[tier] || [];
    }
}

class MemoryItem extends vscode.TreeItem {
    constructor(
        public readonly id: string,
        public readonly label: string,
        public readonly icon: string,
        public readonly description: string,
        private extension: JarvisExtension,
        public readonly tier?: boolean
    ) {
        super(label, tier ? vscode.TreeItemCollapsibleState.Collapsed : vscode.TreeItemCollapsibleState.None);

        this.tooltip = `${label}${tier ? ' (tier)' : ''}`;
        this.description = tier ? undefined : description;
        this.iconPath = new vscode.ThemeIcon(icon);
        this.contextValue = tier ? 'memoryTier' : 'memoryItem';

        if (!tier) {
            this.command = {
                command: 'jarvis-omega.memory.showDetail',
                title: 'Show Detail',
                arguments: [id, tier]
            };
        }
    }
}

export function registerMemoryCommands(context: vscode.ExtensionContext, extension: JarvisExtension): void {
    context.subscriptions.push(
        vscode.commands.registerCommand('jarvis-omega.memory.search', async () => {
            const query = await vscode.window.showInputBox({ placeHolder: 'Search memory...' });
            if (query) {
                // Send search to backend
                extension.send('memory_search', { query });
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.memory.showDetail', (id: string, tier?: string) => {
            showMemoryDetail(id, tier, extension);
        }),

        vscode.commands.registerCommand('jarvis-omega.memory.clear', async (tier: string) => {
            const confirm = await vscode.window.showWarningMessage(`Clear ${tier} memory?`, 'Yes', 'No');
            if (confirm === 'Yes') {
                extension.send('memory_clear', { tier });
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.memory.export', async (tier: string) => {
            const uri = await vscode.window.showSaveDialog({ defaultUri: vscode.Uri.file(`jarvis-memory-${tier}.json`) });
            if (uri) {
                extension.send('memory_export', { tier, path: uri.fsPath });
            }
        })
    );
}

function showMemoryDetail(id: string, tier: string | undefined, extension: JarvisExtension): void {
    const panel = vscode.window.createWebviewPanel(
        'jarvisMemoryDetail',
        `Memory Detail: ${id}`,
        vscode.ViewColumn.Two,
        { enableScripts: true }
    );

    panel.webview.html = `<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; padding: 20px; color: var(--vscode-foreground); background: var(--vscode-editor-background); }
        .header { margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--vscode-panel-border); }
        .detail { white-space: pre-wrap; font-family: monospace; font-size: 13px; }
    </style>
</head>
<body>
    <div class="header">
        <h2>Memory Item: ${id}</h2>
        <span style="color: var(--vscode-descriptionForeground);">Tier: ${tier || 'item'}</span>
    </div>
    <div class="detail">Loading...</div>
</body>
</html>`;
}