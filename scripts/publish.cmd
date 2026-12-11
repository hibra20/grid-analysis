@echo off
setlocal
set "release_python=%~dp0..\backend\.venv\Scripts\python.exe"
if not exist "%release_python%" (
  echo Backend-Umgebung fehlt. Zuerst das Projekt-Setup ausfuehren. 1>&2
  exit /b 1
)
"%release_python%" "%~dp0publish_release.py" %*
exit /b %errorlevel%
