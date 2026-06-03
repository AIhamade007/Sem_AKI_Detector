@echo off
echo === AKI Clinical Dashboard Setup ===
echo.

echo [1/3] Checking Python...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python not found. Install Python 3.10+ from https://www.python.org/
    pause
    exit /b 1
)
python --version

echo [2/3] Upgrading pip...
python -m pip install --upgrade pip

echo [3/3] Installing dependencies (flask, pandas)...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo ERROR: pip install failed
    pause
    exit /b 1
)
echo   Done

echo.
echo === Setup complete ===
echo Run the app with:  python app.py
pause
