@echo off
chcp 65001 >nul
title JARVIS OMEGA - Auto-Start Verification
color 0A

echo.
echo ============================================================
echo   JARVIS OMEGA - Auto-Start Verification
echo ============================================================
echo.

echo [1/5] Checking Windows Registry Auto-Start...
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "JARVIS OMEGA" >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Registry entry found
    reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "JARVIS OMEGA"
) else (
    echo [FAIL] Registry entry NOT found
    echo Run: enable-auto-start.ps1
)

echo.
echo [2/5] Checking Startup Folder Shortcut...
if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk" (
    echo [OK] Startup shortcut exists
) else (
    echo [WARN] Startup shortcut not found
)

echo.
echo [3/5] Checking Ollama Service...
curl -s http://localhost:11434/api/tags >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Ollama API responding
    curl -s http://localhost:11434/api/tags | findstr /c:"name" >nul 2>&1 && echo "   Models loaded"
) else (
    echo [FAIL] Ollama not responding
    echo    Run: ollama serve
)

echo.
echo [4/5] Checking JARVIS Backend API...
curl -s http://localhost:8080/health >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] JARVIS API responding
) else (
    echo [FAIL] JARVIS API not responding
    echo    Start backend: cd backend && python -m uvicorn main:app --reload --port 8080
)

echo.
echo [5/5] Checking Frontend...
curl -s http://localhost:3000 >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Frontend accessible (port 3000)
) else (
    curl -s http://localhost:5173 >nul 2>&1
    if %errorlevel% equ 0 (
        echo [OK] Frontend accessible (Vite dev server on 5173)
    ) else (
        echo [FAIL] Frontend not accessible
        echo    Start: cd frontend && npm run dev
    )
)

echo.
echo ==========================================
echo   VERIFICATION COMPLETE
echo ==========================================
echo.
echo Next steps if any checks failed:
echo 1. Run: .\enable-auto-start.ps1 (as Administrator)
echo 2. Start Ollama: ollama serve
echo 3. Start backend: cd backend && python -m uvicorn main:app --reload --port 8080
echo 4. Start frontend: cd frontend && npm run dev
echo.
pause