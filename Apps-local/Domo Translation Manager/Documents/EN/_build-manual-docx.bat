@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Regenerate the manual docx from the .md (cover = YAML metadata, TOC = --toc, page break after the cover)
where pandoc >nul 2>nul || (echo [ERROR] pandoc not found & pause & exit /b 1)
pandoc "Domo-Translation-Manager-Manual.md" -o "Domo-Translation-Manager-Manual.docx" --from "commonmark_x+attributes" --reference-doc "pandoc-reference.docx" --toc --toc-depth=3 --include-before-body "_cover-pagebreak.openxml"
if errorlevel 1 (echo [ERROR] pandoc failed & pause & exit /b 1)
echo Done: regenerated Domo-Translation-Manager-Manual.docx
pause
