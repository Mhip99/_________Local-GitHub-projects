# Domo Translation Manager — TM Match Explorer (Preparation & Setup)

A CAT tool for translating Domo documentation (TM match → Pre-translation → TEP in the browser → write-back to TM). **Local-only** (`127.0.0.1`); as a rule, confidential content is not sent externally. This document covers installation on another machine (identical to the manual's "Chapter 1: Preparation").

## 1. Requirements
- Windows + **Python 3.x** (`python` must be on your PATH).
- (Optional) **LanguageTool**: required if you want real-time English grammar checking (installed automatically via `_install-LanguageTool.bat`).
- (Optional) **pandoc**: only if you want to regenerate the manual docx.

## 2. Obtaining the tool
- Obtain it by copying the shared application folder (`Domo Translation Manager\EN\`) and this manual (`Documents\EN\`). If you copy the entire folder, it will run as-is on any machine.

## 3. Path configuration (per machine, optional)
- To change the location of the index cache or LanguageTool from the defaults, copy `_dtm-paths.bat.sample` to **`_dtm-paths.bat`** and set `set "CACHE=…"` (index cache) / `set "LTDIR=…"` (LanguageTool). This file is **not tracked by Git** (i.e., it is machine-specific).
- Defaults when unset: index cache = `Domo Translation Manager\EN\_Index` (created automatically on first run), LanguageTool = `%LOCALAPPDATA%\Domo Translation Manager-LT`.

## 4. Placing TM data (important)
- The TM (XTM TMX files, etc., hundreds of MB) is **not included in the repository**. Each user places their own TMX files and specifies their path when creating a project. **Without a TM, analysis, the TM tab, and Concordance will not work** (though the UI itself will still launch).

## 5. Launching
- Double-click **`Start-Domo-Translation-Manager.bat`** → open `http://127.0.0.1:8765/` in your browser.
- **Closing** the black console window **stops** the tool (LanguageTool stops at the same time).
- Recommended browser: **Edge**, or Chrome with extensions (such as Dark Reader) disabled for `127.0.0.1` (if an extension strips the CSS, the display will break).

## 6. Creating and running a project
- On the "Project" tab (or via launcher `[C]`), specify the source (.json / .mdx / a folder), the main TM, and the Product/sub TMs, then create → run (re-analyze).
- In the generated article tabs (**TEP tabs**), review and confirm → **"TEP Complete"** (writes the confirmed translation back to its source TM) / **"Output"** (exports the translated version in its original format; note that `2_For review` will be overwritten → `3_Final` or a location of your choice is recommended).

## 7. (Optional) Real-time English grammar (LanguageTool)
- Run **`_install-LanguageTool.bat`** once (automatically downloads and extracts a portable JRE + LanguageTool to `%LOCALAPPDATA%\Domo Translation Manager-LT`; about 290MB).
- Only when you want to use English checking, manually launch **`Start-LanguageTool.bat`** (`127.0.0.1:8081`; closing the window stops it / it does not start automatically, to save memory). With **"Text Check" ON** on the toolbar, English uses the real-time bottom panel and Japanese uses Claude's semi-automatic review (neither sends data externally).

## 8. (Optional) Regenerating the manual docx
- After installing pandoc, run `_build-manual-docx.bat`. The master copy of the manual is `Domo-Translation-Manager-Manual.md` (the docx is a generated artifact).

## Security & Notes
- Local-only; `/api/*` requires a token; Host validation (blocks DNS rebinding); rendering always passes untrusted data (TM/MT/Claude/LanguageTool output) through `esc()`. See **§11 Security** in the manual for details.
- Because it may contain confidential (Domo) content, share the repository only **within the scope of your organization's information-management rules**.
- The only data sent externally is MT and the **Claude review** of Japanese checking (same as existing practice). LanguageTool, fonts, and the built-in spell checker (basic) do not send data externally.
