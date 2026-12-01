/**
 * JARVIS OMEGA - Voice Manager
 * Handles voice commands, wake word detection, and speech synthesis
 */

import * as vscode from 'vscode';
import { JarvisExtension } from '../extension';

export class VoiceManager {
    private extension: JarvisExtension;
    private context: vscode.ExtensionContext;
    private recognition: any = null; // SpeechRecognition
    private synthesis: any = null; // SpeechSynthesis
    private isListening = false;
    private wakeWord = 'Hey Jarvis';
    private statusBarItem: vscode.StatusBarItem;

    constructor(context: vscode.ExtensionContext, extension: JarvisExtension) {
        this.context = context;
        this.extension = extension;

        // Create status bar item
        this.statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 98);
        this.statusBarItem.command = 'jarvis-omega.voice.toggle';
        this.context.subscriptions.push(this.statusBarItem);

        // Initialize Web Speech API (if available)
        this.initSpeechAPI();

        // Register commands
        this.context.subscriptions.push(
            vscode.commands.registerCommand('jarvis-voice.startListening', () => this.startListening()),
            vscode.commands.registerCommand('jarvis-voice.stopListening', () => this.stopListening()),
            vscode.commands.registerCommand('jarvis-voice.toggle', () => this.toggleListening()),
            vscode.commands.registerCommand('jarvis-voice.setWakeWord', (word: string) => this.setWakeWord(word))
        );

        this.updateStatusBar('idle');
    }

    private initSpeechAPI(): void {
        // Check if we're in a browser context (webview) or need native implementation
        // For VS Code extension, we'll use a combination of:
        // 1. Web Speech API in webviews
        // 2. Native modules for background listening
        // 3. External voice service integration

        // For now, we'll simulate with a placeholder
        // In production, this would use:
        // - @vscode/speech (if available)
        // - node-record-lpcm16 for recording
        // - @google-cloud/speech or similar for STT
        // - edge-tts or similar for TTS
    }

    async startListening(): Promise<void> {
        if (this.isListening) return;

        const config = this.extension['config'];
        if (!config.voiceEnabled) {
            vscode.window.showWarningMessage('Voice commands are disabled in settings');
            return;
        }

        this.isListening = true;
        this.updateStatusBar('listening');

        // Show listening indicator
        vscode.window.setStatusBarMessage('$(mic) JARVIS listening... Say "' + this.wakeWord + '" to activate', 5000);

        // In a real implementation, this would start the speech recognition
        // For now, we'll simulate with a command palette
        this.simulateVoiceInput();
    }

    stopListening(): void {
        if (!this.isListening) return;

        this.isListening = false;
        this.updateStatusBar('idle');
        vscode.window.setStatusBarMessage('$(mic) JARVIS stopped listening', 2000);
    }

    toggleListening(): void {
        if (this.isListening) {
            this.stopListening();
        } else {
            this.startListening();
        }
    }

    setWakeWord(word: string): void {
        this.wakeWord = word;
        const config = vscode.workspace.getConfiguration('jarvis-omega');
        config.update('wakeWord', word, vscode.ConfigurationTarget.Global);
        vscode.window.showInformationMessage(`Wake word set to: "${word}"`);
    }

    private async simulateVoiceInput(): Promise<void> {
        // Simulate voice input with a quick pick for demo
        const commands = [
            'Run tests',
            'Create a new React component',
            'Fix the login bug',
            'Search for payment processing code',
            'Create a GitHub issue',
            'Run the development server',
            'Show me the file structure',
            'Explain this function',
            'Generate unit tests',
            'Deploy to staging'
        ];

        const selected = await vscode.window.showQuickPick(commands, {
            placeHolder: 'Simulated voice command (say "Hey Jarvis" then your command)',
            matchOnDescription: true
        });

        if (selected) {
            this.onCommand({ command: selected, confidence: 0.95 });
        }

        this.stopListening();
    }

    onCommand(data: { command: string; confidence: number }): void {
        // Send to backend
        this.extension.send('voice_command', {
            command: data.command,
            confidence: data.confidence,
            wakeWord: this.wakeWord
        });

        // Also add to chat
        this.extension.send('chat_message', {
            role: 'user',
            content: `🎤 ${data.command}`
        });
    }

    speak(text: string): void {
        // In a real implementation, this would use TTS
        // For now, show a notification
        vscode.window.showInformationMessage(`🔊 JARVIS: ${text}`);

        // If we had SpeechSynthesis:
        // const utterance = new SpeechSynthesisUtterance(text);
        // speechSynthesis.speak(utterance);
    }

    private updateStatusBar(state: 'idle' | 'listening' | 'processing' | 'speaking'): void {
        const icons = {
            idle: '$(mic)',
            listening: '$(mic)~spin',
            processing: '$(sync~spin)',
            speaking: '$(graph)'
        };

        const tooltips = {
            idle: 'JARVIS Voice: Click to start listening',
            listening: 'JARVIS Voice: Listening... Say wake word',
            processing: 'JARVIS Voice: Processing command...',
            speaking: 'JARVIS Voice: Speaking...'
        };

        this.statusBarItem.text = `${icons[state]} Voice`;
        this.statusBarItem.tooltip = tooltips[state];
        this.statusBarItem.show();
    }

    // Handle incoming voice commands from backend
    handleBackendCommand(data: any): void {
        if (data.action === 'speak') {
            this.speak(data.text);
        } else if (data.action === 'listen') {
            this.startListening();
        } else if (data.action === 'stop') {
            this.stopListening();
        }
    }

    dispose(): void {
        this.stopListening();
        if (this.recognition) {
            // recognition.abort();
        }
    }
}