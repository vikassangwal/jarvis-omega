/**
 * JARVIS OMEGA - Tools View Provider
 * Sidebar view for managing and executing tools
 */

import * as vscode from 'vscode';
import { JarvisExtension, ToolCall } from '../extension';

export class ToolsViewProvider implements vscode.TreeDataProvider<ToolItem> {
    private _onDidChangeTreeData: vscode.EventEmitter<ToolItem | undefined | null | void> = new vscode.EventEmitter<ToolItem | undefined | null | void>();
    readonly onDidChangeTreeData: vscode.Event<ToolItem | undefined | null | void> = this._onDidChangeTreeData.event;

    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    refresh(): void {
        this._onDidChangeTreeData.fire();
    }

    getTreeItem(element: ToolItem): vscode.TreeItem {
        return element;
    }

    getChildren(element?: ToolItem): Thenable<ToolItem[]> {
        if (!element) {
            return Promise.resolve(this.getToolItems());
        }
        return Promise.resolve([]);
    }

    private getToolItems(): ToolItem[] {
        // Built-in tools + recent tool calls
        const builtInTools = [
            { name: 'browser_goto', description: 'Navigate to URL', category: 'browser' },
            { name: 'browser_click', description: 'Click element', category: 'browser' },
            { name: 'browser_type', description: 'Type text', category: 'browser' },
            { name: 'browser_scrape', description: 'Scrape page', category: 'browser' },
            { name: 'browser_screenshot', description: 'Take screenshot', category: 'browser' },
            { name: 'github_repo_get', description: 'Get repository', category: 'github' },
            { name: 'github_issue_create', description: 'Create issue', category: 'github' },
            { name: 'github_pr_create', description: 'Create PR', category: 'github' },
            { name: 'sandbox_execute', description: 'Execute code', category: 'sandbox' },
            { name: 'test_run', description: 'Run tests', category: 'test' },
            { name: 'code_search', description: 'Search code', category: 'memory' },
            { name: 'ast_analyze', description: 'Analyze AST', category: 'analysis' },
            { name: 'dependency_graph', description: 'Dependency graph', category: 'analysis' },
        ];

        // Add recent tool calls
        const recentCalls = Array.from(this.extension['tools'] || new Map())
            .slice(-10)
            .map(([id, call]) => ({
                name: `${call.tool} (${call.status})`,
                description: `${call.tool} • ${new Date(call.startTime).toLocaleTimeString()}`,
                category: 'recent',
                call
            }));

        return [
            ...builtInTools.map(t => new ToolItem(t.name, t.description, t.category, this.extension)),
            ...recentCalls.map(t => new ToolItem(t.name, t.description, t.category, this.extension, t.call))
        ];
    }
}

class ToolItem extends vscode.TreeItem {
    constructor(
        public readonly name: string,
        public readonly description: string,
        public readonly category: string,
        private extension: JarvisExtension,
        public readonly call?: ToolCall
    ) {
        super(name, vscode.TreeItemCollapsibleState.Collapsed);

        this.tooltip = `${name}: ${description}`;
        this.description = category;

        // Category icons
        const categoryIcons: Record<string, string> = {
            browser: 'globe',
            github: 'github',
            sandbox: 'terminal',
            test: 'beaker',
            memory: 'database',
            analysis: 'graph',
            recent: 'history'
        };

        this.iconPath = new vscode.ThemeIcon(categoryIcons[category] || 'tool');

        // Context menu
        this.contextValue = call ? 'toolCall' : 'tool';

        // Command
        if (!call) {
            this.command = {
                command: 'jarvis-omega.tools.execute',
                title: 'Execute Tool',
                arguments: [{ tool: name }]
            };
        } else {
            this.command = {
                command: 'jarvis-omega.tools.showResult',
                title: 'Show Result',
                arguments: [call]
            };
        }
    }
}

export function registerToolCommands(context: vscode.ExtensionContext, extension: JarvisExtension): void {
    context.subscriptions.push(
        vscode.commands.registerCommand('jarvis-omega.tools.execute', async (args: { tool: string }) => {
            const input = await vscode.window.showInputBox({
                placeHolder: `Enter input for ${args.tool} (JSON)`,
                prompt: `Tool: ${args.tool}`
            });

            if (input !== undefined) {
                try {
                    const parsed = input ? JSON.parse(input) : {};
                    await extension.executeTool({ tool: args.tool, input: parsed });
                } catch {
                    await extension.executeTool({ tool: args.tool, input: { raw: input } });
                }
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.tools.showResult', (call: ToolCall) => {
            showToolResultPanel(call, extension);
        }),

        vscode.commands.registerCommand('jarvis-omega.tools.configure', (tool: string) => {
            vscode.window.showInformationMessage(`Configure ${tool} - coming soon`);
        }),

        vscode.commands.registerCommand('jarvis-omega.tools.refresh', () => {
            // Auto-refresh via WebSocket
        })
    );
}

function showToolResultPanel(call: ToolCall, extension: JarvisExtension): void {
    const panel = vscode.window.createWebviewPanel(
        'jarvisToolResult',
        `Tool Result: ${call.tool}`,
        vscode.ViewColumn.Two,
        { enableScripts: true }
    );

    panel.webview.html = getToolResultHtml(call);
}

function getToolResultHtml(call: ToolCall): string {
    const statusColors: Record<string, string> = {
        pending: '#FFA500',
        running: '#007ACC',
        completed: '#4EC9B0',
        failed: '#F14C4C'
    };

    const color = statusColors[call.status] || '#FFFFFF';

    return `<!DOCTYPE html>
<html>
<head>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            padding: 20px;
            line-height: 1.6;
            color: var(--vscode-foreground);
            background: var(--vscode-editor-background);
        }
        .header {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 16px;
            padding-bottom: 16px;
            border-bottom: 1px solid var(--vscode-panel-border);
        }
        .tool-name {
            font-size: 18px;
            font-weight: 600;
        }
        .status {
            background: ${color};
            color: white;
            padding: 4px 12px;
            border-radius: 12px;
            font-size: 12px;
            font-weight: 600;
            text-transform: uppercase;
        }
        .meta {
            color: var(--vscode-descriptionForeground);
            font-size: 12px;
            margin-top: 4px;
        }
        .section {
            margin-top: 20px;
        }
        .section-title {
            font-weight: 600;
            margin-bottom: 8px;
            color: var(--vscode-foreground);
        }
        .json {
            background: var(--vscode-textCodeBlock-background);
            padding: 12px;
            border-radius: 6px;
            font-family: monospace;
            font-size: 13px;
            white-space: pre-wrap;
            overflow-x: auto;
        }
    </style>
</head>
<body>
    <div class="header">
        <span class="tool-name">${escapeHtml(call.tool)}</span>
        <span class="status">${call.status}</span>
    </div>
    <div class="meta">Started: ${new Date(call.startTime).toLocaleString()}${call.endTime ? ` • Ended: ${new Date(call.endTime).toLocaleString()}` : ''} • ID: ${call.id}</div>

    <div class="section">
        <div class="section-title">Input</div>
        <div class="json">${escapeHtml(JSON.stringify(call.input, null, 2))}</div>
    </div>

    ${call.output ? `
    <div class="section">
        <div class="section-title">Output</div>
        <div class="json">${escapeHtml(JSON.stringify(call.output, null, 2))}</div>
    </div>
    ` : ''}
</body>
</html>`;
}

function escapeHtml(text: string): string {
    return text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}