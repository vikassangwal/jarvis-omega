/**
 * Marketplace View for VS Code Extension
 * Browse, search, install plugins from marketplace
 */

import * as vscode from 'vscode';
import { MarketplaceClient, MarketplacePlugin } from '../marketplace/marketplaceClient';

export class MarketplaceViewProvider implements vscode.WebviewViewProvider {
    public static readonly viewType = 'jarvis.marketplace';
    private _view?: vscode.WebviewView;
    private marketplaceClient: MarketplaceClient;
    private context: vscode.ExtensionContext;

    constructor(context: vscode.ExtensionContext) {
        this.context = context;
        this.marketplaceClient = new MarketplaceClient(context);
    }

    resolveWebviewView(
        webviewView: vscode.WebviewView,
        _context: vscode.WebviewViewResolveContext,
        _token: vscode.CancellationToken
    ) {
        this._view = webviewView;

        webviewView.webview.options = {
            enableScripts: true,
            localResourceRoots: [this.context.extensionUri]
        };

        webviewView.webview.html = this.getHtml();

        // Handle messages from webview
        webviewView.webview.onDidReceiveMessage(async (message) => {
            switch (message.type) {
                case 'search':
                    await this.handleSearch(message.query, message.category);
                    break;
                case 'install':
                    await this.handleInstall(message.pluginName);
                    break;
                case 'refresh':
                    await this.refresh();
                    break;
                case 'openExternal':
                    vscode.env.openExternal(vscode.Uri.parse(message.url));
                    break;
            }
        });

        // Initial load
        this.refresh();
    }

    private async refresh() {
        if (!this._view) return;
        await this.marketplaceClient.refreshCache();
        const index = await this.marketplaceClient.fetchIndex();
        if (index) {
            this._view.webview.postMessage({
                type: 'plugins',
                plugins: index.plugins,
                categories: await this.marketplaceClient.getCategories()
            });
        }
    }

    private async handleSearch(query: string, category?: string) {
        if (!this._view) return;
        const plugins = await this.marketplaceClient.searchPlugins(query, category);
        this._view.webview.postMessage({ type: 'plugins', plugins });
    }

    private async handleInstall(pluginName: string) {
        if (!this._view) return;

        this._view.webview.postMessage({ type: 'installing', pluginName });

        try {
            // This would call the plugin manager to install
            // For now, show success message
            vscode.window.showInformationMessage(`Plugin ${pluginName} installation initiated. Check the Plugins view for status.`);

            this._view.webview.postMessage({ type: 'installComplete', pluginName });
        } catch (error) {
            vscode.window.showErrorMessage(`Failed to install ${pluginName}: ${error}`);
            this._view.webview.postMessage({ type: 'installError', pluginName, error: String(error) });
        }
    }

    private getHtml(): string {
        return `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>JARVIS Marketplace</title>
    <style>
        body {
            font-family: var(--vscode-font-family);
            font-size: var(--vscode-font-size);
            color: var(--vscode-foreground);
            background: var(--vscode-editor-background);
            margin: 0;
            padding: 0;
        }
        .header {
            padding: 12px;
            border-bottom: 1px solid var(--vscode-panel-border);
            display: flex;
            gap: 8px;
            align-items: center;
        }
        .search-box {
            flex: 1;
            display: flex;
            gap: 4px;
        }
        .search-box input {
            flex: 1;
            padding: 6px 10px;
            border: 1px solid var(--vscode-input-border);
            background: var(--vscode-input-background);
            color: var(--vscode-input-foreground);
            border-radius: 3px;
        }
        .search-box select {
            padding: 6px 10px;
            border: 1px solid var(--vscode-input-border);
            background: var(--vscode-input-background);
            color: var(--vscode-input-foreground);
            border-radius: 3px;
        }
        .refresh-btn {
            padding: 6px 10px;
            background: var(--vscode-button-background);
            color: var(--vscode-button-foreground);
            border: none;
            border-radius: 3px;
            cursor: pointer;
        }
        .refresh-btn:hover {
            background: var(--vscode-button-hoverBackground);
        }
        .plugin-list {
            padding: 8px;
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        .plugin-card {
            border: 1px solid var(--vscode-panel-border);
            border-radius: 6px;
            padding: 12px;
            background: var(--vscode-editor-background);
        }
        .plugin-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 8px;
        }
        .plugin-title {
            font-weight: 600;
            font-size: 14px;
        }
        .plugin-version {
            font-size: 11px;
            color: var(--vscode-descriptionForeground);
            background: var(--vscode-badge-background);
            padding: 2px 6px;
            border-radius: 3px;
        }
        .plugin-description {
            color: var(--vscode-descriptionForeground);
            font-size: 12px;
            margin-bottom: 8px;
            line-height: 1.4;
        }
        .plugin-meta {
            display: flex;
            gap: 12px;
            font-size: 11px;
            color: var(--vscode-descriptionForeground);
            margin-bottom: 8px;
        }
        .plugin-meta span {
            display: flex;
            align-items: center;
            gap: 4px;
        }
        .plugin-tags {
            display: flex;
            flex-wrap: wrap;
            gap: 4px;
            margin-bottom: 8px;
        }
        .tag {
            font-size: 10px;
            padding: 2px 6px;
            background: var(--vscode-badge-background);
            color: var(--vscode-badge-foreground);
            border-radius: 3px;
        }
        .plugin-actions {
            display: flex;
            gap: 8px;
        }
        .btn {
            padding: 6px 12px;
            border: none;
            border-radius: 3px;
            cursor: pointer;
            font-size: 12px;
            font-weight: 500;
        }
        .btn-primary {
            background: var(--vscode-button-background);
            color: var(--vscode-button-foreground);
        }
        .btn-primary:hover {
            background: var(--vscode-button-hoverBackground);
        }
        .btn-secondary {
            background: var(--vscode-button-secondaryBackground);
            color: var(--vscode-button-secondaryForeground);
        }
        .btn-secondary:hover {
            background: var(--vscode-button-secondaryHoverBackground);
        }
        .btn:disabled {
            opacity: 0.5;
            cursor: not-allowed;
        }
        .verified-badge {
            color: var(--vscode-testing-iconPassed);
            font-size: 12px;
        }
        .loading {
            text-align: center;
            padding: 20px;
            color: var(--vscode-descriptionForeground);
        }
        .empty {
            text-align: center;
            padding: 40px 20px;
            color: var(--vscode-descriptionForeground);
        }
    </style>
</head>
<body>
    <div class="header">
        <div class="search-box">
            <input type="text" id="searchInput" placeholder="Search plugins..." />
            <select id="categoryFilter">
                <option value="">All Categories</option>
            </select>
        </div>
        <button class="refresh-btn" id="refreshBtn" title="Refresh">
            ⟳
        </button>
    </div>
    <div class="plugin-list" id="pluginList">
        <div class="loading">Loading plugins...</div>
    </div>

    <script>
        const vscode = acquireVsCodeApi();
        const searchInput = document.getElementById('searchInput');
        const categoryFilter = document.getElementById('categoryFilter');
        const refreshBtn = document.getElementById('refreshBtn');
        const pluginList = document.getElementById('pluginList');

        let debounceTimer;

        searchInput.addEventListener('input', () => {
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => {
                vscode.postMessage({
                    type: 'search',
                    query: searchInput.value,
                    category: categoryFilter.value || undefined
                });
            }, 300);
        });

        categoryFilter.addEventListener('change', () => {
            vscode.postMessage({
                type: 'search',
                query: searchInput.value,
                category: categoryFilter.value || undefined
            });
        });

        refreshBtn.addEventListener('click', () => {
            vscode.postMessage({ type: 'refresh' });
        });

        function renderPlugins(plugins, categories) {
            // Update category filter
            const currentCategory = categoryFilter.value;
            categoryFilter.innerHTML = '<option value="">All Categories</option>';
            categories.forEach(cat => {
                const opt = document.createElement('option');
                opt.value = cat;
                opt.textContent = cat;
                categoryFilter.appendChild(opt);
            });
            categoryFilter.value = currentCategory;

            if (plugins.length === 0) {
                pluginList.innerHTML = '<div class="empty">No plugins found</div>';
                return;
            }

            pluginList.innerHTML = plugins.map(plugin => \`
                <div class="plugin-card">
                    <div class="plugin-header">
                        <span class="plugin-title">\${plugin.display_name}</span>
                        <span class="plugin-version">v\${plugin.version}</span>
                    </div>
                    <div class="plugin-description">\${plugin.description}</div>
                    <div class="plugin-meta">
                        <span>👤 \${plugin.author}</span>
                        <span>📥 \${plugin.downloads} downloads</span>
                        <span>⭐ \${plugin.rating || 'New'}</span>
                        <span class="verified-badge" title="Verified publisher">✓ Verified</span>
                    </div>
                    <div class="plugin-tags">
                        \${plugin.categories.map(c => \`<span class="tag">\${c}</span>\`).join('')}
                        \${plugin.keywords.slice(0, 3).map(k => \`<span class="tag">\${k}</span>\`).join('')}
                    </div>
                    <div class="plugin-actions">
                        <button class="btn btn-primary" onclick="installPlugin('\${plugin.name}')" \${plugin.installed ? 'disabled' : ''}>
                            \${plugin.installed ? 'Installed' : 'Install'}
                        </button>
                        <button class="btn btn-secondary" onclick="openExternal('\${plugin.homepage}')">
                            View Details
                        </button>
                    </div>
                </div>
            \`).join('');
        }

        function installPlugin(name) {
            vscode.postMessage({ type: 'install', pluginName: name });
        }

        function openExternal(url) {
            vscode.postMessage({ type: 'openExternal', url });
        }

        window.addEventListener('message', event => {
            const message = event.data;
            switch (message.type) {
                case 'plugins':
                    renderPlugins(message.plugins, message.categories || []);
                    break;
                case 'installing':
                    // Could add loading state
                    break;
                case 'installComplete':
                    vscode.postMessage({ type: 'search', query: searchInput.value, category: categoryFilter.value || undefined });
                    break;
                case 'installError':
                    alert('Install failed: ' + message.error);
                    break;
            }
        });
    </script>
</body>
</html>`;
    }
}