@echo off
chcp 65001 >nul
title JARVIS OMEGA - Quick Start
color 0A

echo.
echo ============================================================
echo   JARVIS OMEGA - QUICK START
echo ============================================================
echo.

echo Checking prerequisites...

REM Check Docker
docker version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Docker not found. Please install Docker Desktop.
    echo Download: https://www.docker.com/products/docker-desktop/
    pause
    exit /b 1
)
echo [OK] Docker: Installed

REM Check Node.js
node --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Node.js not found. Install from https://nodejs.org/
    pause
    exit /b 1
)
echo [OK] Node.js: Installed

REM Check Rust
cargo --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Rust not found. Install from https://rustup.rs/
    pause
    exit /b 1
)
echo [OK] Rust: Installed

REM Check Tauri CLI
cargo tauri --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Installing Tauri CLI...
    cargo install tauri-cli
)

echo.
echo [OK] All prerequisites satisfied!
echo.

REM Check if .env exists
if not exist .env (
    echo.
    echo Creating .env from template...
    if exist .env.example (
        copy .env.example .env
        echo [OK] Created .env from template
        echo.
        echo IMPORTANT: Edit .env and add your API keys!
        echo.
        pause
    ) else (
        echo [WARNING] No .env.example found. Create .env manually.
    )
) else (
    echo [OK] .env file exists
)

echo.
echo ============================================================
echo   STARTING JARVIS OMEGA
echo ============================================================
echo.

echo Starting Docker containers...
docker-compose up -d

echo.
echo Waiting for services to start...
timeout /t 10 /nobreak >nul

echo.
echo Checking services...

curl -s http://localhost:11434/api/tags >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Ollama: Running
) else (
    echo [WARN] Ollama not responding. Starting...
    ollama serve &
)

curl -s http://localhost:8080/health >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Backend API: Running
) else (
    echo [WARN] Backend not responding. Starting...
    cd backend && python -m uvicorn main:app --reload --port 8080 &
)

echo.
echo ============================================================
echo   JARVIS OMEGA IS READY!
echo ============================================================
echo.
echo Access Points:
echo   Frontend:     http://localhost:3000 (or 5173)
echo   Backend API:  http://localhost:8080
echo   API Docs:     http://localhost:8080/docs
echo   Grafana:      http://localhost:3001 (admin/admin)
echo   Prometheus:   http://localhost:9090
echo.
echo Ollama Models (run once):
echo   ollama pull llama3.3:latest
echo   ollama pull deepseek-r1:latest
echo   ollama pull nomic-embed-text
echo.
echo Auto-start is ENABLED - JARVIS will start on Windows login!
echo.
echo Press Ctrl+C to stop all services.
echo.

pause