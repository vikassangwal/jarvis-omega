/**
 * JARVIS OMEGA - Checkpoint Manager
 * Automatic checkpoint creation and management
 */

import * as vscode from 'vscode';
import { JarvisExtension } from '../extension';

export class CheckpointManager {
    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;
    private lastCheckpointTime = 0;
    private pendingChanges: Map<string, number> = new Map(); // file -> change count
    private changeThreshold = 5; // Create checkpoint after N changes

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;
    }

    maybeCreateCheckpoint(document: vscode.TextDocument): void {
        const config = this.extension['config'];
        if (!config.autoSave) return;

        const now = Date.now();
        const interval = config.checkpointInterval * 60000;

        // Track changes per file
        const count = (this.pendingChanges.get(document.fileName) || 0) + 1;
        this.pendingChanges.set(document.fileName, count);

        // Check if we should create a checkpoint
        const shouldCheckpoint =
            count >= this.changeThreshold ||
            (now - this.lastCheckpointTime) >= interval;

        if (shouldCheckpoint) {
            this.createCheckpoint('Auto-checkpoint');
        }
    }

    async createCheckpoint(description?: string): Promise<void> {
        this.lastCheckpointTime = Date.now();
        this.pendingChanges.clear();
        await this.extension.createCheckpoint(description);
    }

    async createNamedCheckpoint(name: string): Promise<void> {
        await this.extension.createCheckpoint(name);
    }

    getPendingChanges(): Map<string, number> {
        return new Map(this.pendingChanges);
    }

    clearPendingChanges(file?: string): void {
        if (file) {
            this.pendingChanges.delete(file);
        } else {
            this.pendingChanges.clear();
        }
    }
}