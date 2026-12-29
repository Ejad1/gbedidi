@echo off
cd /d "%~dp0"
chcp 65001 >nul
if not exist .studio_home (echo Studio non installe. Lancez : python scripts\install.py & pause & exit /b 1)
set /p STUDIO_HOME=<.studio_home
"%STUDIO_HOME%\venv\Scripts\python.exe" -X utf8 -m studio.api %*
if errorlevel 1 pause
