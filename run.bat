@echo off
rem Study Bot launcher: double-click to start the web app at http://localhost:8501
setlocal
cd /d "%~dp0"
title Study Bot

rem 1. uv (package manager)
where uv >nul 2>nul
if errorlevel 1 (
    echo Installing uv...
    python -m pip install --quiet uv
    if errorlevel 1 (
        echo Could not install uv. Install Python 3.11+ from python.org and try again.
        pause
        exit /b 1
    )
)

rem 2. Dependencies (fast no-op when already installed)
echo Checking dependencies...
uv sync --quiet
if errorlevel 1 (
    echo Dependency install failed. See the messages above.
    pause
    exit /b 1
)

rem 3. .env with the Gemini API key
if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo.
    echo Created .env - paste your free Gemini API key after GEMINI_API_KEY=
    echo Get one at https://aistudio.google.com  ^(Get API key^), save the file, then close Notepad.
    notepad ".env"
)
findstr /r /c:"^GEMINI_API_KEY=..*" ".env" >nul
if errorlevel 1 (
    echo.
    echo Warning: GEMINI_API_KEY is empty in .env - questions will fail until you add it.
    echo.
)

rem 4. Data folder for your materials
if not exist "data\raw" mkdir "data\raw"

rem 5. Start the app (localhost only until phone access is set up in Phase 2)
echo.
echo Starting Study Bot at http://localhost:8501
echo Put PDFs in data\raw\^<module^>\week_^<nn^>\ and ingest them with:
echo     uv run study-bot ingest data\raw
echo Close this window or press Ctrl+C to stop.
echo.
start "" cmd /c "timeout /t 5 >nul & start http://localhost:8501"
uv run streamlit run src\study_bot\ui\app.py --server.address localhost --server.port 8501 --server.headless true --browser.gatherUsageStats false

pause
