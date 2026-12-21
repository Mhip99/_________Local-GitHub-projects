@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem マニュアル docx を .md から再生成 (表紙=YAMLメタデータ, 目次=--toc, 表紙後に改ページ)
where pandoc >nul 2>nul || (echo [ERROR] pandoc が見つかりません & pause & exit /b 1)
pandoc "Domo-Translation-Manager-マニュアル_ポータブルPython版.md" -o "Domo-Translation-Manager-マニュアル_ポータブルPython版.docx" --from "commonmark_x+attributes" --reference-doc "pandoc-reference.docx" --toc --toc-depth=3 --include-before-body "_cover-pagebreak.openxml"
if errorlevel 1 (echo [ERROR] pandoc 失敗 (フルマニュアル) & pause & exit /b 1)
pandoc "ポータブルPython版_クイックスタート.md" -o "ポータブルPython版_クイックスタート.docx" --from "commonmark_x+attributes" --reference-doc "pandoc-reference.docx" --toc --toc-depth=3 --include-before-body "_cover-pagebreak.openxml"
if errorlevel 1 (echo [ERROR] pandoc 失敗 (クイックスタート) & pause & exit /b 1)
echo 完了: フルマニュアルとクイックスタートの docx を再生成しました。
pause
