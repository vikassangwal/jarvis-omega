# JARVIS OMEGA - Complete System Test
# Run this to verify all components are working

Write-Host "🧪 JARVIS OMEGA - Complete System Test" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

$allPassed = $true

function Test-Component {
    param($name, $testScript, $successMsg, $failMsg)
    try {
        $result = & $testScript
        if ($result) {
            Write-Host "✅ $successMsg" -ForegroundColor Green
            return $true
        } else {
            Write-Host "❌ $failMsg" -ForegroundColor Red
            return $false
        }
    } catch {
        Write-Host "❌ $failMsg - Error: $_" -ForegroundColor Red
        return $false
    }
}

$allPassed = $true

# Test 1: Docker Services
$allPassed = Test-Component "Docker Services" {
    $containers = docker ps --format "table {{.Names}}\t{{.Status}}" 2>$null
    $containers -match "jarvis" -and $containers -match "Up"
} "Docker containers running" "Docker containers not running"

# Test 2: Ollama
$allPassed = Test-Component "Ollama API" {
    $resp = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 5 -ErrorAction Stop
    $resp.models.Count -gt 0
} "Ollama API responding with models" "Ollama not responding or no models"

# Test 3: JARVIS Backend API
$allPassed = Test-Component "JARVIS Backend API" {
    $resp = Invoke-RestMethod -Uri "http://localhost:8080/health" -Method Get -TimeoutSec 5 -ErrorAction Stop
    $true
} "Backend API responding" "Backend API not responding"

# Test 4: Frontend
$frontendOk = $false
try {
    $resp = Invoke-RestMethod -Uri "http://localhost:3000" -Method Get -TimeoutSec 5 -ErrorAction Stop
    $frontendOk = $true
} catch {
    try {
        $resp = Invoke-RestMethod -Uri "http://localhost:5173" -Method Get -TimeoutSec 5 -ErrorAction Stop
        $frontendOk = $true
    } catch { $frontendOk = $false }
}
$allPassed = Test-Component "Frontend" { $frontendOk } "Frontend accessible" "Frontend not accessible"

# Test 5: Auto-start registry
$regPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$jarvisEntry = Get-ItemProperty -Path $regPath -Name "JARVIS OMEGA" -ErrorAction SilentlyContinue
$autoStartOk = $jarvisEntry -ne $null -and (Test-Path $jarvisEntry.'JARVIS OMEGA')
$allPassed = Test-Component "Auto-start Registry" { $autoStartOk } "Auto-start configured" "Auto-start NOT configured"

# Test 6: Startup shortcut
$startupShortcut = Join-Path [Environment]::GetFolderPath('Startup') "JARVIS OMEGA.lnk"
$shortcutOk = Test-Path $startupShortcut
$allPassed = Test-Component "Startup Shortcut" { $shortcutOk } "Startup shortcut exists" "Startup shortcut missing"

# Test 6: Ollama Models
try {
    $models = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 5
    $modelCount = $models.models.Count
    $modelCheck = $modelCount -gt 0
    $allPassed = Test-Component "Ollama Models" { $modelCheck } "Models loaded: $($models.models.Count)" "No models loaded"
} catch {
    $allPassed = $false
    Write-Host "❌ Ollama Models - Could not fetch" -ForegroundColor Red
}

# Summary
Write-Host "`n=========================================" -ForegroundColor Cyan
if ($allPassed) {
    Write-Host "🎉 ALL TESTS PASSED! JARVIS is ready!" -ForegroundColor Green
} else {
    Write-Host "⚠️  Some tests failed. Check output above." -ForegroundColor Yellow
}
Write-Host "=========================================" -ForegroundColor Cyan