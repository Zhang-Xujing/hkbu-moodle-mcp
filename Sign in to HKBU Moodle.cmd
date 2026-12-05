@echo off
setlocal
set "HKBU_MCP_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%HKBU_MCP_PYTHON%" set "HKBU_MCP_PYTHON=%~dp0..\..\work\hkbu-moodle-runtime\Scripts\python.exe"
if not exist "%HKBU_MCP_PYTHON%" (
  echo Set up the Python environment using README.md.
  pause
  exit /b 1
)
"%HKBU_MCP_PYTHON%" -B "%~dp0sign_in.py"
if errorlevel 1 pause
