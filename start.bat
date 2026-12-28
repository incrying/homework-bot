@echo off
rem The whole block is read before git pull can replace this file.
(
  cd /d "%~dp0"
  echo Updating...
  git pull --ff-only || echo [WARN] Update failed. Starting the current version.
  call run.bat
  exit /b
)
