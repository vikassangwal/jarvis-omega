@echo off
chcp 65001 >nul
title JARVIS OMEGA - Auto-Start Setup
color 0A

echo.
echo ============================================================
echo   JARVIS OMEGA - AUTO-START SETUP
echo ============================================================
echo.
echo This script will configure JARVIS OMEGA to automatically
echo start when you log into Windows - just like Iron Man's JARVIS!
echo.

REM Check if running as Administrator
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo.
    echo [WARNING] Not running as Administrator.
    echo For best results, please run this as Administrator.
    echo Right-click this file and select "Run as Administrator"
    echo.
    pause
)

echo.
echo [1/4] Finding JARVIS OMEGA executable...

REM Try to find the executable
set "JARVIS_EXE="
for %%I in (
    "%LOCALAPPDATA%\Programs\JARVIS OMEGA\JARVIS OMEGA.exe"
    "%USERPROFILE%\AppData\Local\Programs\JARVIS OMEGA\JARVIS OMEGA.exe"
    "C:\Program Files\JARVIS OMEGA\JARVIS OMEGA.exe"
    "C:\Program Files (x86)\JARVIS OMEGA\JARVIS OMEGA.exe"
) do (
    if exist "%%~I" (
        set "JARVIS_EXE=%%~I"
        goto :found_exe
    )
)

:found_exe
if "%JARVIS_EXE%"=="" (
    echo.
    echo Could not find JARVIS OMEGA executable automatically.
    echo.
    set /p JARVIS_EXE="Enter full path to JARVIS OMEGA.exe: "
    if not exist "%JARVIS_EXE%" (
        echo File not found: %JARVIS_EXE%
        pause
        exit /b 1
    )
)

echo.
echo Found: %JARVIS_EXE%
echo.

REM Add to Windows Registry for auto-start
echo [2/4] Adding to Windows Registry (HKCU\Run)...
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "JARVIS OMEGA" /t REG_SZ /d "\"%JARVIS_EXE%\" --minimized" /f >nul 2>&1
if errorlevel 1 (
    echo [WARNING] Failed to write to registry. Run as Administrator.
    echo Trying alternative method...
    powershell -Command "Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'JARVIS OMEGA' -Value '\"%JARVIS_EXE%\" --minimized'"
) else (
    echo [OK] Registry entry added successfully
)

REM Create shortcut in Startup folder as backup
echo.
echo [3/4] Creating Startup folder shortcut...
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT_PATH=%STARTUP_DIR%\JARVIS OMEGA.lnk"

powershell -Command ^
    "$s = New-Object -ComObject WScript.Shell; ^
    $sc = $s.CreateShortcut('%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk'); ^
    $sc.TargetPath = '%JARVIS_EXE%'; ^
    $sc.Arguments = '--minimized'; ^
    $sc.Description = 'JARVIS OMEGA - Autonomous AI Assistant'; ^
    $sc.Save()" 2>nul

if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk" (
    echo [OK] Startup shortcut created
) else (
    echo [WARNING] Could not create startup shortcut
)

echo.
echo [4/4] Verifying auto-start configuration...

REM Verify registry
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "JARVIS OMEGA" >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Registry entry confirmed
) else (
    echo [WARNING] Registry entry not found - may need Administrator rights
)

REM Check startup shortcut
if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS OMEGA.lnk" (
    echo [OK] Startup shortcut created
) else (
    echo [INFO] Startup shortcut not found (registry method should still work)
)

echo.
echo ==========================================
echo  AUTO-START CONFIGURATION COMPLETE!
echo ==========================================
echo.
echo JARVIS OMEGA will now automatically start when you log into Windows.
echo It will start minimized in the system tray - just like Iron Man's JARVIS!
echo.
echo Next steps:
echo 1. Restart your computer to test auto-start
echo 2. JARVIS will start minimized in system tray
echo 4. Press Ctrl+Space to show/hide the window
echo 5. Say "Hey Jarvis" or double-clap to activate voice
echo.
echo To DISABLE auto-start later, run: disable-auto-start.bat
echo.
pause