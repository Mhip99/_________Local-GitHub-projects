@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Domo Translation Manager - LanguageTool (English grammar)
rem --- LanguageTool を手動起動（英語リアルタイム文法用・任意）。この窓を閉じると LT が止まります ---
set "LTDIR=%LOCALAPPDATA%\Domo Translation Manager-LT"
if exist "%~dp0_dtm-paths.bat" call "%~dp0_dtm-paths.bat"
set "JREEXE="
set "LTJAR="
for /d %%J in ("%LTDIR%\jdk*") do set "JREEXE=%%J\bin\java.exe"
for /d %%L in ("%LTDIR%\LanguageTool-*") do set "LTJAR=%%L\languagetool-server.jar"
if not exist "%JREEXE%" goto noLT
if not exist "%LTJAR%" goto noLT
echo.
echo  Starting LanguageTool on 127.0.0.1:8081 ...
echo  To stop: close this window (or Ctrl+C).
echo.
"%JREEXE%" -cp "%LTJAR%" org.languagetool.server.HTTPServer --port 8081
goto end
:noLT
echo.
echo  LanguageTool / JRE が見つかりません: "%LTDIR%"
echo  先に _install-LanguageTool.bat を実行して導入してください。
pause
:end
