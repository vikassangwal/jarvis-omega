# JARVIS OMEGA - Auto-Start Verification Script
# Run this to verify auto-start is properly configured

Write-Host "🔍 JARVIS OMEGA Auto-Start Verification" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Cyan

# Check 1: Windows Registry Auto-Start
Write-Host "`n1. Checking Windows Registry Auto-Start..." -ForegroundColor Yellow
$regPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$jarvisEntry = Get-ItemProperty -Path $regPath -Name "JARVIS OMEGA" -ErrorAction SilentlyContinue

if ($jarvisEntry) {
    Write-Host "✅ Registry entry found: $($jarvisEntry.'JARVIS OMEGA')" -ForegroundColor Green
} else {
    Write-Host "❌ Registry entry NOT found" -ForegroundColor Red
    Write-Host "   Run: Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'JARVIS OMEGA' -Value '$(Get-Command jarvis-omega.exe).Source'" -ForegroundColor Yellow
}

# Check 2: Ollama Service
Write-Host "`n2. Checking Ollama Service..." -ForegroundColor Yellow
try {
    $ollama = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -ErrorAction Stop
    Write-Host "✅ Ollama API responding" -ForegroundColor Green
    Write-Host "   Models: $($ollama.models.Count) models loaded" -ForegroundColor Gray
} catch {
    Write-Host "❌ Ollama not responding on localhost:11434" -ForegroundColor Red
    Write-Host "   Run: ollama serve" -ForegroundColor Yellow
}

# Check 3: JARVIS API
Write-Host "`n3. Checking JARVIS API..." -ForegroundColor Yellow
try {
    $api = Invoke-RestMethod -Uri "http://localhost:8080/health" -Method Get -ErrorAction Stop
    Write-Host "✅ JARVIS API responding" -ForegroundColor Green
} catch {
    Write-Host "❌ JARVIS API not responding on localhost:8080" -ForegroundColor Red
}

# Check 4: Frontend
Write-Host "`n4. Checking Frontend..." -ForegroundColor Yellow
try {
    $frontend = Invoke-RestMethod -Uri "http://localhost:3000" -Method Get -ErrorAction Stop
    Write-Host "✅ Frontend accessible" -ForegroundColor Green
} catch {
    try {
        $frontend = Invoke-RestMethod -Uri "http://localhost:5173" -Method Get -ErrorAction Stop
        Write-Host "✅ Frontend accessible (Vite dev server on 5173)" -ForegroundColor Green
    } catch {
        Write-Host "❌ Frontend not accessible" -ForegroundColor Red
    }
}

# Check 4: Auto-start registry entry
Write-Host "`n4. Verifying Auto-Start Registry Entry..." -ForegroundColor Yellow
$regPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$jarvisEntry = Get-ItemProperty -Path $regPath -Name "JARVIS OMEGA" -ErrorAction SilentlyContinue

if ($jarvisEntry) {
    Write-Host "✅ Auto-start registry entry exists" -ForegroundColor Green
    Write-Host "   Path: $($jarvisEntry.'JARVIS OMEGA')" -ForegroundColor Gray

    # Verify the executable exists
    $exePath = $jarvisEntry.'JARVIS OMEGA'
    if (Test-Path $exePath) {
        Write-Host "   ✅ Executable exists at path" -ForegroundColor Green
    } else {
        Write-Host "   ❌ Executable NOT found at path!" -ForegroundColor Red
        Write-Host "   Path: $exePath" -ForegroundColor Red
    }
} else {
    Write-Host "❌ Auto-start NOT configured!" -ForegroundColor Red
    Write-Host "   Run the enable-auto-start.ps1 script to enable" -ForegroundColor Yellow
}

# Check 5: Ollama Models
Write-Host "`n5. Checking Ollama Models..." -ForegroundColor Yellow
try {
    $models = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get
    if ($models.models.Count -gt 0) {
        Write-Host "✅ Ollama models loaded: $($models.models.Count) models" -ForegroundColor Green
        $models.models | ForEach-Object { Write-Host "   - $($_.name) ($([math]::round($_.size/1GB)) GB)" -ForegroundColor Gray }
    } else {
        Write-Host "⚠️ No models loaded" -ForegroundColor Yellow
        Write-Host "   Run: ollama pull llama3.3:latest && ollama pull deepseek-r1:latest && ollama pull nomic-embed-text" -ForegroundColor Yellow
    }
} catch {
    Write-Host "❌ Could not fetch models" -ForegroundColor Red
}

Write-Host "`n===========================================" -ForegroundColor Cyan
Write-Host "✅ Verification Complete!" -ForegroundColor Green
Write-Host "`nTo enable auto-start manually, run:" -ForegroundColor Yellow
Write-Host "  .\enable-auto-start.ps1" -ForegroundColor Cyan
Write-Host "`nTo test auto-start: Restart your PC and check if JARVIS starts automatically" -ForegroundColor Cyan