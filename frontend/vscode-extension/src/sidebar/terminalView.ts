/**
 * JARVIS OMEGA - Terminal View Provider
 * Integrated terminal for running commands and viewing output
 */

import * as vscode from 'vscode';
import { JarvisExtension } from '../extension';

export class TerminalViewProvider implements vscode.TreeDataProvider<TerminalItem> {
    private _onDidChangeTreeData: vscode.EventEmitter<TerminalItem | undefined | null | void> = new vscode.EventEmitter<TerminalItem | undefined | null | void>();
    readonly onDidChangeTreeData: vscode.Event<TerminalItem | undefined | null | void> = this._onDidChangeTreeData.event;

    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;
    private output: string[] = [];
    private workingDir: string = '';
    private terminal: vscode.Terminal | null = null;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;

        // Create or get terminal
        this.terminal = vscode.window.createTerminal({
            name: 'JARVIS OMEGA',
            cwd: this.workingDir || vscode.workspace.workspaceFolders?.[0]?.uri.fsPath
        });
    }

    refresh(): void {
        this._onDidChangeTreeData.fire();
    }

    getTreeItem(element: TerminalItem): vscode.TreeItem {
        return element;
    }

    getChildren(element?: TerminalItem): Thenable<TerminalItem[]> {
        if (!element) {
            return Promise.resolve(this.getTerminalItems());
        }
        return Promise.resolve([]);
    }

    private getTerminalItems(): TerminalItem[] {
        // Show recent output lines as items
        const recentOutput = this.output.slice(-50);
        return recentOutput.map((line, index) => new TerminalItem(line, index, this));
    }

    // Terminal operations
    show(): void {
        this.terminal?.show();
    }

    hide(): void {
        this.terminal?.hide();
    }

    sendCommand(command: string): void {
        this.terminal?.sendText(command);
        this.output.push(`$ ${command}`);
        this.refresh();
    }

    sendText(text: string): void {
        this.terminal?.sendText(text);
    }

    appendOutput(output: string): void {
        const lines = output.split('\n').filter(l => l.trim());
        this.output.push(...lines);
        // Keep only last 500 lines
        if (this.output.length > 500) {
            this.output = this.output.slice(-500);
        }
        this.refresh();
    }

    clear(): void {
        this.output = [];
        this.refresh();
    }

    setWorkingDirectory(path: string): void {
        this.workingDir = path;
        if (this.terminal) {
            this.terminal.sendText(`cd "${path}"`);
        }
    }

    dispose(): void {
        this.terminal?.dispose();
        this.terminal = null;
    }
}

class TerminalItem extends vscode.TreeItem {
    constructor(
        public readonly line: string,
        public readonly index: number,
        private provider: TerminalViewProvider
    ) {
        super(line, vscode.TreeItemCollapsibleState.None);

        // Determine if it's a command or output
        const isCommand = line.startsWith('$ ');
        this.iconPath = new vscode.ThemeIcon(isCommand ? 'terminal' : 'output');
        this.contextValue = isCommand ? 'terminalCommand' : 'terminalOutput';

        // Color commands differently
        if (isCommand) {
            this.description = 'command';
        }
    }
}

export function registerTerminalCommands(context: vscode.ExtensionContext, extension: JarvisExtension): void {
    context.subscriptions.push(
        vscode.commands.registerCommand('jarvis-omega.terminal.send', async (command?: string) => {
            const cmd = command || await vscode.window.showInputBox({
                placeHolder: 'Enter command',
                prompt: 'Command to send to terminal'
            });
            if (cmd) {
                extension.terminalProvider.sendCommand(cmd);
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.terminal.clear', () => {
            extension.terminalProvider.clear();
        }),

        vscode.commands.registerCommand('jarvis-omega.terminal.show', () => {
            extension.terminalProvider.show();
        }),

        vscode.commands.registerCommand('jarvis-omega.terminal.hide', () => {
            extension.terminalProvider.hide();
        })
    );
}