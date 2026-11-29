# JARVIS OMEGA - Auto-Start Setup Guide

## 🚀 Quick Setup (Choose One)

### Option 1: PowerShell Script (Recommended)
```powershell
# Run as Administrator
Set-ExecutionPolicy -ExecutionPolicy Bypass -Scope Process -Force
.\enable-auto-start.ps1
```

### Option 2: Batch File (Double-click to run)
Just double-click `AUTO_START_SETUP.bat`

---

## ✅ What Gets Configured

| Method | Description |
|--------|-------------|
| **Windows Registry** | Adds `JARVIS OMEGA` to `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` |
| **Startup Folder Shortcut** | Creates `JARVIS OMEGA.lnk` in `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\` |
| **Launch Argument** | `--minimized` flag starts JARVIS minimized to system tray |

---

## 🎯 After Setup

1. **Restart your computer** to test auto-start
2. JARVIS will start **minimized in system tray** (like Iron Man's JARVIS)
3. **Press `Ctrl+Space`** to show/hide the window
4. Say **"Hey Jarvis"** or **double-clap** to activate voice

---

## 🔧 Manual Verification

### Check Registry
```powershell
Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "JARVIS OMEGA"
```

### Check Startup Shortcut
```powershell
Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk"
```

### Test Ollama Connection
```powershell
Invoke-RestMethod -Uri "http://localhost:11434/api/tags"
```

---

## 🛑 To Disable Auto-Start

Run `.\disable-auto-start.ps1` (as Administrator)

Or manually:
1. Open `regedit`
2. Navigate to `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`
3. Delete `JARVIS OMEGA` entry
4. Delete `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk`

---

## 🛠 Troubleshooting

| Issue | Solution |
|-------|----------|
| "Access denied" | Run PowerShell as Administrator |
| "File not found" | Check JARVIS executable path in registry |
| "Ollama not found" | Run `ollama serve` in separate terminal |
| "Port 8080 in use" | Check for conflicting services on port 8080 |

---

## 📁 File Locations

| File | Purpose |
|------|---------|
| `enable-auto-start.ps1` | PowerShell script to enable auto-start |
| `disable-auto-start.ps1` | PowerShell script to disable auto-start |
| `AUTO_START_SETUP.bat` | Batch file (double-click to run) |
| `verify_auto_start.ps1` | Verification script |
| `test_jarvis.ps1` | Full system test |

---

## 🎯 After Setup

1. **Restart your computer**
2. JARVIS starts **minimized in system tray**
3. Look for the **JARVIS icon** in system tray (bottom-right)
4. **Press `Ctrl+Space`** to open the HUD
5. Say **"Hey Jarvis"** or **double-clap** to activate

---

## 🤖 Just Like Iron Man's JARVIS

> "Sometimes you gotta run before you can walk." - Tony Stark

Your JARVIS OMEGA now starts automatically, runs in the background, and is always ready - just like Iron Man's JARVIS! 🤖⚡