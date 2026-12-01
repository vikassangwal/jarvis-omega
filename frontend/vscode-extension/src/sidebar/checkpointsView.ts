/**
 * JARVIS OMEGA - Checkpoints View Provider
 * Sidebar view for managing checkpoints (git-like undo for AI changes)
 */

import * as vscode from 'vscode';
import { JarvisExtension, Checkpoint } from '../extension';

export class CheckpointsViewProvider implements vscode.TreeDataProvider<CheckpointItem> {
    private _onDidChangeTreeData: vscode.EventEmitter<CheckpointItem | undefined | null | void> = new vscode.EventEmitter<CheckpointItem | undefined | null | void>();
    readonly onDidChangeTreeData: vscode.Event<CheckpointItem | undefined | null | void> = this._onDidChangeTreeData.event;

    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    refresh(): void {
        this._onDidChangeTreeData.fire();
    }

    getTreeItem(element: CheckpointItem): vscode.TreeItem {
        return element;
    }

    getChildren(element?: CheckpointItem): Thenable<CheckpointItem[]> {
        if (!element) {
            return Promise.resolve(this.getCheckpointItems());
        }
        return Promise.resolve([]);
    }

    private getCheckpointItems(): CheckpointItem[] {
        const checkpoints = this.extension['checkpoints'] || [];
        // Sort by timestamp descending (newest first)
        return checkpoints
            .sort((a, b) => b.timestamp - a.timestamp)
            .map(cp => new CheckpointItem(cp, this.extension));
    }
}

class CheckpointItem extends vscode.TreeItem {
    constructor(
        public readonly checkpoint: Checkpoint,
        private extension: JarvisExtension
    ) {
        super(checkpoint.description, vscode.TreeItemCollapsibleState.Collapsed);

        this.tooltip = `${checkpoint.description}\n${new Date(checkpoint.timestamp).toLocaleString()}\n${checkpoint.files.length} files • ${checkpoint.tokenUsage.total} tokens`;
        this.description = `${new Date(checkpoint.timestamp).toLocaleTimeString()} • ${checkpoint.files.length} files`;
        this.iconPath = new vscode.ThemeIcon('git-commit');
        this.contextValue = 'checkpoint';

        // Commands
        this.command = {
            command: 'jarvis-omega.checkpoints.showDiff',
            title: 'Show Diff',
            arguments: [checkpoint]
        };
    }
}

export function registerCheckpointCommands(context: vscode.ExtensionContext, extension: JarvisExtension): void {
    context.subscriptions.push(
        vscode.commands.registerCommand('jarvis-omega.checkpoints.create', async (description?: string) => {
            const desc = description || await vscode.window.showInputBox({
                placeHolder: 'Checkpoint description (optional)',
                prompt: 'Enter checkpoint description'
            });
            if (desc !== undefined) {
                await extension.createCheckpoint(desc);
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.checkpoints.restore', async (checkpoint: Checkpoint) => {
            const confirm = await vscode.window.showWarningMessage(
                `Restore to checkpoint "${checkpoint.description}"? This will overwrite current changes.`,
                'Yes, restore', 'Cancel'
            );
            if (confirm === 'Yes, restore') {
                await extension.restoreCheckpoint(checkpoint);
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.checkpoints.delete', async (checkpoint: Checkpoint) => {
            const confirm = await vscode.window.showWarningMessage(
                `Delete checkpoint "${checkpoint.description}"?`,
                'Yes, delete', 'Cancel'
            );
            if (confirm === 'Yes, delete') {
                await extension.deleteCheckpoint(checkpoint);
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.checkpoints.showDiff', (checkpoint: Checkpoint) => {
            showCheckpointDiff(checkpoint, extension);
        }),

        vscode.commands.registerCommand('jarvis-omega.checkpoints.export', async (checkpoint: Checkpoint) => {
            const uri = await vscode.window.showSaveDialog({
                defaultUri: vscode.Uri.file(`jarvis-checkpoint-${checkpoint.id}.json`),
                filters: { 'JSON': ['json'] }
            });
            if (uri) {
                // Export checkpoint data
                extension.send('checkpoint_export', { checkpointId: checkpoint.id, path: uri.fsPath });
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.checkpoints.compare', async () => {
            const checkpoints = extension['checkpoints'] || [];
            if (checkpoints.length < 2) {
                vscode.window.showInformationMessage('Need at least 2 checkpoints to compare');
                return;
            }

            const cp1 = await vscode.window.showQuickPick(
                checkpoints.map(c => ({ label: c.description, description: new Date(c.timestamp).toLocaleString(), checkpoint: c })),
                { placeHolder: 'Select first checkpoint' }
            );
            if (!cp1) return;

            const cp2 = await vscode.window.showQuickPick(
                checkpoints.filter(c => c.id !== cp1.checkpoint.id).map(c => ({ label: c.description, description: new Date(c.timestamp).toLocaleString(), checkpoint: c })),
                { placeHolder: 'Select second checkpoint' }
            );
            if (!cp2) return;

            showCheckpointComparison(cp1.checkpoint, cp2.checkpoint, extension);
        })
    );
}

function showCheckpointDiff(checkpoint: Checkpoint, extension: JarvisExtension): void {
    const panel = vscode.window.createWebviewPanel(
        'jarvisCheckpointDiff',
        `Checkpoint Diff: ${checkpoint.description}`,
        vscode.ViewColumn.Two,
        { enableScripts: true }
    );

    panel.webview.html = getCheckpointDiffHtml(checkpoint);
}

function showCheckpointComparison(cp1: any, cp2: any, extension: JarvisExtension): void {
    const panel = vscode.window.createWebviewPanel(
        'jarvisCheckpointCompare',
        `Compare: ${cp1.description} vs ${cp2.description}`,
        vscode.ViewColumn.Two,
        { enableScripts: true }
    );

    panel.webview.html = `<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; padding: 20px; color: var(--vscode-foreground); background: var(--vscode-editor-background); }
        .comparison { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
        .panel { padding: 16px; border-radius: 6px; background: var(--vscode-editor-background); border: 1px solid var(--vscode-panel-border); }
        .panel-title { font-weight: 600; margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid var(--vscode-panel-border); }
        .file { margin: 8px 0; padding: 8px; background: var(--vscode-textCodeBlock-background); border-radius: 4px; font-family: monospace; font-size: 13px; }
        .added { border-left: 3px solid #4EC9B0; }
        .removed { border-left: 3px solid #F14C4C; }
        .modified { border-left: 3px solid #FFA500; }
    </style>
</head>
<body>
    <h2>Checkpoint Comparison</h2>
    <div class="comparison">
        <div class="panel">
            <div class="panel-title">${cp1.description} (${new Date(cp1.timestamp).toLocaleString()})</div>
            <div class="detail">Files: ${cp1.files.join(', ')}</div>
            <div class="detail">Tokens: ${cp1.tokenUsage.total}</div>
        </div>
        <div class="panel">
            <div class="panel-title">${cp2.description} (${new Date(cp2.timestamp).toLocaleString()})</div>
            <div class="detail">Files: ${cp2.files.join(', ')}</div>
            <div class="detail">Tokens: ${cp2.tokenUsage.total}</div>
        </div>
    </div>
</body>
</html>`;
}

function getCheckpointDiffHtml(checkpoint: Checkpoint): string {
    return `<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; padding: 20px; color: var(--vscode-foreground); background: var(--vscode-editor-background); }
        .header { margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--vscode-panel-border); }
        .meta { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin: 16px 0; }
        .meta-item { padding: 12px; background: var(--vscode-textCodeBlock-background); border-radius: 6px; }
        .meta-label { font-size: 12px; color: var(--vscode-descriptionForeground); text-transform: uppercase; }
        .meta-value { font-weight: 600; margin-top: 4px; }
        .files { margin-top: 20px; }
        .file { margin: 8px 0; padding: 12px; background: var(--vscode-textCodeBlock-background); border-radius: 6px; font-family: monospace; font-size: 13px; }
        .file.added { border-left: 3px solid #4EC9B0; }
        .file.removed { border-left: 3px solid #F14C4C; }
        .file.modified { border-left: 3px solid #FFA500; }
    </style>
</head>
<body>
    <div class="header">
        <h2>${checkpoint.description}</h2>
        <span style="color: var(--vscode-descriptionForeground);">${new Date(checkpoint.timestamp).toLocaleString()}</span>
    </div>
    <div class="meta">
        <div class="meta-item">
            <div class="meta-label">Files Changed</div>
            <div class="meta-value">${checkpoint.files.length}</div>
        </div>
        <div class="meta-item">
            <div class="meta-label">Input Tokens</div>
            <div class="meta-value">${checkpoint.tokenUsage.input}</div>
        </div>
        <div class="meta-item">
            <div class="meta-label">Output Tokens</div>
            <div class="meta-value">${checkpoint.tokenUsage.output}</div>
        </div>
        <div class="meta-item">
            <div class="meta-label">Total Cost</div>
            <div class="meta-value">$${checkpoint.tokenUsage.cost.toFixed(6)}</div>
        </div>
    </div>
    <div class="files">
        <h3>Modified Files</h3>
        ${checkpoint.files.map(f => `<div class="file modified">${f}</div>`).join('')}
    </div>
</body>
</html>`;
}