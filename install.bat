@echo off
setlocal EnableDelayedExpansion
echo ============================================================
echo  Game Scoop! Downloader - Installer
echo ============================================================
echo.

:: ── Python check ────────────────────────────────────────────
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python not found.
    echo Download Python 3.10+ from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

:: ── Python dependencies ──────────────────────────────────────
echo Installing Python dependencies...
python -m pip install --upgrade pip --quiet
python -m pip install requests beautifulsoup4 lxml mutagen --quiet
echo Python dependencies installed.
echo.

:: ── ffmpeg ───────────────────────────────────────────────────
if exist "%~dp0ffmpeg.exe" (
    echo ffmpeg already present, skipping download.
) else (
    echo Downloading ffmpeg ^(this may take a minute^)...
    powershell -NoProfile -Command ^
        "Invoke-WebRequest -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile '%~dp0ffmpeg.zip' -UseBasicParsing"

    if not exist "%~dp0ffmpeg.zip" (
        echo ERROR: ffmpeg download failed. Check your internet connection.
        pause
        exit /b 1
    )

    echo Extracting ffmpeg...
    powershell -NoProfile -Command ^
        "Expand-Archive -Path '%~dp0ffmpeg.zip' -DestinationPath '%~dp0ffmpeg_tmp' -Force"

    :: Copy ffmpeg.exe out of the versioned subfolder
    for /r "%~dp0ffmpeg_tmp" %%f in (ffmpeg.exe) do (
        copy /y "%%f" "%~dp0ffmpeg.exe" >nul
    )

    :: Clean up
    del /q "%~dp0ffmpeg.zip"
    rmdir /s /q "%~dp0ffmpeg_tmp"

    if exist "%~dp0ffmpeg.exe" (
        echo ffmpeg installed successfully.
    ) else (
        echo ERROR: ffmpeg extraction failed.
        pause
        exit /b 1
    )
)

echo.
echo ============================================================
echo  Installation complete.
echo  Starting the app...
echo ============================================================
echo.
python "%~dp0game_scoop_downloader.py"
pause
