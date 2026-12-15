# -*- coding: utf-8 -*-
"""JA Version Check: check whether the Japanese version matches the current English version.

Compares English (EN) and Japanese (JA) articles and decides whether a Japanese
version matching the current English version exists (i.e. whether EN has been
updated after translation), then produces an Excel report.

Approach:
  * Pairing    : same filename first. If filenames differ, Match rate is derived
                 from the match ratio of image paths / links.
  * EN Updated : combines the git last-commit date (EN>JA) with content structure
                 (images / links / headings).
  * Content    : pairs needing attention are written to content-todo.json; Claude
                 performs the content comparison (Pass2); --inject merges done.jsonl
                 into the Excel (Pass3).

Update categories: Identical / EN Updated / Not localized / Only Japanese / Not in C
"""
import argparse, os, sys, io, re, subprocess, datetime, json
from collections import Counter
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# Folder locations are left empty by default and must be supplied via CLI args
# (or point --hub at your documentation repository).
DEFAULT_HUB = ""
DEFAULT_EN = ""
DEFAULT_JA = ""
DEFAULT_RESULTS = ""
# TM (JA->EN source reference). TMX file and index-cache directory for the TM lookup.
DEFAULT_TMX = ""
DEFAULT_TM_CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tm_cache")

ap = argparse.ArgumentParser()
ap.add_argument("--en", default=DEFAULT_EN, help="English version folder")
ap.add_argument("--ja", default=DEFAULT_JA, help="Japanese version folder (Current)")
ap.add_argument("--published", default="", help="Published Japanese version folder (optional)")
ap.add_argument("--hub", default=DEFAULT_HUB, help="git repository (used to read commit dates)")
ap.add_argument("--results", default=DEFAULT_RESULTS, help="output folder")
ap.add_argument("--identical-min", "--pass2-threshold", dest="identical_min", type=float, default=99.0,
                help="Match rate (TM coverage %%) at or above this value is Identical, below it is EN Updated (needs re-translation) (default 99)")
ap.add_argument("--cover-sim", dest="cover_sim", type=float, default=0.6,
                help="trigram similarity threshold used when computing Match rate to decide whether an EN sentence's TM translation is 'covered' by a JA sentence (default 0.6)")
ap.add_argument("--tmx", default=DEFAULT_TMX, help="TMX for the TM (JA->EN source reference)")
ap.add_argument("--tm-cache", dest="tm_cache", default=DEFAULT_TM_CACHE, help="TM index cache location")
ap.add_argument("--no-tm", dest="no_tm", action="store_true", help="do not use TM reference")
ap.add_argument("--inject", default="", help="Pass3: merge content-done.jsonl into an existing Excel")
ap.add_argument("--xlsx", default="", help="target Excel for --inject")
args = ap.parse_args()

# ---------------- common helpers ----------------
def read_text(path):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return "", "read-error"
    for enc in ("utf-8-sig", "utf-8", "cp932"):
        try:
            return raw.decode(enc), None
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "decode-error"

def split_fm(text):
    m = re.search(r"(?s)^\ufeff?\s*---\s*\n(.*?)\n---\s*\n?", text)
    if m:
        return m.group(1), text[m.end():]
    return "", text

def get_title(text):
    fm, _ = split_fm(text)
    block = fm or text[:2000]
    for pat in (r'(?mi)^\s*title\s*:\s*"([^"]*)"',
                r"(?mi)^\s*title\s*:\s*'([^']*)'",
                r'(?mi)^\s*title\s*:\s*(.+?)\s*$'):
        mm = re.search(pat, block)
        if mm:
            return mm.group(1).strip().strip('"\'')
    return ""

CODE = re.compile(r'(?s)```.*?```')
INLINE_CODE = re.compile(r'`[^`]*`')

# This tool does not use URLs, images, dates, or heading counts for comparison;
# it compares only the body text via the TM.
def text_segments(body):
    """Split the body into sentences/lines for TM matching. Removes frontmatter and
    code examples (fenced/inline), strips list/heading/quote/table markdown markers,
    and drops lines that are too short."""
    b = split_fm(body)[1]
    b = INLINE_CODE.sub(" ", CODE.sub(" ", b))
    segs = []
    for ln in b.split("\n"):
        ln = re.sub(r"^\s*[-*+#>|]+\s*", "", ln).strip()   # remove leading markdown markers
        ln = re.sub(r"\s{2,}", " ", ln)
        if len(ln) >= 12 and not ln.startswith("import"):
            segs.append(ln)
    return segs

def list_mdx(d):
    if not d or not os.path.isdir(d):
        return {}
    return {f: os.path.join(d, f) for f in os.listdir(d)
            if f.lower().endswith(".mdx") and os.path.isfile(os.path.join(d, f))}

def _git_exe():
    """Resolve git.exe (PATH -> common install locations)."""
    import shutil
    g = shutil.which("git")
    if g:
        return g
    for p in (os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Programs\Git\cmd\git.exe"),
              r"C:\Program Files\Git\cmd\git.exe",
              r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if p and os.path.exists(p):
            return p
    return "git"

def git_last_dates(hub, *relroots):
    """In a single git log, get each file's (repo-relative path) last-commit date (YYYY-MM-DD)."""
    dates = {}
    try:
        cp = subprocess.run(
            [_git_exe(), "-C", hub, "log", "--no-renames", "--pretty=format:\x01%cs", "--name-only",
             "--", *relroots],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        cur = None
        for line in cp.stdout.split("\n"):
            if line.startswith("\x01"):
                cur = line[1:].strip()
            elif line.strip() and cur:
                p = line.strip()
                if p not in dates:
                    dates[p] = cur
    except Exception as e:
        print("  (failed to get git dates: %s / dates will be blank)" % e, flush=True)
    return dates

def relkey(hub, path):
    try:
        return os.path.relpath(path, hub).replace("\\", "/")
    except ValueError:
        return ""

# =================== Pass3: inject ===================
if args.inject:
    xlsx = args.xlsx
    if not xlsx or not os.path.exists(xlsx):
        print("ERROR: --inject requires a valid --xlsx", flush=True); sys.exit(1)
    done = {}
    txt = open(args.inject, encoding="utf-8-sig").read().strip()
    for ln in txt.split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        rec = json.loads(ln)
        key = rec.get("en") or rec.get("ja") or rec.get("key")
        if key:
            done[key] = rec
    # Re-apply cell colors to match the rewritten Update value (so no stale color
    # remains on demotion/promotion)
    _inj_fills = {
        "EN Updated":    PatternFill("solid", fgColor="FCE4D6"),
        "Mismatch":      PatternFill("solid", fgColor="FFC7CE"),
        "Not localized": PatternFill("solid", fgColor="FFF2CC"),
        "Only Japanese": PatternFill("solid", fgColor="DDEBF7"),
        "Not in C":      PatternFill("solid", fgColor="D9D9D9"),
        "Identical":     PatternFill("solid", fgColor="E2EFDA"),
    }
    wb = load_workbook(xlsx)
    ws = wb["Compare"]
    hdr = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(hdr)}
    filled = 0
    for r in range(2, ws.max_row + 1):
        en = ws.cell(r, col.get("EN File name", 1)).value or ""
        ja = ws.cell(r, col.get("JA File name", 2)).value or ""
        rec = done.get(en) or done.get(ja)
        if not rec:
            continue
        if rec.get("update"):
            uc = ws.cell(r, col["Update"])
            uc.value = rec["update"]
            if rec["update"] in _inj_fills:               # re-color to match the new classification
                uc.fill = _inj_fills[rec["update"]]
        if rec.get("summary") is not None:
            ws.cell(r, col["Summary"]).value = rec["summary"]
        if rec.get("match_rate") is not None and "Match rate" in col:
            ws.cell(r, col["Match rate"]).value = rec["match_rate"]
        if rec.get("note") is not None:
            ws.cell(r, col["Note"]).value = rec["note"]
        filled += 1
    wb.save(xlsx)
    print("injected:", filled, "rows ->", xlsx, flush=True)
    sys.exit(0)

# =================== Pass1: check ===================
EN, JA, PUB = args.en, args.ja, args.published
for label, p in (("EN", EN), ("JA", JA)):
    if not os.path.isdir(p):
        print("ERROR: %s folder not found: %s" % (label, p), flush=True); sys.exit(1)

print("EN       :", EN, flush=True)
print("JA       :", JA, flush=True)
if PUB:
    print("Published:", PUB, flush=True)

en_files = list_mdx(EN)
ja_files = list_mdx(JA)
pub_files = list_mdx(PUB) if PUB else {}
print("EN: %d files | JA: %d files%s" % (len(en_files), len(ja_files),
      (" | Published JA: %d" % len(pub_files)) if PUB else ""), flush=True)

# ---- git dates ----
print("Getting git last-commit dates...", flush=True)
gdates = git_last_dates(args.hub, relkey(args.hub, EN), relkey(args.hub, JA))
def gdate(path):
    return gdates.get(relkey(args.hub, path), "")

# ---- pre-read each file's info ----
def load_info(path):
    t, err = read_text(path)
    return {"title": ("" if err else get_title(t)), "body": t, "err": err}

en_info = {n: load_info(p) for n, p in en_files.items()}
ja_info = {n: load_info(p) for n, p in ja_files.items()}

# ---- prepare TM index (EN->JA / JA->EN) ----
tmidx = None
if not args.no_tm and args.tmx and os.path.exists(args.tmx):
    try:
        import tm_ja_en
        print("Preparing TM index (EN<->JA)... (tens of seconds on first run only)", flush=True)
        tmidx = tm_ja_en.load_or_build([args.tmx], args.tm_cache, log=lambda *a: print(*a, flush=True))
    except Exception as e:
        print("  (failed to prepare TM index: %s / TM features disabled)" % e, flush=True)
        tmidx = None

def _ja_sentence_index(ja_body):
    """Split the JA body into a set of sentences (norm_ja) and return each sentence's
    trigram set plus a trigram inverted index. Preprocessing to compute fuzzy matching
    (coverage) quickly against candidate sentences only."""
    sents = []          # [(norm_sentence, trigram_set)]
    inv = {}            # trigram -> [sentence idx]
    seen = set()
    for seg in text_segments(ja_body):
        ns = tm_ja_en.norm_ja(seg)
        if not ns or ns in seen:
            continue
        seen.add(ns)
        tg = tm_ja_en.trigrams(ns)
        i = len(sents); sents.append((ns, tg))
        for t in tg:
            inv.setdefault(t, []).append(i)
    return sents, inv

def tm_coverage(en_body, ja_body):
    """Look up the EN body sentence by sentence in the TM (EN->JA) and return the
    percentage of those translations covered by the JA body (%). = JA coverage rate
    of the EN content (Match rate). Coverage is decided by "exact match (substring)"
    or "trigram similarity >= cover-sim against some JA sentence", so it also catches
    translations whose wording changed during post-editing. EN sentences with no TM
    translation are excluded from the denominator. Undeterminable returns (None,0,0)."""
    if not tmidx:
        return None, 0, 0
    ja_norm = tm_ja_en.norm_ja(ja_body)                 # for exact-match (fast) check
    sents, inv = _ja_sentence_index(ja_body)            # for fuzzy match
    sim = args.cover_sim
    total = covered = 0
    for seg in text_segments(en_body):
        ja_ref = tm_ja_en.lookup_en2ja_exact(tmidx, seg)   # EN sentence -> TM translation (JA, exact)
        if not ja_ref:
            continue
        total += 1
        if ja_ref in ja_norm:                            # exact match
            covered += 1
            continue
        q = tm_ja_en.trigrams(ja_ref)                    # fuzzy match: compare candidate sentences only
        if not q:
            continue
        cand = set()
        for t in q:
            cand.update(inv.get(t, ()))
        for i in cand:
            tg = sents[i][1]
            if (len(q & tg) / len(q | tg) if (q | tg) else 0.0) >= sim:
                covered += 1
                break
    if total == 0:
        return None, 0, 0
    return round(covered / total * 100.0, 1), covered, total

def _tm_title_ja(en_title):
    """TM translation of the EN title (norm_ja). Exact first, otherwise fuzzy matching
    (acceptable since the count is small)."""
    if not tmidx or not en_title:
        return None
    ja_ref = tm_ja_en.lookup_en2ja_exact(tmidx, en_title)
    if ja_ref:
        return ja_ref
    ja_ref, _ = tm_ja_en.lookup_en2ja(tmidx, en_title)
    return ja_ref

def title_matches(ja_ref, ja_title):
    """Whether the TM-translated EN title (ja_ref) matches the JA title
    (normalized equality / containment / high similarity)."""
    jt = tm_ja_en.norm_ja(ja_title)
    if not ja_ref or not jt:
        return False
    if ja_ref == jt or ja_ref in jt or jt in ja_ref:
        return True
    a, b = tm_ja_en.trigrams(ja_ref), tm_ja_en.trigrams(jt)
    return bool(a and b) and (len(a & b) / len(a | b) >= 0.6)

# ---- Pairing: (1) filename match (2) Title match (TM translation) (3) content (TM).
#      Dates/images/URLs are not used ----
en_names = set(en_files); ja_names = set(ja_files)
pairs = []                       # (en_name, ja_name, method)
matched_en = set(); matched_ja = set()
tm_notes = {}

# (1) filename (code) match
for n in sorted(en_names & ja_names):
    pairs.append((n, n, "filename")); matched_en.add(n); matched_ja.add(n)

# (2) Title match (translate the EN title via TM and compare with the JA title).
#     The translation is computed once per EN for speed.
if tmidx:
    en_title_ja = {en: _tm_title_ja(en_info[en]["title"]) for en in sorted(en_names - matched_en)}
    for jn in sorted(ja_names - matched_ja):
        jt = ja_info[jn]["title"]
        if not jt:
            continue
        for en in sorted(en_names - matched_en):
            if en in matched_en:
                continue
            if title_matches(en_title_ja.get(en), jt):
                pairs.append((en, jn, "title")); matched_en.add(en); matched_ja.add(jn)
                tm_notes[jn] = "Title match (TM translation)"
                break

# (3) Content (TM): pair the remaining JA by matching Japanese body -> TM (JA->EN) source -> EN body
if tmidx:
    avail_en = sorted(en_names - matched_en)
    en_norm = {e: tm_ja_en.norm_en(en_info[e]["body"]) for e in avail_en}
    for jn in sorted(ja_names - matched_ja):
        found_en, snippet = None, None
        for js in sorted(text_segments(ja_info[jn]["body"]), key=len, reverse=True)[:5]:
            ens, _ = tm_ja_en.lookup(tmidx, js)
            if ens and len(ens) >= 12:
                if snippet is None:
                    snippet = ens
                key = tm_ja_en.norm_en(ens)
                for e in avail_en:
                    if e not in matched_en and key and key in en_norm[e]:
                        found_en = e; break
                if found_en:
                    break
        if found_en:
            pairs.append((found_en, jn, "content")); matched_en.add(found_en); matched_ja.add(jn)
            tm_notes[jn] = "content match (TM source): " + (snippet[:80] if snippet else "")
        # When no English version is found (= Only Japanese), do not attach a TM source candidate.
        # Reason: the original English source has already been removed from the repository,
        # so showing a TM candidate is meaningless.

# ---- Update classification ----
# Mismatch (possibly a different article) is decided by "same code name yet the TM
#   translation of the EN title does not correspond to the JA title".
#   Note: classifying by an extremely low Match rate is not used, because it falsely
#   flags identical articles not in the TM (e.g. short articles).
# Otherwise use Match rate (TM coverage): >=identical-min (default 99) = Identical,
#   below / undeterminable = EN Updated (needs re-translation).
# Match rate is "the percentage of EN sentences whose TM translation is covered by the
#   JA body (fuzzy match)". Pass2 is not performed.
TH = args.identical_min
def classify(mr):
    if mr is None:
        return "EN Updated", "No TM-registered EN sentences, so coverage cannot be computed. Needs review/re-translation"
    if mr >= TH:
        return "Identical", ("" if mr >= 100.0 else "TM coverage %.1f%% (at or above threshold %.0f%%)" % (mr, TH))
    return "EN Updated", "TM coverage %.1f%% (EN sentences not matched in JA; needs re-translation)" % mr

# ---- build rows ----
rows = []
stat = Counter()
for en_name, ja_name, method in pairs:
    ei = en_info[en_name]; ji = ja_info[ja_name]
    mr, cov, tot = tm_coverage(ei["body"], ji["body"])
    ed = gdate(en_files[en_name]); jd = gdate(ja_files[ja_name])
    mr_cell = "" if mr is None else mr
    update, summary = classify(mr)
    rows.append([en_name, ja_name, ei["title"], ji["title"], update, summary, mr_cell, jd, ed, tm_notes.get(ja_name, "")])
    stat[update] += 1

# Not localized: EN only (no matching JA)
for en_name in sorted(en_names - matched_en):
    ei = en_info[en_name]
    rows.append([en_name, "", ei["title"], "", "Not localized", "No Japanese version", "", "", gdate(en_files[en_name]), ""])
    stat["Not localized"] += 1

# Only Japanese: JA only (no matching EN)
for ja_name in sorted(ja_names - matched_ja):
    ji = ja_info[ja_name]
    rows.append(["", ja_name, "", ji["title"], "Only Japanese", "No English version", "", gdate(ja_files[ja_name]), "", tm_notes.get(ja_name, "")])
    stat["Only Japanese"] += 1

# Published JA vs Current EN: Published JA not present in Current (EN/JA) -> Not in C
if PUB:
    cur_all = en_names | ja_names
    for pn in sorted(set(pub_files) - cur_all):
        pi = load_info(pub_files[pn])
        rows.append(["", pn, "", pi["title"], "Not in C", "Not present in the Current version (Published JA only)",
                     "", gdate(pub_files[pn]), "", ""])
        stat["Not in C"] += 1

# ---- Sort order: EN Updated -> Not localized -> Only Japanese -> Not in C -> Identical ----
order = {"EN Updated": 0, "Mismatch": 1, "Not localized": 2, "Only Japanese": 3, "Not in C": 4, "Identical": 5}
rows.sort(key=lambda r: (order.get(r[4], 5), (r[0] or r[1]).lower()))

# ---- output location ----
RESULTS = args.results
if not os.path.isdir(RESULTS):
    _ans = ""
    if sys.stdin and sys.stdin.isatty():
        try:
            print("Output folder does not exist:", RESULTS, flush=True)
            _ans = input("Enter the full path of the output folder (press Enter to create the above): ").strip().strip('"')
        except (EOFError, KeyboardInterrupt):
            _ans = ""
    if _ans:
        RESULTS = _ans
    os.makedirs(RESULTS, exist_ok=True)

today = datetime.datetime.now().strftime("%Y%m%d")
def _latest_base(results, today):
    """The latest version is always unnumbered (JA_version-YYYYMMDD.xlsx). If a latest
    version already exists, archive it to -NN (existing max + 1) to free up the name for
    the new latest (old versions are not deleted; they go -01, -02, ... oldest first)."""
    numre = re.compile(r"^JA_version-" + re.escape(today) + r"-(\d+)\.xlsx$")
    base = os.path.join(results, "JA_version-%s.xlsx" % today)
    if os.path.exists(base):
        mx = 0
        for f in os.listdir(results):
            m = numre.match(f)
            if m:
                mx = max(mx, int(m.group(1)))
        arch = os.path.join(results, "JA_version-%s-%02d.xlsx" % (today, mx + 1))
        try:
            os.replace(base, arch)
            print("  archived old version:", os.path.basename(arch), flush=True)
        except OSError as e:
            print("  (cannot archive old version: %s / saving new file with a number)" % e, flush=True)
            i = mx + 1
            while os.path.exists(os.path.join(results, "JA_version-%s-%02d.xlsx" % (today, i))):
                i += 1
            return os.path.join(results, "JA_version-%s-%02d.xlsx" % (today, i))
    return base
out = _latest_base(RESULTS, today)

# ---- Excel ----
wb = Workbook(); ws = wb.active; ws.title = "Compare"
headers = ["EN File name", "JA File name", "EN Article title", "JA Article title",
           "Update", "Summary", "Match rate", "Target translated date", "Current date", "Note"]
hfill = PatternFill("solid", fgColor="1F4E78"); hfont = Font(color="FFFFFF", bold=True)
fills = {
    "EN Updated":    PatternFill("solid", fgColor="FCE4D6"),
    "Mismatch":      PatternFill("solid", fgColor="FFC7CE"),
    "Not localized": PatternFill("solid", fgColor="FFF2CC"),
    "Only Japanese": PatternFill("solid", fgColor="DDEBF7"),
    "Not in C":      PatternFill("solid", fgColor="D9D9D9"),
    "Identical":     PatternFill("solid", fgColor="E2EFDA"),
}
UPDATE_COL = 5
widths = [26, 26, 40, 40, 14, 60, 11, 18, 14, 30]
_thin = Side(style="thin", color="BFBFBF")
grid = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)

def write_sheet(ws, data_rows):
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(1, c); cell.fill = hfill; cell.font = hfont
        cell.alignment = Alignment(vertical="center")
    for r in data_rows:
        ws.append(r)
        i = ws.max_row
        upd = r[UPDATE_COL - 1]
        if upd in fills:
            ws.cell(i, UPDATE_COL).fill = fills[upd]
        ws.cell(i, UPDATE_COL).alignment = Alignment(horizontal="center")
        ws.cell(i, 7).alignment = Alignment(horizontal="center")   # Match rate
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for r in range(2, ws.max_row + 1):
        ws.cell(r, 3).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 4).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 6).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 10).alignment = Alignment(wrap_text=True, vertical="top")
    ncols = len(headers)
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=1, max_col=ncols):
        for cell in row:
            cell.border = grid
    ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(ncols), ws.max_row)
    ws.freeze_panes = "A2"

write_sheet(ws, rows)

# Data sheet
ws_d = wb.create_sheet("Data")
run_dt = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
ws_d.append(["Item", "Note"])
ws_d.append(["English version folder", EN])
ws_d.append(["Current Japanese version folder", JA])
ws_d.append(["Published Japanese version folder", PUB or "(not specified)"])
ws_d.append(["Work date/time", run_dt])
# counts per Update category plus total
ws_d.append(["Update counts", ""])
_upd_order = ["Identical", "EN Updated", "Not localized", "Only Japanese", "Not in C"]
_upd_total = 0
for _k in _upd_order:
    _v = int(stat.get(_k, 0)); _upd_total += _v
    ws_d.append([_k, _v])
ws_d.append(["Total", _upd_total])
for c in (1, 2):
    hc = ws_d.cell(1, c); hc.fill = hfill; hc.font = hfont; hc.alignment = Alignment(vertical="center")
for r in range(2, ws_d.max_row + 1):
    ws_d.cell(r, 1).font = Font(bold=True)
    ws_d.cell(r, 1).alignment = Alignment(vertical="top")
    ws_d.cell(r, 2).alignment = Alignment(vertical="top", wrap_text=True)
ws_d.column_dimensions["A"].width = 34
ws_d.column_dimensions["B"].width = 95
for row in ws_d.iter_rows(min_row=1, max_row=ws_d.max_row, min_col=1, max_col=2):
    for cell in row:
        cell.border = grid
ws_d.freeze_panes = "A2"

try:
    wb.save(out)
except PermissionError:
    out = out[:-5] + "_" + datetime.datetime.now().strftime("%H%M%S") + ".xlsx"
    wb.save(out)

# ---- summary ----
print("\n== Results ==", flush=True)
for k in ["Identical", "EN Updated", "Not localized", "Only Japanese", "Not in C"]:
    print("  %-14s: %d" % (k, stat.get(k, 0)), flush=True)
print("Saved:", out, flush=True)
print("EN Updated = needs re-translation (Match rate below identical-min)", flush=True)
