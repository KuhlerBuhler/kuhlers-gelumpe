@echo off
rem Double-click to start the electribe JTAG rescue from Windows. start.ps1 is UTF-8 without BOM (a BOM breaks irm | iex).
if exist "%~dp0start.ps1" (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content -Encoding UTF8 -Raw '%~dp0start.ps1' | iex"
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.ps1 | iex"
)
pause
