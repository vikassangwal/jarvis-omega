/**
 * JARVIS OMEGA - Settings Manager
 * Manages extension configuration and model routing UI
 */

import * as vscode from 'vscode';
import { JarvisExtension, JarvisConfig } from '../extension';

export class SettingsManager {
    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;
    private panel: vscode.WebviewPanel | null = null;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    open(): void {
        if (this.panel) {
            this.panel.reveal();
            return;
        }

        this.panel = vscode.window.createWebviewPanel(
            'jarvisSettings',
            'JARVIS OMEGA Settings',
            vscode.ViewColumn.One,
            {
                enableScripts: true,
                retainContextWhenHidden: true
            }
        );

        this.panel.webview.html = this.getSettingsHtml();
        this.panel.onDidDispose(() => { this.panel = null; }, null, this.context.subscriptions);

        // Handle messages from webview
        this.panel.webview.onDidReceiveMessage(
            message => this.handleMessage(message),
            undefined,
            this.context.subscriptions
        );
    }

    private handleMessage(message: any): void {
        switch (message.command) {
            case 'save':
                this.saveSettings(message.settings);
                break;
            case 'testConnection':
                this.testConnection(message.url);
                break;
            case 'selectModel':
                this.selectModel(message.task, message.model);
                break;
            case 'resetToDefaults':
                this.resetToDefaults();
                break;
        }
    }

    private saveSettings(settings: Partial<JarvisConfig>): void {
        const config = vscode.workspace.getConfiguration('jarvis-omega');

        Object.entries(settings).forEach(([key, value]) => {
            config.update(key, value, vscode.ConfigurationTarget.Global);
        });

        vscode.window.showInformationMessage('Settings saved');
        this.extension['config'] = this.extension.loadConfig();
    }

    private async testConnection(url: string): Promise<void> {
        try {
            const response = await fetch(`${url}/health`, { method: 'GET', signal: AbortSignal.timeout(5000) });
            if (response.ok) {
                this.panel?.webview.postMessage({ command: 'connectionResult', success: true });
            } else {
                this.panel?.webview.postMessage({ command: 'connectionResult', success: false, error: `HTTP ${response.status}` });
            }
        } catch (error: any) {
            this.panel?.webview.postMessage({ command: 'connectionResult', success: false, error: error.message });
        }
    }

    private selectModel(task: string, model: string): void {
        const config = vscode.workspace.getConfiguration('jarvis-omega');
        const routing = config.get('modelRouting', {});
        routing[task] = model;
        config.update('modelRouting', routing, vscode.ConfigurationTarget.Global);
    }

    private resetToDefaults(): void {
        const config = vscode.workspace.getConfiguration('jarvis-omega');
        const defaults = {
            backendUrl: 'http://localhost:8080',
            wsUrl: 'ws://localhost:8080/ws',
            modelRouting: {
                chat: 'llama3.3:latest',
                code: 'qwen2.5-coder:latest',
                reasoning: 'deepseek-r1:latest',
                fast: 'phi3.5:latest'
            },
            tokenBudget: 100000,
            voiceEnabled: true,
            wakeWord: 'Hey Jarvis',
            autoSave: true,
            checkpointInterval: 5,
            showTokenUsage: true,
            githubIntegration: true,
            githubToken: ''
        };

        Object.entries(defaults).forEach(([key, value]) => {
            config.update(key, value, vscode.ConfigurationTarget.Global);
        });

        this.extension['config'] = this.extension.loadConfig();
        this.panel?.webview.postMessage({ command: 'settingsReset' });
    }

    updateConfig(config: JarvisConfig): void {
        if (this.panel) {
            this.panel.webview.postMessage({ command: 'updateConfig', config });
        }
    }

    private getSettingsHtml(): string {
        const config = this.extension['config'];

        return `<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; padding: 20px; color: var(--vscode-foreground); background: var(--vscode-editor-background); max-width: 800px; margin: 0 auto; }
        .section { margin-bottom: 32px; padding: 20px; background: var(--vscode-editor-background); border: 1px solid var(--vscode-panel-border); border-radius: 8px; }
        .section-title { font-size: 18px; font-weight: 600; margin-bottom: 16px; padding-bottom: 8px; border-bottom: 1px solid var(--vscode-panel-border); }
        .field { margin-bottom: 16px; }
        .field-label { display: block; font-weight: 500; margin-bottom: 6px; }
        .field-input { width: 100%; padding: 8px 12px; border: 1px solid var(--vscode-input-border); border-radius: 4px; background: var(--vscode-input-background); color: var(--vscode-input-foreground); font-size: 14px; box-sizing: border-box; }
        .field-input:focus { outline: none; border-color: var(--vscode-focusBorder); }
        .model-routing { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; }
        .model-field { display: flex; flex-direction: column; gap: 4px; }
        .btn { padding: 10px 20px; border-radius: 4px; border: none; cursor: pointer; font-weight: 500; font-size: 14px; margin-right: 8px; }
        .btn-primary { background: var(--vscode-button-background); color: var(--vscode-button-foreground); }
        .btn-primary:hover { background: var(--vscode-button-hoverBackground); }
        .btn-secondary { background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); }
        .btn-danger { background: var(--vscode-errorForeground); color: white; }
        .actions { display: flex; gap: 8px; margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--vscode-panel-border); }
        .status { padding: 12px; border-radius: 4px; margin: 16px 0; display: none; }
        .status.success { background: rgba(78, 201, 176, 0.2); border: 1px solid #4EC9B0; color: #4EC9B0; display: block; }
        .status.error { background: rgba(241, 76, 76, 0.2); border: 1px solid #F14C4C; color: #F14C4C; display: block; }
        .checkbox { display: flex; align-items: center; gap: 8px; }
        .checkbox input { width: auto; }
    </style>
</head>
<body>
    <h1>JARVIS OMEGA Settings</h1>

    <div class="section">
        <div class="section-title">Connection</div>
        <div class="field">
            <label class="field-label">Backend URL</label>
            <input type="text" class="field-input" id="backendUrl" value="${config.backendUrl}" placeholder="http://localhost:8080">
        </div>
        <div class="field">
            <label class="field-label">WebSocket URL</label>
            <input type="text" class="field-input" id="wsUrl" value="${config.wsUrl}" placeholder="ws://localhost:8080/ws">
        </div>
        <div class="field">
            <button class="btn btn-secondary" onclick="testConnection()">Test Connection</button>
            <div id="connectionStatus" class="status"></div>
        </div>
    </div>

    <div class="section">
        <div class="section-title">Model Routing</div>
        <p style="color: var(--vscode-descriptionForeground); margin-bottom: 16px;">Select models for different task types</p>
        <div class="model-routing">
            <div class="model-field">
                <label class="field-label">Chat / General</label>
                <select class="field-input" id="model_chat">
                    <option value="llama3.3:latest" ${config.modelRouting.chat === 'llama3.3:latest' ? 'selected' : ''}>Llama 3.3</option>
                    <option value="mistral-nemo:latest" ${config.modelRouting.chat === 'mistral-nemo:latest' ? 'selected' : ''}>Mistral Nemo</option>
                    <option value="phi3.5:latest" ${config.modelRouting.chat === 'phi3.5:latest' ? 'selected' : ''}>Phi 3.5</option>
                    <option value="gpt-4o-mini" ${config.modelRouting.chat === 'gpt-4o-mini' ? 'selected' : ''}>GPT-4o Mini</option>
                </select>
            </div>
            <div class="model-field">
                <label class="field-label">Code Generation</label>
                <select class="field-input" id="model_code">
                    <option value="qwen2.5-coder:latest" ${config.modelRouting.code === 'qwen2.5-coder:latest' ? 'selected' : ''}>Qwen 2.5 Coder</option>
                    <option value="deepseek-coder:latest" ${config.modelRouting.code === 'deepseek-coder:latest' ? 'selected' : ''}>DeepSeek Coder</option>
                    <option value="codellama:latest" ${config.modelRouting.code === 'codellama:latest' ? 'selected' : ''}>CodeLlama</option>
                </select>
            </div>
            <div class="model-field">
                <label class="field-label">Reasoning</label>
                <select class="field-input" id="model_reasoning">
                    <option value="deepseek-r1:latest" ${config.modelRouting.reasoning === 'deepseek-r1:latest' ? 'selected' : ''}>DeepSeek R1</option>
                    <option value="llama3.3:latest" ${config.modelRouting.reasoning === 'llama3.3:latest' ? 'selected' : ''}>Llama 3.3</option>
                </select>
            </div>
            <div class="model-field">
                <label class="field-label">Fast / Simple</label>
                <select class="field-input" id="model_fast">
                    <option value="phi3.5:latest" ${config.modelRouting.fast === 'phi3.5:latest' ? 'selected' : ''}>Phi 3.5</option>
                    <option value="gemma2:2b" ${config.modelRouting.fast === 'gemma2:2b' ? 'selected' : ''}>Gemma 2 2B</option>
                </select>
            </div>
        </div>
    </div>

    <div class="section">
        <div class="section-title">Token Budget</div>
        <div class="field">
            <label class="field-label">Token Budget per Session</label>
            <input type="number" class="field-input" id="tokenBudget" value="${config.tokenBudget}" min="1000" max="1000000" step="1000">
        </div>
    </div>

    <div class="section">
        <div class="section-title">Voice Settings</div>
        <div class="field checkbox">
            <input type="checkbox" id="voiceEnabled" ${config.voiceEnabled ? 'checked' : ''}>
            <label for="voiceEnabled">Enable Voice Commands</label>
        </div>
        <div class="field">
            <label class="field-label">Wake Word</label>
            <input type="text" class="field-input" id="wakeWord" value="${config.wakeWord}" placeholder="Hey Jarvis">
        </div>
    </div>

    <div class="section">
        <div class="section-title">Checkpoints</div>
        <div class="field checkbox">
            <input type="checkbox" id="autoSave" ${config.autoSave ? 'checked' : ''}>
            <label for="autoSave">Auto-save Checkpoints</label>
        </div>
        <div class="field">
            <label class="field-label">Checkpoint Interval (minutes)</label>
            <input type="number" class="field-input" id="checkpointInterval" value="${config.checkpointInterval}" min="1" max="60">
        </div>
    </div>

    <div class="section">
        <div class="section-title">Display</div>
        <div class="field checkbox">
            <input type="checkbox" id="showTokenUsage" ${config.showTokenUsage ? 'checked' : ''}>
            <label for="showTokenUsage">Show Token Usage in Status Bar</label>
        </div>
    </div>

    <div class="section">
        <div class="section-title">GitHub Integration</div>
        <div class="field checkbox">
            <input type="checkbox" id="githubIntegration" ${config.githubIntegration ? 'checked' : ''}>
            <label for="githubIntegration">Enable GitHub Integration</label>
        </div>
        <div class="field">
            <label class="field-label">GitHub Token</label>
            <input type="password" class="field-input" id="githubToken" value="${config.githubToken}" placeholder="ghp_...">
        </div>
    </div>

    <div class="actions">
        <button class="btn btn-primary" onclick="saveSettings()">Save Settings</button>
        <button class="btn btn-secondary" onclick="resetToDefaults()">Reset to Defaults</button>
    </div>

    <script>
        const vscode = acquireVsCodeApi();

        function getSettings() {
            return {
                backendUrl: document.getElementById('backendUrl').value,
                wsUrl: document.getElementById('wsUrl').value,
                modelRouting: {
                    chat: document.getElementById('model_chat').value,
                    code: document.getElementById('model_code').value,
                    reasoning: document.getElementById('model_reasoning').value,
                    fast: document.getElementById('model_fast').value
                },
                tokenBudget: parseInt(document.getElementById('tokenBudget').value),
                voiceEnabled: document.getElementById('voiceEnabled').checked,
                wakeWord: document.getElementById('wakeWord').value,
                autoSave: document.getElementById('autoSave').checked,
                checkpointInterval: parseInt(document.getElementById('checkpointInterval').value),
                showTokenUsage: document.getElementById('showTokenUsage').checked,
                githubIntegration: document.getElementById('githubIntegration').checked,
                githubToken: document.getElementById('githubToken').value
            };
        }

        function saveSettings() {
            vscode.postMessage({ command: 'save', settings: getSettings() });
        }

        function testConnection() {
            const url = document.getElementById('backendUrl').value;
            const statusEl = document.getElementById('connectionStatus');
            statusEl.textContent = 'Testing...';
            statusEl.className = 'status';
            vscode.postMessage({ command: 'testConnection', url });
        }

        function resetToDefaults() {
            if (confirm('Reset all settings to defaults?')) {
                vscode.postMessage({ command: 'resetToDefaults' });
            }
        }

        // Handle messages from extension
        window.addEventListener('message', event => {
            const message = event.data;
            if (message.command === 'connectionResult') {
                const statusEl = document.getElementById('connectionStatus');
                if (message.success) {
                    statusEl.textContent = '✓ Connection successful';
                    statusEl.className = 'status success';
                } else {
                    statusEl.textContent = '✗ Connection failed: ' + message.error;
                    statusEl.className = 'status error';
                }
            } else if (message.command === 'settingsReset') {
                location.reload();
            }
        });
    </script>
</body>
</html>`;
    }
}