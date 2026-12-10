@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "site\index.html" (
  echo Building site...
  python tools\build_site.py
)
python tools\serve.py --open
pause
