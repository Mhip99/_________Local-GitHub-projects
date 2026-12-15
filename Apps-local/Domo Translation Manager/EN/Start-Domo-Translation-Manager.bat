@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Domo Translation Manager Hub (Dashboard)
set "PY=python"
where python >nul 2>nul || set "PY=py"
rem --- Default paths (machine-independent). Override per environment in _dtm-paths.bat (optional, not in Git) with set CACHE= ---
set "CACHE=%~dp0_Index"
if exist "%~dp0_dtm-paths.bat" call "%~dp0_dtm-paths.bat"
rem --- LanguageTool (English real-time grammar, optional) is NOT auto-started. Run Start-LanguageTool.bat manually only when you need it ---
echo.
echo  Starting Domo Translation Manager Hub... a browser window will open automatically.
echo  (LanguageTool is NOT auto-started. Run Start-LanguageTool.bat only when you need the English grammar check.)
echo  To stop: press Ctrl+C in this window, or just close it.
echo.
"%PY%" "%~dp0projects.py" serve --cache-dir "%CACHE%" --template "%~dp0TM-Match-Explorer-demo.html" --engine "%~dp0tm_match_analysis.py"
echo.
echo  Server stopped.
pause
