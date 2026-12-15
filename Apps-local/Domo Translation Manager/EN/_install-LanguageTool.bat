@echo off
chcp 65001 >nul
set "LTDIR=%LOCALAPPDATA%\Domo Translation Manager-LT"
echo Installing LanguageTool + a portable JRE to "%LTDIR%" (about 290MB, a few minutes).
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=$env:LOCALAPPDATA+'\Domo Translation Manager-LT'; New-Item -ItemType Directory -Force -Path $d ^| Out-Null; $ProgressPreference='SilentlyContinue'; Write-Host 'Downloading JRE...'; Invoke-WebRequest 'https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jre/hotspot/normal/eclipse?project=jdk' -OutFile ($d+'\jre.zip'); Expand-Archive ($d+'\jre.zip') $d -Force; Write-Host 'Downloading LanguageTool...'; Invoke-WebRequest 'https://languagetool.org/download/LanguageTool-stable.zip' -OutFile ($d+'\lt.zip'); Expand-Archive ($d+'\lt.zip') $d -Force; Remove-Item ($d+'\jre.zip'),($d+'\lt.zip') -Force; Write-Host 'Done: '+$d"
pause
