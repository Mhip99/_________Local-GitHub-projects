---
title: "Domo Translation Manager Operation Manual"
subtitle: "TM Match Explorer — Hub, TEP Window, TM Tab (TM editing), Reference Box, Glossary Pane Editing, Concordance, History Tab, Multi-format Output, Optional MT, Translation History (TM-accumulating)"
author: "Domo Translation Manager"
date: "2026-12-01"
lang: en-US
---

Domo Translation Manager is a local-only computer-aided translation (CAT) tool that matches a source document against a translation memory (TM), automatically generates a Pre-translation based on the match rate, and then lets you edit and confirm (TEP) everything in a browser GUI from start to finish.

**Key features**: TM matching and Pre-translation (accelerated by an index cache) / one-click hub launch and project management / a full browser GUI for every feature (TEP window, TM tab, Reference box, glossary, Concordance, history tab) / TEP completion that writes confirmed translations back to the matched source TM (accumulating translation history) / optional use of MT (AI draft translation) / output of the final version in the original format (JSON / DOCX / XLSX). Intermediate artifacts are collected in each project's `_dtm` folder.

> Distribution: the application itself is in `Domo Translation Manager\EN\`, and this manual is in `Domo Translation Manager\Documents\EN\`. Copy the whole folder and it will run as-is on any machine (you provide/specify the TM data and index yourself).

## 1. Getting started (setup)

Installation steps for a different machine (identical to the `README.md` bundled with the repository). This tool is local-only (`127.0.0.1`) and, as a rule, does not send confidential data externally.

### 1.1 Requirements
- Windows plus **Python 3.x** (with `python` on the PATH).
- (Optional) **LanguageTool**: if you want real-time English grammar checking (installed automatically by `_install-LanguageTool.bat`).
- (Optional) **pandoc**: only if you want to regenerate the docx version of this manual.

### 1.2 Obtaining the tool
- Obtain it by copying the shared application folder (`Domo Translation Manager\EN\`) and this manual (`Documents\EN\`). Copy the whole folder and it runs as-is on any machine.

### 1.3 Path configuration (per machine, optional)
- To change the location of the index cache or LanguageTool from the defaults, copy `_dtm-paths.bat.sample` to **`_dtm-paths.bat`** and set `set "CACHE=…"` (index cache) / `set "LTDIR=…"` (LanguageTool) (**not tracked by Git** = machine-specific).
- Defaults: index = `Domo Translation Manager\EN\_Index` (created automatically on first run), LanguageTool = `%LOCALAPPDATA%\Domo Translation Manager-LT`.

### 1.4 Placing TM data (important)
- The TM (TMX files from XTM, etc.; hundreds of MB) is **not included in the repository**. Place the TMX yourself and specify its path when you create a project. **Without a TM, analysis, the TM tab, and Concordance will not work** (the UI can still start).

### 1.5 Launching
- Double-click **`Start-Domo-Translation-Manager.bat`** → open `http://127.0.0.1:8765/` in your browser. Closing the black console window stops it (LanguageTool stops at the same time).
- Recommended browsers: **Edge**, or Chrome with extensions (Dark Reader, etc.) disabled for `127.0.0.1`.

### 1.6 Creating and running a project
- In the "Projects" tab (or launcher `[C]`), specify the source, main TM, and Product/sub TMs to create a project, then run it. Review and confirm in the generated article (TEP tab) → "TEP completion" / "Output" (details in §4, §4a/4b/4c).

### 1.7 (Optional) Real-time English grammar (LanguageTool)
- Run **`_install-LanguageTool.bat`** once (it automatically installs a portable JRE plus LanguageTool into `%LOCALAPPDATA%\Domo Translation Manager-LT`; about 290 MB). From then on, **start `Start-LanguageTool.bat` manually only when you need the English check** (it does not start automatically, to save memory; alternatively use the **"Start LanguageTool" button** in the work-view action row). With "Text check" ON in the action row, English is checked in real time and Japanese is checked semi-automatically by Claude (no external transmission). Details in §10.25.

### 1.8 (Optional) Regenerating the manual docx
The master of this manual is the Markdown file `Domo-Translation-Manager-Manual.md`; the `.docx` is generated from it. Regenerate the docx after you edit the `.md`:

1. Install **pandoc** if you have not already (https://pandoc.org).
2. Keep `Domo-Translation-Manager-Manual.md`, `pandoc-reference.docx`, and `_cover-pagebreak.openxml` together in this folder (`Documents\EN\`).
3. Double-click **`_build-manual-docx.bat`**. It rebuilds `Domo-Translation-Manager-Manual.docx` in the same folder (overwriting the old one), with the cover from the YAML front matter, a table of contents, and a page break after the cover.

- **Edit the `.md`, not the `.docx`** — the docx is a build output and is overwritten on the next run. If you only need to read the manual, you do not need pandoc or this step.

> Security note: local-only, `/api/*` token required, Host validation, untrusted data is always passed through `esc()`. Details in **§11 Security**. Because it may contain confidential (Domo) content, share the repository only within the bounds of internal policy.

## 2. Component files

| File | Role |
|---|---|
| `Start-Domo-Translation-Manager.bat` | **One-click launch** (`projects.py serve` plus automatic browser open). Use this normally. **LanguageTool does not start automatically** (start `Start-LanguageTool.bat` only when needed). **Closing the black console stops it.** |
| `Start-LanguageTool.bat` | **Starts LanguageTool manually** (for real-time English grammar, optional, `127.0.0.1:8081`). Closing this window stops LT. Shows guidance if not installed. |
| `tm_index.py` | **(1)** Builds the index plus a pickle cache. Retains the version history of past translations (`exact_hist`) plus the **source TM (`src_tm`)** and the **approval status (`src_status` = approved/notapproved)** (for per-entry write-back on TEP completion and confidence display). |
| `tm_match_analysis.py` | **Pass 1**: analysis plus Pre-translation. Supports (2) batch and (3) combined. Each segment gets a translation history `hist`. `--run-mt` / `<x>` tag normalization of TM-matched translations / `META.runMT`. |
| `inject_mt.py` | **Pass 3**: applies MT. Single plus (3) batch (combined). When `META.runMT=false`, MT goes into the history (`{ja,mt:true}`) rather than the translation field. |
| `tm_writeback.py` | **Pass 4**: writes confirmed TEP rows (XLIFF) back to Live_TM. **Accumulating** (keeps past translations). The core is `tm_writeback_lib.py`. |
| `tm_writeback_lib.py` | Core of the accumulating merge (side-effect free). Shared by manual write-back (`tm_writeback.py`) and **TEP completion** (per-entry write-back to the matched source TM). |
| `ui_glossary.py` | Extracts UI terms from the work content and creates a glossary (CSV plus JSON). |
| `projects.py` | Manages the project ledger, generates the dashboard, provides **server mode (`serve`)** and various APIs (TEP completion / backup / cloud TM / TM edits / **`/api/lt` (LanguageTool proxy)** / **`/api/check-todo`, `/api/check-done` (spell/grammar check)** / **`/fonts/` (bundled font serving)**, etc.). Security: `_host_ok` (Host limited to loopback), `_js_embed` (escaping for script embedding), `_csv_safe` (formula-injection protection). Version constant `VERSION`. |
| `doc_io.py` | Format registry for output (extraction / re-insertion). **.txt / .json (`json_io`) / .docx (python-docx) / .xlsx (openpyxl)**. |
| `json_io.py` | Extraction / re-insertion for Domo app JSON (protects HTML tags as `{n}` tags, restores them via `uidmap`). |
| `tm_io.py` | TMX input/output for the TM tab (argparse-independent, accumulating). List / search / edit / delete plus a pre-write backup. |
| `tm_concordance.py` | Dedicated cache and search for Concordance (argparse-independent). Parses even large TMs with low memory using `ET.iterparse`; `conc_<fingerprint>.pkl` (same location as the index cache). |
| `doc_export.py` | Applies the project TM sentence by sentence and **outputs the translated version in the original format** (the round-trip stage for non-JSON). |
| `_projects.json` | Project ledger (**user-created only**; edit through the tool. Holds `run_mt` and `artifacts`). |
| `_projects.html` | Project list dashboard (works for both static and server mode; auto-generated). |
| `TM-Match-Explorer-demo.html` | UI template (specified with `--template`; required to run). Includes Confirm, the **translation history pane (English diff)**, Confirm all, Insert MT, Run MT, Repetition (auto-propagation), TEP completion, **enlarge/shrink each pane, pop out (separate tab/window), column resize, frozen column headers**, the **search-and-replace popup (regex / find all / replace in target / Ctrl+F / Ctrl+H)**, and the **spell/grammar check (built-in plus LanguageTool panel)**. **Edits are reflected by editing the template then regenerating the article.** |
| `fonts/` plus `dtm-fonts.css` | **Bundled fonts** (woff2 = IBM Plex Sans/Mono, Fraunces, Noto Sans JP, SIL OFL) and `@font-face` CSS. Served from `/fonts/` = **no external communication to Google Fonts, etc.** (self-hosted). |
| (outside repo) `%LOCALAPPDATA%\Domo Translation Manager-LT\` | **LanguageTool plus a portable JRE** (for real-time English grammar; not synced by OneDrive, not bundled in the repo). Installed by `_install-LanguageTool.bat` and **started manually by `Start-LanguageTool.bat`** (`127.0.0.1:8081`). If absent, only the built-in spell check plus (B) Claude check work. |
| `README.md` | **Setup steps** for a different machine (identical to §1 Getting started of this manual). |
| `_install-LanguageTool.bat` | **Automatic install of LanguageTool plus JRE** (downloads and extracts into `%LOCALAPPDATA%\Domo Translation Manager-LT`; optional). |
| `_dtm-paths.bat.sample` | **Template** for per-environment path settings (`CACHE` = index cache / `LTDIR` = LanguageTool). Copy it to create `_dtm-paths.bat` (the actual file is not tracked by Git). When unset, the defaults apply (`_Index` / `%LOCALAPPDATA%\Domo Translation Manager-LT`). |
| Environment-dependent state/settings (auto-generated, **not tracked by Git**) | `_wip/` (TEP in-progress saves / **`<article>.check-todo.json`, `<article>.check-done.jsonl` = exchange for the spell/grammar check**), `_Index/` (local index cache, regenerable), `_dtm-paths.bat` (per-environment paths), `_history.json` (operation history), `_uistate.json` (UI state), `_backup.json` (TM backup settings), `_cloud.json` (cloud TM folder settings). |

**Intermediate artifacts (`_dtm`)**: the work files generated by a run (analysis plus Pre-translation) — `<article>.html`, `uidmap`, `combined.mt-todo.json`, manifest, mt-done, etc. — are saved under each project folder in **`_dtm`** (created automatically if absent). You can list them and open them in Explorer from a row's **[Details]**.

**Operating requirements**: Python 3.x. JSON/TXT use only the standard library. **DOCX uses `python-docx` and XLSX uses `openpyxl`** (installed in the user site; the tools that use these are run without `-I`). Native file selection in server mode uses `tkinter` (bundled with the standard library).

---

## 3. TM and cache locations (TM management spec)

| Type | Location | Purpose |
|---|---|---|
| **XTM (source TM)** | Arbitrary (specified at run time), e.g. `<TM-management-folder>\XTM\<YYYYMMDD>\` | **Read-only**. The source of the index. Never written to. Specify your own TM folder. |
| **Index cache** | Default `EN\_Index\` (changeable with `--cache-dir`; overridable in `_dtm-paths.bat`) | `idx_<fingerprint>.pkl` plus `idx_<fingerprint>.json`. |
| **Working TM (Live_TM)** | Default `EN\_Live_TM\` (specifiable at run time) | Write-back target for confirmed TEP rows ([7]). **Accumulates past translations** (§7c). The Master / project TM paths are specified at run time. |

> It is fine for the index to be synced by OneDrive. If you want to avoid sync load, you can point `--cache-dir` at a local drive (e.g. `C:\DTM-Cache`).

---

## 4. Usage (batch / launcher)

Normally you use the **hub** (double-click `Start-Domo-Translation-Manager.bat` → server mode §4b; all features in the browser GUI).

> The old menu-style launcher (`TM-Match-Explorer.bat`) is not included in this distribution. The following is for reference when running each process individually (equivalent to the command-line operations in §5).

| Choice | Content |
|---|---|
| **[C]** | **Create and run a project** (single article or folder). Register the name, source, and TM, and run analysis plus Pre-translation directly. → §4a |
| **[P]** | **Past projects** (show the list dashboard in a separate tab, resume work, manage state, run a saved definition G, output in the original format X). → §4a |
| **[D]** | **Open the dashboard (server mode)**: starts a local server and lets you create, run, output, edit, and operate every tool from the browser. → §4b |
| **[3]** | Apply MT (single). |
| **[4]** | Apply MT in bulk ((3) combined). |
| **[5]** | Pre-build the index cache (first time only; a few minutes). |
| **[6]** | Preview the template. |
| **[7]** | Write confirmed TEP rows back to the TM (confirmed rows only, with dry-run confirmation, **accumulating**). → §7a |
| **[8]** | Show / change path settings. |
| **[9]** | Create the UI Glossary (CSV plus JSON). → §7b |

> The old **[1]/[2] (analysis plus Pre-translation) have been consolidated into [C]/[P]** (2026-10-08). For a single article, add one file as the source; for a folder batch, add a folder and run.

**Bulk work order**: **[C] (or [5] first time only → [C]) → translate `combined.mt-todo.json` with Claude → [4] → TEP plus confirm in the browser → export XLIFF → [7] write-back.**

### Path memory (previous values shown as defaults)
- Each menu's input **shows the previous value as a default**. Press Enter to keep it; type only when changing it. Values are auto-saved to `_paths.cfg` (`KEY=VALUE`).
- If you do not use a Product TMX, or want the Project TM to be Master only, you can clear it with **`-` (a hyphen)**. Use [8] to review the list and change them in bulk.

### Behavior on input errors (re-enter / cancel)
- A path that cannot be found or an empty required field shows `Note: … not found` → **`Re-enter (R) / Cancel (C)`**. **C goes back to the previous input** (C at the very first input aborts to the menu).
- The final confirmation for write-back [7] is **Y = run / N = back one step**. An invalid menu number shows `Re-enter (R) / Quit (Q)`.

> ⚠ Save `.bat` files with **CRLF line endings** (if LF-only, Windows cmd cannot interpret them correctly).

---

## 4a. Project management (create [C] / list [P])

Create and manage "projects" that bundle the targets of your work, and resume any time. The ledger is `_projects.json` and the list is `_projects.html`.

### [C] Create and run a project (wizard)
Enter the following in order (each step re-displays the current content; a path that cannot be found shows `Re-enter (R) / Cancel (C = back one step)`).
1. **Project name**
2. **Add source(s)**: `F = add file` / `D = add folder (preserve hierarchy)` / `U = undo last` / `X = next`. Any number of single/multiple files, mixed.
3. **Main TM** (one, for matching): `A = specify existing` / `N = create new (empty TMX)`.
4. **Product TM** (optional, glossary hints): `A = specify existing` / `S = do not use`.
5. **Sub TM** (multiple allowed, for matching): `A = add` / `N = create new` / `U = undo` / `X = next`.
6. **Additional info (optional)**: output folder, assignee, due date, notes.
7. Review the content in a list and **save the definition**. Then "Run analysis plus Pre-translation now?" → **Y = run** (the artifacts are registered in the ledger).

### [P] Past projects (dashboard / console operation)
`[P]` opens the list dashboard in a separate browser tab, and you operate by selecting a number in the console.
- **"Open" on an article row**: opens the artifact HTML in a separate tab and resumes work.
- **Definition rows**: `G` = run analysis plus Pre-translation on the saved definition / `X` = **output the translated version in the original format** (→ §4c).
- `S` = state (In progress / In review / Done), `M` = notes, `E` = due date, `D` = delete (choose keep/delete files), `N` = create new, `R` = refresh.
- Dashboard table: search / state filter / column width, visibility, sort, freeze, restore defaults (saved in the browser).

> Browser operations (create, run, edit, each tool) can be done in **[D] server mode** (§4b).

---

## 4b. Server mode [D] (all features in the browser GUI)

`[D]` starts `projects.py serve`. It is a local server **limited to 127.0.0.1 with random-token authentication** (`X-KT-Token`), and the browser opens automatically. Stop it with **Ctrl+C** in the console.

What you can do in the browser dashboard (server mode):

- **+ Create new**: a modal lets you specify a name, source(s) (multiple), and Main/Product/Sub TM to create (**create only** / **create and run**).
- **Each definition row**: "**Run**" (analysis plus Pre-translation, one click) / "**Output**" (translated version in the original format, §4c).
- **"Edit" on each row**: change state (select), notes, due date, and **delete** (two-step confirmation).
- **Toolbar "Tools ▾"**:
  - **Apply MT to HTML** (single = HTML plus mt-done / bulk = combined).
  - **Pre-build the index cache** (specify University plus Product; may take a few minutes).
  - **Write TEP results back to the TM**: first preview with **dry-run** → confirm → run. **Just before the run, back up the target TMX with a date stamp** (`<name>.bak_YYYYMMDD-HHMMSS.tmx`).
  - **Create the UI Glossary** (§7b). When done, "Open output folder".
- **File selection** uses the **standard Windows "Open file / Browse folder" dialog** (brought to front). In environments where tkinter is unavailable, it falls back automatically to the server's built-in file browser.

> Heavy processes (index build, etc.) run **synchronously**. **Do not close the tab** while "Running…" is shown. The server still accepts other operations during processing.
>
> If you open the static `_projects.html` directly (via `file://`), creating, running, editing, and the tools are unavailable ("Run" only copies the command). Use **[D] server mode** for all operations.

---

## 4c. Output the translated version in the original format (JSON/DOCX/XLSX plus destination selection)

Outputs the **translated version keeping the original file format**. Use the "**Output**" button on the dashboard, or `export` on the CLI.

- **Supported formats**: `.json` (Domo app), `.docx`, `.xlsx`, `.txt` (the `doc_io` registry). PDF and legacy binaries are not supported.
- **JSON output** does not re-match against the TM; it **applies the article's translations (the Pre-translation result plus MT plus edits) directly** (100%). It writes back to the relevant locations in the original JSON via `uidmap`, and English UI terms such as DataSet and Magic ETL are kept as-is.
- **Non-JSON (docx/xlsx/txt)** applies exact matches from the project TM (main plus sub) sentence by sentence. **Run it after TEP write-back (§7a)** and it fills in with confirmed translations. Sentences not in the TM stay as the original by default (`--mark-missing` adds `〔untranslated〕`).
- **You can select the destination**: in the output dialog, choose from **2_For review / 3_Final / any folder** (default is 2_For review).
  - ⚠ **If 2_For review has an artifact with the same name as the source, it is overwritten** (choose 3_Final or another folder if you want to keep the original file; the dialog also shows a warning).
- Intermediate artifacts always go to `_dtm`; the final translated version is output to the destination you chose (§10).

---

## 5. Usage (command line)

Run from the tool's main folder (`Domo Translation Manager\EN`).

### Pre-build the index cache (optional, first time only)
```powershell
python tm_index.py --tmx "…\University-….tmx" --product-tmx "…\Product-….tmx" --cache-dir "…\Domo Translation Manager\Index"
```

### Run analysis plus Pre-translation from a project definition
```powershell
python projects.py run --id <proj-id> --cache-dir "…\Domo Translation Manager\Index" `
  --template "TM-Match-Explorer-demo.html" --engine "tm_match_analysis.py"
```
(`idof --index <N>` gets the definition id from the list number.)

### Output the translated version in the original format
```powershell
python projects.py export --id <proj-id> --cache-dir "…\Domo Translation Manager\Index" [--mark-missing]
```

### Write the translation back into Domo app JSON (reinsert-json)
```powershell
python projects.py reinsert-json --xliff "…\<article>.xliff" `
  --uidmap "…\_dtm\<article>.html.uidmap.json" `
  --out "…\2_For review\<article>_JA.json" [--confirmed-only]
```
Writes the XLIFF exported from TEP back to the relevant locations in the original Domo app JSON via `uidmap` (output by Pass 1), producing translated JSON (if `--out` is omitted, `<article>_JA.json` is placed next to the XLIFF; `--confirmed-only` applies confirmed rows only).

### Server mode (browser GUI)
```powershell
python projects.py serve --cache-dir "…\Domo Translation Manager\Index" `
  --template "TM-Match-Explorer-demo.html" --engine "tm_match_analysis.py"
```

### Pass 1 (direct execution)
```powershell
python tm_match_analysis.py --source "…\<article>.mdx" --tmx "…\University-….tmx" `
  --product-tmx "…\Product-….tmx" --template "TM-Match-Explorer-demo.html" `
  --out "…\TM-Match-Explorer-<article-name>.html" --cache-dir "…\Domo Translation Manager\Index"
# Folder batch: --source-dir "…\article-folder" --out-dir "…\Domo Translation Manager-out" --combined-todo "…\combined.mt-todo.json"
# Sub TM: --sub-tmx "…\sub1.tmx" "…\sub2.tmx"
```

| Argument | Description |
|---|---|
| `--source` / `--source-dir` | English source .mdx (multiple allowed) / folder (recursive, (2) batch) |
| `--tmx` / `--sub-tmx` | Main TM (University) / sub TMs (multiple, for matching) |
| `--product-tmx` | Product TM (extra UI matching plus MT term hints; omittable) |
| `--out` / `--out-dir` | `--out` for single, `--out-dir` for batch |
| `--cache-dir` | Index cache (default = TM management's Index) |
| `--combined-todo` | mt-todo combining `<=74%` across all articles ((3)) |
| `--no-cache` / `--rebuild-cache` | Do not use the cache / ignore the existing one and rebuild |

### Pass 3 — apply MT
```powershell
python inject_mt.py --html "…\<article>.html" --mt "…\<article>.html.mt-done.jsonl"
# Bulk ((3)): --combined-todo "…\combined.mt-todo.json" --combined-mt "…\combined.mt-done.jsonl"
```

---

## 6. Intermediate file formats

**`combined.mt-todo.json`** (output by (2) / input for (3) bulk translation)
```json
{ "count": 3079,
  "articles": [ {"art":"TM-Match-Explorer-DomoStats Connector","html":"…\\….html",
                 "title":"DomoStats Connector","source":"…","segs":1703,"mt":1695} ],
  "segments": [ {"gi":0,"art":"TM-Match-Explorer-DomoStats Connector","i":2,
                 "en":"This article…","pct":32.0,
                 "glossary":[{"en":"DomoStats","ja":"DomoStats"}],
                 "tm_candidates":[{"en":"this article covers…","ja":"この記事では…","pct":"47.1"}]} ] }
```
- `gi` … the **global sequential number** across all articles. `art` plus `i` … which article and which line.
- `glossary` … term hints from the specified TM (Product TM). `tm_candidates` … **existing translations from the specified TM (main/sub/Product) for this segment (the closest candidates, top 5 by similarity)**. When creating MT, the external AI refers to these to keep the translation in line with the TM (common to all projects).

**`combined.mt-done.jsonl`** (created by Claude / input for (3) bulk application; one record per line)
```
{"gi":0,"ja":"この記事では、DomoStats コネクターについて…"}
```
- The key is `gi` (recommended). The `{"art":..,"i":..,"ja":..}` form is also accepted. Single mode uses `<article>.html.mt-done.jsonl` (the `i` key).

**Spell/grammar check (B, Claude check)** … `_wip\<article>.check-todo.json` (written by the tool / auto-updated when the translation field loses focus while SPELL is ON)
```json
{ "art":"Creating DataFlows in Magic ETL", "savedAt":"…", "instructions":"…",
  "items":[ {"i":0, "en":"Select the card you want to resize.", "ja":"サイズ変更したいカードを選択します。"} ] }
```
`_wip\<article>.check-done.jsonl` (**created by Claude** / imported via "Apply results"; one record per line; items with no issue are not written)
```json
{"i":0,"issues":[{"field":"ja","msg":"句点が不足","suggest":"…します。"}]}
```
- `field` … `en` (source) / `ja` (target). `msg` is the finding, `suggest` the proposed fix. Once applied, the relevant segment shows a **⚠** (hover for details, shown as plain text).

---

## 7. Match categories, UI, and XLIFF output

The match categories are **ICE / 100% / 95-99 / 85-94 / 75-84% apply the TM translation, and `<=74%` uses MT**. It has a browser UI (summary, filters, edit mode, localStorage auto-save, XLIFF 1.2 export).

**"Confirm"**: a confirm checkbox on each row, "Confirm all shown", and a "Confirmed" filter. Confirmation is auto-saved to `localStorage`. **Editing a confirmed row automatically clears its confirmation.** On XLIFF export, confirmed rows get `state="final"` plus `| confirmed` in the `<note>`. **Only these confirmed rows** are the write-back targets of §7a.
> **Keyboard**: click a row to **select (highlight)** it, then press **Space** to toggle that row's confirm checkbox (confirm/clear) (a row with an empty translation cannot be confirmed; while a field or button has focus, Space works normally).
> **Enter = move to the next segment** (works even while editing a translation = focus moves to the next row's translation field; **it does not confirm**). **Ctrl+Enter (⌘+Enter) = confirm that segment then move on** (a row whose translation is empty or already confirmed is not confirmed, it only moves; **the IME's conversion-confirming Enter is excluded**). Confirming is also possible with **Space / the checkbox**. A line break within the translation is **Shift+Enter** (Note: currently line breaks in the translation are ignored on save). Enter while the search/replace/filter field has focus works as before (find next / replace then next).

**Search and replace (popup)**: the search box in the action row is only for **filtering the list**. **Regex, find all, and replacing in the target** are done in an **Excel-style independent popup** opened with the "🔍 Search and replace" button (**Ctrl+F** / **Ctrl+H**) (two boxes for search term and replacement, drag to move, Esc). `{n}` tags are protected, and if a replacement changes the translation, confirmation is cleared automatically (→ §10.26).

**Reference pane (Reference box)**: at the bottom of the edit screen, three panes — **translation history, glossary, and Concordance search** — are placed (you can reorder them by drag-and-drop, resize/enlarge/shrink each pane, and pop them out to a separate tab/window). Clicking a row (segment) links each pane to that source text: translation history = past translations plus the updated date/time (newest first; MT candidates also show the English diff), glossary = displays/inline-edits/registers source/target terms, Concordance = cross-search of bilingual examples. Details in §7c, §10.9–§10.11, §10.24–§10.26.

---

## 7a. TEP confirmation → Live_TM write-back (Pass 4, accumulating)

The policy is "do not write back until the worker confirms". Confirm in the browser → export XLIFF → write back to Live_TM with `tm_writeback.py` (or [7] / "Tools ▾" in server mode).

```powershell
python tm_writeback.py --xliff "…\<article>.xliff" --customer University --live-dir "…\Domo Translation Manager\Live_TM"
# Multiple at once: --xliff a.xliff b.xliff … / --xliff-dir "…\folder"
# Check content only first: --dry-run
```

| Argument | Description |
|---|---|
| `--xliff` / `--xliff-dir` | Exported XLIFF (multiple allowed) / folder (recursive) |
| `--customer` | `University`/`Website`/`Marketing`/`Product`/`Subtitle`. If omitted, Master only |
| `--project-tmx` | Explicitly specify the project TM path (overrides the `--customer` mapping) |
| `--master` / `--live-dir` | Master TMX path / Live_TM folder |
| `--dry-run` | Show only the added (new) / identical (same) counts without changing anything |

**Behavior (changed to accumulating in Rev 3.00)**:
- Writes back only confirmed rows (`state="final"` or `confirmed` in the note) whose translation is not empty.
- The write targets are **the Master TMX (always) plus the project TM (`--customer` / `--project-tmx`)**.
- **It does not overwrite or delete past translations.** When a new confirmed translation arrives for the same source text, it is **appended as a new version (TU)**, and each TU gets an updated date/time (`changedate`). If the **same translation** is written back again, no new version is added and only the date/time is updated (no duplicate TUs are created). → See §7c for details on accumulation.
- Attaches surrounding context for ICE (`x-previous-source-text` / `x-next-source-text`) to each TU.
- If there are 0 confirmations and the target TMX does not yet exist, **no file is created**.
- **In server mode, "Tools ▾ → Write-back" backs up the target TMX with a date stamp just before the run.**

**Project TM name (inside Live_TM, canonical name without a date)**: `Domo_Domo University-en_US-ja_JP.tmx`, etc. Master is `Domo_Domo-Master.tmx`.

---

## 7b. UI Glossary creation (ui_glossary.py, menu [9])

**Extracts UI terms (UI elements, commands, messages) from the work content** and outputs a source→target glossary as **CSV plus JSON**.

```powershell
python ui_glossary.py --source "…\<article>.mdx" --html "…\<article>.html" `
  --xliff "…\<article>.xliff" [--confirmed-only] `
  --product-tmx "…\Product-….tmx" --tmx "…\University-….tmx" --cache-dir "…\Index" `
  --out "…\UI-Glossary"
```

- **One or more** of `--source` / `--html` / `--xliff` is required (can be combined).
- **Extraction targets**: the source `.mdx` (`**bold**` / `` `code` `` / `A > B` menu paths), and short UI labels/messages in HTML/XLIFF.
- **Filling in the target (in priority order)**: (1) confirmed/segment translation → (2) exact match in the Product/University TM → (3) commands and product names left in the source language → (4) blank.
- **Output columns** (CSV, `EN, JA, Type, JA_source, Count`). The CSV is UTF-8 with BOM (Excel-ready).
- `--max-words` (default 6) adjusts the maximum word count treated as a UI term.

---

## 7c. Translation history (TM-accumulating) and the history pane on the edit screen

**Purpose**: to never lose past translations and make them referenceable any time.

- **Accumulation (write-back)**: as in §7a, a confirmed translation for the same source text is **not overwritten but accumulated as a version in the TM (TU)** (each version with an updated date/time).
- **Matching (Pre-translation)**: when the same source text has multiple versions, the index uses the **latest version (the one with the maximum updated date/time)** for 100%/fuzzy matches (**newest-wins**). Past versions are not used in match results (they are only retained as history). A source text with a single version behaves as before, with no change.
- **History pane (edit screen)**: clicking a row (segment) lists that source text's past translations in the **"Translation history" pane at the bottom left**, **newest first** (with the latest emphasized and dated). If there are no past translations, it shows "No past translations yet".
- **Layout**: the segment table is full width, with the Reference box below it (**translation history, glossary, Concordance search**). You can reorder, resize, enlarge/shrink, and pop out (§10.9, §10.24). When the screen is narrow, they stack vertically. **The glossary pane is implemented** (display source/target terms, inline-edit, register = §10.10).

> The existing Live_TM currently has "one translation per source text". **Version accumulation starts from future write-backs**, and only re-translated source texts gain versions (a one-off source text stays at one version). Combined with the automatic backup before each write-back (server mode), past states also remain as files.

---

## 8. Speed guide

| Situation | Guide |
|---|---|
| First article (index not yet built) | About 2–4 minutes (index building = cache saved) |
| Second article onward / another article | **A few seconds** (cache HIT plus matching only) |
| N-article folder | Index once plus matching for each article only |

Replacing the TM (XTM's .tmx) changes the fingerprint and automatically rebuilds the index on the next run.

---

## 9. Constraints and notes

- Source files (`.mdx` / Domo app JSON, etc.) cannot be overwritten directly from the browser. Apply changes by exporting XLIFF then applying separately, by `reinsert-json` for JSON (§5), or by **output in the original format** (§4c, supports **JSON/DOCX/XLSX/TXT**).
- With static `file://`, creating, running, editing, and the tools are unavailable (use **[D] server mode**). Download works when opened via `file://`.
- ICE can only be determined with context-property TMX. MT is a draft translation (assumes TEP). Similarity is character-based, so it differs slightly from XTM's actual measurements.
- Write-back **never writes anything to XTM (the source TM, read-only)**. The write targets are only the Master / project TM in Live_TM.
- **Accumulating**: past translations for the same source text remain as versions in the TM, and matching uses the latest version (§7c). The TM grows a little with each re-translation (only for re-translated source texts).
- The write-back key is the **source string (with surrounding whitespace trimmed)**. Differences in case or punctuation are treated as separate entries.
- The Live_TM TMX is in a format managed by this tool. If you mix in a TMX hand-edited by an external tool, be careful of format differences.
- Server mode is **limited to 127.0.0.1 plus token authentication** (inaccessible from other hosts or sites). Heavy processes are synchronous (do not close the tab until done).

---

## 10. Feature details

### 10.1 Launch (hub), tabs, and the TEP window
- Double-clicking **`Start-Domo-Translation-Manager.bat`** starts `projects.py serve` and opens the browser automatically (= the entry point of §4b server mode).
- **Parent tabs** at the top of the dashboard: the permanent "**Projects**" tab at the far left (cannot be closed). "Run" or "Open" an article and a **tab with that project name** opens; each tab can be closed with **×**. When there are 0 tabs, an empty **"TM-Match-Explorer"** tab (empty translation/summary) is shown.
- **TEP window** (= the per-article edit screen; formerly "project-name window"): on the right of the header (left of the theme toggle) are **Reload / Open in new tab / Save and close / TEP completion ✓**. "Save and close" saves the work and then closes that tab (if there are edits/confirmations, it confirms TM write-back; §10.15). "TEP completion" writes confirmed translations back to the TM and marks it complete (§10.15). To maximize the work area, the margins around the tabs are compressed, and the status text (analyzed/Pre-translated / auto-saved) has moved to the **parent tab's tooltip** (on mouseover).

### 10.2 Only users create projects / intermediate artifacts go to `_dtm`
- **Only the user creates projects.** The tool never registers a generated article in the ledger as a separate project on its own (artifacts are recorded as the project's `artifacts`).
- The **intermediate artifacts** generated by a run (work file `<article>.html`, `uidmap`, `combined.mt-todo.json`, manifest, mt-done, etc.) are saved under each project folder in **`_dtm`** (created automatically if absent). Even for a separate project, work happens in the `_dtm` under its parent project folder.
- Pressing a row's **[Details]** opens a subsection below that row showing a **work summary** (state, number of sources, each TM, number of generated articles, etc.) and **the contents of `_dtm`** (file list). Work files (HTML) can be "opened and edited", and each file can be shown in Explorer with "Open". "Open folder" opens `_dtm`.

### 10.3 Serving is "the generated file as-is" = the latest UI is reflected by "Run"
- When you open a work file in the hub, the **generated `.html` is served as-is** (content exactly matches the file; only the server token is added).
- Therefore, **updating the template (UI) is not reflected in existing work files**. **Regenerating the target article with "Run"** rebuilds it with the current template so it gets the latest UI.

### 10.4 Destination selection (see §4c)
- On output, you can choose the destination from **2_For review / 3_Final / any folder** (default is 2_For review). Note that 2_For review overwrites when the source name matches.

### 10.5 Optional MT (controlling the application target) / MT refers to the specified TM
> This tool does not have a built-in MT engine. MT is a human-in-the-loop flow where you translate `mt-todo` with an external AI (Claude, etc.) → **apply** `mt-done`. Here "Run MT" **controls the application target**.
- **MT always refers to the specified TM**: each segment in `mt-todo` includes term hints (`glossary` = from the Product TM) plus **`tm_candidates` (existing translations from the specified TM for this segment = the closest candidates, top 5 by similarity)** (common to all projects). The external AI refers to these to produce a translation in line with the TM. Since ≤74% is the category with no exact match, "existing translation for this segment" means using the closest candidate.
- **The "Run MT" checkbox in the create dialog** (remembered by the browser and carried over to the next creation):
  - **ON**: applies the MT of segments with no existing translation (≤74%) **to the translation field** (as before).
  - **OFF**: shows the translation field **in English as-is**, and the applied MT result goes into the **translation history pane**, shown at the top left as **"MT"** rather than a date. Later, the work file's toolbar **"Run MT"** can apply the history's MT into the translation field in bulk.
- **Right-click the translation field → "Insert MT"**: keeps the current translation and **appends MT at the end** (one segment at a time).

### 10.6 Confirm all (translation tab)
- The **"Confirm all"** checkbox in the confirm-column header lets you confirm/clear all **currently shown (post-filter)** rows at once (rows with an empty translation are excluded). Changing the filter syncs the state.
- **"Confirm all" and "Confirm all shown" show a confirmation dialog before running** (presenting the count; also confirmed on clearing). Even if run by mistake, you can **restore the confirm state with "↶ Undo" (Ctrl+Z / §10.28)**.

### 10.7 Terminology
- Unify terminology in the UI and documentation: **Pre-translation (draft translation) = applying the TM translation plus MT**, **do not use "pour-in" or "MT injection"** (use "Apply MT"), and **TEP is work (a process), not a file name** (the generated HTML is the "**work file / edit screen** = TEP window").

### 10.8 TM tab (editing TM entries)
The "**TM**" of the dashboard's subtabs **Projects / Term management / TM**. Lists the TMs a project references, and for **writable TMs** (Main-TM in the `_dtm` family, etc.; a huge **XTM is read-only** and files over the size limit cannot be edited) you can **list, search, edit (EN+JA), delete, and add** entries.
- **Select a TM** at the top, and narrow by **EN/JA partial match** in the search box. **Edit** each row (fix EN/JA in a modal), **delete**, and **+ Add entry**.
- **Auto-creates a dated backup before writing** (`<TM-name>.bak_YYYYMMDD-HHMMSS.tmx`). Retains the accumulating form (multiple versions of the same source text).
- Editing a TMX changes the index fingerprint, so the cache is rebuilt automatically on the next "Run" (since XTM is not an edit target, the impact is limited).

### 10.9 Reference box (integrating the reference panes, drag-and-drop)
At the bottom of the TEP window's translation tab is a **Reference box** containing three panes — **translation history / glossary / Concordance search** (the name is hidden). Concordance works in server mode (§10.11; it shows "preparing" only when opened via `file://`).
- **Drag and drop each pane's header** to swap positions (the order is saved in the browser).
- **Auto-expands** without leaving empty space (with three panes, two on top plus one below, or stacked vertically depending on screen width).

### 10.10 Glossary pane (display/edit source and target)
In the translation tab's glossary pane, clicking a row displays that **segment's EN source and JA target**. Selecting a **sentence / phrase / word** in the source/target (or the body table) feeds the EN/JA of the add form, and you can **edit the EN/JA and add it to the glossary**. **Existing terms can be inline-edited (saved) / deleted** (in server mode). The glossary is `_terms.tsv`, common to all projects.

### 10.11 Concordance search (cross-search of bilingual examples)
In the **Concordance search** pane of the Reference box, search for bilingual examples across the specified TMs.
- **TMs to search**: by default, the TMs of the project the article belongs to (main/sub/Product). Use checkboxes to narrow the targets, and **+ Add TM** (choose from the list of known TMs) / × to adjust. Each TM shows **Index: ✓/not yet**.
- **Build index**: for checked but unbuilt TMs, creates a dedicated search index (`conc_<fingerprint>.pkl`) (a large TM takes time the first time only, and is fast afterward; saved in the same TM-management folder as the index cache).
- **Search conditions**: search terms (multiple, space-separated) plus **field (EN+JA / EN only / JA only)** plus **AND/OR** plus **case sensitivity** plus **regex**.
- **Results**: a table of **English / translation / TM name / updated date**. If there is an unbuilt target TM, it warns and prompts "Build index". Truncated at a count limit.
- **Highlighting search hits**: in the result table, **matches of the search terms are highlighted in green in the English and translation cells** (reflecting the search conditions = field EN/JA/both, all terms for AND/OR, case sensitivity, regex). Because searching/referencing **does not affect editing**, the **reference pop-out (separate window, `?view=ref`) is not locked** (§10.29), and searching in the separate window still highlights the hits. Note: The highlight just `esc()`s the matched text and wraps it in `<mark>` = **it adds no rendering XSS** (§11). The colors differ from the search highlight (yellow/orange) and the QA diff emphasis (red/yellow, §10.31) — Concordance uses green.

### 10.12 History tab (automatic operation logging) / removing descriptions and moving them to tooltips
- The **long descriptions** that used to be under each view's title **have been removed** so the work area can be used more widely. Instead, each **button, checkbox, search field, and tab** shows a **tooltip** on mouseover with its usage/content.
- The "**History**" of the project window's subtabs **Projects / Term management / TM / History**. The tool's operations (**create, run, output, state change, delete, apply MT, TM write-back, term/TM edit, Concordance index build**, etc.) are **automatically logged** to **`_history.json`** and listed newest first with **date, type, and work content**.
- You can enter a comment in each row's **Notes** field and "**Save**", and "**Delete**" unneeded history. The search field narrows by work content, note, and project name. `_history.json` is environment-dependent and not tracked by Git (auto-generated).

### 10.13 The "Resume" button on row actions (open the existing work file without re-analyzing)
- For **a project that has been "Run" once** (a row with an actual `artifacts` = generated work file), the row's button becomes **"Resume"**.
- **"Resume"** opens the **existing work file (edit screen = TEP window) as-is** without re-analyzing. You can pick up where you left off immediately.
- To rebuild with a different source or TM, press the adjacent **"Re-analyze"** (= the former "Run"; regenerates the work file with the current template).
- For a project that has never been run, **"Run"** is shown as before.

### 10.14 Server-side saving of UI state (restored even in a different browser or after restart)
- The **screen state** — the list of open **TEP tabs and the active tab**, the subtabs (Projects/Term management/TM/History), the **order, size, column count, and box height of each Reference box pane**, filters, theme, etc. — is saved on the server in **`_uistate.json`**.
- As a result, **even if you reopen in a different browser or on a different PC, or restart the tool (even if the port number changes)**, the previous screen state is restored (previously it depended on per-browser `localStorage` and was lost when the environment changed).
- How it works: the served page reads the previous state at the start, then auto-syncs subsequent screen-state changes to the server (the `dtm-*` settings are the targets). Saving is automatic; no special action is needed.
- If you had closed all tabs and exited last time, an empty **TM-Match-Explorer** is shown at startup.
- `_uistate.json` is environment-dependent and thus **not tracked by Git** (auto-generated).

### 10.15 TEP completion (per-entry write-back of confirmed translations to the matched source TM plus completion)
There is a **"TEP completion ✓"** button **to the right of "Save and close"** in the edit screen (TEP window) header. Press it when wrapping up translation work. In one click it does **write confirmed translations back to the TM → set the project to "Done" → close the tab** (consolidating the former "confirm → export XLIFF → Tools ▾ → write-back").
- **Write-back targets = confirmed segments only.** If unconfirmed rows remain, a **warning dialog** appears ("N unconfirmed rows will not be written back. Continue?"), and **continuing writes back only the confirmed ones**.
- **Write-back destination = individually to the TM each segment actually matched (the matched source TM).** Segments with no match (MT / no match), or whose matched source is non-writable (read-only like XTM) or outside the project, are grouped into the **main TM**.
- It is accumulating (keeps existing translations and **appends a new version** rather than overwriting) and **backs up each TMX with a date stamp before writing**. On completion it reports the results (number of TMs written, count, number routed to the main TM), and the operation is logged in the **history tab as "TEP completion"**.
- To do TEP again later, reopen with **"Resume"** in the project tab (§10.13).
- **To enable per-entry routing to the matched source TM, run/re-analyze the target article once after this update to regenerate the work file** (work files from before that have no source-TM information, so all confirmed items are routed to the main TM). Manual write-back (Tools ▾ "Write TEP results back to the TM") is also still available as before.

**TM write-back on in-progress save / save and close (optional)**: when you press **In-progress save** or **Save and close**, if there is **at least one edit or confirmation**, it asks "**Save the changes to the TM?**" (Yes/No).
- **Yes**: writes back **only confirmed (approved) segments** to the matched source TM (that article only; **does not set the status to "Done"** = still in progress). Unconfirmed rows are not written back.
- **No**: as before, just saves the work (Save and close also closes the tab) and does not write to the TM.
- The TEP completion button (above) continues to be "all segments plus complete plus close". No confirmation appears for auto-save or Ctrl+S (only when clicking In-progress save / Save and close).

### 10.16 Project status (Created / In progress / In review / Done)
The **State** column in the project list has these four values. You can switch/filter them with the filter chips and the select in the "Edit" dialog.
- **Created**: right after a new creation (not yet run).
- **In progress**: after a work file is generated by "Run" (translating/editing).
- **In review**: optional (when you want to manually indicate a review stage).
- **Done**: after **TEP completion** writes confirmed translations back to the TM (you can hide completed rows from the list with "Hide done").
- Note: **"Done" cannot be set manually.** To ensure it is always accompanied by a TM write-back, **"Done" is applied only by TEP completion** (the "Edit" dialog's select does not offer "Done"; a row that is already done can be **reverted** to In progress, etc.).
### 10.17 Repetition (auto-propagation / automatic propagation to identical source text)
The translation tab's toolbar has a **"Repetition"** (auto-propagation) checkbox (default ON). When on, the **moment you "Confirm"** a segment, the same translation is auto-filled into **other segments in the same article whose source text is an exact match (character-by-character identical including tags)**. This saves typing for repetitive content such as button names, labels, and boilerplate.
- **Targets = only segments whose source text is a 100% exact match** (it does not propagate to fuzzy matches).
- **The propagation targets only get the translation filled in, not confirmed** (review and confirm each yourself).
- **A segment filled by propagation shows "R" in the Match column** (Repetition). **Manually editing that segment clears the "R"** (it returns to normal match display). The "R" state is saved and retained even if reopened in a different browser.
- **Overwrite handling**: if a propagation target is **unedited and unconfirmed**, the translation is filled in. If it already has a **different translation** (manually edited / confirmed), it **asks "Overwrite N rows?"** and **cancelling keeps the existing translations**.
- When propagation happens, it notifies "Propagated the translation to N identical source texts". The setting (ON/OFF) is retained in the browser (maintained across browsers).
- Turning it off means, as before, that confirming does not fill anything into other segments.

### 10.18 The "i" button (usage and save-location info)
To make the work area wider, the **description (footer)** that used to be at the bottom of each page **has been removed**. Instead, there is an **"i" button at the top right of the project list box**, which shows the following in a **dialog** when clicked.
- How to proceed with TEP (edit the Japanese (Pre-translation) column and confirm → "Export XLIFF". Only confirmed rows are write-back targets for Live_TM = Master / project TM. TM rows are TM translations, MT rows are AI draft translations. Edits and confirmations are auto-saved in the browser. Editing a confirmed row clears the confirmation and requires reconfirming).
- Save locations, etc. (ledger `_projects.json` / glossary `_terms.tsv` [common to all projects] / this list is generated by `projects.py dashboard`; reopen for the latest).

### 10.19 Approval status (approved / notapproved)
Each TU in the TM carries an **`x-xtm-status` (approved = approved / notapproved = not approved)**, which is used as "a guide to translation confidence".
- **Writing (on TEP completion)**: project completion writes **all segments** back to each segment's **matched source TM**, assigning **confirmed rows = approved / unconfirmed rows = notapproved**. If the matched source is a (large) XTM, it is **appended to the end of that XTM** (existing TUs unchanged, no full rewrite); a writable small TM gets an accumulating merge; and items with no match / MT or whose matched source is out of scope are routed to the **main TM**. Writing is serialized with an **exclusive lock**.
- **Reading (controlling the draft translation)**: the **"Also use unapproved segments" checkbox** in the new-creation dialog (default ON, remembers the previous value). **Turning it OFF Pre-translates using only approved existing translations** (excluding notapproved from the index). Toggling rebuilds the index on the first analysis.
- **Display**: the Match column in the translation tab shows an **"Unapproved" badge** if the matched source is unapproved (approved and status-less show normally). The badge is a guide to the **"provenance" of the draft translation (the source TM's approval status)**. **A confirmed segment shows no badge** (confirmed = treated as approved, written back as approved on TEP completion). Only unconfirmed rows that come from an unapproved source show "Unapproved".
- Note: because unconfirmed rows are also written as notapproved, they may include **the default translation of a fuzzy row (an existing translation of a different source text) or English with no MT applied** (the needs-review warning in §10.20 helps you notice). Writing to an XTM means **that XTM is re-indexed on the next analysis** (a large TM takes a few minutes).

### 10.20 The "⚠ Needs review" warning (number/tag mismatches)
Detects rows where **numbers (compared with full/half-width normalization) or `{n}` tags disagree between source and translation** and shows **"⚠ Needs review"** in the Match column (e.g. `OAuth 2.0` in the source versus `1.0` in the translation).
- **"Needs review only"** in the toolbar shows just those rows, with the count beside it.
- This is only a **suspicion (non-blocking)** and does not prevent writing. The count is also shown in the TEP completion confirmation dialog.

### 10.21 TM backup (manual confirmation; not created automatically)
In preparation for appending to an XTM, you can **back up the TM** (TM tab).
- **"Create TM backup"** checkbox plus **frequency** (once / daily / weekly / monthly / never). The setting is saved.
- **It is not created automatically.** At tool startup, if the frequency is due it **asks whether to create one**, and on creation **specifies the destination folder via a dialog**. You can also run it with the "**Back up now**" button.
- The targets are **the TMs that Domo Translation Manager writes to (the main TM plus the project-referenced TMs)**. It creates a `Domo Translation Manager-TM-backup_<date-time>` folder in the destination and copies them there.

### 10.22 Cloud (OneDrive) TM save/load
You can store and retrieve TMs in **a specified folder in OneDrive for team sharing** (file copy, folder-level too; syncing is left to the OneDrive app).
- **Specifying the cloud TM folder** (TM tab): choose the shared folder in OneDrive with "**Change**" next to "Cloud TM folder" (it is saved).
- **The TM tab's "Cloud operations ▾"**:
  - **Save the selected TM to the cloud** (copy/overwrite a single file).
  - **Save the whole folder to the cloud** (copy all `.tmx` in the chosen folder).
  - **Load from the cloud** (choose a cloud `.tmx` and copy it to the destination folder).
  - **Load the whole folder** (all cloud `.tmx` into a chosen local folder).
- **Specify on project creation/change**: added **"From the cloud"** to the Main/Product/Sub TM in the create dialog and the **"Edit" dialog**. Choose from the list of `.tmx` in the cloud folder to set that OneDrive TM directly as the project's TM (**you can now change the TM from the Edit dialog**).
- Copying is **overwrite** (latest wins). Because the app auto-syncs under OneDrive, if you place a TM directly in the cloud folder and reference it in a project, it is shared as-is.

### 10.23 Work-view layout (scroll, resize, freeze) and TM tab wording
The work view of the translation (TEP) screen has been adjusted for readability. The settings are reflected in **both the already-served work file (HTML)** and the template (`TM-Match-Explorer-demo.html`) (since `/article` serving is the file as-is, it is also applied directly to existing work files).

- **Single-scroll basis**: the whole work view stretches vertically, and vertical scrolling is in principle consolidated into **one bar on the page side**.
- **Sticky tab row and action row**: even when scrolling down, the view-switch tabs and the search/filter action row stay at the top.
- **Resizing the TEP (segment) pane**: drag the grip at the pane's bottom right to **adjust the height**. The internal vertical scrollbar appears only when the content exceeds the set height (**only when needed**).
- **Each reference pane (history/glossary/Concordance)**: **resizable** (width and height). The internal scrollbar appears only when the content overflows. The resized width/height is saved and restored next time.
- **Moving the "○ / ○ segments" count**: moved from a standalone row to the **right end of the action row (the same row as "Last saved")** to save vertical space.
- **Hiding the page (browser) vertical scrollbar**: only the vertical bar at the page's right edge is hidden for a cleaner look (limited to `html`/`body`). **Scrolling by wheel/keyboard is still possible**, and the scrollbars inside each pane are unaffected.

**TM tab wording**: the "read-only" in the TM edit tab's dropdown and status display has been changed to **"bulk update"**. A large/official-corpus TM such as XTM **cannot be edited individually** (a policy of not contaminating it with drafts; also out of scope above the 60 MB size limit), but the wording matches the reality that **approved items are appended at the end on TEP completion**. The dropdown's role labels have also been simplified so that **only the TM name is shown except for the main TM** (the "Product TM" and "Sub TM" labels are hidden).

### 10.24 Work-view feature extensions (enlarge/shrink, pop out, linking) and the Concordance dropdown
**Terminology**: the segment-edit pane being worked on is the **TEP pane**, and each project's edit tab is the **TEP tab** (TEP tab ⊃ TEP window ⊃ TEP pane plus reference panes).

- **Enlarge/shrink**: the toggle (▾/▸) at the right end of each pane's header **shrinks the pane to a one-line header** / **click to enlarge**. The TEP pane has a new header row "TEP".
- **Popping out a pane**: open in a separate window from **⧉ / ⧈** in the header/arrangement bar (⧉ = 1400×900 / ⧈ = 1200×800; no tabs/bookmarks. Note: due to browser behavior, **a thin read-only address display remains**).
- **The TEP window header's "⧉ Open frameless"**: in server mode, opens in the **browser's app mode (`--app`)**, maximizing the work area in a frameless window with **no address bar, bookmark bar, or tabs** (starts Edge/Chrome / `/api/open-app`, local URL only). When not in server mode, it falls back to a normal separate window (a thin URL bar remains).
  - **TEP pane alone** (`?view=tep`): the segment table plus the action row (search/filter/confirm/XLIFF) only.
  - **The three reference panes together** (`?view=ref`): translation history, Concordance, and glossary shown together.
  - Serving is the **full document of standard mode**, so even a single separate tab/window does not break.
- **Linking**: even with the references in a separate window, the **translation history/glossary link to the segment selected in the main TEP pane** (the selected number is shared via a same-origin **BroadcastChannel** = `dtm-seg:<pid>`; a separate project is a separate channel). Concordance operates independently of the selection.
- **Hub tabs**: **⧉/⧈** to the right of the dashboard's **"Projects" tab** and each **TEP tab**. The Projects tab opens the hub `/`, and a TEP tab opens that article's URL in a separate tab/window.
- **Concordance's TMs to search**: changed to a **dropdown** ("TMs to search (selected/total) ▾"). The panel is a fixed-position overlay (not clipped by the pane's overflow), with a fixed **"+ Add TM"** at the bottom and **"Build Index"** beside it. The wording is unified to **"Index"**.
- **Labels**: the category "Reuse" → **"Pre-Trans."**, the toggle "Edited only" → **"Edited"**, and "Confirmed only" → **"Confirmed"**. Each pane's header (toolbar) is slimmed down.

> Browser note: if a separate tab becomes "black text only" in Chrome, the cause is that **a browser extension (Dark Reader, etc.) is stripping the CSS of localhost (127.0.0.1)** (it is normal in Edge / incognito). Disable the extension for 127.0.0.1 or use Edge.

### 10.25 Spell/grammar check / real-time English grammar / English diff in the translation history / self-hosted fonts
Implemented on a policy of **not sending confidential (Domo) content to external services**. The **"Text check" checkbox (spell/grammar check, default OFF)** in the action row toggles it all ON/OFF. English LanguageTool does not start automatically, so before use, start it with the action row's **"Start LanguageTool" button** (or `Start-LanguageTool.bat`) (`/api/start-lt`; does nothing if 8081 is already running).

- **(A) Browser built-in spell check**: when ON, adds `spellcheck` to the translation field to show English spelling squiggles in real time. Note: The built-in "advanced/cloud" and extensions are recommended OFF (to avoid sending confidential data externally).
- **(1) Real-time English grammar (LanguageTool, local)**: **start `%LOCALAPPDATA%\Domo Translation Manager-LT` (portable JRE 21 plus LanguageTool 6.6) with `Start-LanguageTool.bat`** (`127.0.0.1:8081`; it does not start automatically, to save memory). Via the hub's **`/api/lt` same-origin proxy**, it debounce-checks translation edits → shows findings plus suggestions in a **panel at the bottom of the screen** (method P). Confidential data stays local between the hub and LT = no external transmission. English grammar is high quality; **Japanese grammar is basic** (not Word-level).
- **(2) Japanese = semi-automatic Claude check**: 2 seconds after the translation field loses focus, it auto-updates `_wip\<article>.check-todo.json`. **Claude checks it** and creates `_wip\<article>.check-done.jsonl` (each line `{"i":index,"issues":[{"field":"en|ja","msg","suggest"}]}`) → **"Apply results"** shows a **⚠** on the relevant segment (hover for the finding plus suggestion, shown as plain text). It is a human-in-the-loop flow of the same type as the MT flow, with no external transmission.
- **English diff in the translation history pane**: for a fuzzy candidate of an MT segment, it shows **past English = reference / the new or changed words of the current source with strikethrough** (to help judge reuse of a past translation).
- **Self-hosting fonts**: dropped the external Google Fonts link and serves the bundled woff2 (`fonts\`, SIL OFL) from `/fonts/` = **zero external communication** when displaying an article.

> Operation: reflect into the generated article by **editing the template (`TM-Match-Explorer-demo.html`) → regenerating the article** (`python projects.py run --id <pid> --engine … --template … --cache-dir …`; MT is re-applied automatically). Place LanguageTool/JRE outside the repo (`%LOCALAPPDATA%\Domo Translation Manager-LT`) and start it from the hub launch bat (closing the black console stops both LT and the hub).

### 10.26 Search and replace (Excel-style popup)
The search box in the action row (`#q`) is only for **filtering the list (normal partial-match filter)**. **Regex, find all, and replacing in the target** are done in an **independent popup** opened with the action row's **"🔍 Search and replace"** button (or **Ctrl+F** = find / **Ctrl+H** = replace) (equivalent to MS Excel's "Find and Replace"; Concordance is a separate feature in §10.11).

**Popup structure** (**non-modal** so it does not cover the screen, **drag the header to move**, close with **Esc**):
- A **search term** box and a **replacement** box (two independent inputs).
- **Scope**: choose **Target / Source / Both**. Switches the field targeted by the highlight, count, and prev/next navigation. **Replacing is always done on the Target**, and **while Source is selected the replace button and replacement box are disabled** (the source is the basis of translation, so it is not changed). The selection is saved.
- **Regex** checkbox: e.g. `\d+%` / `設定|構成` / line-end `ます。$`. OFF is normal partial match. An invalid regex turns the input box red and aborts (does not crash). The setting is saved.
- **Match case** checkbox: ON distinguishes upper/lower case of letters. Default is case-insensitive. The setting is saved.
- **Count display**: "**N matches / M segments (Target)**".

**Action buttons**:
- **Find all**: highlights **all matches in the target of the shown segments** and goes to the first. **Next / Prev** (Enter in the search box = next, Shift+Enter = prev) cycles through, emphasizing the current match. The source/TM side is also highlighted for reference.
- **Replace then next**: replaces just the current match (Enter in the replacement box does the same).
- **Replace all (shown)**: replaces all targets of the **segments currently shown by the filter**. Before running, a confirmation dialog says "**Replace M occurrences across N shown segments**". With regex ON, **backreferences like `$1`** can be used in the replacement.

**Common safeguards**:
- **Only the target is replaced** (the source is not changed).
- **Inline protection tags `{n}`** (chips) are protected, and a segment where a replacement would hit a tag is **skipped** and shown as "Skipped K (tag-protected)".
- If a replacement changes the translation, **confirmation is cleared automatically** (reconfirm needed). Edits ride on `localStorage` plus server auto-save.

> **You can search and highlight the target even in edit mode** (when the translation field is editable, only inside that field is highlighted; only the segment being typed in [focused] is temporarily excluded to protect the caret).

> The implementation is all client-side (template `TM-Match-Explorer-demo.html`). The highlight walks text nodes without breaking chips/edit fields, and the search term is used only as a regex = **no rendering XSS path, no external transmission** (§11). Reflection into generated articles is as in §10.25, "edit the template then regenerate the article".
> (Initially, 2026-11-24, it was implemented as inline search/replace in the action row. On 2026-11-30 it was changed to an **Excel-style independent popup**, and the action-row search was simplified to filtering only.)

### 10.27 Final check (QA) popup
The **final check (QA)** after finishing TEP work is gathered into a popup opened by the action row's **"✓ Final check"** button (non-modal, drag the header to move, close with Esc). **Select the items you want to check with checkboxes and click "Run"** to check them all at once. The results are shown per item with a **count plus a list of relevant segments**, and clicking each row's **"#number"** jumps to that row (clearing the filter) and highlights it briefly.

**Check items**:
- **Detect unconfirmed/untranslated** (immediate): lists rows not yet confirmed / rows with an empty translation.
- **Number/tag mismatch** (immediate): rows where numbers or `{n}` tags disagree between source and translation (the same determination as "⚠ Needs review" in §10.20). The body highlight of the relevant spots is §10.31 (diff emphasis).
- **Reference to an undefined tag** (immediate): rows whose translation references a **`{n}` tag not defined in that segment** (an "orphan tag" from a TM-derived existing translation). Shows which `{n}` is undefined.
- **Month-name mismatch (English⇄Japanese)** (immediate): detects **rows where the source's English month name (January–December) disagrees with the translation's "N月"** (only rows with a month name in the source). It finds mix-ups where a fuzzy draft translation reused a previous month's translation (e.g. the source is September but the translation is "1月"). Shows the source month name and the translation's month side by side. Note: Even if a number like "2026" matches, a month-name ↔ "N月" mismatch slips past the number check, so it is a separate item. (This check is specific to Japanese targets.)
- **English spelling/grammar (LanguageTool)**: checks all translations at once with local LanguageTool (`/api/lt`) (**requires LT started, no external transmission**; if not started, it says so). Hundreds of items take a little time (with a progress display).
- **Japanese/translation/terminology (Claude check)** (**two stages**): "Run" writes `_wip\<article>.check-todo.json` for checking (the instructions include "Japanese typos/omissions, grammar, unnaturalness, translation improvement, terminology consistency") → **Claude checks it** and creates `check-done.jsonl` → **"Apply results (Claude)"** imports it and shows a **⚠** on each table row (hover for the finding plus suggestion) plus a list in the popup. (This check is for Japanese targets.)

> The untrusted result text (LanguageTool / Claude findings) is inserted via `textContent` = **no rendering XSS**. Immediate and LanguageTool checks stay local; the Claude check goes through the same human-in-the-loop path as existing MT (only Claude is external). §11.

### 10.28 Undo / Redo
The action row's **"↶ Undo" / "↷ Redo"** buttons (or **Ctrl+Z** / **Ctrl+Y, Ctrl+Shift+Z**) undo/redo **one previous operation at a time**. The targets are changes to edit/confirm/propagation state (`edits`/`confirms`/`propagated`) such as confirm/clear, **Confirm all shown**, **Confirm all**, replace (replace then next / replace all), **Repetition propagation**, MT application, and translation editing (**per field**).
- **Ctrl+Z while a translation input field has focus is left to the browser's standard character undo** (fine-grained character level). Outside the field, "Undo" works per operation.
- Right-click "**Undo**" is still **per-segment translation text** undo as before (can be combined).
- The stack is up to 100 steps. Restored results are also reflected in server auto-save.

### 10.29 Exclusive control across multiple windows (always prioritize the current window, lock the rest)
When the **same article is opened and edited in multiple windows/tabs at once**, each window's auto-save could **overwrite the others wholesale**, losing edits. To prevent this, **the edit target is always only the one "current (frontmost, focused) window"**, and **the rest are automatically locked** (editing, confirming, and saving stopped).
- **Always prioritize the current window (2026-12-09)**: just **bringing a locked window to the front (clicking / switching to its tab to focus it) automatically makes it the edit target**, and the other windows are locked (switching without the former "Edit in this screen" button). On switching, it **takes in the latest saved content (shared storage)** before activating, so it **does not overwrite other windows' edits with stale content**.
- A locked window is **fully covered by an overlay** showing "Another window is editing (this screen is locked)". There are **"Edit in this screen"** (switch explicitly) / **"Close this tab"** buttons (= always edit in just one window = prevents mix-ups).
- "Close this tab" **may not close automatically** due to browser behavior (a tab the user opened cannot be force-closed by script); in that case it advises closing it manually.
- A locked window **does not save**, so it does not overwrite the active window's content (no data is lost).
- Because **searching/referencing does not affect editing**, the **reference-only pop-out (`?view=ref`, separate window) is not subject to locking**, and you can **search (Concordance) in the separate window and highlight hits** while continuing to edit in the main window (§10.11). **The hub's project screen is also out of scope** (always usable). It is determined per article, so a window for a different article is not locked.
- In addition, it **saves to the server the moment you leave the translation field** (minimizing loss) and flushes the save just before the tab is hidden/closed.
> The edit target is always the **one window you are currently viewing** (searching/referencing can run in parallel in a separate window).

### 10.30 The output three-choice menu (① final version / ② XLIFF / ③ TM+MT test version), all-format TEP support, overwrite prevention
The dashboard's **"Output"** has been redesigned into a **three-choice menu** by purpose (the destination 2_For review / 3_Final / any is still selectable as before).

- **① Final translated version in the same format as the source**: outputs the article's (TEP) translations = **draft plus MT plus human edits** in the **same format as the source**. **It does not reference the TM** (the source = the TEP result). = The confirmed final version.
- **② Output as XLIFF**: outputs the same TEP result as **XLIFF 1.2**, **per source file** (server-side). state/approved/note are assigned from confirmation, edits, and the bundle.
- **③ Provisional translation with TM and MT → test version in the source format**: **without using human edits**, outputs only the article's **automatic draft translation (TM Pre-translation plus Claude MT)** in the source format. = A pre-editing "rough draft / test print". The difference from ① is **whether human edits are included**.

**Supported formats**: in addition to the existing **.json**, **.txt / .docx / .xlsx** now also support TEP editing through output ① (the analysis engine extracts via `doc_io`, generating the article plus `uidmap`).
- **.docx**: paragraphs and table cells are **segmented sentence by sentence** (split on sentence-end `. ! ? 。！？` plus **semicolons `; ；`**; not split inside `{n}` spans). **Hyperlinks** (obtained via `iter_inner_content` = the link text is translated and the URL is preserved) and **inline formatting** are round-tripped protected as `{n}`. Output ① joins the translations per paragraph and **duplicates the original run's formatting (`rPr`) to restore it** = **preserves size, color, bold/italic/underline, and the link's original style**. Paragraph formatting (**line spacing, before/after spacing**) is also preserved. **The fonts for output (the translated version) are set per run as Latin/alphanumeric = Open Sans / Japanese (East Asian) = Yu Gothic** (changeable via `doc_io._DOCX_LATIN_FONT` / `_DOCX_EA_FONT`; the source English version is unchanged, output only). Note: Internal anchors / mail links keep their text; turning them into links was deferred.
- **.xlsx**: replaces only string cells (preserves formulas `=…`, numbers, dates, cell formatting, and merges).
- **.txt**: line by line (preserves line breaks, blank lines, and indentation).

**File names and overwrite prevention**: the output name is **auto-generated** (① = `<original>-ja`, ③ = `<original>-test`, ② = `<original>.xliff`). If a file of the same name exists in the destination, **it appends `-2`, `-3`, … and never overwrites an existing file**. **Output to the source's own path is rejected** (to prevent a source-output collision/contamination).

**Internals**: `/api/export` takes `mode` (`final` / `xliff` / `test`; the old TM application is `legacy-tm`), and the CLI `export` takes `--mode`. `uidmap` is unified on the `source`/`format` keys (the old `json` key is still read for backward compatibility). Note: Because `projects.py` and the analysis engine change, a **hub restart** is needed. To use output ① for docx/xlsx/txt, a **regeneration (run)** of the article from that source is required.

### 10.31 Diff emphasis (highlight the mismatched/unapproved spots in the source/translation)
The **"⚠ Needs review" (§10.20) and "Unapproved" (§10.19) badges show "which row" but not "where"** the problem is in the body. So a **"Diff emphasis" checkbox** (**default ON**, retained in `localStorage: dtm-qahl`) was added to the action row, and while ON it **highlights the relevant spots in the source (EN) and translation (JA) body**.

- **Number/tag mismatch (red, automatic)**: on a row judged `⚠ Needs review`, emphasizes **only the disagreeing tokens**.
  - **Numbers**: matches up the numbers in source and translation with full/half-width normalization and marks **only the numbers whose count does not match** in red in both EN and JA (e.g. source `September 2026` / translation `2026年1月` → the common `2026` is excluded, and **only the `1` in the translation** is emphasized).
  - **Tags**: emphasizes with a **red border** the chips of **`{n}` present in the source but missing in the translation** (and any extra `{n}` in the translation).
- **Unapproved (Fuzzy diff, yellow, automatic)**: on a row whose matched source is unapproved (notapproved) **and unconfirmed**, emphasizes **the spots changed from the matched source TM**.
  - **Source (EN)**: adds a **dashed border** to the fuzzy diff (`ins` = added / `del` = deleted) to show "what changed" at a glance.
  - **Translation (JA, best effort)**: marks in yellow **the central diff flanked by the common prefix/suffix** of the matched source TM's translation `s.tm` and the current translation (e.g. the changed part of TM "…OAuth **1.0** を…" → current "…OAuth **2.0** を…"). Note: Japanese is an **approximation** because automatic word alignment is in principle impossible (rows with inline `{n}` and the edit-mode input field are excluded for safety). **Confirming makes it disappear** (treated as approved).

**Safety and implementation**: the highlight targets **only the text nodes of the rendered DOM** and inserts `<mark>`, with **the inside of chips (`{n}`), the search `mark`, and the edit field (`.jaedit`) excluded** from the walk = it does not break existing HTML. The inserted text is only the original node's string (**adds no new rendering XSS**, §11). The colors avoid conflicting with the search highlight (yellow/orange) (mismatch = red family / Fuzzy = yellow family) and support both light/dark. **Template-only change** (`projects.py` and the analysis engine unchanged) = **no hub restart needed**. The **same change is already applied to existing work files** (reflected without re-analysis). Related: §10.19 (unapproved), §10.20 (⚠ Needs review), §10.27 (QA).

## 11. Security {#security}

This tool is **local-only**, and confidential (Domo) content stays local as a rule. Below is a brief assessment and the implemented countermeasures (operating policy: review the attack surface on every new feature/change and clearly state concerns, countermeasures, and residual risks).

### 11.1 Premises and trust boundary
- The hub is **bound to 127.0.0.1 only** (not exposed to the LAN/external). `/api/*` **requires a random token `X-KT-Token` (custom header)** = blocks CSRF via the browser. External process launches are **list-form** (no `shell=True`) = shell injection impossible.
- LanguageTool is also local (`127.0.0.1:8081`). It is called via the hub's `/api/lt` proxy, and **confidential text does not leave** externally.
- **What is sent externally**: only the MT and spell/grammar-check (B) "Claude check" path (= passes the translation body to Claude / same operation as existing MT). LanguageTool, the built-in spell check (basic), and fonts **do not send anything externally** (the built-in spell check's "advanced/cloud" mode and some browser extensions are the only exceptions = recommended OFF).

### 11.2 Implemented countermeasures (2026-11-19)
| Item | Risk | Countermeasure |
|---|---|---|
| Script-embedding XSS | If `</script>`/`<` gets into the JSON of `window.__KT`/`__UISTATE`, it can break out of `<script>` and run arbitrary JS | `_js_embed()` escapes `<`→`<`, `>`, `&`, U+2028/2029 |
| DNS rebinding | A remote site rebinds to 127.0.0.1 to become same-origin → reads content | `_host_ok()` limits Host to 127.0.0.1/localhost/::1 (403 at the start of `do_GET`/`do_POST`) |
| CSV/Excel formula injection | A term starting with `= + - @` runs a formula in Excel | `_csv_safe()` prepends `'` (TSV/CSV/Xlsx) |
| Rendering XSS (ongoing policy) | TM/MT/Claude/LanguageTool output and input inserted without escaping | Insert everything after `esc()`. Claude findings use the `title` attribute (plain) = HTML cannot execute. History diffs and LT results also `esc()` each fragment |
| Path traversal | `/article?path=` / `/fonts/` read arbitrary files | `/article` uses `abspath` plus containment within the project root plus `.html` only; `/fonts/` uses basename plus `.woff2/.css` only |
| External communication | Confidential data leaking / activity exposed externally | Self-hosted Google Fonts (zero external communication). Grammar check uses self-hosted LanguageTool (no external transmission). Only the Claude check is external (approved operation) |

### 11.3 Residual risks and operational notes
- **A malicious local process of the same user**: a process with the same user privileges that can reach `127.0.0.1` could in theory retrieve content via `GET /article` (no token required). However, such a process can access the files directly, so the **incremental risk is essentially zero**. The main remote risk (rebinding) is already blocked in §11.2.
- **The Claude check / MT external processing**: an operation that passes the translation body to Claude. Use within the bounds of internal approval. When automating the API in the future, **do not hardcode the key** — manage it with environment variables/secrets and make external transmission explicit.
- **Browser extensions (Chrome, etc.)**: there have been cases of Dark Reader, etc. stripping localhost CSS (normal in Edge/incognito). The built-in spell check's "advanced/cloud" and some extensions may send the body externally, so OFF is recommended for confidential work.
- **Integrity of TM write-back**: appending to a huge XTM risks corruption on interruption → mitigated by a **pre-write backup** (manual confirmation).
