@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Domo Translation Manager Hub (Dashboard)
rem --- Prefer the bundled portable Python; fall back to system python/py if missing ---
set "PY=%~dp0python\python.exe"
if not exist "%PY%" set "PY=python"
if "%PY%"=="python" where python >nul 2>nul || set "PY=py"
rem --- 既定パス（マシン非依存）。環境別の上書きは _dtm-paths.bat（任意・Git管理外）で set CACHE= ---
set "CACHE=%~dp0_Index"
if exist "%~dp0_dtm-paths.bat" call "%~dp0_dtm-paths.bat"
rem --- LanguageTool（英語リアルタイム文法・任意）は自動起動しません。使う時だけ 起動_LanguageTool.bat を手動実行してください ---
echo.
echo  Starting Domo Translation Manager Hub... a browser window will open automatically.
echo  (LanguageTool is NOT auto-started. Run 起動_LanguageTool.bat only when you need the English grammar check.)
echo  To stop: press Ctrl+C in this window, or just close it.
echo.
"%PY%" "%~dp0projects.py" serve --cache-dir "%CACHE%" --template "%~dp0TM-Match-Explorer-demo.html" --engine "%~dp0tm_match_analysis.py"
echo.
echo  Server stopped.
pause
