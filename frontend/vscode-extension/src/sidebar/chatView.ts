/**
 * JARVIS OMEGA - Chat View Provider
 * Sidebar chat interface with message history, input, and tool call display
 */

import * as vscode from 'vscode';
import { JarvisExtension, ChatMessage, ToolCall } from '../extension';

export class ChatViewProvider implements vscode.TreeDataProvider<ChatItem> {
    private _onDidChangeTreeData: vscode.EventEmitter<ChatItem | undefined | null | void> = new vscode.EventEmitter<ChatItem | undefined | null | void>();
    readonly onDidChangeTreeData: vscode.Event<ChatItem | undefined | null | void> = this._onDidChangeTreeData.event;

    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    refresh(): void {
        this._onDidChangeTreeData.fire();
    }

    getTreeItem(element: ChatItem): vscode.TreeItem {
        return element;
    }

    getChildren(element?: ChatItem): Thenable<ChatItem[]> {
        if (!element) {
            // Root level - show chat messages
            return Promise.resolve(this.getChatItems());
        }
        return Promise.resolve([]);
    }

    private getChatItems(): ChatItem[] {
        const messages = this.extension['chatHistory'] || [];
        return messages.map((msg, index) => new ChatItem(msg, index, this.extension));
    }

    // Message input handling
    async showInput(): Promise<void> {
        const input = await vscode.window.showInputBox({
            placeHolder: 'Ask JARVIS...',
            prompt: 'Enter your message'
        });

        if (input) {
            await this.extension.sendMessage(input);
        }
    }

    async clearChat(): Promise<void> {
        const confirm = await vscode.window.showWarningMessage(
            'Clear chat history?',
            'Yes', 'No'
        );
        if (confirm === 'Yes') {
            this.extension['chatHistory'] = [];
            this.refresh();
        }
    }

    async exportChat(): Promise<void> {
        const messages = this.extension['chatHistory'] || [];
        const content = messages.map(m => `[${m.role.toUpperCase()}] ${m.content}`).join('\n\n');

        const uri = await vscode.window.showSaveDialog({
            defaultUri: vscode.Uri.file('jarvis-chat-export.md'),
            filters: { 'Markdown': ['md'], 'Text': ['txt'] }
        });

        if (uri) {
            await vscode.workspace.fs.writeFile(uri, Buffer.from(content, 'utf8'));
            vscode.window.showInformationMessage('Chat exported successfully');
        }
    }
}

class ChatItem extends vscode.TreeItem {
    constructor(
        public readonly message: ChatMessage,
        public readonly index: number,
        private extension: JarvisExtension
    ) {
        super(message.content.substring(0, 100) + (message.content.length > 100 ? '...' : ''), vscode.TreeItemCollapsibleState.Collapsed);

        this.tooltip = message.content;
        this.description = `${message.role} • ${new Date(message.timestamp).toLocaleTimeString()}`;

        // Set icon based on role
        switch (message.role) {
            case 'user':
                this.iconPath = new vscode.ThemeIcon('account');
                break;
            case 'assistant':
                this.iconPath = new vscode.ThemeIcon('robot');
                break;
            case 'tool':
                this.iconPath = new vscode.ThemeIcon('tools');
                break;
            case 'system':
                this.iconPath = new vscode.ThemeIcon('gear');
                break;
        }

        // Context menu
        this.contextValue = 'chatMessage';

        // Command to show full message
        this.command = {
            command: 'jarvis-omega.chat.showMessage',
            title: 'Show Message',
            arguments: [message]
        };
    }
}

// Register additional commands
export function registerChatCommands(context: vscode.ExtensionContext, extension: JarvisExtension): void {
    context.subscriptions.push(
        vscode.commands.registerCommand('jarvis-omega.chat.showMessage', (message: ChatMessage) => {
            showMessagePanel(message, extension);
        }),

        vscode.commands.registerCommand('jarvis-omega.chat.showInput', () => {
            const provider = new ChatViewProvider(context, extension);
            provider.showInput();
        }),

        vscode.commands.registerCommand('jarvis-omega.chat.clear', () => {
            const provider = new ChatViewProvider(context, extension);
            provider.clearChat();
        }),

        vscode.commands.registerCommand('jarvis-omega.chat.export', () => {
            const provider = new ChatViewProvider(context, extension);
            provider.exportChat();
        })
    );
}

function showMessagePanel(message: ChatMessage, extension: JarvisExtension): void {
    const panel = vscode.window.createWebviewPanel(
        'jarvisChatMessage',
        `Message from ${message.role}`,
        vscode.ViewColumn.Two,
        { enableScripts: true }
    );

    panel.webview.html = getMessageHtml(message);
}

function getMessageHtml(message: ChatMessage): string {
    const roleColors: Record<string, string> = {
        user: '#007ACC',
        assistant: '#4EC9B0',
        tool: '#DCDCAA',
        system: '#808080'
    };

    const color = roleColors[message.role] || '#FFFFFF';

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
        .role {
            background: ${color};
            color: white;
            padding: 4px 12px;
            border-radius: 12px;
            font-size: 12px;
            font-weight: 600;
            text-transform: uppercase;
        }
        .timestamp {
            color: var(--vscode-descriptionForeground);
            font-size: 12px;
        }
        .content {
            white-space: pre-wrap;
            word-wrap: break-word;
        }
        .tool-calls {
            margin-top: 16px;
            padding: 12px;
            background: var(--vscode-textBlockQuote-background);
            border-radius: 6px;
        }
        .tool-call {
            margin: 8px 0;
            font-family: monospace;
            font-size: 13px;
        }
    </style>
</head>
<body>
    <div class="header">
        <span class="role">${message.role}</span>
        <span class="timestamp">${new Date(message.timestamp).toLocaleString()}</span>
    </div>
    <div class="content">${escapeHtml(message.content)}</div>
    ${message.toolCalls && message.toolCalls.length > 0 ? `
    <div class="tool-calls">
        <strong>Tool Calls:</strong>
        ${message.toolCalls.map(tc => `
            <div class="tool-call">
                <strong>${tc.tool}</strong>(${JSON.stringify(tc.input).substring(0, 200)})
                <br><span style="color: var(--vscode-descriptionForeground);">Status: ${tc.status}</span>
            </div>
        `).join('')}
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