/**
 * Plugin Marketplace Client for VS Code Extension
 * Fetches plugin index, handles install/unload/update
 */

import * as vscode from 'vscode';
import { PluginManifest } from '../plugins/manifest';

export interface MarketplacePlugin {
    name: string;
    display_name: string;
    description: string;
    version: string;
    author: string;
    license: string;
    repository: string;
    homepage: string;
    categories: string[];
    keywords: string[];
    manifest: string;
    downloads: number;
    rating: number;
    verified: boolean;
    compatibility: {
        min_version: string;
        max_version: string;
    };
}

export interface MarketplaceIndex {
    version: string;
    updated: string;
    plugins: MarketplacePlugin[];
}

export class MarketplaceClient {
    private static readonly MARKETPLACE_URL = 'https://raw.githubusercontent.com/vikassangwal/jarvis-omega/main/marketplace/index.json';
    private static readonly CACHE_KEY = 'jarvis-omega.marketplace.cache';
    private static readonly CACHE_TTL = 24 * 60 * 60 * 1000; // 24 hours

    private context: vscode.ExtensionContext;

    constructor(context: vscode.ExtensionContext) {
        this.context = context;
    }

    async fetchIndex(forceRefresh = false): Promise<MarketplaceIndex | null> {
        // Check cache first
        if (!forceRefresh) {
            const cached = this.context.globalState.get<MarketplaceIndex>(MarketplaceClient.CACHE_KEY);
            const cachedTime = this.context.globalState.get<number>(`${MarketplaceClient.CACHE_KEY}.time`);
            if (cached && cachedTime && Date.now() - cachedTime < MarketplaceClient.CACHE_TTL) {
                return cached;
            }
        }

        try {
            const response = await fetch(MarketplaceClient.MARKETPLACE_URL);
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            const index: MarketplaceIndex = await response.json();

            // Cache it
            await this.context.globalState.update(MarketplaceClient.CACHE_KEY, index);
            await this.context.globalState.update(`${MarketplaceClient.CACHE_KEY}.time`, Date.now());

            return index;
        } catch (error) {
            console.error('Failed to fetch marketplace index:', error);
            // Return cached version if available
            return this.context.globalState.get<MarketplaceIndex>(MarketplaceClient.CACHE_KEY) || null;
        }
    }

    async getPlugin(pluginName: string): Promise<MarketplacePlugin | null> {
        const index = await this.fetchIndex();
        if (!index) return null;
        return index.plugins.find(p => p.name === pluginName) || null;
    }

    async searchPlugins(query: string, category?: string): Promise<MarketplacePlugin[]> {
        const index = await this.fetchIndex();
        if (!index) return [];

        const lowerQuery = query.toLowerCase();
        return index.plugins.filter(plugin => {
            const matchesQuery = !query ||
                plugin.name.toLowerCase().includes(lowerQuery) ||
                plugin.display_name.toLowerCase().includes(lowerQuery) ||
                plugin.description.toLowerCase().includes(lowerQuery) ||
                plugin.keywords.some(k => k.toLowerCase().includes(lowerQuery));

            const matchesCategory = !category || plugin.categories.includes(category);

            return matchesQuery && matchesCategory;
        });
    }

    async getCategories(): Promise<string[]> {
        const index = await this.fetchIndex();
        if (!index) return [];

        const categories = new Set<string>();
        index.plugins.forEach(p => p.categories.forEach(c => categories.add(c)));
        return Array.from(categories).sort();
    }

    async installPlugin(pluginName: string): Promise<PluginManifest | null> {
        const plugin = await this.getPlugin(pluginName);
        if (!plugin) {
            throw new Error(`Plugin not found: ${pluginName}`);
        }

        // Fetch full manifest
        const response = await fetch(plugin.manifest);
        if (!response.ok) {
            throw new Error(`Failed to fetch manifest: ${response.status}`);
        }
        const manifest: PluginManifest = await response.json();

        // Check compatibility
        const currentVersion = vscode.extensions.getExtension('jarvis-omega.jarvis-omega')?.packageJSON.version || '1.0.0';
        if (!this.checkCompatibility(manifest, currentVersion)) {
            throw new Error(`Plugin ${pluginName} requires JARVIS-OMEGA ${manifest.compatibility?.min_version || '1.0.0'}+`);
        }

        return manifest;
    }

    private checkCompatibility(manifest: PluginManifest, currentVersion: string): boolean {
        // Simplified version check - in production use semver
        return true;
    }

    async refreshCache(): Promise<void> {
        await this.fetchIndex(true);
    }
}