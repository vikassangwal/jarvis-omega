/**
 * JARVIS OMEGA - Diff Provider
 * Shows diffs for AI-generated changes with accept/reject functionality
 */

import * as vscode from 'vscode';
import { JarvisExtension } from '../extension';

export class DiffProvider implements vscode.TextDocumentContentProvider {
    private _onDidChange: vscode.EventEmitter<vscode.Uri> = new vscode.EventEmitter<vscode.Uri>();
    readonly onDidChange: vscode.Event<vscode.Uri> = this._onDidChange.event;

    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;
    private diffs: Map<string, DiffData> = new Map();

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    provideTextDocumentContent(uri: vscode.Uri): string | Thenable<string> {
        const diff = this.diffs.get(uri.fsPath) || this.diffs.get(uri.path) || this.diffs.get(uri.toString());
        if (!diff) {
            return 'Diff not found';
        }

        return this.generateDiffHtml(diff);
    }

    showDiff(filePath: string): void {
        const uri = vscode.Uri.parse(`jarvis-diff:${filePath}`);
        const diff = this.diffs.get(filePath);

        if (!diff) {
            // Fetch diff from backend
            this.extension.send('get_diff', { file: filePath });
            return;
        }

        vscode.commands.executeCommand('vscode.diff', uri, vscode.Uri.file(filePath), `JARVIS Changes: ${filePath}`);
    }

    acceptDiff(filePath: string): void {
        const diff = this.diffs.get(filePath);
        if (diff) {
            // Apply the changes
            const workspaceEdit = new vscode.WorkspaceEdit();
            workspaceEdit.replace(
                vscode.Uri.file(filePath),
                new vscode.Range(0, 0, diff.originalLineCount, 0),
                diff.newContent
            );
            vscode.workspace.applyEdit(workspaceEdit).then(success => {
                if (success) {
                    this.diffs.delete(filePath);
                    this.extension.send('diff_accepted', { file: filePath });
                    vscode.window.showInformationMessage(`Accepted changes to ${filePath}`);
                }
            });
        }
    }

    rejectDiff(filePath: string): void {
        const diff = this.diffs.get(filePath);
        if (diff) {
            this.diffs.delete(filePath);
            this.extension.send('diff_rejected', { file: filePath });
            vscode.window.showInformationMessage(`Rejected changes to ${filePath}`);
        }
    }

    updateDiff(filePath: string, data: DiffData): void {
        this.diffs.set(filePath, data);
        this._onDidChange.fire(vscode.Uri.parse(`jarvis-diff:${filePath}`));
    }

    private generateDiffHtml(diff: DiffData): string {
        return `<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; padding: 20px; color: var(--vscode-foreground); background: var(--vscode-editor-background); }
        .header { margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--vscode-panel-border); }
        .file-header { display: flex; align-items: center; gap: 10px; margin-bottom: 16px; }
        .actions { display: flex; gap: 8px; margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--vscode-panel-border); }
        .btn { padding: 8px 16px; border-radius: 4px; border: none; cursor: pointer; font-weight: 500; }
        .btn-accept { background: #4EC9B0; color: white; }
        .btn-reject { background: #F14C4C; color: white; }
        .diff { font-family: monospace; font-size: 13px; line-height: 1.5; }
        .diff-line { padding: 2px 8px; margin: 2px 0; border-radius: 3px; white-space: pre-wrap; }
        .diff-added { background: rgba(78, 201, 176, 0.2); border-left: 3px solid #4EC9B0; }
        .diff-removed { background: rgba(241, 76, 76, 0.2); border-left: 3px solid #F14C4C; }
        .diff-unchanged { color: var(--vscode-descriptionForeground); }
        .line-number { display: inline-block; width: 50px; color: var(--vscode-lineNumbers-foreground); text-align: right; padding-right: 12px; user-select: none; }
    </style>
</head>
<body>
    <div class="header">
        <div class="file-header">
            <span class="icon">$(file-code)</span>
            <strong>${diff.filePath}</strong>
            <span style="color: var(--vscode-descriptionForeground);">${diff.changes} changes</span>
        </div>
    </div>
    <div class="diff">
        ${diff.lines.map(line => `
            <div class="diff-line ${line.type}">
                <span class="line-number">${line.oldLine || ''}</span>
                <span class="line-number">${line.newLine || ''}</span>
                ${line.content}
            </div>
        `).join('')}
    </div>
    <div class="actions">
        <button class="btn btn-accept" onclick="accept()">Accept Changes</button>
        <button class="btn btn-reject" onclick="reject()">Reject Changes</button>
    </div>
    <script>
        function accept() { acquireVsCodeApi().postMessage({ command: 'accept', file: '${diff.filePath}' }); }
        function reject() { acquireVsCodeApi().postMessage({ command: 'reject', file: '${diff.filePath}' }); }
    </script>
</body>
</html>`;
    }
}

interface DiffData {
    filePath: string;
    originalContent: string;
    newContent: string;
    changes: number;
    originalLineCount: number;
    lines: DiffLine[];
}

interface DiffLine {
    type: 'added' | 'removed' | 'unchanged';
    oldLine?: number;
    newLine?: number;
    content: string;
}

export function registerDiffCommands(context: vscode.ExtensionContext, extension: JarvisExtension): void {
    context.subscriptions.push(
        vscode.commands.registerCommand('jarvis-omega.diff.show', (file: string) => {
            extension.diffProvider.showDiff(file);
        }),

        vscode.commands.registerCommand('jarvis-omega.diff.accept', (file: string) => {
            extension.diffProvider.acceptDiff(file);
        }),

        vscode.commands.registerCommand('jarvis-omega.diff.reject', (file: string) => {
            extension.diffProvider.rejectDiff(file);
        }),

        vscode.commands.registerCommand('jarvis-omega.diff.acceptAll', async () => {
            const diffs = extension.diffProvider['diffs'];
            for (const [file] of diffs) {
                extension.diffProvider.acceptDiff(file);
            }
        }),

        vscode.commands.registerCommand('jarvis-omega.diff.rejectAll', async () => {
            const diffs = extension.diffProvider['diffs'];
            for (const [file] of diffs) {
                extension.diffProvider.rejectDiff(file);
            }
        })
    );
}