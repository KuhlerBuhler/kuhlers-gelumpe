@echo off
rem Double-click to start the electribe JTAG rescue from Windows.
if exist "%~dp0start.ps1" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.ps1 | iex"
)
pause
