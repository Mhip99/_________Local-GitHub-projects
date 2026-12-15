# -*- coding: utf-8 -*-
"""Project registry + dashboard for the Domo Translation Manager beta6 launcher.

Records each analyzed / Pre-translated article (List of past projects) so work
can be resumed anytime: re-opening a project's work file (HTML) restores the TEP
edits/confirms the browser saved in localStorage. The project list is shown in its own
browser tab via a generated dashboard (_projects.html), separate from the work files.

Store: _projects.json next to this script (override with --store). Fields per project:
  html, title, source, segs, mt, status(Created/In progress/In review/Done), memo, due, created, updated

Commands:
  add        --html <path>           register one ([1]); title/source/MT from <html>.mt-todo.json
  add-batch  --combined <todo.json>  register every article in a combined mt-todo.json ([2])
  list       [--status S|--active]   numbered list (newest first); --active hides Done
  get        --index N               print the N-th project's HTML path
  set-status --index N --status S    Created / In progress / In review / Done
  set-memo   --index N --memo "..."  set/clear memo
  set-due    --index N --due "..."   set/clear due date
  remove     --index N [--delete-file]  drop from list (optionally delete the HTML + mt-todo)
  dashboard  [--out _projects.html]  (re)generate the browser dashboard
Indices match the numbers shown by `list` / the dashboard.
"""
import argparse, sys, io, os, json, datetime, html as _html, threading
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_STORE = os.path.join(HERE, "_projects.json")
VERSION = "7.0"   # Screen banner / Used for EMPTY_TMX’s creationtoolversion, etc.
LT_PORT = 8081    # Port of the local LanguageTool server (English real-time grammar./api/proxy via lt)
STATUSES = ["Created", "In progress", "In review", "Done"]

def load(store):
    if os.path.exists(store):
        try:
            return json.load(open(store, encoding="utf-8-sig")).get("projects", [])
        except Exception:
            return []
    return []

def save(store, projects):
    json.dump({"projects": projects}, open(store, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

def ncase(p):
    return os.path.normcase(os.path.abspath(p)) if p else ""

def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


# ===== Operation history (activity log): _history.json (next to _projects.json)=====
_HIST_CAP = 3000   # Prevent bloat (trim oldest first)

def history_path(store):
    return os.path.join(os.path.dirname(os.path.abspath(store)), "_history.json")

def load_history(store):
    p = history_path(store)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8-sig")).get("rows", [])
        except Exception:
            return []
    return []

def save_history(store, rows):
    json.dump({"rows": rows[-_HIST_CAP:]}, open(history_path(store), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

def log_history(store, action, detail="", project=""):
    """Append one operation. Does not stop the main process on failure."""
    try:
        rows = load_history(store)
        hid = "h-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        rows.append({"id": hid, "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     "action": action, "detail": detail or "", "project": project or "", "memo": ""})
        save_history(store, rows)
    except Exception:
        pass

def history_update(store, hid, data):
    rows = load_history(store)
    for r in rows:
        if r.get("id") == hid:
            for k in ("detail", "memo"):
                if k in data:
                    r[k] = (data.get(k) or "")
            r["updated"] = now()
            break
    save_history(store, rows)
    return True

def history_delete(store, hid):
    rows = load_history(store)
    n = len(rows)
    rows[:] = [r for r in rows if r.get("id") != hid]
    save_history(store, rows)
    return n - len(rows)


# ===== Server-side save of UI state (_uistate.json): Restore the previous state even in another browser =====
# The client’s localStorage("dtm-*") mirror to the server. At serve time, window.__UISTATE
# inject as, and the SHIM below seeds localStorage + subsequent changes /api/Sync to uistate-set.
def uistate_path(store):
    return os.path.join(os.path.dirname(os.path.abspath(store)), "_uistate.json")

def load_uistate(store):
    p = uistate_path(store)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8-sig")) or {}
        except Exception:
            return {}
    return {}

def save_uistate(store, d):
    json.dump(d, open(uistate_path(store), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def uistate_set(store, key, value):
    if not key:
        return
    d = load_uistate(store)
    if value is None:
        d.pop(key, None)
    else:
        d[str(key)] = value
    save_uistate(store, d)

# localStorage("dtm-*") seed it, and subsequent set/Injection script that syncs remove to the server.
UISTATE_SHIM = (
    "<script>(function(){try{var st=window.__UISTATE||{};"
    "for(var k in st){if(Object.prototype.hasOwnProperty.call(st,k)){try{localStorage.setItem(k,st[k]);}catch(e){}}}}catch(e){}"
    "try{var _set=localStorage.setItem.bind(localStorage),_rm=localStorage.removeItem.bind(localStorage);"
    "var q={},t=null;function tok(){return (window.__KT&&window.__KT.token)||'';}"
    "function flush(){t=null;var it=q;q={};for(var k in it){(function(key,val){try{fetch('/api/uistate-set',{method:'POST',headers:{'X-KT-Token':tok(),'Content-Type':'application/json'},body:JSON.stringify({key:key,value:val})});}catch(e){}})(k,it[k]);}}"
    "function sc(k,v){q[k]=v;if(!t)t=setTimeout(flush,400);}"
    "localStorage.setItem=function(k,v){_set(k,v);if(window.__KT&&window.__KT.served&&String(k).indexOf('dtm-')===0)sc(k,String(v));};"
    "localStorage.removeItem=function(k){_rm(k);if(window.__KT&&window.__KT.served&&String(k).indexOf('dtm-')===0)sc(k,null);};"
    "}catch(e){}})();</script>")

def _js_embed(obj):
    """JSON <script> embed safely within (</script> and <prevent breakout and XSS via !--)."""
    return (json.dumps(obj, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))

def _served_prefix(kt_dict, store):
    """__KT placed at the top of the served page / __UISTATE / A block of SHIM."""
    return ("<script>window.__KT=%s;window.__UISTATE=%s;</script>%s"
            % (_js_embed(kt_dict),
               _js_embed(load_uistate(store)),
               UISTATE_SHIM))

# Generated article(Template)is doctype/html/head/A fragment with no body.
# Renders inside the iframe, but a separate tab/Displaying it standalone in a separate window triggers quirks mode and breaks the layout.
# So at serve time **Full documentation of standard mode** wrap in (content unchanged).
def _full_page(kt_dict, store, content):
    return ('<!doctype html>\n<html lang="en">\n<head>\n'
            '<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            + _served_prefix(kt_dict, store)
            + content
            + "\n</body>\n</html>")

# ===== Term management (termbase): A single TSV shared across all projects =====
TERM_COLS = ["id", "source", "target", "example", "note", "doc", "project", "created", "updated"]
TERM_EXPORT = [("source", "Source"), ("target", "Target"), ("example", "Example"),
               ("note", "Note"), ("doc", "Document"), ("project", "Project"), ("updated", "Updated date")]

def default_term_store():
    """Default path of the shared glossary TSV (under Live_TM, or next to the script if absent)."""
    live = read_cfg().get("LIVETM", "")
    base = live if (live and os.path.isdir(live)) else HERE
    return os.path.join(base, "_terms.tsv")

def load_terms(path):
    if not path or not os.path.exists(path):
        return []
    import csv
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return [{c: (r.get(c) or "") for c in TERM_COLS}
                    for r in csv.DictReader(f, delimiter="\t")]
    except Exception:
        return []

def save_terms(path, rows):
    import csv
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_COLS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: (r.get(c) or "") for c in TERM_COLS})

def make_term_id(rows):
    base = "term-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    ids = {r.get("id") for r in rows}
    tid = base; k = 1
    while tid in ids:
        k += 1; tid = base + "-" + str(k)
    return tid

def term_save(rows, data):
    """Add (no id) or update (id given) one term record. Returns the record."""
    tid = (data.get("id") or "").strip()
    rec = None
    if tid:
        for r in rows:
            if r.get("id") == tid:
                rec = r; break
    if rec is None:
        rec = {"id": make_term_id(rows), "created": now()}
        rows.append(rec)
    for k in ("source", "target", "example", "note", "doc", "project"):
        if k in data:
            rec[k] = (data.get(k) or "")
    rec["updated"] = now()
    return rec

def term_delete(rows, tid):
    before = len(rows)
    rows[:] = [r for r in rows if r.get("id") != tid]
    return before - len(rows)

def terms_for_segment(rows, seg):
    """Terms whose source appears in the segment text (case-insensitive substring)."""
    s = (seg or "").lower()
    if not s:
        return []
    out = [r for r in rows if (r.get("source") or "").strip()
           and (r.get("source") or "").strip().lower() in s]
    out.sort(key=lambda r: -len(r.get("source", "")))
    return out

def _write_xlsx(path, header, data_rows):
    """A minimal dependency-free XLSX writer (inlineStr, Japanese support)."""
    import zipfile
    def col(n):
        s = ""; n += 1
        while n:
            n, r = divmod(n - 1, 26); s = chr(65 + r) + s
        return s
    def esc(v):
        return str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    rows_xml = []
    for ri, row in enumerate([header] + data_rows, 1):
        cells = "".join('<c r="%s%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>'
                        % (col(ci), ri, esc(v)) for ci, v in enumerate(row))
        rows_xml.append('<row r="%d">%s</row>' % (ri, cells))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData>%s</sheetData></worksheet>' % "".join(rows_xml))
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<sheets><sheet name="Terms" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wbrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
              'Target="worksheets/sheet1.xml"/></Relationships>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", wbrels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)

def _csv_safe(v):
    """Excel/Guard against CSV formula injection: dangerous leading characters ' sanitize with (= + - @ TAB CR）。"""
    s = "" if v is None else str(v)
    return ("'" + s) if (s and s[0] in ("=", "+", "-", "@", "\t", "\r")) else s

def export_terms(rows, out_path, fmt="tsv"):
    fmt = (fmt or "tsv").lower()
    cols = [c for c, _ in TERM_EXPORT]; heads = [h for _, h in TERM_EXPORT]
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    if fmt in ("tsv", "csv"):
        import csv
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=("\t" if fmt == "tsv" else ","))
            w.writerow(heads)
            for r in rows:
                w.writerow([_csv_safe(r.get(c) or "") for c in cols])
    elif fmt == "xlsx":
        _write_xlsx(out_path, heads, [[_csv_safe(r.get(c) or "") for c in cols] for r in rows])
    else:
        return {"ok": False, "error": "unknown format: %s" % fmt}
    return {"ok": True, "out": out_path, "count": len(rows)}

def upsert(projects, html, title=None, source=None, segs=None, mt=None, project=None,
           main_tm=None, product_tm=None, sub_tms=None, sources=None, out_dir=None, name=None):
    key = ncase(html)
    for p in projects:
        if ncase(p.get("html", "")) == key:
            if title is not None:  p["title"] = title
            if source is not None: p["source"] = source
            if segs is not None:   p["segs"] = segs
            if mt is not None:     p["mt"] = mt
            if project is not None: p["project"] = project
            # each article ”run on its own/a recipe to make it an independent project that “can be output”
            if name is not None:        p["name"] = name
            if main_tm is not None:     p["main_tm"] = main_tm
            if product_tm is not None:  p["product_tm"] = product_tm
            if sub_tms is not None:     p["sub_tms"] = list(sub_tms)
            if sources is not None:     p["sources"] = sources
            if out_dir is not None:     p["out_dir"] = out_dir
            p["updated"] = now()
            return False
    projects.append({
        "id": make_id(projects),
        "html": html,
        "title": title or os.path.splitext(os.path.basename(html))[0],
        "name": name or title or "",
        "project": project or "",
        "source": source or "", "segs": segs, "mt": mt,
        "main_tm": main_tm or "", "product_tm": product_tm or "",
        "sub_tms": list(sub_tms) if sub_tms else [],
        "sources": sources or ([{"kind": "file", "path": source}] if source else []),
        "out_dir": out_dir or "",
        "status": "In progress", "memo": "", "due": "",
        "created": now(), "updated": now(),
    })
    return True

def meta_from_todo(html):
    todo = html + ".mt-todo.json"
    if os.path.exists(todo):
        try:
            j = json.load(open(todo, encoding="utf-8-sig"))
            return j.get("title"), j.get("source"), j.get("count")
        except Exception:
            pass
    return None, None, None

def ordered(projects):
    return sorted(projects, key=lambda p: p.get("updated", ""), reverse=True)

def file_uri(path):
    try:
        return Path(os.path.abspath(path)).as_uri()
    except Exception:
        return ""

ap = argparse.ArgumentParser()
ap.add_argument("cmd", choices=["add", "add-batch", "list", "get", "set-status",
                                 "set-memo", "set-due", "remove", "dashboard",
                                 "create", "add-source", "set-main-tm", "add-sub-tm",
                                 "new-tm", "show", "srcs", "subs", "undo-source",
                                 "undo-sub-tm", "set-outdir", "set-assignee",
                                 "set-product-tm", "run", "export", "idof", "serve",
                                 "reinsert-json"])
ap.add_argument("--store", default=DEFAULT_STORE)
ap.add_argument("--xliff", default="", help="reinsert-json: XLIFF exported by TEP")
ap.add_argument("--uidmap", default="", help="reinsert-json: output by tm_match_analysis <html>.uidmap.json")
ap.add_argument("--confirmed-only", dest="confirmed_only", action="store_true",
                help="reinsert-json: Confirmed rows(state=final/confirmed)apply only")
ap.add_argument("--term-store", dest="term_store", default="", help="Glossary TSV (shared, default is Live_TM\\_terms.tsv）")
ap.add_argument("--html", default="")
ap.add_argument("--title", default=None)
ap.add_argument("--source", default=None)
ap.add_argument("--segs", type=int, default=None)
ap.add_argument("--mt", type=int, default=None)
ap.add_argument("--combined", default="")
ap.add_argument("--index", type=int, default=0)
ap.add_argument("--status", default="")
ap.add_argument("--memo", default=None)
ap.add_argument("--due", default=None)
ap.add_argument("--active", action="store_true", help="list: hide Done")
ap.add_argument("--out", default="")
ap.add_argument("--delete-file", dest="delete_file", action="store_true")
ap.add_argument("--id", default="")
ap.add_argument("--name", default="")
ap.add_argument("--kind", default="file", help="add-source: file | dir")
ap.add_argument("--path", default="")
ap.add_argument("--assignee", default="")
# run: locate the engine/template/cache and (optionally) override the combined to-do path
ap.add_argument("--engine", default="", help="run: path to tm_match_analysis.py")
ap.add_argument("--template", default="", help="run: HTML template path")
ap.add_argument("--cache-dir", dest="cache_dir", default="", help="run: index cache folder")
ap.add_argument("--port", type=int, default=8765, help="serve: local HTTP port (auto-advances if busy)")
ap.add_argument("--mark-missing", dest="mark_missing", action="store_true",
                help="export: wrap untranslated sentences with 〔untranslated〕")
ap.add_argument("--mode", default="final",
                help="export: final=(1) Final version(TEP result) / test=(3) automatic pre-translation only / xliff=②XLIFF / legacy-tm=Apply TM")
a = ap.parse_args()

def find_by_id(projects, pid):
    for p in projects:
        if p.get("id") == pid:
            return p
    return None

def row_id(p):
    """Stable id for any ledger entry. Definitions/new artifacts carry a real 'id';
    legacy artifacts (registered before ids) get a deterministic id from their html path."""
    i = p.get("id")
    if i:
        return i
    import hashlib
    h = p.get("html", "")
    return ("art-" + hashlib.md5(ncase(h).encode("utf-8")).hexdigest()[:12]) if h else ""

def find_by_row_id(projects, rid):
    if not rid:
        return None
    for p in projects:
        if row_id(p) == rid:
            return p
    return None

def make_id(projects):
    base = "proj-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    pid = base; k = 1
    while find_by_id(projects, pid):
        k += 1; pid = base + "-" + str(k)
    return pid

EMPTY_TMX = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<tmx version="1.4">\n'
             '  <header creationtool="Domo Translation Manager" creationtoolversion="' + VERSION + '" segtype="sentence" '
             'o-tmf="Domo Translation Manager" adminlang="en-US" srclang="en-US" datatype="plaintext"/>\n'
             '  <body>\n  </body>\n</tmx>\n')

# Native Windows "Open" dialog, run in a fresh subprocess (avoids Tk threading issues
# inside the HTTP server). Prints selected absolute path(s), newline-separated.
TK_PICK = r'''
import sys
try:
    import tkinter as tk
    from tkinter import filedialog as fd
except Exception:
    sys.stderr.write("NOTK"); sys.exit(2)
kind = sys.argv[1] if len(sys.argv) > 1 else "source"
multiple = len(sys.argv) > 2 and sys.argv[2] == "1"
root = tk.Tk(); root.withdraw()
try:
    root.attributes("-topmost", True); root.update()
except Exception:
    pass
if kind == "dir":
    res = fd.askdirectory(title="Select a folder", mustexist=True)
    paths = [res] if res else []
else:
    FT = {
        "tmx":    ([("TMX", "*.tmx"), ("All files", "*.*")], "TM (.tmx) Select"),
        "source": ([("MDX / MD", "*.mdx *.md"), ("All files", "*.*")], "Source (.mdx / .md) Select"),
        "xliff":  ([("XLIFF", "*.xliff *.xlf"), ("All files", "*.*")], "Select XLIFF"),
        "html":   ([("HTML", "*.html *.htm"), ("All files", "*.*")], "Select HTML"),
        "json":   ([("JSON / JSONL", "*.json *.jsonl"), ("All files", "*.*")], "JSON / Select JSONL"),
    }
    ft, title = FT.get(kind, FT["source"])
    if multiple:
        res = fd.askopenfilenames(title=title, filetypes=ft)
        paths = list(root.tk.splitlist(res)) if res else []
    else:
        res = fd.askopenfilename(title=title, filetypes=ft)
        paths = [res] if res else []
sys.stdout.write("\n".join(paths))
'''

# Native "Save As" dialog for creating a new .tmx. Prints the chosen path (or empty if cancelled).
TK_SAVE_TMX = r'''
import sys
try:
    import tkinter as tk
    from tkinter import filedialog as fd
except Exception:
    sys.stderr.write("NOTK"); sys.exit(2)
root = tk.Tk(); root.withdraw()
try:
    root.attributes("-topmost", True); root.update()
except Exception:
    pass
res = fd.asksaveasfilename(title="New Main TM (.tmx) ’s destination",
                          defaultextension=".tmx",
                          filetypes=[("TMX", "*.tmx"), ("All files", "*.*")])
sys.stdout.write(res or "")
'''


def create_project_full(projects, name, sources=None, main_tm="", product_tm="", sub_tms=None,
                         run_mt=True, use_notapproved=True, auto_inject_mt=True,
                         tgt_lang="ja-JP", src_lang="en-US"):
    """Create a definition in one shot (used by the serve API). Caller saves.
    run_mt: with no existing translation(≤74%)whether to apply the segment’s MT to the translation column (False=stays in the source language, MT goes to history).
    use_notapproved: notapproved(notapproved)whether to also use these TUs as Pre-translation candidates (False=approved only).
    auto_inject_mt: Whether to automatically re-apply a saved mt-done to the article at run time (default ON, local only, no charges)."""
    pid = make_id(projects)
    projects.append({
        "id": pid, "type": "project", "name": name or pid, "status": "Created",
        "sources": [{"kind": (s.get("kind") or "file"), "path": s.get("path", "")}
                    for s in (sources or []) if s.get("path")],
        "main_tm": main_tm or "", "product_tm": product_tm or "",
        "sub_tms": [t for t in (sub_tms or []) if t],
        "run_mt": bool(run_mt),
        "use_notapproved": bool(use_notapproved),
        "auto_inject_mt": bool(auto_inject_mt),
        "tgt_lang": (tgt_lang or "ja-JP"), "src_lang": (src_lang or "en-US"),
        "created": now(), "updated": now(),
    })
    return pid


def expand_sources(srcs, dir_exts, log=print):
    """Expand a definition's sources into manifest entries [{src, rel}].
    Explicitly-added files are kept as-is (rel = basename stem); folders are walked
    recursively (only files ending in dir_exts) and rooted at the folder name so the
    internal hierarchy is preserved in the output (and two folders can't collide)."""
    entries = []; seen = set()
    def add_entry(src, rel):
        ab = os.path.abspath(src)
        if ab in seen or not os.path.isfile(src):
            return
        seen.add(ab); entries.append({"src": ab, "rel": rel.replace("\\", "/")})
    for s in (srcs or []):
        kind = s.get("kind", "file"); path = s.get("path", "")
        if kind == "dir":
            if not os.path.isdir(path):
                log("WARN: folder not found: %s" % path); continue
            root = os.path.basename(os.path.normpath(path)) or "src"
            for base, _dirs, files in os.walk(path):
                for fn in sorted(files):
                    if fn.lower().endswith(tuple(dir_exts)):
                        full = os.path.join(base, fn)
                        stem = os.path.splitext(os.path.relpath(full, path))[0]
                        add_entry(full, root + "/" + stem)
        else:
            if os.path.isfile(path):
                add_entry(path, os.path.splitext(os.path.basename(path))[0])
            else:
                log("WARN: file not found: %s" % path)
    return entries


def _first_source_path(p):
    """Path of the project’s first source (dict/supports both str forms). If absent, p['source']。"""
    srcs = p.get("sources") or []
    if srcs:
        s0 = srcs[0]
        return (s0.get("path", "") if isinstance(s0, dict) else (s0 or "")) or ""
    return p.get("source", "") or ""


# Project working subfolder (the parent of a folder with this name is treated as the project root)
_WORK_SUBFOLDERS = {"1_en", "2_for review", "3_final", "_dtm", "_details"}


def project_root_for(path):
    """Infer and return the project folder (parent) from the source path.
    1_en / 2_For review / 3_Final / _dtm / a working subfolder such as _Details
    If found in an ancestor, use its parent as the project root. Otherwise, the folder where the source resides."""
    if not path:
        return ""
    path = os.path.abspath(path)
    probe = path if os.path.isdir(path) else os.path.dirname(path)
    base_dir = probe
    while True:
        if os.path.basename(probe).lower() in _WORK_SUBFOLDERS:
            return os.path.dirname(probe)
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return base_dir


def details_dir_for(p, create=True):
    """Returns the save location for intermediate outputs (working file, manifest, combined, etc.).
    = <Project root>/_dtm (auto-created if absent).
    When the source cannot be determined, use the legacy out_dir or the fallback destination."""
    src0 = _first_source_path(p)
    if src0:
        root = project_root_for(src0)
    else:
        root = p.get("out_dir") or os.path.join(HERE, "..", "Domo Translation Manager-out",
                                                 (p.get("name") or p.get("id") or "project"))
    det = os.path.join(root, "_dtm")
    if create:
        os.makedirs(det, exist_ok=True)
    return os.path.abspath(det)


def export_dest_for(p, out_path=""):
    """Destination for the output (translated version).
    - out_path is absolute/A path with a separator → that folder
    - out_path is just a name (e.g. "3_Final") → a subfolder under the project root
    - unspecified → <Root>/2_For review (default)"""
    src0 = _first_source_path(p)
    root = project_root_for(src0) if src0 else (p.get("out_dir") or HERE)
    if out_path:
        if (os.sep in out_path) or ("/" in out_path) or (":" in out_path):
            d = os.path.abspath(out_path)
        else:
            d = os.path.join(root, out_path)
    else:
        d = os.path.join(root, "2_For review")
    os.makedirs(d, exist_ok=True)
    return os.path.abspath(d)


def run_project(projects, store, pid, out_path="", engine="", template="",
                cache_dir="", log=print, capture=False):
    """Analyze + Pre-translate a saved definition. Shared by the `run` CLI command
    and the serve API. Returns a result dict; registers produced articles and saves."""
    import subprocess
    p = find_by_id(projects, pid)
    if not p or not (p.get("main_tm") and p.get("sources")):
        return {"ok": False, "error": "No runnable project (source + Main TM) found: %s" % pid}
    srcs = p.get("sources", [])
    main_tm = p.get("main_tm", "")
    if not srcs:
        return {"ok": False, "error": "project has no sources"}
    if not main_tm or not os.path.exists(main_tm):
        return {"ok": False, "error": "main TM not found: %s" % (main_tm or "(Not set)")}

    entries = expand_sources(srcs, (".mdx", ".md"), log)
    if not entries:
        return {"ok": False, "error": "no .mdx/.md source files found under the project's sources"}

    # Intermediate outputs are under the project folder <2_For review>/Save to _Details
    out_dir = os.path.abspath(out_path) if out_path else details_dir_for(p)
    os.makedirs(out_dir, exist_ok=True)
    manifest = os.path.join(out_dir, "_sources.manifest.json")
    json.dump({"sources": entries}, open(manifest, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    combined = os.path.join(out_dir, "combined.mt-todo.json")
    engine = engine or os.path.join(HERE, "tm_match_analysis.py")
    template = template or os.path.join(HERE, "TM-Match-Explorer-demo.html")

    cmd = [sys.executable, engine, "--tmx", main_tm,
           "--source-manifest", manifest, "--template", template,
           "--out-dir", out_dir, "--combined-todo", combined,
           "--run-mt", ("1" if p.get("run_mt", True) else "0"),
           "--use-notapproved", ("1" if p.get("use_notapproved", True) else "0"),
           "--src-lang", (p.get("src_lang") or "en-US"),
           "--tgt-lang", (p.get("tgt_lang") or "ja-JP")]
    product_tm = p.get("product_tm", "")
    if product_tm:
        if os.path.exists(product_tm):
            cmd += ["--product-tmx", product_tm]
        else:
            log("WARN: Product TM not found (skipped): %s" % product_tm)
            product_tm = ""
    for st in p.get("sub_tms", []):
        if st:
            cmd += ["--sub-tmx", st]
    if cache_dir:
        cmd += ["--cache-dir", cache_dir]
    # Pass the project name / details for the summary’s metadata
    _pdetail = "Status: %s / Source: %d / Sub TM: %d" % (
        (p.get("status") or "-"), len(entries), len(p.get("sub_tms", [])))
    if p.get("memo"):
        _pdetail += " / Note: " + str(p.get("memo"))
    if p.get("due"):
        _pdetail += " / Due date: " + str(p.get("due"))
    cmd += ["--project-name", (p.get("name") or p.get("id") or ""), "--project-detail", _pdetail]

    log("Project “%s”: Source: %d / Main TM: 1 / Product TM: %s / Sub TM: %d → %s"
        % (p.get("name", ""), len(entries), ("Yes" if product_tm else "No"),
           len(p.get("sub_tms", [])), out_dir))
    out_text = ""
    if capture:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace")
        out_text = r.stdout or ""; rc = r.returncode
    else:
        rc = subprocess.call(cmd)
    if rc != 0:
        return {"ok": False, "error": "The analysis engine terminated abnormally (exit %d)" % rc,
                "rc": rc, "log": out_text}

    # Intermediate outputs are only recorded in the project. Not added to the store as a separate project
    # No automatic registration (only the user creates projects).
    artifacts = []
    produced = []   # Working file auto-displayed in the project-name tab after running (title+html)
    # If a saved MT translation (mt-done.jsonl) exists, automatically re-apply it to the article at run time (default ON).
    # = local processing only (no Anthropic call = no charges). auto_inject_mt=Can be disabled with False.
    _auto_mt = p.get("auto_inject_mt", True)
    mt_reinj_arts = 0; mt_reinj_segs = 0
    if os.path.exists(combined):
        import re as _re
        data = json.load(open(combined, encoding="utf-8-sig"))
        for art in data.get("articles", []):
            htmlp = art.get("html", "")
            if not htmlp:
                continue
            # Even when regenerated, auto-re-apply a saved MT translation if present (so MT application is not lost on Run)
            md = htmlp + ".mt-done.jsonl"
            if _auto_mt and os.path.isfile(htmlp) and os.path.isfile(md):
                try:
                    _r = inject_mt_run(mode="single", html=htmlp, mt=md, capture=True)
                    _m = _re.search(r"filled:\s*(\d+)", (_r.get("log") or "")) if isinstance(_r, dict) else None
                    _nf = int(_m.group(1)) if _m else 0
                    mt_reinj_arts += 1; mt_reinj_segs += _nf
                    log("  Re-apply MT: %s (%d segments)" % (os.path.basename(md), _nf))
                except Exception as _e:
                    log("  WARN: Failed to re-apply MT: %s" % _e)
            rec = {"title": art.get("title", ""), "html": htmlp,
                   "source": art.get("source", ""),
                   "segs": art.get("segs"), "mt": art.get("mt")}
            artifacts.append(rec)
            if art.get("title"):
                produced.append({"title": art.get("title"), "html": htmlp})
    if _auto_mt and mt_reinj_arts:
        log("Re-apply MT (default ON, from mt-done): %d articles / %d segments total (local processing, no charges)"
            % (mt_reinj_arts, mt_reinj_segs))
    elif not _auto_mt:
        log("Re-apply MT: disabled (auto_inject_mt=False）")
    p["artifacts"] = artifacts
    if p.get("status") in (None, "", "Unanalyzed", "Created"):
        p["status"] = "In progress"
    p["out_dir"] = out_dir; p["combined"] = combined
    p["last_run"] = now(); p["updated"] = now()
    save(store, projects)
    return {"ok": True, "out_dir": out_dir, "combined": combined,
            "registered": len(artifacts), "produced": produced,
            "mt_reinjected": {"articles": mt_reinj_arts, "segments": mt_reinj_segs, "enabled": bool(_auto_mt)},
            "project": (p.get("name") or p.get("id")), "log": out_text}


def _balanced_end(s, j):
    """s[j]=='[' as, the corresponding ']' returns its position (parentheses inside string literals are ignored)."""
    depth = 0; k = j; instr = False; esc = False; q = ''
    while k < len(s):
        c = s[k]
        if instr:
            if esc: esc = False
            elif c == '\\': esc = True
            elif c == q: instr = False
        else:
            if c == '"' or c == "'": instr = True; q = c
            elif c == '[': depth += 1
            elif c == ']':
                depth -= 1
                if depth == 0: return k
        k += 1
    return -1

def _seg_from_html(html):
    i = html.find("const SEG = [")
    if i < 0: return None
    j = html.find("[", i); e = _balanced_end(html, j)
    if e < 0: return None
    try:
        return json.loads(html[j:e + 1])
    except Exception:
        return None

def build_out_path(dest, src_basename, ext, suffix="", src_path=""):
    """Build a safe file path in the destination dest using the source name + a purpose suffix + extension.
    If one exists, -2,avoid with -3…, never overwrite. An output matching the source path is rejected."""
    import re
    stem = os.path.splitext(os.path.basename(src_basename or ""))[0]
    safe = re.sub(r'[\\/:*?"<>|]+', "_", stem).strip() or "translated"
    base = safe + (suffix or "")
    def _same(a, b):
        try:
            return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
        except Exception:
            return False
    cand = os.path.join(dest, base + ext); n = 2
    while os.path.exists(cand) or (src_path and _same(cand, src_path)):
        cand = os.path.join(dest, "%s-%d%s" % (base, n, ext)); n += 1
    return cand


def export_from_tep(art, out_path, store, ignore_edits=False):
    """The article’s ”Output (1)/③』: Apply the TEP target text (pre-translation + MT + saved edits) to the original source format via uidmap
    Apply and output the translated version (no TM re-matching). ignore_edits=If True, do not use the human edits in _wip
    Automatic pre-translation only (TM pre-translation + injected MT) = (3) test version. Supported formats are doc_io (.json/.txt/.docx/.xlsx）。
    art is the artifact dict (html/title/source）。"""
    html = art.get("html", "")
    if not (html and os.path.isfile(html)):
        return {"ok": False, "error": "Working file(HTML)not found"}
    uidmap = html + ".uidmap.json"
    if not os.path.isfile(uidmap):
        return {"ok": False, "error": "uidmap not found: %s" % uidmap}
    m = json.load(open(uidmap, encoding="utf-8-sig"))
    uids = m.get("uids", [])
    # Backward compatible: New schema source → old schema json → art.source
    spath = m.get("source", "") or m.get("json", "") or art.get("source", "")
    if not (spath and os.path.isfile(spath)):
        return {"ok": False, "error": "Original source not found: %s" % spath}
    seg = _seg_from_html(open(html, encoding="utf-8").read())
    if seg is None:
        return {"ok": False, "error": "Cannot get SEG from the working file"}
    # Overlay saved edits (_wip) (keyed by article name = TEP title). Not used for the (3) test version.
    edits = {}
    if not ignore_edits:
        try:
            safe = ("".join(("_" if c in '\\/:*?"<>|' else c) for c in (art.get("title") or ""))[:120]) or "untitled"
            wip = os.path.join(os.path.dirname(os.path.abspath(store)), "_wip", safe + ".json")
            if os.path.isfile(wip):
                edits = (json.load(open(wip, encoding="utf-8")).get("edits") or {})
        except Exception:
            edits = {}
    def plain_ja(s):
        return "".join(t for op, t in (s.get("ja") or []) if op != "del")
    trans = {}; applied = 0
    for i, uid in enumerate(uids):
        if i >= len(seg):
            break
        txt = edits.get(str(i))
        if txt is None:
            txt = plain_ja(seg[i])
        if txt and txt.strip():
            trans[uid] = txt; applied += 1
    if not trans:
        return {"ok": False, "error": "No translations can be applied"}
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    except Exception:
        pass
    ext = os.path.splitext(spath)[1].lower()
    if ext == ".json":
        import json_io
        res = json_io.apply(spath, out_path, trans)
    else:
        import doc_io
        res = doc_io.apply(spath, out_path, trans)
    return {"ok": True, "out": out_path, "applied": applied,
            "filled": (res.get("filled") if isinstance(res, dict) else None)}


# Backward-compatible alias (keeps calls under the old name)
def export_json_from_tep(art, out_path, store):
    return export_from_tep(art, out_path, store, ignore_edits=False)


def export_xliff_from_tep(art, out_path, store):
    """The article’s “Output (2)”: Article SEG + _wip (edits/confirmed) export XLIFF 1.2 from it.
    Same state as the browser-side exportXliff/qualifier/Port the note rules to the server side."""
    html = art.get("html", "")
    if not (html and os.path.isfile(html)):
        return {"ok": False, "error": "Working file(HTML)not found"}
    seg = _seg_from_html(open(html, encoding="utf-8").read())
    if seg is None:
        return {"ok": False, "error": "Cannot get SEG from the working file"}
    # Read edits and confirmations from _wip
    edits = {}; confirms = {}
    try:
        safe = ("".join(("_" if c in '\\/:*?"<>|' else c) for c in (art.get("title") or ""))[:120]) or "untitled"
        wip = os.path.join(os.path.dirname(os.path.abspath(store)), "_wip", safe + ".json")
        if os.path.isfile(wip):
            w = json.load(open(wip, encoding="utf-8"))
            edits = (w.get("edits") or {}); confirms = (w.get("confirms") or {})
    except Exception:
        edits = {}; confirms = {}

    def plain(parts):
        return "".join(t for op, t in (parts or []) if op != "del")

    def xesc(s):
        return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    orig = os.path.basename(art.get("source", "") or (art.get("title", "") or "export"))
    rows = []
    for i, s in enumerate(seg):
        src = plain(s.get("en"))
        ed = (str(i) in edits) or (i in edits)
        conf = (str(i) in confirms) or (i in confirms)
        tgt = (edits.get(str(i)) if ed else None)
        if tgt is None:
            tgt = plain(s.get("ja"))
        st = s.get("st", ""); band = s.get("b", ""); pct = s.get("pct", "")
        sq = ""
        if conf:
            state = "final"
        elif ed:
            state = "translated"
        elif st == "mt":
            state = "needs-review-translation"; sq = "mt-suggestion"
        elif band in ("ICE", "100%"):
            state = "translated"; sq = "exact-match"
        else:
            state = "needs-review-translation"; sq = "fuzzy-match"
        sqattr = (' state-qualifier="%s"' % sq) if (not conf and not ed and sq) else ""
        note = ("TM match: %s %s%%" % (band, pct)
                + (" | MT" if st == "mt" else "") + (" | edited" if ed else "")
                + (" | confirmed" if conf else ""))
        rows.append(
            '      <trans-unit id="%d" approved="%s">\n'
            '        <source xml:lang="en-US">%s</source>\n'
            '        <target xml:lang="ja-JP" state="%s"%s>%s</target>\n'
            '        <note>%s</note>\n'
            '      </trans-unit>'
            % (i + 1, ("yes" if (conf or ed) else "no"),
               xesc(src), state, sqattr, xesc(tgt), xesc(note)))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<xliff version="1.2" xmlns="urn:oasis:names:tc:xliff:document:1.2">\n'
           '  <file original="%s" source-language="en-US" target-language="ja-JP" datatype="plaintext">\n'
           '    <body>\n%s\n    </body>\n  </file>\n</xliff>\n'
           % (xesc(orig), "\n".join(rows)))
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    except Exception:
        pass
    open(out_path, "w", encoding="utf-8", newline="\n").write(xml)
    return {"ok": True, "out": out_path, "applied": len(rows)}


def export_tep_project(projects, store, pid, mode="final", out_path="", log=print):
    """Output from the TEP result: final=(1) Final version(Includes human edits)／test=(3) automatic pre-translation only / xliff=②XLIFF。
    Output each artifact safely using the source name + a suffix (existing files get a sequence number, never overwritten)."""
    p = find_by_id(projects, pid)
    if not p:
        return {"ok": False, "error": "Project not found: %s" % pid}
    arts = list(p.get("artifacts") or [])
    if not arts and p.get("html"):
        arts = [{"title": p.get("title", ""), "html": p.get("html", ""), "source": p.get("source", "")}]
    arts = [a for a in arts if a.get("html") and os.path.isfile(a["html"])
            and os.path.isfile(a["html"] + ".uidmap.json")]
    if not arts:
        return {"ok": False, "error": "No TEP article (with uidmap) found. Run first."}
    dest = export_dest_for(p, out_path)
    outs = []; total = 0; errs = []
    for a in arts:
        src = a.get("source", "")
        try:
            um = json.load(open(a["html"] + ".uidmap.json", encoding="utf-8-sig"))
            src = um.get("source", "") or um.get("json", "") or src
        except Exception:
            pass
        srcbase = os.path.basename(src) or (a.get("title", "") or "translated")
        if mode == "xliff":
            outp = build_out_path(dest, srcbase, ".xliff", "", src_path=src)
            res = export_xliff_from_tep(a, outp, store)
        else:
            ext = (os.path.splitext(src)[1] or ".txt").lower()
            suffix = "-test" if mode == "test" else "-ja"
            outp = build_out_path(dest, srcbase, ext, suffix, src_path=src)
            res = export_from_tep(a, outp, store, ignore_edits=(mode == "test"))
        if res.get("ok"):
            total += (res.get("applied") or 0); outs.append(outp)
            log("Output(%s)『%s』→ %s（%d）" % (mode, a.get("title", ""), outp, res.get("applied", 0)))
        else:
            errs.append("%s: %s" % (a.get("title", ""), res.get("error")))
            log("WARN: Output failed %s: %s" % (a.get("title", ""), res.get("error")))
    if not outs:
        return {"ok": False, "error": ("; ".join(errs) or "Output failed")}
    return {"ok": True, "mode": mode, "out_dir": dest, "outs": outs, "out": outs[0],
            "names": [os.path.basename(x) for x in outs], "applied": total, "errors": errs}


def export_project(projects, store, pid, out_path="", cache_dir="",
                   mark_missing=False, log=print, capture=False):
    """Round-trip output: apply the definition's TM(s) to its sources and write a
    translated copy IN THE ORIGINAL FORMAT (via doc_export.py / doc_io). Run after
    pre-translation + MT + TEP writeback so the TM covers the content. Shared by the
    `export` CLI command and the serve API."""
    import subprocess
    p = find_by_id(projects, pid)
    if not p or not (p.get("main_tm") and p.get("sources")):
        return {"ok": False, "error": "No runnable project (source + Main TM) found: %s" % pid}
    main_tm = p.get("main_tm", "")
    if not main_tm or not os.path.exists(main_tm):
        return {"ok": False, "error": "main TM not found: %s" % (main_tm or "(Not set)")}
    try:
        import doc_io
        exts = tuple(doc_io.supported_exts())
    except Exception:
        exts = (".txt",)
    entries = expand_sources(p.get("sources", []), exts, log)
    if not entries:
        return {"ok": False, "error": "no exportable source files (Supported formats: %s)" % " ".join(exts)}

    # Destination for the output (translated version): Selectable (2_For review / 3_Final / optional). Default is 2_For review.
    dest = export_dest_for(p, out_path)
    # Intermediate outputs (manifest, etc.) are always placed in _Details
    det = details_dir_for(p)

    # JSON article: Not re-matching against the TM, but directly applying the article’s target text (Pre-translation result + MT + edits) for 100% output
    arts = list(p.get("artifacts") or [])
    if not arts and p.get("html"):
        arts = [{"title": p.get("title", ""), "html": p.get("html", ""), "source": p.get("source", "")}]
    json_arts = [a for a in arts
                 if a.get("html") and os.path.isfile(a["html"])
                 and os.path.isfile(a["html"] + ".uidmap.json")
                 and (a.get("source", "") or "").lower().endswith(".json")]
    if json_arts:
        outs = []; total = 0; errs = []
        for a in json_arts:
            base = os.path.basename(a.get("source", "") or ((a.get("title", "") or "translated") + ".json"))
            outp = os.path.join(dest, base)
            res = export_json_from_tep(a, outp, store)
            if res.get("ok"):
                total += (res.get("applied") or 0); outs.append(outp)
                log("JSON『%s』: Apply the article’s target text and output → %s (applied %d)"
                    % (a.get("title", ""), outp, res.get("applied", 0)))
            else:
                errs.append("%s: %s" % (a.get("title", ""), res.get("error")))
                log("WARN: Output failed %s: %s" % (a.get("title", ""), res.get("error")))
        if outs:
            return {"ok": True, "out_dir": dest, "out": outs[0], "outs": outs,
                    "applied": total, "mode": "tep", "log": ""}
        log("WARN: Output from the article’s target text failed; falling back to the TM method: %s" % "; ".join(errs))

    out_dir = det
    manifest = os.path.join(out_dir, "_export.manifest.json")
    json.dump({"sources": entries}, open(manifest, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    exporter = os.path.join(HERE, "doc_export.py")
    cmd = [sys.executable, exporter, "--source-manifest", manifest,
           "--tmx", main_tm, "--out-dir", dest]
    subs = [st for st in p.get("sub_tms", []) if st]
    if subs:
        cmd += ["--sub-tmx"] + subs          # one flag, all paths (nargs="*")
    if cache_dir:
        cmd += ["--cache-dir", cache_dir]
    if mark_missing:
        cmd += ["--mark-missing"]

    log("Project “%s”: Output the translated version in the original format → %s"
        % (p.get("name", ""), os.path.join(dest, "translated")))
    out_text = ""
    if capture:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace")
        out_text = r.stdout or ""; rc = r.returncode
    else:
        rc = subprocess.call(cmd)
    if rc != 0:
        return {"ok": False, "error": "Output failed (exit %d)" % rc, "rc": rc, "log": out_text}
    return {"ok": True, "out_dir": os.path.join(dest, "translated"), "log": out_text}


def project_details(projects, pid):
    """For the “Details” panel: Returns the work summary + a listing of the _Details (intermediate outputs) folder."""
    import datetime as _dt
    p = find_by_id(projects, pid)
    if not p:
        return {"ok": False, "error": "project not found"}
    det = details_dir_for(p, create=False)
    root = os.path.dirname(det)         # Project root (parent of _dtm)
    rev = os.path.join(root, "2_For review")
    arts = p.get("artifacts") or []
    art_html = set(os.path.abspath(a.get("html", "")) for a in arts if a.get("html"))
    files = []
    if os.path.isdir(det):
        for nm in sorted(os.listdir(det)):
            fp = os.path.join(det, nm)
            if not os.path.isfile(fp):
                continue
            rec = {"name": nm, "path": fp,
                   "is_tep": (nm.lower().endswith(".html") and os.path.abspath(fp) in art_html)}
            try:
                st = os.stat(fp)
                rec["size"] = st.st_size
                rec["mtime"] = _dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            except Exception:
                pass
            files.append(rec)
    summary = {
        "name": p.get("name") or p.get("id") or "",
        "status": p.get("status", ""),
        "sources": len(p.get("sources") or []),
        "main_tm": os.path.basename(p.get("main_tm", "")),
        "main_tm_path": p.get("main_tm", ""),
        "product_tm": bool(p.get("product_tm")),
        "product_tm_path": p.get("product_tm", ""),
        "sub_tms": len(p.get("sub_tms") or []),
        "sub_tms_paths": list(p.get("sub_tms") or []),
        "last_run": p.get("last_run", ""),
        "updated": p.get("updated", ""),
        "artifacts": [{"title": a.get("title", ""), "html": a.get("html", ""),
                       "segs": a.get("segs"), "mt": a.get("mt")} for a in arts],
    }
    return {"ok": True, "project_root": root, "review_dir": rev, "details_dir": det,
            "exists": os.path.isdir(det), "summary": summary, "files": files}


# ===== TM tab: Enumerate the TMs used by the project (editing allowed only for writable TMs) =====
_TM_EDIT_MAXSIZE = 60 * 1024 * 1024   # TMs larger than this are excluded from editing (protects huge XTM)

def _tm_editable(path, size):
    """whether the TM is writable: Not under XTM (a read-only corpus), and size below the threshold."""
    p = (path or "").replace("\\", "/").lower()
    if "/xtm/" in p:
        return False
    return 0 < size < _TM_EDIT_MAXSIZE

def _tmx_langs(path, default_src="en-US", default_tgt="ja-JP"):
    """Detect (src_lang, tgt_lang) from a TMX by reading its first few <tuv xml:lang>.
    The source is assumed English; the first non-English language found is the target.
    Streams with iterparse and stops early, so it is cheap even for a huge TMX.
    Falls back to the defaults (en-US/ja-JP) when detection is not possible."""
    try:
        import xml.etree.ElementTree as _ET
        src = ""; tgt = ""; seen = 0
        for _ev, _el in _ET.iterparse(path, events=("end",)):
            if _el.tag.split("}")[-1] == "tuv":
                lang = (_el.attrib.get("{http://www.w3.org/XML/1998/namespace}lang")
                        or _el.attrib.get("lang") or "")
                if lang:
                    if lang.lower().startswith("en"):
                        if not src: src = lang
                    elif not tgt:
                        tgt = lang
                _el.clear()
                seen += 1
                if (src and tgt) or seen > 50:
                    break
        return (src or default_src, tgt or default_tgt)
    except Exception:
        return (default_src, default_tgt)

def tm_list_rows(projects, with_count=True):
    """The TM referenced by all projects in the store (Main/Sub/list Product)."""
    import tm_io
    seen = set(); rows = []
    def add(path, role):
        if not path:
            return
        ap = os.path.abspath(path)
        key = ap.lower()
        if key in seen:
            return
        seen.add(key)
        exists = os.path.isfile(ap)
        size = (os.path.getsize(ap) if exists else 0)
        editable = exists and _tm_editable(ap, size)
        cnt = (tm_io.count(ap, *_tmx_langs(ap)) if (editable and with_count) else None)
        rows.append({"path": ap, "name": os.path.basename(ap), "role": role,
                     "exists": exists, "size": size, "editable": editable, "count": cnt})
    for p in projects:
        add(p.get("main_tm", ""), "Main TM")
        add(p.get("product_tm", ""), "Product TM")
        for st in (p.get("sub_tms") or []):
            add(st, "Sub TM")
    return rows

def _tm_known_paths(projects):
    return set(r["path"].lower() for r in tm_list_rows(projects, with_count=False))

def _conc_cache_dir():
    """Concordance cache location (the same TM-management Index folder as the index cache).
    Repository/It is excluded from sync, so placing a huge pkl here is fine."""
    try:
        c = read_cfg().get("CACHE", "")
    except Exception:
        c = ""
    if c:
        return c
    return os.path.join(HERE, "_Index")


# ===== TM backup (manual-confirm style, no automatic writes. Mitigates the risk of appending to XTM) =====
_BACKUP_FREQS = ("once", "daily", "weekly", "monthly", "never")

def backup_cfg_path(store):
    return os.path.join(os.path.dirname(os.path.abspath(store)), "_backup.json")

def load_backup_cfg(store):
    p = backup_cfg_path(store)
    d = {"enabled": False, "freq": "never", "last": "", "dir": ""}
    if os.path.exists(p):
        try:
            d.update(json.load(open(p, encoding="utf-8-sig")) or {})
        except Exception:
            pass
    return d

def save_backup_cfg(store, d):
    json.dump(d, open(backup_cfg_path(store), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def backup_targets(projects):
    """Backup targets = TMs that Domo Translation Manager writes to (Main-TM + project-referenced XTM, etc.). Existing only."""
    return [{"path": r["path"], "name": r["name"], "size": r["size"]}
            for r in tm_list_rows(projects, with_count=False) if r.get("exists")]

def backup_due(cfg):
    """From freq and last, decide whether to prompt for creation at startup."""
    if not cfg.get("enabled") or cfg.get("freq") in ("", "never"):
        return False
    last = cfg.get("last", "")
    if not last:
        return True
    try:
        lt = datetime.datetime.strptime(last[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return True
    nowdt = datetime.datetime.now()
    freq = cfg.get("freq")
    if freq == "once":
        return False                      # once = prompt no more after creating once
    if freq == "daily":
        return lt.date() < nowdt.date()
    if freq == "weekly":
        return (nowdt - lt).days >= 7
    if freq == "monthly":
        return (nowdt - lt).days >= 28
    return False

def backup_run(store, projects, dst_dir):
    """the target TM <dst_dir>\\Domo Translation Manager-TM-backup_YYYYMMDD-HHMMSS\\<name> copy to. last/Update dir."""
    import shutil
    if not dst_dir or not os.path.isdir(dst_dir):
        return {"ok": False, "error": "The destination folder is invalid"}
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = os.path.join(dst_dir, "Domo Translation Manager-TM-backup_" + ts)
    os.makedirs(folder, exist_ok=True)
    copied = []; errors = []
    for t in backup_targets(projects):
        try:
            shutil.copy2(t["path"], os.path.join(folder, t["name"]))
            copied.append({"name": t["name"], "size": t["size"]})
        except Exception as ex:
            errors.append({"name": t["name"], "error": str(ex)})
    cfg = load_backup_cfg(store)
    cfg["last"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cfg["dir"] = dst_dir
    save_backup_cfg(store, cfg)
    return {"ok": True, "folder": folder, "copied": copied, "errors": errors, "last": cfg["last"]}


# ===== Cloud(OneDrive)TM: Copy and save the TM to the specified folder/Load (per folder allowed) =====
def cloud_cfg_path(store):
    return os.path.join(os.path.dirname(os.path.abspath(store)), "_cloud.json")

def load_cloud_cfg(store):
    p = cloud_cfg_path(store)
    d = {"cloud_dir": "", "last": ""}
    if os.path.exists(p):
        try:
            d.update(json.load(open(p, encoding="utf-8-sig")) or {})
        except Exception:
            pass
    return d

def save_cloud_cfg(store, d):
    json.dump(d, open(cloud_cfg_path(store), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def cloud_tmx_list(cloud_dir):
    """List of .tmx in the cloud folder (if any)."""
    out = []
    if cloud_dir and os.path.isdir(cloud_dir):
        for n in sorted(os.listdir(cloud_dir)):
            if n.lower().endswith(".tmx"):
                fp = os.path.join(cloud_dir, n)
                if os.path.isfile(fp):
                    out.append({"name": n, "path": os.path.abspath(fp), "size": os.path.getsize(fp)})
    return out

def tm_copy_run(src, dst_dir, folder=False):
    """Copy the TM from src → dst_dir (overwrite existing = latest wins).
    folder=True: all in the src folder *.tmx to dst_dir. folder=False: Single file src→dst_dir."""
    import shutil
    if not dst_dir:
        return {"ok": False, "error": "Copy destination folder not specified"}
    os.makedirs(dst_dir, exist_ok=True)
    copied = []; errors = []
    if folder:
        if not src or not os.path.isdir(src):
            return {"ok": False, "error": "The copy source folder is invalid"}
        names = [n for n in sorted(os.listdir(src)) if n.lower().endswith(".tmx")
                 and os.path.isfile(os.path.join(src, n))]
        if not names:
            return {"ok": False, "error": "No .tmx in the copy source"}
        for n in names:
            try:
                d = os.path.join(dst_dir, n)
                if os.path.abspath(os.path.join(src, n)).lower() == os.path.abspath(d).lower():
                    continue   # Skip identical paths
                shutil.copy2(os.path.join(src, n), d)
                copied.append({"name": n, "size": os.path.getsize(d)})
            except Exception as ex:
                errors.append({"name": n, "error": str(ex)})
    else:
        if not src or not os.path.isfile(src):
            return {"ok": False, "error": "The copy source file is invalid"}
        if not src.lower().endswith(".tmx"):
            return {"ok": False, "error": "Specify a .tmx file"}
        name = os.path.basename(src)
        d = os.path.join(dst_dir, name)
        if os.path.abspath(src).lower() == os.path.abspath(d).lower():
            return {"ok": False, "error": "The copy source and destination are the same"}
        try:
            shutil.copy2(src, d)
            copied.append({"name": name, "size": os.path.getsize(d)})
        except Exception as ex:
            errors.append({"name": name, "error": str(ex)})
    return {"ok": True, "dst_dir": os.path.abspath(dst_dir), "copied": copied, "errors": errors}


# ===== Store field operations (pid-based, for the serve API; the CLI has a separate --index version) =====
def update_field(projects, store, pid, field, value):
    """Set one ledger field (status/memo/due) on the project with this id, then save."""
    p = find_by_row_id(projects, pid)
    if not p:
        return {"ok": False, "error": "project not found: %s" % pid}
    p[field] = value or ""
    p["updated"] = now()
    save(store, projects)
    return {"ok": True, "field": field, "value": p[field]}


def remove_project(projects, store, pid, delete_file=False):
    """Remove the project with this id (optionally its artifact HTML + mt-todo), then save."""
    p = find_by_row_id(projects, pid)
    if not p:
        return {"ok": False, "error": "project not found: %s" % pid}
    deleted = []
    if delete_file:
        for f in (p.get("html", ""), p.get("html", "") + ".mt-todo.json"):
            try:
                if f and os.path.exists(f):
                    os.remove(f); deleted.append(f)
            except Exception:
                pass
    projects[:] = [x for x in projects if x is not p]   # keep same list object
    save(store, projects)
    return {"ok": True, "deleted": deleted}


# ===== Helper script call (same subprocess method as export_project; returns stdout via capture) =====
def _run_script(cmd, capture=False, cwd=None):
    import subprocess
    if capture:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace", cwd=cwd)
        return r.returncode, (r.stdout or "")
    return subprocess.call(cmd, cwd=cwd), ""


# ===== Hub integration: A separate tool (File Comparison / run JA Version Check) as a subprocess =====
FILECOMPARE_SCRIPT = os.path.join(HERE, "tools", "file_compare_fullset.py")
VERSIONCHECK_SCRIPT = os.path.join(HERE, "tools", "ja_version_check.py")

def filecompare_run(target="", current="", results="", label="", translatable_only=False, capture=True):
    """EN file comparison (file_compare_fullset.py). Target translated folder vs Current."""
    script = os.path.abspath(FILECOMPARE_SCRIPT)
    if not os.path.exists(script):
        return {"ok": False, "error": "file_compare_fullset.py not found: %s" % script}
    cmd = [sys.executable, script]
    if target:
        cmd.append(target)
    if current:
        cmd += ["--current", current]
    if results:
        cmd += ["--results", results]
    if label:
        cmd += ["--label", label]
    if translatable_only:
        cmd.append("--translatable-only")
    rc, out = _run_script(cmd, capture=True, cwd=os.path.dirname(script))
    return {"ok": rc == 0, "log": out, "reveal": (results or ""), "error": ("" if rc == 0 else "exit %d" % rc)}

def versioncheck_run(en="", ja="", published="", results="", no_tm=False, capture=True):
    """JA version check (ja_version_check.py). EN/Compare the JA folders."""
    script = os.path.abspath(VERSIONCHECK_SCRIPT)
    if not os.path.exists(script):
        return {"ok": False, "error": "ja_version_check.py not found: %s" % script}
    cmd = [sys.executable, script]
    if en:
        cmd += ["--en", en]
    if ja:
        cmd += ["--ja", ja]
    if published:
        cmd += ["--published", published]
    if results:
        cmd += ["--results", results]
    if no_tm:
        cmd.append("--no-tm")
    rc, out = _run_script(cmd, capture=True, cwd=os.path.dirname(script))
    return {"ok": rc == 0, "log": out, "reveal": (results or ""), "error": ("" if rc == 0 else "exit %d" % rc)}


def inject_mt_run(mode="single", html="", mt="", combined_todo="", combined_mt="", capture=False):
    """Apply MT to HTML (inject_mt.py). mode='single'（html+mt）/ 'batch'（combined-todo+combined-mt）。"""
    script = os.path.join(HERE, "inject_mt.py")
    if mode == "batch":
        if not (combined_todo and os.path.exists(combined_todo)):
            return {"ok": False, "error": "combined.mt-todo.json not found"}
        if not (combined_mt and os.path.exists(combined_mt)):
            return {"ok": False, "error": "combined.mt-done.jsonl not found"}
        cmd = [sys.executable, script, "--combined-todo", combined_todo, "--combined-mt", combined_mt]
    else:
        if not (html and os.path.exists(html)):
            return {"ok": False, "error": "HTML not found"}
        if not (mt and os.path.exists(mt)):
            return {"ok": False, "error": "mt-done file not found"}
        cmd = [sys.executable, script, "--html", html, "--mt", mt]
    rc, out = _run_script(cmd, capture)
    if rc != 0:
        return {"ok": False, "error": "Failed to apply MT (exit %d)" % rc, "rc": rc, "log": out}
    return {"ok": True, "log": out}


def prebuild_index(univ="", prod="", cache_dir="", rebuild=False, capture=False):
    """Pre-build the index cache. Import tm_index and call load_or_build directly
    (avoids the known issue where running tm_index.py as __main__ makes the Index unpicklable and cache saving fails).
    May take a few minutes (sync)."""
    if not (univ and os.path.exists(univ)):
        return {"ok": False, "error": "University TMX not found"}
    if not cache_dir:
        return {"ok": False, "error": "Index cache folder not specified"}
    try:
        import tm_index
    except Exception as e:
        return {"ok": False, "error": "Cannot load tm_index: %s" % e}
    specs = [(univ, False)]
    if prod and os.path.exists(prod):
        specs.append((prod, True))
    logs = []
    def _log(*a):
        logs.append(" ".join(str(x) for x in a))
    try:
        idx = tm_index.load_or_build(specs, cache_dir, rebuild=rebuild, log=_log)
    except Exception as e:
        return {"ok": False, "error": "Index building failed: %s" % e, "log": "\n".join(logs)}
    logs.append("ready. keys: %d product terms: %d" % (len(idx.keys), len(idx.product_terms)))
    return {"ok": True, "keys": len(idx.keys), "product_terms": len(idx.product_terms),
            "log": "\n".join(logs)}


def writeback_run(xliff=None, xliff_dir="", master="", project_tmx="", customer="",
                  dry_run=True, backup=True, capture=False):
    """Write TEP confirmed rows back to the TM (tm_writeback.py). Real run(dry_run=False)back up the destination TMX with a dated copy right before."""
    import shutil, time as _time
    script = os.path.join(HERE, "tm_writeback.py")
    xliff = [x for x in (xliff or []) if x]
    if not xliff and not xliff_dir:
        return {"ok": False, "error": "Specify an XLIFF file or folder"}
    backed = []
    if backup and not dry_run:
        ts = _time.strftime("%Y%m%d-%H%M%S")
        for t in (master, project_tmx):
            if t and os.path.exists(t):
                base, ext = os.path.splitext(t)
                bak = "%s.bak_%s%s" % (base, ts, ext or ".tmx")
                try:
                    shutil.copy2(t, bak); backed.append(bak)
                except Exception as e:
                    return {"ok": False, "error": "Aborted because the backup failed: %s" % e}
    cmd = [sys.executable, script]
    if xliff:
        cmd += ["--xliff"] + xliff
    if xliff_dir:
        cmd += ["--xliff-dir", xliff_dir]
    if master:
        cmd += ["--master", master]
    if project_tmx:
        cmd += ["--project-tmx", project_tmx]
    if customer:
        cmd += ["--customer", customer]
    if dry_run:
        cmd += ["--dry-run"]
    rc, out = _run_script(cmd, capture)
    if rc != 0:
        return {"ok": False, "error": "Write-back failed (exit %d)" % rc, "rc": rc, "log": out}
    return {"ok": True, "dry_run": bool(dry_run), "backed_up": backed, "log": out}


def _tm_appendable(path):
    """Huge/Allow tail-append even for read-only TMX (for appending to XTM).
    Any existing .tmx is fine (routing restricts it to project TMs)."""
    p = (path or "")
    return bool(p) and os.path.isfile(p) and p.lower().endswith(".tmx")


# Exclusive lock for TM writes (multiple tabs within the same server/serialize the browser)
_TM_WRITE_LOCK = threading.Lock()


def tep_complete_run(project, entries, backup=True):
    """TEP completion: Write all segments back to their source TM (accumulating, new-version TU).
    Each entry has a status (approved/assign notapproved) and <prop type="x-xtm-status"> record as.
    The source TM is a small writable TM → accumulating merge(dedup)、XTM(Large)→ append to the end(Duplicates allowed)、
    No match/MT and out-of-scope → fallback to Main TM. Serialize all writes with _TM_WRITE_LOCK.
    entries = [{en, ja, srctm, prev, next, status}]。"""
    import shutil, time as _time
    import tm_writeback_lib
    main_tm = os.path.abspath(project.get("main_tm", "")) if project.get("main_tm") else ""
    _sl = project.get("src_lang") or "en-US"; _tl = project.get("tgt_lang") or "ja-JP"
    proj_tms = {}   # abspath.lower() -> abspath
    for _p in ([project.get("main_tm", ""), project.get("product_tm", "")] + list(project.get("sub_tms") or [])):
        if _p:
            ap = os.path.abspath(_p)
            proj_tms[ap.lower()] = ap
    def _writable(ap):
        return bool(ap) and os.path.isfile(ap) and _tm_editable(ap, os.path.getsize(ap))
    main_mode = "merge" if _writable(main_tm) else ("append" if _tm_appendable(main_tm) else "")
    # Route each entry to its destination TM and method
    merge_groups = {}; append_groups = {}   # target abspath -> [ {src,tgt,prev,next,status} ]
    routed_to_main = 0; skipped = 0
    for e in entries:
        en = (e.get("en") or "").strip(); ja = (e.get("ja") or "").strip()
        if not en or not ja:
            skipped += 1; continue
        src_tm = (e.get("srctm") or "").strip()
        target = ""; mode = ""
        if src_tm:
            sap = os.path.abspath(src_tm)
            if sap.lower() in proj_tms:
                if _writable(sap): target, mode = sap, "merge"
                elif _tm_appendable(sap): target, mode = sap, "append"
        if not target:
            if main_mode:
                target, mode = main_tm, main_mode
                if src_tm.lower() != main_tm.lower():
                    routed_to_main += 1
            else:
                skipped += 1; continue
        rec = {"src": en, "tgt": ja, "prev": (e.get("prev") or ""), "next": (e.get("next") or ""),
               "status": (e.get("status") or "")}
        (merge_groups if mode == "merge" else append_groups).setdefault(target, []).append(rec)
    backed = []; written = []
    with _TM_WRITE_LOCK:
        # Pre-write backup is for ”small TMs(merge)” only (XTM is huge, so not fully copied)
        if backup:
            ts = _time.strftime("%Y%m%d-%H%M%S")
            for tgt in merge_groups:
                if os.path.exists(tgt):
                    base, ext = os.path.splitext(tgt)
                    bak = "%s.bak_%s%s" % (base, ts, ext or ".tmx")
                    try:
                        shutil.copy2(tgt, bak); backed.append(bak)
                    except Exception as ex:
                        return {"ok": False, "error": "Aborted because the backup failed: %s" % ex}
        for tgt, ents in merge_groups.items():
            r = tm_writeback_lib.merge_entries(tgt, ents, _sl, _tl)
            written.append({"tm": tgt, "name": os.path.basename(tgt),
                            "added": r["added"], "same": r["refreshed"], "mode": "merge"})
        for tgt, ents in append_groups.items():
            r = tm_writeback_lib.append_tus(tgt, ents, _sl, _tl)
            written.append({"tm": tgt, "name": os.path.basename(tgt),
                            "added": r["added"], "same": 0, "mode": "append"})
    approved = len([e for e in entries if e.get("en") and e.get("ja") and e.get("status") == "approved"])
    notapproved = len([e for e in entries if e.get("en") and e.get("ja") and e.get("status") == "notapproved"])
    return {"ok": True, "written": written, "backed_up": backed,
            "routed_to_main": routed_to_main, "skipped": skipped,
            "approved": approved, "notapproved": notapproved,
            "confirmed": approved}


def glossary_run(source=None, source_dir="", html=None, xliff=None, xliff_dir="",
                 confirmed_only=False, tmx="", product_tmx="", cache_dir="", out="", capture=False):
    """Create the UI Glossary (ui_glossary.py).<out>.csv / <out>Output .json."""
    script = os.path.join(HERE, "ui_glossary.py")
    source = [s for s in (source or []) if s]
    html = [h for h in (html or []) if h]
    xliff = [x for x in (xliff or []) if x]
    if not (source or source_dir or html or xliff or xliff_dir):
        return {"ok": False, "error": "Source/HTML/Specify at least one XLIFF"}
    if not out:
        return {"ok": False, "error": "Specify the output prefix"}
    cmd = [sys.executable, script, "--out", out]
    if cache_dir:
        cmd += ["--cache-dir", cache_dir]
    if source:
        cmd += ["--source"] + source
    if source_dir:
        cmd += ["--source-dir", source_dir]
    if html:
        cmd += ["--html"] + html
    if xliff:
        cmd += ["--xliff"] + xliff
    if xliff_dir:
        cmd += ["--xliff-dir", xliff_dir]
    if confirmed_only:
        cmd += ["--confirmed-only"]
    if tmx and os.path.exists(tmx):
        cmd += ["--tmx", tmx]
    if product_tmx and os.path.exists(product_tmx):
        cmd += ["--product-tmx", product_tmx]
    rc, out_text = _run_script(cmd, capture)
    if rc != 0:
        return {"ok": False, "error": "Glossary creation failed (exit %d)" % rc, "rc": rc, "log": out_text}
    return {"ok": True, "out": out, "csv": out + ".csv", "json": out + ".json", "log": out_text}


def reinsert_json(xliff_path, uidmap_path, out_path, json_path="", confirmed_only=False):
    """Apply the translations from the TEP-exported XLIFF to the original JSON via uidmap, and output the translated JSON.
    XLIFF trans-unit id(=Segment index+1) → uid → json_io.apply。"""
    import json_io, xml.etree.ElementTree as ET
    if not (uidmap_path and os.path.exists(uidmap_path)):
        return {"ok": False, "error": "uidmap not found: %s" % uidmap_path}
    m = json.load(open(uidmap_path, encoding="utf-8-sig"))
    uids = m.get("uids", [])
    jpath = json_path or m.get("json", "")
    if not (jpath and os.path.exists(jpath)):
        return {"ok": False, "error": "Original JSON not found: %s" % jpath}
    if not (xliff_path and os.path.exists(xliff_path)):
        return {"ok": False, "error": "XLIFF not found: %s" % xliff_path}
    strip = lambda t: t.split("}")[-1]
    root = ET.parse(xliff_path).getroot()
    trans = {}; applied = 0
    for tu in root.iter():
        if strip(tu.tag) != "trans-unit":
            continue
        tid = tu.attrib.get("id", "")
        tgt = None; state = ""; note = ""
        for ch in tu:
            ct = strip(ch.tag)
            if ct == "target":
                tgt = "".join(ch.itertext()); state = ch.attrib.get("state", "")
            elif ct == "note":
                note = "".join(ch.itertext())
        if tgt is None:
            continue
        if confirmed_only and not (state == "final" or "confirmed" in note.lower()):
            continue
        try:
            idx = int(tid) - 1
        except ValueError:
            continue
        if 0 <= idx < len(uids) and tgt.strip():
            trans[uids[idx]] = tgt; applied += 1
    if not trans:
        return {"ok": False, "error": "No translations from the XLIFF can be applied (no confirmed rows?)"}
    res = json_io.apply(jpath, out_path, trans)
    return {"ok": True, "out": out_path, "applied": applied, "filled": res.get("filled")}


def read_cfg():
    """Read _paths.cfg (KEY=VALUE, # comments) next to this script into a dict."""
    cfg = os.path.join(HERE, "_paths.cfg"); d = {}
    if os.path.exists(cfg):
        try:
            for line in open(cfg, encoding="utf-8-sig"):
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1); d[k.strip()] = v.strip()
        except Exception:
            pass
    return d


def build_rows(projects, served=False):
    """Row dicts for the dashboard table and the /api/projects endpoint (same shape).
    served=When True, the artifact’s “Open” URI is same-origin /article?id=set to …
    (to serve the editor from the server = to enable live syncing of the term pane)."""
    cache = read_cfg().get("CACHE", "")
    pyexe = os.path.join(HERE, "projects.py")
    def _q(s):
        return ('"%s"' % s) if (s and " " in s) else s
    def run_cmd(pid):
        parts = ["python", _q(pyexe), "run", "--id", pid]
        if cache:
            parts += ["--cache-dir", _q(cache)]
        return " ".join(parts)
    rows = []
    for i, p in enumerate(ordered(projects), 1):
        is_def = p.get("type") == "project"
        runnable = bool(p.get("main_tm") and p.get("sources"))   # Whether a definition or an article, run if there is a recipe/Can output
        if is_def:
            src = "Source: %d / Main TM: %s / Product: %s / Sub TM: %d" % (
                len(p.get("sources", [])),
                (os.path.basename(p.get("main_tm", "")) or "Not set"),
                ("Yes" if p.get("product_tm") else "No"),
                len(p.get("sub_tms", [])))
        else:
            src = p.get("source", "")
        # “Resume” decision: Generated working file(artifacts)can resume if it exists (just open, no re-analysis)
        produced = [{"title": a.get("title", ""), "html": a.get("html", "")}
                    for a in (p.get("artifacts") or [])
                    if a.get("html") and os.path.isfile(a.get("html", ""))]
        rows.append({
            "n": i, "title": (p.get("title") or p.get("name") or ""), "status": p.get("status", ""),
            "project": p.get("project", ""),
            "segs": p.get("segs"), "mt": p.get("mt"), "memo": p.get("memo", ""),
            "due": p.get("due", ""), "updated": p.get("updated", ""),
            "source": src,
            "main_tm": p.get("main_tm", ""), "product_tm": p.get("product_tm", ""),
            "sub_tms": list(p.get("sub_tms") or []),
            "auto_inject_mt": p.get("auto_inject_mt", True),
            "uri": (("/article?id=" + row_id(p)) if (served and p.get("html"))
                    else (file_uri(p.get("html", "")) if p.get("html") else "")),
            "id": row_id(p),
            "pid": (p.get("id", "") if runnable else ""),
            "cmd": (run_cmd(p.get("id", "")) if runnable else ""),
            "produced": produced,
            "ran": bool(produced),
        })
    return rows


projects = load(a.store)

def dashboard_html(projects, served=False, token="", uistate=None):
    cols = [("n", "#", 48), ("title", "Title", 260), ("status", "Status", 100),
            ("segmt", "seg / MT", 90), ("due", "Due date", 108), ("memo", "Note", 220),
            ("updated", "Update", 128)]
    data = json.dumps(build_rows(projects, served=served), ensure_ascii=False)
    colmeta = json.dumps([{"id": c[0], "label": c[1], "w": c[2]} for c in cols], ensure_ascii=False)
    ktcfg = json.dumps({"served": bool(served), "token": token or ""}, ensure_ascii=False)
    tpl = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Domo Translation Manager project list (__VER__)</title>
<style>
:root{--bg:#F5F6F8;--card:#fff;--ink:#1B1F27;--muted:#5C6470;--line:#E4E7EC;--accent:#146C82;
--work:#B77C1F;--work-bg:#F6ECD8;--rev:#146C82;--rev-bg:#E4F0F3;--done:#2E9E6B;--done-bg:#E4F3EC;}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#101319;--card:#191D25;--ink:#E9EBEF;--muted:#9BA3AF;--line:#2A303A;--accent:#48AEC6;--work:#D6A24A;--work-bg:#33280f80;--rev:#48AEC6;--rev-bg:#17303880;--done:#4CB985;--done-bg:#15302480;}}
:root[data-theme=dark]{--bg:#101319;--card:#191D25;--ink:#E9EBEF;--muted:#9BA3AF;--line:#2A303A;--accent:#48AEC6;--work:#D6A24A;--work-bg:#33280f80;--rev:#48AEC6;--rev-bg:#17303880;--done:#4CB985;--done-bg:#15302480;}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:"Segoe UI","Noto Sans JP",system-ui,sans-serif;line-height:1.5}
.wrap{max-width:none;margin:0;padding:8px clamp(8px,1.2vw,16px) 36px}
body.served .wrap{padding-top:4px}
h1{font-size:22px;margin:.2em 0}.sub{color:var(--muted);font-size:13px;margin-bottom:16px}
.ctl{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:14px 0}
.ctl input[type=search]{flex:1;min-width:180px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}
.chip{border:1px solid var(--line);background:var(--card);color:var(--muted);border-radius:999px;padding:6px 11px;font-size:13px;cursor:pointer}
.chip[aria-pressed=true]{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.toggle{font-size:13px;color:var(--muted);display:inline-flex;gap:6px;align-items:center;cursor:pointer}
.colmenu{position:relative}
#colbtn{border:1px solid var(--line);background:var(--card);color:var(--muted);border-radius:8px;padding:6px 11px;font-size:13px;cursor:pointer}
#colpanel{position:absolute;z-index:20;top:116%;right:0;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;box-shadow:0 8px 24px rgba(0,0,0,.18);min-width:150px}
#colpanel label{display:block;font-size:13px;color:var(--ink);padding:4px 0;white-space:nowrap;cursor:pointer}
.toolspanel{position:absolute;z-index:20;top:116%;right:0;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px;box-shadow:0 8px 24px rgba(0,0,0,.18);min-width:200px}
.toolspanel button{display:block;width:100%;text-align:left;border:none;background:transparent;color:var(--ink);padding:8px 10px;border-radius:6px;font-size:13px;cursor:pointer;white-space:nowrap}
.toolspanel button:hover{background:color-mix(in srgb,var(--card),var(--ink) 8%)}
.fld select,.fld textarea{padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);width:100%}
.fld textarea{min-height:68px;font-family:inherit}
.edit{display:inline-block;margin-left:5px;background:transparent;color:var(--muted);border:1px solid var(--line);padding:5px 10px;border-radius:8px;font-size:13px;font-weight:600;white-space:nowrap;cursor:pointer}
.edit:hover{border-color:var(--accent);color:var(--accent)}
.pre{white-space:pre-wrap;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px;font-size:12px;max-height:38vh;overflow:auto;font-family:Consolas,"Courier New",monospace;color:var(--ink)}
.toggle2{display:inline-flex;gap:7px;align-items:center;font-size:13px;color:var(--ink);cursor:pointer}
.btn{border:1px solid var(--line);background:var(--card);color:var(--muted);border-radius:8px;padding:6px 11px;font-size:13px;cursor:pointer}
.btn:hover{color:var(--ink);border-color:var(--accent)}
.btn[aria-pressed=true]{background:var(--accent);color:#fff;border-color:var(--accent)}
.btn.new{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:600}
.note{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:8px;padding:10px 12px;color:var(--ink);font-size:13px;margin:0 0 12px}
#ptable.locked th{cursor:default}
#ptable.locked th .rz{display:none}
.themebtn{margin-left:auto;border:1px solid var(--line);background:var(--card);color:var(--muted);border-radius:8px;padding:6px 10px;cursor:pointer}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}
table{table-layout:fixed;width:100%;border-collapse:collapse}
th,td{padding:10px 12px;border-bottom:1px solid var(--line);border-right:1px solid var(--line);text-align:left;font-size:14px;vertical-align:top;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
th:last-child,td:last-child{border-right:none}
tbody tr:hover td{background:color-mix(in srgb,var(--card),var(--ink) 4%)}
th{position:relative;background:color-mix(in srgb,var(--card),var(--ink) 5%);font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;user-select:none}
tr:last-child td{border-bottom:none}
td.ti,td.memo{white-space:normal;word-break:break-word}
th{cursor:grab}
th.dragover{outline:2px dashed var(--accent);outline-offset:-2px}
th.act,td.act{position:sticky;right:0;overflow:visible;text-align:center;background:var(--card);box-shadow:-8px 0 8px -8px rgba(0,0,0,.25);cursor:default}
th.act{background:color-mix(in srgb,var(--card),var(--ink) 5%)}
th .rz{position:absolute;top:0;right:-3px;width:8px;height:100%;cursor:col-resize;z-index:5}
th .rz:hover{background:var(--accent);opacity:.35}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:2px 9px;border-radius:999px;border:1px solid}
.b-work{color:var(--work);background:var(--work-bg);border-color:var(--work)}
.b-rev{color:var(--rev);background:var(--rev-bg);border-color:var(--rev)}
.b-done{color:var(--done);background:var(--done-bg);border-color:var(--done)}
.b-todo{color:var(--muted);background:transparent;border-color:var(--line)}
.n{color:var(--muted);font-variant-numeric:tabular-nums}
.open{display:inline-block;background:var(--accent);color:#fff;text-decoration:none;padding:6px 12px;border-radius:8px;font-size:13px;font-weight:600;white-space:nowrap}
.run{display:inline-block;background:transparent;color:var(--accent);border:1px solid var(--accent);padding:5px 11px;border-radius:8px;font-size:13px;font-weight:600;white-space:nowrap;cursor:pointer}
.run:hover{background:var(--accent);color:#fff}
.run:disabled,.exp:disabled,.resume:disabled{opacity:.55;cursor:default}
.resume{display:inline-block;background:var(--accent);color:#fff;border:1px solid var(--accent);padding:5px 11px;border-radius:8px;font-size:13px;font-weight:600;white-space:nowrap;cursor:pointer}
.resume:hover{filter:brightness(1.08)}
.run.reana{margin-left:5px;padding:5px 9px;font-size:12px;opacity:.85}
.exp{display:inline-block;margin-left:5px;background:transparent;color:var(--done);border:1px solid var(--done);padding:5px 10px;border-radius:8px;font-size:13px;font-weight:600;white-space:nowrap;cursor:pointer}
.exp:hover{background:var(--done);color:#fff}
.det{display:inline-block;margin-left:5px;background:transparent;color:var(--muted);border:1px solid var(--line);padding:5px 10px;border-radius:8px;font-size:13px;font-weight:600;white-space:nowrap;cursor:pointer}
.det:hover{border-color:var(--accent);color:var(--accent)}
.det[aria-pressed=true]{background:var(--accent);color:#fff;border-color:var(--accent)}
tr.detrow td{background:var(--bg);padding:0;border-right:none}
.detpanel{white-space:normal;padding:14px 16px;font-size:13px;color:var(--ink)}
.detpanel h3{font-size:14px;margin:0 0 8px}
.detpanel .sumline{color:var(--muted);margin:0 0 12px;line-height:1.7}
.detpanel .sumline b{color:var(--ink);font-weight:600}
.detpanel .dpath{font-family:Consolas,"Courier New",monospace;font-size:12px;color:var(--muted);word-break:break-all}
.detpanel .flist{border:1px solid var(--line);border-radius:8px;background:var(--card);overflow:hidden}
.detpanel .frow{display:flex;align-items:center;gap:10px;padding:8px 12px;border-bottom:1px solid var(--line)}
.detpanel .frow:last-child{border-bottom:none}
.detpanel .frow .fn{flex:1;min-width:0;word-break:break-all}
.detpanel .frow .fm{color:var(--muted);font-size:12px;white-space:nowrap}
.detpanel .frow .tep{color:var(--accent);font-weight:600;cursor:pointer;text-decoration:none}
.detpanel .frow .reveal{color:var(--muted);cursor:pointer;text-decoration:none;font-size:12px;white-space:nowrap}
.detpanel .frow .tep:hover,.detpanel .frow .reveal:hover{text-decoration:underline;color:var(--accent)}
.detpanel .ebar{display:flex;gap:8px;align-items:center;margin:0 0 10px;flex-wrap:wrap}
.detpanel .ebar button{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;padding:5px 11px;font-size:13px;cursor:pointer}
.detpanel .ebar button:hover{border-color:var(--accent);color:var(--accent)}
.detpanel .empty{color:var(--muted);padding:10px 0}
#toast{position:fixed;left:50%;bottom:28px;transform:translateX(-50%) translateY(12px);background:var(--ink);color:var(--bg);padding:10px 16px;border-radius:10px;font-size:13px;max-width:min(92vw,640px);box-shadow:0 8px 24px rgba(0,0,0,.3);opacity:0;pointer-events:none;transition:opacity .18s,transform .18s;z-index:50}
#toast.show{opacity:1;transform:translateX(-50%) translateY(0)}
.srvbadge{display:none;font-size:12px;font-weight:600;color:#fff;background:var(--done);border-radius:999px;padding:3px 10px;margin-left:10px;vertical-align:middle}
body.served .srvbadge{display:inline-block}
.verbadge{font-size:12px;font-weight:600;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:2px 9px;margin-left:8px;vertical-align:middle}
.ibtn{float:right;width:28px;height:28px;border-radius:50%;border:1px solid var(--line);background:var(--card);color:var(--muted);font:italic 700 15px Georgia,"Times New Roman",serif;cursor:pointer;line-height:1;padding:0}
.ibtn:hover{border-color:var(--accent);color:var(--accent)}
.modal .bd p.infopara{margin:0;font-size:13.5px;line-height:1.7;color:var(--ink)}
.ovl{position:fixed;inset:0;background:rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center;z-index:60;padding:16px}
.modal{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:12px;max-width:720px;width:100%;max-height:88vh;display:flex;flex-direction:column;box-shadow:0 20px 60px rgba(0,0,0,.4)}
.modal h2{font-size:17px;margin:0;padding:16px 18px;border-bottom:1px solid var(--line)}
.modal .bd{padding:16px 18px;display:flex;flex-direction:column;gap:14px;overflow:auto}
.modal .ft{padding:14px 18px;border-top:1px solid var(--line);display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap}
.fld{display:flex;flex-direction:column;gap:6px}
.fld>label{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.fld input[type=text]{padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);width:100%}
.srcitem{display:flex;gap:8px;align-items:center;font-size:13px;padding:4px 0}
.srcitem .p{flex:1;word-break:break-all}
.srcitem .k{color:var(--muted);font-size:11px;border:1px solid var(--line);border-radius:5px;padding:1px 6px}
.pathval{flex:1;word-break:break-all;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:7px 9px;min-height:34px;font-size:13px;color:var(--ink)}
.pathval.empty{color:var(--muted)}
.row{display:flex;gap:8px;align-items:center}
.mini{border:1px solid var(--line);background:var(--card);color:var(--accent);border-radius:7px;padding:5px 10px;font-size:12px;cursor:pointer;white-space:nowrap}
.mini:hover{background:var(--accent);color:#fff}
.mini.danger{color:#c0392b;border-color:#c0392b}.mini.danger:hover{background:#c0392b;color:#fff}
.roots{display:flex;gap:6px;flex-wrap:wrap}
.crumbs{font-size:12px;color:var(--muted);word-break:break-all;margin:2px 0 6px}
.brow{display:flex;flex-direction:column;gap:2px;max-height:46vh;overflow:auto;border:1px solid var(--line);border-radius:8px;padding:6px;background:var(--bg)}
.brow .it{padding:6px 8px;border-radius:6px;cursor:pointer;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.brow .it:hover{background:color-mix(in srgb,var(--bg),var(--ink) 8%)}
.brow .it.dir{color:var(--accent);font-weight:600}
.primary{background:var(--accent);color:#fff;border:1px solid var(--accent);border-radius:8px;padding:8px 16px;font-size:14px;font-weight:600;cursor:pointer}
.primary:disabled{opacity:.55;cursor:default}
.ghost{background:var(--card);color:var(--muted);border:1px solid var(--line);border-radius:8px;padding:8px 16px;font-size:14px;cursor:pointer}
.hint{font-size:12px;color:var(--muted)}
.memo{color:var(--muted);font-size:13px}.due{white-space:nowrap}.meta{color:var(--muted);font-size:12px}
.empty{padding:40px;text-align:center;color:var(--muted)}
.tabs{display:flex;gap:6px;margin:12px 0 0;border-bottom:1px solid var(--line)}
.tab{background:transparent;border:1px solid transparent;border-bottom:none;color:var(--muted);border-radius:8px 8px 0 0;padding:8px 16px;font-size:14px;font-weight:600;cursor:pointer}
.tab[aria-pressed=true]{background:var(--card);border-color:var(--line);color:var(--ink)}
body:not(.served) .tabs{display:none}
.termcount{color:var(--muted);font-size:12.5px;margin-left:auto}
.termtext{white-space:normal;word-break:break-word}
footer{color:var(--muted);font-size:12px;margin-top:18px}
</style><style id="colhide"></style></head><body>
<script>window.__KT=__KTCFG__;window.__UISTATE=__UISTATE__;</script>
__UISTATE_SHIM__
<div class="wrap">
<style>
.ptabs{display:flex;flex-wrap:wrap;gap:2px;margin:2px 0 6px;border-bottom:2px solid var(--hairline);align-items:flex-end}
.ptab{appearance:none;border:1px solid var(--hairline);border-bottom:none;background:var(--surface);color:inherit;padding:5px 8px;border-radius:9px 9px 0 0;font-weight:700;font-size:13px;cursor:pointer;margin-bottom:-2px;max-width:280px;display:flex;align-items:center;gap:6px;text-align:left}
.ptab[aria-pressed="true"]{background:var(--accent,#2563eb);color:#fff;border-color:transparent}
.ptab .lbl{flex:1 1 auto;min-width:0;line-height:1.25;max-height:2.9em;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;word-break:break-word}
.ptab .x{flex:0 0 auto;margin-left:2px;opacity:.7;font-weight:700;font-size:15px;line-height:1;cursor:pointer;border-radius:4px;padding:0 3px}
.ptab .x:hover{opacity:1;background:rgba(127,127,127,.25)}
.ptab .pop{flex:0 0 auto;margin-left:2px;opacity:.6;font-size:12px;line-height:1;cursor:pointer;border-radius:4px;padding:0 3px}
.ptab .pop:hover{opacity:1;background:rgba(127,127,127,.25)}
.tepbar{display:flex;align-items:center;gap:10px;margin:2px 0 8px}
.tepbar .tephint{color:var(--muted);font-size:13px}
.tepframe{display:block;width:100%;height:calc(100vh - 84px);min-height:460px;border:1px solid var(--hairline);border-radius:8px;background:var(--surface)}
</style>
<div class="ptabs" id="ptabs"></div>
<div id="ptab-proj">
<h1>Domo Translation Manager project list <span class="verbadge">__VER__</span><span class="srvbadge">Server mode (create and run enabled)</span><button class="ibtn" id="infobtn" type="button" title="About this tool (usage, save location)" aria-label="Info">i</button></h1>
<div class="tabs" id="tabs" hidden>
  <button class="tab" id="tab-projects" data-view="projects" aria-pressed="true" type="button" title="Project list. Definition row = run/Output/Edit/Details">Project</button>
  <button class="tab" id="tab-terms" data-view="terms" aria-pressed="false" type="button" title="Manage the glossary (shared _terms.tsv across all projects)">Term management</button>
  <button class="tab" id="tab-tm" data-view="tm" aria-pressed="false" type="button" title="List of TM (translation memory) entries/Search/Edit/Delete">TM</button>
  <button class="tab" id="tab-history" data-view="history" aria-pressed="false" type="button" title="Operation history (date, work description). Notes can be added, edited, deleted">History</button>
</div>
<div id="view-projects">
<div class="ctl">
  <button class="btn new" id="newbtn" type="button" title="Create a new project (name, source, Main/Product/Specify a Sub TM. You can also create and run)">+ Create new</button>
  <input id="q" type="search" placeholder="Search title, note, source…" title="Filter by title, note, source (partial match)">
  <button class="chip" data-st="all" aria-pressed="true" title="Show all statuses">All</button>
  <button class="chip" data-st="Created" aria-pressed="false" title="Status=Show only Created">Created</button>
  <button class="chip" data-st="In progress" aria-pressed="false" title="Status=Show only In progress">In progress</button>
  <button class="chip" data-st="In review" aria-pressed="false" title="Status=Show only In review">In review</button>
  <button class="chip" data-st="Done" aria-pressed="false" title="Status=Show only Done">Done</button>
  <label class="toggle" title="Hide completed projects from the list"><input type="checkbox" id="hideDone"> Hide Done</label>
  <span class="colmenu" id="toolswrap" hidden><button class="btn" id="toolsbtn" type="button" title="Apply MT, build index cache, TM write-back, UI Glossary, file comparison, JA version check">Tools ▾</button><div id="toolspanel" class="toolspanel" hidden></div></span>
  <span class="colmenu"><button class="btn" id="colbtn" type="button" title="Select which columns to show (saved in the browser)">Columns ▾</button><div id="colpanel" hidden></div></span>
  <button class="btn" id="resetbtn" type="button" title="Reset column width, visibility, and order to defaults">Reset to defaults</button>
  <button class="btn" id="lockbtn" type="button" aria-pressed="false" title="Reorder columns/Lock width changes">Pin</button>
  <button class="themebtn" id="theme" title="Light/Toggle the dark theme">◐ Theme</button>
</div>
<div id="newnote" class="note" hidden>Creating and running a new project is via the launcher <b>TM-Match-Explorer.bat</b> is done via: the menu <b>[C]</b> Create and run a project (single article or folder / Main + Product + Sub TM), or <b>[P]</b> screen’s <b>N=Create new</b>/<b>G=Run the saved definition</b>. After creating or running, reload this page (F5) to reflect it in the list.<button class="btn" id="newclose" type="button" style="margin-left:8px">Close</button></div>
<div class="tablewrap"><table id="ptable"><colgroup id="cg"></colgroup>
<thead><tr id="thr"></tr></thead><tbody id="rows"></tbody></table></div>
<div class="empty" id="empty" hidden>No matching projects.</div>
</div><!-- /view-projects -->
<div id="view-terms" hidden>
  <div class="ctl">
    <button class="btn new" id="termadd" type="button" title="Add a new term (source EN, target JA, example, note)">+ Add term</button>
    <input id="tq" type="search" placeholder="Search terms (source, target, note, document)…" title="Glossary as source/Target/Note/Filter by document">
    <button class="btn" id="termextract" type="button" title="Source/TEP/Extract and register UI terms from the XLIFF">Extract terms…</button>
    <span class="colmenu"><button class="btn" id="termexportbtn" type="button" title="the glossary as TSV/CSV/Export as XLSX">Export ▾</button><div id="termexportpanel" class="toolspanel" hidden></div></span>
    <span class="termcount" id="termcount" title="Number of registered terms"></span>
  </div>
  <div class="tablewrap"><table id="ttable"><colgroup>
    <col style="width:200px"><col style="width:200px"><col style="width:260px"><col style="width:160px"><col style="width:150px"><col style="width:120px"><col style="width:128px"><col style="width:120px"></colgroup>
  <thead><tr><th>Source</th><th>Target</th><th>Example</th><th>Note</th><th>Document</th><th>Project</th><th>Update</th><th class="act">Actions</th></tr></thead>
  <tbody id="trows"></tbody></table></div>
  <div class="empty" id="tempty" hidden>No terms. Register one with “+ Add term” or “Extract terms…”.</div>
</div><!-- /view-terms -->
<div id="view-tm" hidden>
  <div class="ctl">
    <select id="tmsel" title="Select the TM to edit (XTM is bulk update only)"></select>
    <input id="tmq" type="search" placeholder="Search the TM (EN, JA partial match)…" title="EN/Filter JA by partial match">
    <button class="btn new" id="tmaddbtn" type="button" title="an entry in the selected TM (EN/Add (JA)">+ Add entry</button>
    <span class="termcount" id="tmcount" title="Number of entries shown"></span>
    <span class="termcount" id="tminfo" style="opacity:.75" title="Whether the selected TM is editable"></span>
  </div>
  <div class="ctl" id="bkctl">
    <label class="toggle" title="Enable TM backup (confirm creation at startup according to the frequency)"><input type="checkbox" id="bkon"> Create a TM backup</label>
    <select id="bkfreq" title="How often to prompt for backup (not created automatically, confirmed at startup)">
      <option value="once">Once only</option><option value="daily">Daily</option>
      <option value="weekly">Weekly</option><option value="monthly">Monthly</option>
      <option value="never">Do not</option>
    </select>
    <button class="btn" id="bknow" type="button" title="Back up the current target TMs (TMs that Domo Translation Manager writes to) to the specified folder now">Back up now</button>
    <span class="termcount" id="bklast" style="opacity:.75" title="Last backup date/time, target TM"></span>
  </div>
  <div class="ctl" id="cloudctl">
    <span class="termcount" style="opacity:.85">Cloud TM folder:</span>
    <span class="termcount" id="clouddir" style="opacity:.75" title="OneDrive folder for sharing">(Not set)</span>
    <button class="btn" id="cloudset" type="button" title="Specify the shared TM folder on OneDrive">Change</button>
    <button class="btn" id="cloudbtn" type="button" title="TM to cloud(Specified OneDrive folder)save to / load from (per file or folder)">Cloud operations ▾</button>
  </div>
  <div class="tablewrap"><table id="tmtable"><colgroup>
    <col style="width:44%"><col style="width:44%"><col style="width:132px"><col style="width:120px"></colgroup>
  <thead><tr><th>EN (source)</th><th>JA (translation)</th><th>Update</th><th class="act">Actions</th></tr></thead>
  <tbody id="tmrows"></tbody></table></div>
  <div class="empty" id="tmempty" hidden>No entries (or nothing matches the search). Select an editable TM (writable, non-XTM).</div>
</div><!-- /view-tm -->
<div id="view-history" hidden>
  <div class="ctl">
    <input id="hq" type="search" placeholder="Search history (work description, note, project)…" title="Filter by work description, note, project name">
    <span class="termcount" id="hcount" title="History count"></span>
    <button class="btn" id="hrefresh" type="button" title="Reload history">Update</button>
  </div>
  <div class="tablewrap"><table id="htable"><colgroup>
    <col style="width:150px"><col style="width:120px"><col style="width:34%"><col style="width:34%"><col style="width:110px"></colgroup>
  <thead><tr><th>Date</th><th>Type</th><th>Work description</th><th>Note</th><th class="act">Actions</th></tr></thead>
  <tbody id="hrows"></tbody></table></div>
  <div class="empty" id="hempty" hidden>No history yet. Actions such as create, run, and export are recorded automatically.</div>
</div><!-- /view-history -->
</div><!-- /ptab-proj -->
<div id="tepviews"></div>
</div>
<script>
let P = __DATA__;
const COLS = __COLS__;
const KT = (window.__KT||{served:false,token:""});
const BADGE={"Created":"b-todo","Unanalyzed":"b-todo","In progress":"b-work","In review":"b-rev","Done":"b-done"};
const esc=s=>String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
const LSW="dtm-proj-w",LSH="dtm-proj-hidden",LST="dtm-proj-theme";
let widths={},hidden=[];
try{widths=JSON.parse(localStorage.getItem(LSW)||"{}")||{}}catch(e){}
try{hidden=JSON.parse(localStorage.getItem(LSH)||"[]")||[]}catch(e){}
try{const t=localStorage.getItem(LST);if(t)document.documentElement.setAttribute("data-theme",t);}catch(e){}
const state={q:"",st:"all",hideDone:false};
const cg=document.getElementById("cg"),thr=document.getElementById("thr"),styleHide=document.getElementById("colhide");
const LSO="dtm-proj-order",LSLK="dtm-proj-lock";
const DEFAULTS=COLS.map(c=>({...c}));
let locked=false;try{locked=localStorage.getItem(LSLK)==="1"}catch(e){}
try{const ord=JSON.parse(localStorage.getItem(LSO)||"[]");if(ord&&ord.length){COLS.sort((a,b)=>{let i=ord.indexOf(a.id),j=ord.indexOf(b.id);if(i<0)i=99;if(j<0)j=99;return i-j;});}}catch(e){}
function colEls(){return cg.querySelectorAll("col");}
let drag=null,dnd=null;

// build colgroup + header (resize handle + drag-to-reorder) + fixed action column
function buildHead(){
  cg.innerHTML="";thr.innerHTML="";
  COLS.forEach((c,i)=>{
    const col=document.createElement("col");col.style.width=((widths[c.id]||c.w))+"px";cg.appendChild(col);
    const th=document.createElement("th");th.textContent=c.label;th.draggable=!locked;th.title=locked?"Pinned (unpin with the pin button)":"Drag to reorder / resize width at the right edge";
    const rz=document.createElement("span");rz.className="rz";rz.draggable=false;th.appendChild(rz);
    rz.addEventListener("mousedown",e=>{e.stopPropagation();th.draggable=false;startDrag(e,i);});
    th.addEventListener("dragstart",()=>{dnd=i;});
    th.addEventListener("dragover",e=>{e.preventDefault();th.classList.add("dragover");});
    th.addEventListener("dragleave",()=>th.classList.remove("dragover"));
    th.addEventListener("drop",e=>{e.preventDefault();th.classList.remove("dragover");if(dnd!=null&&dnd!==i){reorder(dnd,i);}dnd=null;});
    th.addEventListener("dragend",()=>{dnd=null;thr.querySelectorAll("th").forEach(x=>x.classList.remove("dragover"));});
    thr.appendChild(th);
  });
  const acol=document.createElement("col");acol.style.width=(KT.served?"240px":"88px");cg.appendChild(acol);
  const ath=document.createElement("th");ath.className="act";ath.textContent="Actions";ath.draggable=false;thr.appendChild(ath);
  document.getElementById("ptable").classList.toggle("locked",locked);
}
function reorder(from,to){const m=COLS.splice(from,1)[0];COLS.splice(to,0,m);try{localStorage.setItem(LSO,JSON.stringify(COLS.map(c=>c.id)))}catch(e){}buildHead();buildMenu();applyHidden();render();}
function startDrag(e,i){e.preventDefault();drag={i,x:e.clientX,w:colEls()[i].getBoundingClientRect().width};document.body.style.cursor="col-resize";}
document.addEventListener("mousemove",e=>{if(!drag)return;const w=Math.max(36,Math.round(drag.w+(e.clientX-drag.x)));colEls()[drag.i].style.width=w+"px";});
document.addEventListener("mouseup",()=>{if(drag){const c=COLS[drag.i];widths[c.id]=parseInt(colEls()[drag.i].style.width,10);try{localStorage.setItem(LSW,JSON.stringify(widths))}catch(e){}drag=null;document.body.style.cursor="";}if(!locked){thr.querySelectorAll("th").forEach(t=>{if(!t.classList.contains("act"))t.draggable=true;});}});

// column show/hide
function applyHidden(){
  styleHide.textContent=hidden.map(id=>{const i=COLS.findIndex(c=>c.id===id);return i<0?"":("#ptable th:nth-child("+(i+1)+"),#ptable td:nth-child("+(i+1)+"){display:none}");}).join("\n");
  try{localStorage.setItem(LSH,JSON.stringify(hidden))}catch(e){}
}
const panel=document.getElementById("colpanel");
function buildMenu(){
  panel.innerHTML="";
  COLS.forEach(c=>{
    const lab=document.createElement("label");
    lab.innerHTML='<input type="checkbox" '+(hidden.includes(c.id)?"":"checked")+'> '+esc(c.label);
    panel.appendChild(lab);
    lab.querySelector("input").addEventListener("change",e=>{if(e.target.checked){hidden=hidden.filter(x=>x!==c.id);}else if(!hidden.includes(c.id)){hidden.push(c.id);}applyHidden();});
  });
}
document.getElementById("colbtn").addEventListener("click",()=>{panel.hidden=!panel.hidden;});
document.addEventListener("click",e=>{if(!e.target.closest(".colmenu"))panel.hidden=true;});

// rows (open is not a column but a separate button pinned to the right edge)
function cell(p,id){
  if(id==="n")return '<td class="n">'+p.n+'</td>';
  if(id==="title")return '<td class="ti">'+esc(p.title)+'<div class="meta">'+esc(p.source||"")+'</div></td>';
  if(id==="status")return '<td><span class="badge '+(BADGE[p.status]||"")+'">'+esc(p.status)+'</span></td>';
  if(id==="segmt")return '<td class="n">'+(p.segs==null?"–":p.segs)+' / '+(p.mt==null?"–":p.mt)+'</td>';
  if(id==="due")return '<td class="due">'+esc(p.due||"–")+'</td>';
  if(id==="memo")return '<td class="memo">'+esc(p.memo||"")+'</td>';
  if(id==="updated")return '<td class="meta">'+esc(p.updated||"")+'</td>';
  return "<td></td>";
}
function render(){
  const q=state.q.trim().toLowerCase();
  const list=P.filter(p=>{
    if(state.st!=="all"&&p.status!==state.st)return false;
    if(state.hideDone&&p.status==="Done")return false;
    if(q){const hay=(p.title+" "+(p.memo||"")+" "+(p.source||"")).toLowerCase();if(!hay.includes(q))return false;}
    return true;
  });
  document.getElementById("empty").hidden=list.length>0;
  document.getElementById("rows").innerHTML=list.map(p=>{
    let inner="";
    if(p.pid){
      if(KT.served){
        if(p.ran){
          inner='<button class="resume" type="button" data-pid="'+esc(p.pid)+'" title="Open an existing working file (TEP window). No re-analysis, so edits are preserved">Resume</button>';
          inner+='<button class="run reana" type="button" data-pid="'+esc(p.pid)+'" data-n="'+p.n+'" title="Redo analysis + Pre-translation (MT is auto-re-applied from the saved copy)">Re-analyze</button>';
        } else {
          inner='<button class="run" type="button" data-pid="'+esc(p.pid)+'" data-cmd="'+esc(p.cmd)+'" data-n="'+p.n+'" title="Click to run analysis + Pre-translation (results shown in the project-name tab)">Run</button>';
        }
        inner+='<button class="exp" type="button" data-pid="'+esc(p.pid)+'" title="Output (3 choices): (1) Final version (TEP result in source format) / (2) XLIFF / (3) TM+MT test version. Destination and file name are auto-generated and never overwrite existing files.">Output</button>';
      } else {
        inner='<button class="run" type="button" data-pid="'+esc(p.pid)+'" data-cmd="'+esc(p.cmd)+'" data-n="'+p.n+'" title="Click to copy the run command / or the launcher [P] with G → number '+p.n+'">Run</button>';
      }
    }
    else if(p.uri){inner='<a class="open" href="'+esc(p.uri)+'" data-title="'+esc(p.project||p.title||p.name||"")+'" target="_blank" rel="noopener">Open</a>';}
    if(KT.served&&p.id){inner+='<button class="edit" type="button" data-id="'+esc(p.id)+'" title="Status, note, due date, delete">Edit</button>';}
    if(KT.served&&p.pid){inner+='<button class="det" type="button" data-pid="'+esc(p.pid)+'" aria-pressed="false" title="Show the work summary and intermediate outputs (_Details folder)">Details</button>';}
    var main="<tr>"+COLS.map(c=>cell(p,c.id)).join("")+'<td class="act">'+inner+'</td></tr>';
    if(KT.served&&p.pid){main+='<tr class="detrow" id="detrow-'+esc(p.pid)+'" hidden><td colspan="'+(COLS.length+1)+'"><div class="detpanel" id="detpanel-'+esc(p.pid)+'"></div></td></tr>';}
    return main;
  }).join("");
}
// clipboard copy (file:// navigator.clipboard may be absent here, so fall back to execCommand)
function fallbackCopy(t){try{const ta=document.createElement("textarea");ta.value=t;ta.style.position="fixed";ta.style.opacity="0";document.body.appendChild(ta);ta.focus();ta.select();const ok=document.execCommand("copy");document.body.removeChild(ta);return ok;}catch(e){return false;}}
function copyText(t){return (navigator.clipboard&&navigator.clipboard.writeText)?navigator.clipboard.writeText(t).then(()=>true,()=>fallbackCopy(t)):Promise.resolve(fallbackCopy(t));}
let toastT=null;
function toast(msg){let el=document.getElementById("toast");if(!el){el=document.createElement("div");el.id="toast";document.body.appendChild(el);}el.textContent=msg;el.classList.add("show");clearTimeout(toastT);toastT=setTimeout(()=>el.classList.remove("show"),3000);}
document.getElementById("rows").addEventListener("click",e=>{
  const tep=e.target.closest("a.tep[data-path]");
  if(tep&&KT.served){e.preventDefault();openTEPbyPath(tep.getAttribute("data-path"),tep.textContent.replace(/（.*/,"").trim());return;}
  const rv=e.target.closest("[data-reveal]");
  if(rv&&KT.served){e.preventDefault();api("/api/open",{method:"POST",body:JSON.stringify({path:rv.getAttribute("data-reveal")})}).then(r=>toast(r&&r.ok?"Opened the save location":("Could not open:"+((r&&r.error)||""))));return;}
  const dopen=e.target.closest("button.detopen");
  if(dopen&&KT.served){api("/api/open",{method:"POST",body:JSON.stringify({path:dopen.getAttribute("data-path")})}).then(r=>toast(r&&r.ok?"Opened the folder":("Could not open:"+((r&&r.error)||""))));return;}
  const eb=e.target.closest("button.edit");
  if(eb&&KT.served){const id=eb.getAttribute("data-id");const row=P.find(x=>x.id===id);if(row)openEdit(row);return;}
  const db=e.target.closest("button.det");
  if(db&&KT.served){toggleDetails(db.getAttribute("data-pid"),db);return;}
  const xb=e.target.closest("button.exp");
  if(xb&&KT.served){openExportChoice(xb.getAttribute("data-pid"),xb);return;}
  const rz=e.target.closest("button.resume");
  if(rz&&KT.served){
    const pid=rz.getAttribute("data-pid");const row=P.find(x=>x.pid===pid);
    if(row&&row.produced&&row.produced.length){openProduced(row.title||row.project||row.name||"",row.produced);}
    else{toast("Working file not found. Generate it with Re-analyze.");}
    return;
  }
  const b=e.target.closest("button.run");if(!b)return;
  const pid=b.getAttribute("data-pid"),cmd=b.getAttribute("data-cmd"),n=b.getAttribute("data-n");
  if(KT.served&&pid){
    b.disabled=true;const old=b.textContent;b.textContent="Running…";
    api("/api/run",{method:"POST",body:JSON.stringify({id:pid})}).then(r=>{
      b.disabled=false;b.textContent=old;
      var _mt=(r&&r.mt_reinjected&&r.mt_reinjected.articles)?("/ re-apply MT "+r.mt_reinjected.articles+" Article,"+r.mt_reinjected.segments+" Segment"):"";
      toast(r&&r.ok?("Run complete (generated "+(r.registered||0)+" items"+_mt+"）"):("Run failed:"+((r&&r.error)||"Unknown error")));
      refresh().then(function(){if(r&&r.ok&&r.produced)openProduced(r.project,r.produced);});
    }).catch(err=>{b.disabled=false;b.textContent=old;toast("Communication error: "+err);});
    return;
  }
  copyText(cmd).then(ok=>toast(ok?("Copied the run command. Paste it in the terminal and run / or the launcher [P] → G → number "+n):("Could not copy. Please copy manually: "+cmd)));
});
document.getElementById("q").addEventListener("input",e=>{state.q=e.target.value;render();});
document.getElementById("hideDone").addEventListener("change",e=>{state.hideDone=e.target.checked;render();});
document.querySelectorAll(".chip").forEach(b=>b.addEventListener("click",()=>{
  state.st=b.dataset.st;document.querySelectorAll(".chip").forEach(x=>x.setAttribute("aria-pressed",x===b));render();
}));
document.getElementById("theme").addEventListener("click",()=>{
  const cur=document.documentElement.getAttribute("data-theme");
  const dark=cur?cur==="dark":matchMedia("(prefers-color-scheme:dark)").matches;
  const nv=dark?"light":"dark";document.documentElement.setAttribute("data-theme",nv);
  try{localStorage.setItem(LST,nv)}catch(e){}
});
document.getElementById("newbtn").addEventListener("click",()=>{if(KT.served){openCreate();return;}const n=document.getElementById("newnote");n.hidden=!n.hidden;});
document.getElementById("newclose").addEventListener("click",()=>{document.getElementById("newnote").hidden=true;});
document.getElementById("resetbtn").addEventListener("click",()=>{
  COLS.splice(0,COLS.length,...DEFAULTS.map(c=>({...c})));widths={};hidden=[];
  try{localStorage.removeItem(LSO);localStorage.removeItem(LSW);localStorage.removeItem(LSH);}catch(e){}
  buildHead();buildMenu();applyHidden();render();
});
function updateLockBtn(){const b=document.getElementById("lockbtn");b.setAttribute("aria-pressed",String(locked));b.textContent=locked?"Pinned":"Pin";}
document.getElementById("lockbtn").addEventListener("click",()=>{
  locked=!locked;try{localStorage.setItem(LSLK,locked?"1":"0")}catch(e){}
  updateLockBtn();buildHead();render();
});
updateLockBtn();
buildHead();buildMenu();applyHidden();render();

// ===== Server mode (projects.py serve): Create and run from the browser =====
function api(path,opts){opts=opts||{};opts.headers=Object.assign({"X-KT-Token":KT.token,"Content-Type":"application/json"},opts.headers||{});return fetch(path,opts).then(r=>r.json());}
function refresh(){return api("/api/projects").then(d=>{if(d&&d.rows){P=d.rows;render();}}).catch(()=>{});}
// Windows native file/Folder selection (server-side tkinter). false when unavailable.
function pick(kind,multiple){return api("/api/pick",{method:"POST",body:JSON.stringify({kind:kind,multiple:!!multiple})});}
function el(tag,cls,txt){const e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e;}
function closeOvl(){const o=document.getElementById("ovl");if(o)o.remove();}
function overlay(node){closeOvl();const o=el("div");o.id="ovl";o.className="ovl";o.appendChild(node);o.addEventListener("mousedown",e=>{if(e.target===o)closeOvl();});document.body.appendChild(o);return o;}
// kind: 'tmx' | 'source' | 'dir'
function openBrowser(kind,startDir,onPick){
  const m=el("div","modal");
  m.appendChild(el("h2",null,kind==="dir"?"Select a folder":(kind==="tmx"?"TM (.tmx) Select":"Source (.mdx / .md) Select")));
  const bd=el("div","bd");const roots=el("div","roots");const crumbs=el("div","crumbs");const listw=el("div","brow");
  bd.appendChild(roots);bd.appendChild(crumbs);bd.appendChild(listw);m.appendChild(bd);
  const ft=el("div","ft");let curDir=startDir||"";
  if(kind==="dir"){const pick=el("button","primary","Select this folder");pick.onclick=()=>{if(curDir){onPick(curDir);closeOvl();}};ft.appendChild(pick);}
  const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;ft.appendChild(cancel);m.appendChild(ft);
  function load(dir){
    api("/api/browse?kind="+encodeURIComponent(kind)+"&dir="+encodeURIComponent(dir||"")).then(d=>{
      if(d.error){toast("Reference error: "+d.error);return;}
      curDir=d.dir;crumbs.textContent=d.dir||"";
      roots.innerHTML="";(d.roots||[]).forEach(r=>{const b=el("button","mini",r.name);b.title=r.path;b.onclick=()=>load(r.path);roots.appendChild(b);});
      listw.innerHTML="";
      if(d.parent){const up=el("div","it dir","↑ Parent level");up.onclick=()=>load(d.parent);listw.appendChild(up);}
      (d.dirs||[]).forEach(x=>{const it=el("div","it dir","▸ "+x.name);it.onclick=()=>load(x.path);listw.appendChild(it);});
      if(kind!=="dir")(d.files||[]).forEach(x=>{const it=el("div","it","/ "+x.name);it.onclick=()=>{onPick(x.path);closeOvl();};listw.appendChild(it);});
      if(!(d.dirs||[]).length && (kind==="dir" || !(d.files||[]).length)){listw.appendChild(el("div","hint",kind==="dir"?"(no subfolder. Confirm with “Select this folder” above)":"(No matching file)"));}
    }).catch(err=>toast("Communication error: "+err));
  }
  overlay(m);load(startDir||"");
}
// ===== Share: TM selection (dropdown from the union of known TMs across all projects/select with checkboxes) =====
function knownTMs(){return api("/api/tm-list?count=0").then(function(d){return (d&&d.rows)||[];}).catch(function(){return [];});}
function _tmBase(p){return (p||"").split(/[\\/]/).pop();}
function _tmLabel(r){return (r.name||_tmBase(r.path))+((r&&r.exists===false)?"(Not found)":"");}
// Single TM (Main/Product): dropdown + picker + full path display. optional=true adds “(none)” at the top.
function tmPickField(label,hint,optional,get,set,opts){
  opts=opts||{}; opts.known=opts.known||[];
  var f=el("div","fld"); f.appendChild(el("label",null,label)); if(hint)f.appendChild(el("div","hint",hint));
  var sel=el("select"); sel.style.cssText="width:100%;padding:5px;margin:2px 0;";
  var pathv=el("div","pathval");
  function drawPath(){var v=get()||""; pathv.textContent=v||"(None selected)"; pathv.classList.toggle("empty",!v);}
  function rebuild(){
    sel.innerHTML=""; var cur=get()||"";
    if(optional){var o0=el("option",null,"(None)"); o0.value=""; sel.appendChild(o0);}
    var have=false;
    opts.known.forEach(function(r){var o=el("option",null,_tmLabel(r)); o.value=r.path; o.title=r.path; if(r.path===cur)have=true; sel.appendChild(o);});
    if(cur&&!have){var o2=el("option",null,_tmBase(cur)+"(Current value)"); o2.value=cur; o2.title=cur; sel.appendChild(o2);}
    sel.value=cur; drawPath();
  }
  sel.onchange=function(){set(sel.value); drawPath();};
  var row=el("div","row"); var choose=el("button","mini","Select by file"); var cloud=el("button","mini","From the cloud");
  var mk=opts.create?el("button","mini","+ Create new"):null; var clr=el("button","mini danger","Clear");
  row.appendChild(choose); row.appendChild(cloud); if(mk)row.appendChild(mk); row.appendChild(clr);
  var cbox=el("div"); cbox.style.marginTop="4px";
  function added(p){if(!p)return; if(!opts.known.some(function(r){return r.path===p;}))opts.known.push({path:p,name:_tmBase(p),exists:true}); set(p); rebuild();}
  choose.onclick=function(){pick("tmx",false).then(function(r){if(r&&r.available===false){openBrowser("tmx","",function(pp){added(pp);});return;}if((r&&r.paths||[]).length)added(r.paths[0]);}).catch(function(e){toast("Selection error: "+e);});};
  cloud.onclick=function(){cloudInline(cbox,function(pp){added(pp);});};
  if(mk)mk.onclick=function(){mk.disabled=true;api("/api/new-tmx",{method:"POST",body:JSON.stringify({})}).then(function(r){mk.disabled=false;if(!r||r.available===false){toast("Creating new is available only in server mode");return;}if(r.ok&&r.path){added(r.path);toast("Created an empty Main TM");}else if(!r.path){}else{toast("Creation failed:"+(r.error||"Unknown"));}}).catch(function(e){mk.disabled=false;toast("Communication error: "+e);});};
  clr.onclick=function(){set(""); rebuild();};
  f.appendChild(sel); f.appendChild(pathv); f.appendChild(row); f.appendChild(cbox);
  f.__ktRefresh=rebuild; rebuild(); return f;
}
// Sub TM (multiple): checkbox list of known TMs (+ current value) + picker to add. Full path shown on each row.
function tmSubField(label,hint,arr,opts){
  opts=opts||{}; opts.known=opts.known||[];
  var f=el("div","fld"); f.appendChild(el("label",null,label)); if(hint)f.appendChild(el("div","hint",hint));
  var listw=el("div"); f.appendChild(listw);
  var addSub=el("button","mini","+ Add by file"); var addSubC=el("button","mini","+ Add from cloud");
  f.appendChild(addSub); f.appendChild(addSubC); var cbox=el("div"); cbox.style.marginTop="4px"; f.appendChild(cbox);
  function draw(){
    listw.innerHTML="";
    var paths=opts.known.map(function(r){return r.path;}); arr.forEach(function(p){if(paths.indexOf(p)<0)paths.push(p);});
    if(!paths.length){listw.appendChild(el("div","hint","(No known TMs. Add with the button below)")); return;}
    paths.forEach(function(p){
      var r=opts.known.filter(function(x){return x.path===p;})[0];
      var lab=el("label"); lab.style.cssText="display:flex;align-items:center;gap:8px;margin:4px 0;font-size:13px;";
      var cb=el("input"); cb.type="checkbox"; cb.checked=(arr.indexOf(p)>=0);
      cb.onchange=function(){var i=arr.indexOf(p); if(cb.checked){if(i<0)arr.push(p);}else if(i>=0)arr.splice(i,1);};
      var nm=el("span",null,(r?(r.name||_tmBase(p)):_tmBase(p))+((r&&r.exists===false)?"(Not found)":"")); nm.style.fontWeight="600"; nm.title=p;
      var pp=el("span",null,p); pp.style.cssText="color:#8a8f98;font-size:11px;word-break:break-all;";
      lab.appendChild(cb); lab.appendChild(nm); lab.appendChild(pp); listw.appendChild(lab);
    });
  }
  function added(p){if(!p)return; if(!opts.known.some(function(r){return r.path===p;}))opts.known.push({path:p,name:_tmBase(p),exists:true}); if(arr.indexOf(p)<0)arr.push(p); draw();}
  addSub.onclick=function(){pick("tmx",true).then(function(r){if(r&&r.available===false){openBrowser("tmx","",function(pp){added(pp);});return;}(r&&r.paths||[]).forEach(function(pp){added(pp);});}).catch(function(e){toast("Selection error: "+e);});};
  addSubC.onclick=function(){cloudInline(cbox,function(pp){added(pp);});};
  f.__ktRefresh=draw; draw(); return f;
}
function openCreate(){
  let runmtDefault=true;try{runmtDefault=(localStorage.getItem("dtm-proj-runmt")!=="0");}catch(e){}
  let unappDefault=true;try{unappDefault=(localStorage.getItem("dtm-proj-useunapp")!=="0");}catch(e){}
  let aimtDefault=true;try{aimtDefault=(localStorage.getItem("dtm-proj-autoinjectmt")!=="0");}catch(e){}
  let tgtDefault="ja-JP";try{tgtDefault=(localStorage.getItem("dtm-proj-tgtlang")||"ja-JP");}catch(e){}
  const st={name:"",sources:[],main_tm:"",product_tm:"",sub_tms:[],run_mt:runmtDefault,use_notapproved:unappDefault,auto_inject_mt:aimtDefault,tgt_lang:tgtDefault};
  const m=el("div","modal");m.appendChild(el("h2",null,"Create a new project"));
  const bd=el("div","bd");
  bd.appendChild(el("div","hint","Select the source and TM in the Windows “Open File” dialog (the dialog comes to the front)."));
  // Name
  const fn=el("div","fld");fn.appendChild(el("label",null,"Project name"));
  const nameI=el("input");nameI.type="text";nameI.placeholder="Example: Spring Release 2026";nameI.oninput=()=>{st.name=nameI.value;};fn.appendChild(nameI);bd.appendChild(fn);
  // Source
  const fs=el("div","fld");fs.appendChild(el("label",null,"Source (.mdx / .md file, or folder, multiple allowed)"));
  const srcList=el("div");fs.appendChild(srcList);
  const sb=el("div","roots");const addF=el("button","mini","+ Add file");const addD=el("button","mini","+ Add folder");sb.appendChild(addF);sb.appendChild(addD);fs.appendChild(sb);bd.appendChild(fs);
  function drawSrc(){srcList.innerHTML="";if(!st.sources.length){srcList.appendChild(el("div","hint","(Not added)"));}
    st.sources.forEach((s,i)=>{const r=el("div","srcitem");r.appendChild(el("span","k",s.kind==="dir"?"Folder":"File"));const pp=el("span","p",s.path);r.appendChild(pp);const x=el("button","mini danger","Delete");x.onclick=()=>{st.sources.splice(i,1);drawSrc();};r.appendChild(x);srcList.appendChild(r);});}
  addF.onclick=()=>pick("source",true).then(r=>{if(r&&r.available===false){openBrowser("source","",p=>{st.sources.push({kind:"file",path:p});drawSrc();});return;}(r&&r.paths||[]).forEach(p=>st.sources.push({kind:"file",path:p}));drawSrc();}).catch(err=>toast("Selection error: "+err));
  addD.onclick=()=>pick("dir",false).then(r=>{if(r&&r.available===false){openBrowser("dir","",p=>{st.sources.push({kind:"dir",path:p});drawSrc();});return;}(r&&r.paths||[]).forEach(p=>st.sources.push({kind:"dir",path:p}));drawSrc();}).catch(err=>toast("Selection error: "+err));
  drawSrc();
  // Main TM / Product TM
  function pathField(label,hint,get,set){const f=el("div","fld");f.appendChild(el("label",null,label));if(hint)f.appendChild(el("div","hint",hint));const row=el("div","row");const v=el("div","pathval");const choose=el("button","mini","Select");const cloud=el("button","mini","From the cloud");const clr=el("button","mini danger","Clear");row.appendChild(v);row.appendChild(choose);row.appendChild(cloud);row.appendChild(clr);f.appendChild(row);const cbox=el("div");cbox.style.marginTop="4px";f.appendChild(cbox);
    function draw(){const val=get();v.textContent=val||"(None selected)";v.classList.toggle("empty",!val);}
    choose.onclick=()=>pick("tmx",false).then(r=>{if(r&&r.available===false){openBrowser("tmx","",p=>{set(p);draw();});return;}if((r&&r.paths||[]).length){set(r.paths[0]);draw();}}).catch(err=>toast("Selection error: "+err));
    cloud.onclick=()=>cloudInline(cbox,p=>{set(p);draw();});
    clr.onclick=()=>{set("");draw();};draw();return f;}
  function newTmxField(label,hint,get,set){const f=el("div","fld");f.appendChild(el("label",null,label));if(hint)f.appendChild(el("div","hint",hint));const row=el("div","row");const v=el("div","pathval");const choose=el("button","mini","Select");const cloud=el("button","mini","From the cloud");const mk=el("button","mini","+ Create new");const clr=el("button","mini danger","Clear");row.appendChild(v);row.appendChild(choose);row.appendChild(cloud);row.appendChild(mk);row.appendChild(clr);f.appendChild(row);const cbox=el("div");cbox.style.marginTop="4px";f.appendChild(cbox);
    function draw(){const val=get();v.textContent=val||"(None selected)";v.classList.toggle("empty",!val);}
    choose.onclick=()=>pick("tmx",false).then(r=>{if(r&&r.available===false){openBrowser("tmx","",p=>{set(p);draw();});return;}if((r&&r.paths||[]).length){set(r.paths[0]);draw();}}).catch(err=>toast("Selection error: "+err));
    cloud.onclick=()=>cloudInline(cbox,p=>{set(p);draw();});
    mk.onclick=()=>{mk.disabled=true;api("/api/new-tmx",{method:"POST",body:JSON.stringify({})}).then(r=>{mk.disabled=false;if(!r||r.available===false){toast("Creating new is available only in server mode");return;}if(r.ok&&r.path){set(r.path);draw();toast("Created an empty Main TM");}else if(!r.path){/*Cancel*/}else{toast("Creation failed:"+(r.error||"Unknown"));}}).catch(err=>{mk.disabled=false;toast("Communication error: "+err);});};
    clr.onclick=()=>{set("");draw();};draw();return f;}
  // TM: Select from known TMs shared across all projects (dropdown/checkbox) + add new with the picker. Full path shown.
  var KNOWN=[];
  var mainF=tmPickField("Main TM (.tmx, one, required / for matching)","Select from known TMs, or select an existing one with the button below/Create new.",false,()=>st.main_tm,x=>{st.main_tm=x;},{known:KNOWN,create:true});
  var prodF=tmPickField("Product TM (.tmx, optional / glossary hints)","UI term matching + glossary hints for AI translation. Selectable from known TMs.",true,()=>st.product_tm,x=>{st.product_tm=x;},{known:KNOWN,create:false});
  var subF=tmSubField("Sub TM (.tmx, optional, multiple allowed / for matching)","Select known TMs with checkboxes. Add new with the button below.",st.sub_tms,{known:KNOWN});
  bd.appendChild(mainF); bd.appendChild(prodF); bd.appendChild(subF);
  knownTMs().then(function(rows){rows.forEach(function(r){if(!KNOWN.some(function(x){return x.path===r.path;}))KNOWN.push(r);}); [mainF,prodF,subF].forEach(function(ff){if(ff.__ktRefresh)ff.__ktRefresh();});});
  // Target language (BCP-47 code; default ja-JP = English->Japanese). Drives index matching, XLIFF target-language, and output font.
  const ftl=el("div","fld");
  ftl.appendChild(el("label",null,"Target language (code, e.g. ja-JP, ko-KR, zh-CN, fr-FR)"));
  const tlin=el("input");tlin.type="text";tlin.value=st.tgt_lang||"ja-JP";tlin.placeholder="ja-JP";tlin.style.maxWidth="200px";
  tlin.oninput=()=>{st.tgt_lang=(tlin.value||"").trim()||"ja-JP";try{localStorage.setItem("dtm-proj-tgtlang",st.tgt_lang);}catch(e){}};
  ftl.appendChild(tlin);
  ftl.appendChild(el("div","hint","BCP-47 target-language code. Default ja-JP (English→Japanese). The TMX target language must match (matched on the first 2 letters). Japanese-specific aids (month-name check, Noto Sans JP font) apply only when the target is Japanese."));
  bd.appendChild(ftl);
  // Run MT (apply MT for ≤74% segments with no existing translation to the translation column / OFF = translation column stays in source language, MT shown in the history pane)
  const fmt=el("div","fld");
  const mtlab=el("label","toggle2");const mtcb=el("input");mtcb.type="checkbox";mtcb.checked=!!st.run_mt;
  mtlab.appendChild(mtcb);mtlab.appendChild(document.createTextNode(" Run MT (apply MT for segments with no existing translation to the translation column)"));
  fmt.appendChild(mtlab);
  fmt.appendChild(el("div","hint","When OFF, the translation column stays in the source language and the MT result is shown as “MT” in the translation history pane (you can also apply it later with the “Run MT” button in the working file). This choice carries over to the next creation."));
  mtcb.onchange=()=>{st.run_mt=mtcb.checked;try{localStorage.setItem("dtm-proj-runmt",mtcb.checked?"1":"0");}catch(e){}};
  bd.appendChild(fmt);
  // Use notapproved too (use notapproved TUs as Pre-translation candidates / OFF = approved only)
  const fun=el("div","fld");
  const unlab=el("label","toggle2");const uncb=el("input");uncb.type="checkbox";uncb.checked=!!st.use_notapproved;
  unlab.appendChild(uncb);unlab.appendChild(document.createTextNode(" Use notapproved segments too (use notapproved in Pre-translation)"));
  fun.appendChild(unlab);
  fun.appendChild(el("div","hint","When OFF, approved(approved)Pre-translate using only the existing translations from (notapproved excluded). Turn OFF when you want to prioritize TM reliability. This choice carries over to the next creation. Note: when toggled, the index is rebuilt on the first analysis."));
  uncb.onchange=()=>{st.use_notapproved=uncb.checked;try{localStorage.setItem("dtm-proj-useunapp",uncb.checked?"1":"0");}catch(e){}};
  bd.appendChild(fun);
  // Re-apply MT (if a saved mt-done exists at run time, automatically re-apply it to the article. Local only, no charges)
  const fai=el("div","fld");
  const ailab=el("label","toggle2");const aicb=el("input");aicb.type="checkbox";aicb.checked=!!st.auto_inject_mt;
  ailab.appendChild(aicb);ailab.appendChild(document.createTextNode(" Re-apply MT (default ON): if a saved MT translation (mt-done) exists at run time, automatically re-apply it to the article"));
  fai.appendChild(ailab);
  fai.appendChild(el("div","hint","While ON, existing MT translations are automatically restored to the article on every Run (MT is not lost on re-analysis). This only applies the local mt-done<b>Local processing; no AI calls or usage charges</b>(does not include generating new translations). This choice carries over to the next creation."));
  aicb.onchange=()=>{st.auto_inject_mt=aicb.checked;try{localStorage.setItem("dtm-proj-autoinjectmt",aicb.checked?"1":"0");}catch(e){}};
  bd.appendChild(fai);
  m.appendChild(bd);
  // Footer
  const ft=el("div","ft");const run=el("button","primary","Create and run");const mk=el("button","primary","Save");const cancel=el("button","ghost","Cancel");
  ft.appendChild(run);ft.appendChild(mk);ft.appendChild(cancel);m.appendChild(ft);cancel.onclick=closeOvl;
  function validate(){if(!st.name.trim()){toast("Enter the project name");return false;}if(!st.sources.length){toast("Add at least one source");return false;}if(!st.main_tm){toast("Select a Main TM");return false;}return true;}
  function create(then){if(!validate())return;run.disabled=true;mk.disabled=true;
    api("/api/create",{method:"POST",body:JSON.stringify(st)}).then(r=>{
      if(!r||!r.id){run.disabled=false;mk.disabled=false;toast("Creation failed:"+((r&&r.error)||"Unknown"));return;}
      if(then==="run"){toast("Created. Running…");api("/api/run",{method:"POST",body:JSON.stringify({id:r.id})}).then(rr=>{closeOvl();var _mt=(rr&&rr.mt_reinjected&&rr.mt_reinjected.articles)?("/ re-apply MT "+rr.mt_reinjected.articles+" Article,"+rr.mt_reinjected.segments+" Segment"):"";toast(rr&&rr.ok?("Run complete (generated "+(rr.registered||0)+" items"+_mt+"）"):("Created / run failed:"+((rr&&rr.error)||"Unknown")));refresh().then(function(){if(rr&&rr.ok&&rr.produced)openProduced(rr.project,rr.produced);});}).catch(err=>{closeOvl();toast("Created / run communication error: "+err);refresh();});}
      else{closeOvl();toast("Project created (saved as a definition)");refresh();}
    }).catch(err=>{run.disabled=false;mk.disabled=false;toast("Communication error: "+err);});}
  run.onclick=()=>create("run");mk.onclick=()=>create("mk");
  overlay(m);nameI.focus();
}

// ===== Full GUI for all features: Row editing / the tool-menu dialogs =====
function modalShell(title){const m=el("div","modal");m.appendChild(el("h2",null,title));const bd=el("div","bd");m.appendChild(bd);const ft=el("div","ft");return {m:m,bd:bd,ft:ft};}
// i button: Show usage and save-location help in a dialog (help text is not kept permanently on the page = preserves work area)
function openInfo(){
  const sh=modalShell("About this tool");
  sh.bd.appendChild(el("p","infopara","Edit the Target (Pre-translation) column to do TEP (translate, edit, proofread), then check Confirm on finished rows (good matches that need no editing can be confirmed as-is) and run XLIFF export. Only confirmed rows are written back to Live_TM (Master / project TM). TM rows hold the TM translation, MT rows the AI pre-translation. Edits and confirmations are auto-saved in the browser (same PC, same browser). Editing a confirmed row clears the confirmation and requires re-confirming."));
  sh.bd.appendChild(el("p","infopara","Store: _projects.json / glossary: _terms.tsv (shared across all projects) / This list is generated by projects.py dashboard. Reopen to refresh."));
  const close=el("button","primary","Close");close.onclick=closeOvl;
  sh.ft.appendChild(close);sh.m.appendChild(sh.ft);overlay(sh.m);
}
(function(){var ib=document.getElementById("infobtn");if(ib)ib.addEventListener("click",openInfo);})();
function textField(label,hint,val,set,ph){const f=el("div","fld");f.appendChild(el("label",null,label));if(hint)f.appendChild(el("div","hint",hint));const i=el("input");i.type="text";if(ph)i.placeholder=ph;if(val!=null)i.value=val;i.oninput=()=>set(i.value);f.appendChild(i);return f;}
function pathFieldK(label,hint,kind,get,set){const f=el("div","fld");f.appendChild(el("label",null,label));if(hint)f.appendChild(el("div","hint",hint));const row=el("div","row");const v=el("div","pathval");const choose=el("button","mini","Select");const clr=el("button","mini danger","Clear");row.appendChild(v);row.appendChild(choose);row.appendChild(clr);f.appendChild(row);
  function draw(){const val=get();v.textContent=val||"(None selected)";v.classList.toggle("empty",!val);}
  choose.onclick=()=>pick(kind,false).then(r=>{if(r&&r.available===false){openBrowser(kind,"",p=>{set(p);draw();});return;}if((r&&r.paths||[]).length){set(r.paths[0]);draw();}}).catch(err=>toast("Selection error: "+err));
  clr.onclick=()=>{set("");draw();};draw();return f;}
function listFieldK(label,hint,kind,arr){const f=el("div","fld");f.appendChild(el("label",null,label));if(hint)f.appendChild(el("div","hint",hint));const listw=el("div");f.appendChild(listw);const add=el("button","mini","+ Add");f.appendChild(add);
  function draw(){listw.innerHTML="";if(!arr.length){listw.appendChild(el("div","hint","(Not added)"));}arr.forEach((p,i)=>{const r=el("div","srcitem");r.appendChild(el("span","p",p));const x=el("button","mini danger","Delete");x.onclick=()=>{arr.splice(i,1);draw();};r.appendChild(x);listw.appendChild(r);});}
  add.onclick=()=>pick(kind,true).then(r=>{if(r&&r.available===false){openBrowser(kind,"",p=>{arr.push(p);draw();});return;}(r&&r.paths||[]).forEach(p=>arr.push(p));draw();}).catch(err=>toast("Selection error: "+err));
  draw();return f;}
function busy(btn,on,label){if(on){btn.dataset.old=btn.textContent;btn.textContent=label||"Running…";btn.disabled=true;}else{btn.textContent=btn.dataset.old||btn.textContent;btn.disabled=false;}}
function showLog(title,log,revealPath){const sh=modalShell(title);const pre=el("div","pre");pre.textContent=log||"(No output)";sh.bd.appendChild(pre);const close=el("button","primary","Close");close.onclick=closeOvl;if(revealPath){const open=el("button","ghost","Open the output folder");open.onclick=()=>api("/api/reveal",{method:"POST",body:JSON.stringify({path:revealPath})}).then(r=>{if(!(r&&r.ok))toast("Could not open the folder");});sh.ft.appendChild(open);}sh.ft.appendChild(close);sh.m.appendChild(sh.ft);overlay(sh.m);}

function openEdit(p){
  const st={status:((p.status&&p.status!=="Unanalyzed")?p.status:"Created"),memo:p.memo||"",due:p.due||"",
            main_tm:(p.main_tm||""),product_tm:(p.product_tm||""),sub_tms:((p.sub_tms||[]).slice()),
            auto_inject_mt:(p.auto_inject_mt!==false)};
  const sh=modalShell("Edit: "+(p.title||p.id||""));
  const fs=el("div","fld");fs.appendChild(el("label",null,"Status"));const sel=el("select");
  // Done cannot be selected manually (set automatically by TEP completion = write-back to the TM). Shows only currently-done rows; reverting is allowed.
  const _opts=["Created","In progress","In review"];if(st.status==="Done")_opts.push("Done");
  _opts.forEach(s=>{const o=el("option",null,s);o.value=s;if(s===st.status)o.selected=true;sel.appendChild(o);});sel.onchange=()=>{st.status=sel.value;};fs.appendChild(sel);
  fs.appendChild(el("div","hint","Done is in the editor’s <b>TEP completion</b>(writing confirmed translations back to the TM) sets it automatically. You cannot mark Done manually here."));
  sh.bd.appendChild(fs);
  sh.bd.appendChild(textField("Note","",st.memo,v=>{st.memo=v;}));
  sh.bd.appendChild(textField("Due date (YYYY-MM-DD)","",st.due,v=>{st.due=v;},"2026-12-31"));
  // Change the TM (select / from the cloud). On save /api/Reflect into set-tms.
  function etmField(label,hint,get,set){const f=el("div","fld");f.appendChild(el("label",null,label));if(hint)f.appendChild(el("div","hint",hint));const row=el("div","row");const v=el("div","pathval");const choose=el("button","mini","Select");const cloud=el("button","mini","From the cloud");const clr=el("button","mini danger","Clear");row.appendChild(v);row.appendChild(choose);row.appendChild(cloud);row.appendChild(clr);f.appendChild(row);const cbox=el("div");cbox.style.marginTop="4px";f.appendChild(cbox);
    function draw(){const val=get();v.textContent=val||"(None selected)";v.classList.toggle("empty",!val);}
    choose.onclick=()=>pick("tmx",false).then(r=>{if(r&&r.available===false){openBrowser("tmx","",pp=>{set(pp);draw();});return;}if((r&&r.paths||[]).length){set(r.paths[0]);draw();}}).catch(err=>toast("Selection error: "+err));
    cloud.onclick=()=>cloudInline(cbox,pp=>{set(pp);draw();});
    clr.onclick=()=>{set("");draw();};draw();return f;}
  // TM: Select from known TMs shared across all projects (dropdown/checkbox) + picker. Current value preselected. Full path shown.
  var KNOWN=[];
  var mainF=tmPickField("Main TM (.tmx / for matching)","Select from known TMs, or select an existing one with the button below.",false,()=>st.main_tm,x=>{st.main_tm=x;},{known:KNOWN,create:false});
  var prodF=tmPickField("Product TM (.tmx, optional)","Selectable from known TMs.",true,()=>st.product_tm,x=>{st.product_tm=x;},{known:KNOWN,create:false});
  var subF=tmSubField("Sub TM (.tmx, optional, multiple allowed)","Select known TMs with checkboxes. Add with the button below.",st.sub_tms,{known:KNOWN});
  sh.bd.appendChild(mainF); sh.bd.appendChild(prodF); sh.bd.appendChild(subF);
  knownTMs().then(function(rows){rows.forEach(function(r){if(!KNOWN.some(function(x){return x.path===r.path;}))KNOWN.push(r);}); [mainF,prodF,subF].forEach(function(ff){if(ff.__ktRefresh)ff.__ktRefresh();});});
  // Re-apply MT (default ON, local only, no charges)
  const fai=el("div","fld");const ailab=el("label","toggle2");const aicb=el("input");aicb.type="checkbox";aicb.checked=!!st.auto_inject_mt;
  ailab.appendChild(aicb);ailab.appendChild(document.createTextNode(" Re-apply MT (default ON): if a saved MT translation exists at run time, automatically re-apply it to the article"));
  fai.appendChild(ailab);fai.appendChild(el("div","hint","Local processing that only applies the local mt-done (no AI call, no usage charges). When OFF, it is not re-applied at run time."));
  aicb.onchange=()=>{st.auto_inject_mt=aicb.checked;};sh.bd.appendChild(fai);
  const del=el("button","ghost","Delete this project");del.style.color="#c0392b";let armed=false;
  del.onclick=()=>{if(!armed){armed=true;del.textContent="Really delete? (click again to confirm)";return;}busy(del,true,"Deleting…");api("/api/remove",{method:"POST",body:JSON.stringify({id:p.id,delete_file:false})}).then(r=>{closeOvl();toast(r&&r.ok?"Deleted":("Deletion failed:"+((r&&r.error)||"Unknown")));refresh();}).catch(err=>{busy(del,false);toast("Communication error: "+err);});};
  const save=el("button","primary","Save");const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  save.onclick=()=>{busy(save,true,"Saving…");Promise.all([
      api("/api/set-status",{method:"POST",body:JSON.stringify({id:p.id,status:st.status})}),
      api("/api/set-memo",{method:"POST",body:JSON.stringify({id:p.id,memo:st.memo})}),
      api("/api/set-due",{method:"POST",body:JSON.stringify({id:p.id,due:st.due})}),
      api("/api/set-tms",{method:"POST",body:JSON.stringify({id:p.id,main_tm:st.main_tm,product_tm:st.product_tm,sub_tms:st.sub_tms})}),
      api("/api/set-autoinject",{method:"POST",body:JSON.stringify({id:p.id,auto_inject_mt:st.auto_inject_mt})})
    ]).then(()=>{closeOvl();toast("Updated");refresh();}).catch(err=>{busy(save,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(del);sh.ft.appendChild(cancel);sh.ft.appendChild(save);sh.m.appendChild(sh.ft);overlay(sh.m);
}

function openInject(){
  const st={mode:"single",html:"",mt:"",combined_todo:"",combined_mt:""};
  const sh=modalShell("Apply MT to HTML");
  sh.bd.appendChild(el("div","hint","For the translated mt-done, specify the artifact produced with Claude or similar. Single = one article HTML + mt-done; batch = combined.mt-todo.json + combined.mt-done.jsonl."));
  const fm=el("div","fld");fm.appendChild(el("label",null,"Mode"));const sel=el("select");[["single","Single (HTML + mt-done)"],["batch","Batch (combined)"]].forEach(o=>{const op=el("option",null,o[1]);op.value=o[0];sel.appendChild(op);});fm.appendChild(sel);sh.bd.appendChild(fm);
  const single=el("div");const batch=el("div");batch.hidden=true;
  single.appendChild(pathFieldK("HTML (generated)","",'html',()=>st.html,x=>{st.html=x;}));
  single.appendChild(pathFieldK("mt-done（.jsonl / .json）","",'json',()=>st.mt,x=>{st.mt=x;}));
  batch.appendChild(pathFieldK("combined.mt-todo.json","",'json',()=>st.combined_todo,x=>{st.combined_todo=x;}));
  batch.appendChild(pathFieldK("combined.mt-done.jsonl","",'json',()=>st.combined_mt,x=>{st.combined_mt=x;}));
  sh.bd.appendChild(single);sh.bd.appendChild(batch);
  sel.onchange=()=>{st.mode=sel.value;single.hidden=(st.mode!=="single");batch.hidden=(st.mode!=="batch");};
  const run=el("button","primary","Apply");const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  run.onclick=()=>{busy(run,true,"Applying…");api("/api/inject",{method:"POST",body:JSON.stringify(st)}).then(r=>{busy(run,false);if(r&&r.ok){toast("Applied");showLog("MT apply: result",r.log);}else{toast("Apply failed:"+((r&&r.error)||"Unknown"));if(r&&r.log)showLog("MT apply: log",r.log);}}).catch(err=>{busy(run,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(cancel);sh.ft.appendChild(run);sh.m.appendChild(sh.ft);overlay(sh.m);
}

function openPrebuild(){
  const st={univ:"",prod:"",rebuild:false};
  const sh=modalShell("Pre-build the index cache");
  sh.bd.appendChild(el("div","hint","Builds the index from University TM (required) and Product TM (optional). The first time can take a few minutes (do not close this tab until it finishes)."));
  sh.bd.appendChild(pathFieldK("University TM (.tmx, required)","",'tmx',()=>st.univ,x=>{st.univ=x;}));
  sh.bd.appendChild(pathFieldK("Product TM (.tmx, optional)","",'tmx',()=>st.prod,x=>{st.prod=x;}));
  const fr=el("div","fld");const lab=el("label","toggle2");const cb=el("input");cb.type="checkbox";cb.onchange=()=>{st.rebuild=cb.checked;};lab.appendChild(cb);lab.appendChild(document.createTextNode(" Rebuild even if a cache exists"));fr.appendChild(lab);sh.bd.appendChild(fr);
  const run=el("button","primary","Create");const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  run.onclick=()=>{if(!st.univ){toast("Select a University TM");return;}busy(run,true,"Creating… (a few minutes)");api("/api/prebuild",{method:"POST",body:JSON.stringify(st)}).then(r=>{busy(run,false);if(r&&r.ok){toast("Index built (keys "+(r.keys||0)+"）");showLog("Index building: log",r.log);}else{toast("Creation failed:"+((r&&r.error)||"Unknown"));if(r&&r.log)showLog("Index building: log",r.log);}}).catch(err=>{busy(run,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(cancel);sh.ft.appendChild(run);sh.m.appendChild(sh.ft);overlay(sh.m);
}

function openWriteback(){
  const st={xliff:[],xliff_dir:"",master:"",project_tmx:"",customer:""};
  const sh=modalShell("Write the TEP result back to the TM");
  sh.bd.appendChild(el("div","hint","Confirm (state=final / Writes back only rows with confirmed in note). First check the count with dry-run, then back up the destination TMX with a dated copy right before the real run."));
  sh.bd.appendChild(listFieldK("XLIFF files (multiple allowed)","",'xliff',st.xliff));
  sh.bd.appendChild(pathFieldK("or an XLIFF folder (recursive)","",'dir',()=>st.xliff_dir,x=>{st.xliff_dir=x;}));
  sh.bd.appendChild(pathFieldK("Destination Master TM (.tmx)","Default is Live_TM’s Master. For testing, a scratch TMX is recommended.",'tmx',()=>st.master,x=>{st.master=x;}));
  sh.bd.appendChild(pathFieldK("Destination Project TM (.tmx, optional)","",'tmx',()=>st.project_tmx,x=>{st.project_tmx=x;}));
  const prev=el("div","pre");prev.hidden=true;sh.bd.appendChild(prev);
  const dry=el("button","ghost","Check with dry-run");const run=el("button","primary","Write-back (real run)");run.disabled=true;const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  dry.onclick=()=>{busy(dry,true,"Checking…");api("/api/writeback",{method:"POST",body:JSON.stringify(Object.assign({},st,{dry_run:true}))}).then(r=>{busy(dry,false);if(r&&r.ok){prev.hidden=false;prev.textContent=r.log||"(No output)";run.disabled=false;toast("dry-run complete. Review it and do the real run");}else{toast("dry-run failed:"+((r&&r.error)||"Unknown"));if(r&&r.log){prev.hidden=false;prev.textContent=r.log;}}}).catch(err=>{busy(dry,false);toast("Communication error: "+err);});};
  run.onclick=()=>{busy(run,true,"Writing back…");api("/api/writeback",{method:"POST",body:JSON.stringify(Object.assign({},st,{dry_run:false}))}).then(r=>{busy(run,false);if(r&&r.ok){const bk=(r.backed_up&&r.backed_up.length)?("/ backup "+r.backed_up.length+" items"):"";toast("Wrote back"+bk);prev.hidden=false;prev.textContent=(r.log||"")+((r.backed_up&&r.backed_up.length)?("\n\n backup:\n"+r.backed_up.join("\n")):"");run.disabled=true;refresh();}else{toast("Write-back failed:"+((r&&r.error)||"Unknown"));if(r&&r.log){prev.hidden=false;prev.textContent=r.log;}}}).catch(err=>{busy(run,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(cancel);sh.ft.appendChild(dry);sh.ft.appendChild(run);sh.m.appendChild(sh.ft);overlay(sh.m);
}

function openGlossary(){
  const st={source:[],html:[],xliff:[],confirmed_only:false,out:""};
  const sh=modalShell("Create the UI Glossary");
  sh.bd.appendChild(el("div","hint","Source(.mdx)Specify at least one of: generated HTML, confirmed XLIFF.<out>Outputs .csv (Excel-compatible) and .json."));
  sh.bd.appendChild(listFieldK("Source .mdx (multiple allowed)","",'source',st.source));
  sh.bd.appendChild(listFieldK("Generated working file(HTML)(multiple allowed)","",'html',st.html));
  sh.bd.appendChild(listFieldK("Confirmed XLIFF (multiple allowed)","",'xliff',st.xliff));
  const fr=el("div","fld");const lab=el("label","toggle2");const cb=el("input");cb.type="checkbox";cb.onchange=()=>{st.confirmed_only=cb.checked;};lab.appendChild(cb);lab.appendChild(document.createTextNode(" Use only confirmed rows from the XLIFF"));fr.appendChild(lab);sh.bd.appendChild(fr);
  sh.bd.appendChild(textField("Output prefix (full path)","<prefix>.csv / Output .json",st.out,v=>{st.out=v;},"C:\\...\\UI-Glossary"));
  const run=el("button","primary","Create");const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  run.onclick=()=>{if(!st.out){toast("Enter the output prefix");return;}busy(run,true,"Creating…");api("/api/glossary",{method:"POST",body:JSON.stringify(st)}).then(r=>{busy(run,false);if(r&&r.ok){toast("Glossary created");showLog("Glossary: result",r.log,r.csv);}else{toast("Creation failed:"+((r&&r.error)||"Unknown"));if(r&&r.log)showLog("Glossary: log",r.log);}}).catch(err=>{busy(run,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(cancel);sh.ft.appendChild(run);sh.m.appendChild(sh.ft);overlay(sh.m);
}

function openFileCompare(){
  const st={target:"",current:"",results:"",label:"",translatable_only:false};
  const sh=modalShell("File comparison (EN: Current vs Target)");
  sh.bd.appendChild(el("div","hint","A set of translated English sources(Target)and current(Current)compares them and outputs an Excel report. Everything except Target can use defaults."));
  sh.bd.appendChild(pathFieldK("Target (translated EN folder, required)","",'dir',()=>st.target,x=>{st.target=x;}));
  sh.bd.appendChild(pathFieldK("Current (current folder, optional)","If unspecified, the default",'dir',()=>st.current,x=>{st.current=x;}));
  sh.bd.appendChild(pathFieldK("Output folder (optional)","If unspecified, the default Results",'dir',()=>st.results,x=>{st.results=x;}));
  sh.bd.appendChild(textField("Label (optional)","File name suffix",st.label,v=>{st.label=v;},"Fullset / Project"));
  const fr=el("div","fld");const lab=el("label","toggle2");const cb=el("input");cb.type="checkbox";cb.onchange=()=>{st.translatable_only=cb.checked;};lab.appendChild(cb);lab.appendChild(document.createTextNode(" Compare using only the translatable text"));fr.appendChild(lab);sh.bd.appendChild(fr);
  const run=el("button","primary","Run the comparison");const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  run.onclick=()=>{if(!st.target){toast("Select the Target folder");return;}busy(run,true,"Comparing…");api("/api/filecompare",{method:"POST",body:JSON.stringify(st)}).then(r=>{busy(run,false);if(r&&r.ok){toast("The comparison completed");showLog("File comparison: result",r.log,r.reveal);}else{toast("Failed:"+((r&&r.error)||"Unknown"));showLog("File comparison: log",(r&&r.log)||((r&&r.error)||""),r&&r.reveal);}}).catch(err=>{busy(run,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(cancel);sh.ft.appendChild(run);sh.m.appendChild(sh.ft);overlay(sh.m);
}
function openVersionCheck(){
  const st={en:"",ja:"",published:"",results:"",no_tm:false};
  const sh=modalShell("JA version check");
  sh.bd.appendChild(el("div","hint","Determines whether the Japanese version matches the English version and outputs an Excel report. Uses defaults for any folder left unspecified."));
  sh.bd.appendChild(pathFieldK("English version folder EN (optional)","",'dir',()=>st.en,x=>{st.en=x;}));
  sh.bd.appendChild(pathFieldK("Japanese version folder JA (optional)","",'dir',()=>st.ja,x=>{st.ja=x;}));
  sh.bd.appendChild(pathFieldK("Published JA (optional)","",'dir',()=>st.published,x=>{st.published=x;}));
  sh.bd.appendChild(pathFieldK("Output folder (optional)","",'dir',()=>st.results,x=>{st.results=x;}));
  const fr=el("div","fld");const lab=el("label","toggle2");const cb=el("input");cb.type="checkbox";cb.onchange=()=>{st.no_tm=cb.checked;};lab.appendChild(cb);lab.appendChild(document.createTextNode(" Do not use TM reference"));fr.appendChild(lab);sh.bd.appendChild(fr);
  const run=el("button","primary","Run the check");const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  run.onclick=()=>{busy(run,true,"Checking…");api("/api/versioncheck",{method:"POST",body:JSON.stringify(st)}).then(r=>{busy(run,false);if(r&&r.ok){toast("The check completed");showLog("JA version check: result",r.log,r.reveal);}else{toast("Failed:"+((r&&r.error)||"Unknown"));showLog("JA version check: log",(r&&r.log)||((r&&r.error)||""),r&&r.reveal);}}).catch(err=>{busy(run,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(cancel);sh.ft.appendChild(run);sh.m.appendChild(sh.ft);overlay(sh.m);
}
const toolsPanel=document.getElementById("toolspanel");
if(toolsPanel){
  [["Apply MT to HTML",openInject],["Pre-build the index cache",openPrebuild],["Write the TEP result back to the TM",openWriteback],["Create the UI Glossary",openGlossary],["File comparison (EN)",openFileCompare],["JA version check",openVersionCheck]].forEach(t=>{const b=el("button",null,t[0]);b.onclick=()=>{toolsPanel.hidden=true;t[1]();};toolsPanel.appendChild(b);});
  document.getElementById("toolsbtn").addEventListener("click",()=>{toolsPanel.hidden=!toolsPanel.hidden;});
  document.addEventListener("click",e=>{if(!e.target.closest("#toolswrap"))toolsPanel.hidden=true;});
}

// ===== Term management tab =====
let TERMS=[]; const tstate={q:""};
function loadTerms(){return api("/api/terms").then(d=>{TERMS=(d&&d.rows)||[];renderTerms();}).catch(()=>{});}
function termMatch(t,q){if(!q)return true;const h=((t.source||"")+" "+(t.target||"")+" "+(t.note||"")+" "+(t.doc||"")+" "+(t.project||"")).toLowerCase();return h.includes(q);}
function renderTerms(){
  const q=tstate.q.trim().toLowerCase();
  const list=TERMS.filter(t=>termMatch(t,q));
  const tb=document.getElementById("trows");if(!tb)return;
  document.getElementById("tempty").hidden=list.length>0;
  document.getElementById("termcount").textContent=list.length+" / "+TERMS.length+" items";
  tb.innerHTML=list.map(t=>'<tr data-id="'+esc(t.id)+'">'
    +'<td class="termtext">'+esc(t.source)+'</td>'
    +'<td class="termtext">'+esc(t.target)+'</td>'
    +'<td class="termtext meta">'+esc(t.example||"")+'</td>'
    +'<td class="termtext meta">'+esc(t.note||"")+'</td>'
    +'<td class="meta">'+esc(t.doc||"")+'</td>'
    +'<td class="meta">'+esc(t.project||"")+'</td>'
    +'<td class="meta">'+esc(t.updated||"")+'</td>'
    +'<td class="act"><button class="edit" type="button" data-id="'+esc(t.id)+'">Edit</button></td></tr>').join("");
}
function openTermEdit(t){
  t=t||{};const st={id:t.id||"",source:t.source||"",target:t.target||"",example:t.example||"",note:t.note||"",doc:t.doc||"",project:t.project||""};
  const sh=modalShell(st.id?"Edit term":"Add term");
  sh.bd.appendChild(textField("Source (the source term)","",st.source,v=>{st.source=v;}));
  sh.bd.appendChild(textField("Target (the translation)","",st.target,v=>{st.target=v;}));
  sh.bd.appendChild(textField("Example","",st.example,v=>{st.example=v;}));
  sh.bd.appendChild(textField("Note","",st.note,v=>{st.note=v;}));
  sh.bd.appendChild(textField("Document name","",st.doc,v=>{st.doc=v;}));
  sh.bd.appendChild(textField("Project name","",st.project,v=>{st.project=v;}));
  const save=el("button","primary","Save");const cancel=el("button","ghost","Cancel");cancel.onclick=closeOvl;
  let del=null;
  if(st.id){del=el("button","ghost","Delete");del.style.color="#c0392b";let armed=false;
    del.onclick=()=>{if(!armed){armed=true;del.textContent="Really delete? (again)";return;}busy(del,true,"Deleting…");api("/api/term-delete",{method:"POST",body:JSON.stringify({id:st.id})}).then(()=>{closeOvl();toast("Deleted");loadTerms();}).catch(err=>{busy(del,false);toast("Communication error: "+err);});};}
  save.onclick=()=>{if(!st.source.trim()){toast("Enter a source");return;}busy(save,true,"Saving…");api("/api/term-save",{method:"POST",body:JSON.stringify(st)}).then(()=>{closeOvl();toast("Saved");loadTerms();}).catch(err=>{busy(save,false);toast("Communication error: "+err);});};
  if(del)sh.ft.appendChild(del);sh.ft.appendChild(cancel);sh.ft.appendChild(save);sh.m.appendChild(sh.ft);overlay(sh.m);
}
function openTermExtract(){
  const st={source:[],html:[],xliff:[],confirmed_only:false};
  const sh=modalShell("Extract and register terms");
  sh.bd.appendChild(el("div","hint","Source(.mdx)/Generated HTML/Extract candidates from the confirmed XLIFF and register the selected terms into the glossary."));
  sh.bd.appendChild(listFieldK("Source .mdx (multiple allowed)","",'source',st.source));
  sh.bd.appendChild(listFieldK("Generated working file(HTML)(multiple allowed)","",'html',st.html));
  sh.bd.appendChild(listFieldK("Confirmed XLIFF (multiple allowed)","",'xliff',st.xliff));
  const doc=el("div","fld");doc.appendChild(el("label",null,"The document name at registration / Project name (optional)"));
  const dwrap=el("div","row");const di=el("input");di.type="text";di.placeholder="Document name";const pi=el("input");pi.type="text";pi.placeholder="Project name";dwrap.appendChild(di);dwrap.appendChild(pi);doc.appendChild(dwrap);sh.bd.appendChild(doc);
  const box=el("div","brow");box.hidden=true;sh.bd.appendChild(box);
  const extract=el("button","ghost","Extract candidates");const reg=el("button","primary","Register selection");reg.disabled=true;const cancel=el("button","ghost","Close");cancel.onclick=closeOvl;
  let cands=[];
  extract.onclick=()=>{busy(extract,true,"Extracting…");api("/api/term-extract",{method:"POST",body:JSON.stringify(st)}).then(r=>{busy(extract,false);if(!r||!r.ok){toast("Extraction failed:"+((r&&r.error)||"Unknown"));return;}cands=r.candidates||[];box.hidden=false;box.innerHTML="";if(!cands.length){box.appendChild(el("div","hint","No candidates."));reg.disabled=true;return;}cands.forEach((c,i)=>{const row=el("label","it");row.innerHTML='<input type="checkbox" checked data-i="'+i+'"> '+esc(c.source)+' → '+esc(c.target||"(No translation)");box.appendChild(row);});reg.disabled=false;toast(cands.length+" candidates");}).catch(err=>{busy(extract,false);toast("Communication error: "+err);});};
  reg.onclick=()=>{const picks=[].slice.call(box.querySelectorAll('input[type=checkbox]')).filter(c=>c.checked).map(c=>cands[+c.getAttribute("data-i")]);if(!picks.length){toast("Choose the terms to register");return;}busy(reg,true,"Registering…");let n=0;const seq=picks.reduce((pr,c)=>pr.then(()=>api("/api/term-save",{method:"POST",body:JSON.stringify({source:c.source,target:c.target||"",doc:di.value,project:pi.value})}).then(()=>{n++;})),Promise.resolve());seq.then(()=>{busy(reg,false);closeOvl();toast(n+" items registered");loadTerms();}).catch(err=>{busy(reg,false);toast("Communication error: "+err);});};
  sh.ft.appendChild(cancel);sh.ft.appendChild(extract);sh.ft.appendChild(reg);sh.m.appendChild(sh.ft);overlay(sh.m);
}
const termExportPanel=document.getElementById("termexportpanel");
if(termExportPanel){
  [["TSV","tsv"],["CSV","csv"],["Xlsx","xlsx"]].forEach(f=>{const b=el("button",null,f[0]);b.onclick=()=>{termExportPanel.hidden=true;api("/api/term-export",{method:"POST",body:JSON.stringify({fmt:f[1]})}).then(r=>{if(r&&r.ok){toast("Exported");showLog("Export",r.out,r.out);}else{toast("Failed:"+((r&&r.error)||"Unknown"));}}).catch(err=>toast("Communication error: "+err));};termExportPanel.appendChild(b);});
  document.getElementById("termexportbtn").addEventListener("click",()=>{termExportPanel.hidden=!termExportPanel.hidden;});
  document.addEventListener("click",e=>{if(!e.target.closest("#termexportbtn")&&!e.target.closest("#termexportpanel"))termExportPanel.hidden=true;});
}
(function(){
  const tr=document.getElementById("trows");if(tr)tr.addEventListener("click",e=>{const b=e.target.closest("button.edit");if(!b)return;const t=TERMS.find(x=>x.id===b.getAttribute("data-id"));if(t)openTermEdit(t);});
  const tq=document.getElementById("tq");if(tq)tq.addEventListener("input",e=>{tstate.q=e.target.value;renderTerms();});
  const ta=document.getElementById("termadd");if(ta)ta.addEventListener("click",()=>openTermEdit(null));
  const tx=document.getElementById("termextract");if(tx)tx.addEventListener("click",openTermExtract);
})();
function switchView(v){
  document.getElementById("view-projects").hidden=(v!=="projects");
  document.getElementById("view-terms").hidden=(v!=="terms");
  var vtm=document.getElementById("view-tm");if(vtm)vtm.hidden=(v!=="tm");
  var vh=document.getElementById("view-history");if(vh)vh.hidden=(v!=="history");
  document.getElementById("tab-projects").setAttribute("aria-pressed",String(v==="projects"));
  document.getElementById("tab-terms").setAttribute("aria-pressed",String(v==="terms"));
  var ttm=document.getElementById("tab-tm");if(ttm)ttm.setAttribute("aria-pressed",String(v==="tm"));
  var th=document.getElementById("tab-history");if(th)th.setAttribute("aria-pressed",String(v==="history"));
  if(v==="terms")loadTerms();
  if(v==="tm"){loadTM();bkLoad();cloudLoad();}
  if(v==="history")loadHistory();
  try{localStorage.setItem("dtm-subview",v);}catch(e){}
}
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>switchView(b.dataset.view)));
// Subtab (Project/Term/TM/Restore the previous selection of (History)
(function(){try{var sv=localStorage.getItem("dtm-subview");
  if(sv&&document.getElementById("view-"+sv))switchView(sv);}catch(e){}})();
// ===== History tab: Automatic operation logging (date, work description) + note editing/deletion =====
var HIST=[];
function loadHistory(){return api("/api/history").then(function(d){HIST=(d&&d.rows)||[];renderHistory();}).catch(function(){});}
function renderHistory(){
  var q=(document.getElementById("hq")||{}).value||"";var ql=q.trim().toLowerCase();
  var list=HIST.filter(function(r){if(!ql)return true;return ((r.action||"")+" "+(r.detail||"")+" "+(r.memo||"")+" "+(r.project||"")).toLowerCase().indexOf(ql)>=0;});
  document.getElementById("hcount").textContent=list.length?(list.length+" items"):"";
  document.getElementById("hempty").hidden=list.length>0;
  document.getElementById("hrows").innerHTML=list.map(function(r){
    var det=(r.detail||"")+(r.project?('　<span class="meta">['+esc(r.project)+']</span>'):"");
    return '<tr data-id="'+esc(r.id)+'">'
      +'<td class="meta">'+esc(r.at||"")+'</td>'
      +'<td>'+esc(r.action||"")+'</td>'
      +'<td class="ti">'+det+'</td>'
      +'<td class="memo"><input class="hmemo" value="'+esc(r.memo||"").replace(/"/g,"&quot;")+'" placeholder="Note"></td>'
      +'<td class="act"><button class="edit" type="button" data-act="hsave" title="Save note">Save</button>'
      +'<button class="edit" type="button" data-act="hdel" title="Delete this history entry" style="margin-left:4px">Delete</button></td></tr>';
  }).join("");
}
(function(){
  var q=document.getElementById("hq");if(q)q.addEventListener("input",renderHistory);
  var rf=document.getElementById("hrefresh");if(rf)rf.addEventListener("click",loadHistory);
  var tb=document.getElementById("hrows");if(tb)tb.addEventListener("click",function(e){
    var b=e.target.closest("button[data-act]");if(!b)return;var tr=b.closest("tr");if(!tr)return;var id=tr.getAttribute("data-id");
    if(b.getAttribute("data-act")==="hsave"){
      var memo=tr.querySelector(".hmemo").value;
      api("/api/history-save",{method:"POST",body:JSON.stringify({id:id,memo:memo})}).then(function(){toast("Note saved");});
    }else if(b.getAttribute("data-act")==="hdel"){
      if(!confirm("Delete this history entry?"))return;
      api("/api/history-delete",{method:"POST",body:JSON.stringify({id:id})}).then(function(){loadHistory();});
    }
  });
})();
// ===== TM tab: List of TM entries/Search/Edit(EN+JA)/Delete =====
var TMLIST=[], TMCUR="";
function tmDate(d){var m=/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})/.exec(d||"");return m?(m[1]+"-"+m[2]+"-"+m[3]+" "+m[4]+":"+m[5]):(d||"");}
function loadTM(){
  return api("/api/tm-list").then(function(d){
    TMLIST=(d&&d.rows)||[];
    var sel=document.getElementById("tmsel");if(!sel)return;
    sel.innerHTML=TMLIST.map(function(r){
      var lbl=r.name+(r.role==="Main TM"?" [Main]":"")+(r.editable?(r.count!=null?(" /"+r.count+"items"):""):" , bulk update");
      return '<option value="'+esc(r.path)+'"'+(r.editable?"":" data-ro=\"1\"")+'>'+esc(lbl)+'</option>';
    }).join("");
    // Default is the first editable TM
    var firstEditable=TMLIST.filter(function(r){return r.editable;})[0];
    TMCUR=(firstEditable?firstEditable.path:(TMLIST[0]?TMLIST[0].path:""));
    if(TMCUR)sel.value=TMCUR;
    loadTMEntries();
  }).catch(function(){});
}
function curTMrow(){return TMLIST.find(function(r){return r.path===TMCUR;});}
function loadTMEntries(){
  var q=(document.getElementById("tmq")||{}).value||"";
  var info=document.getElementById("tminfo");var row=curTMrow();
  if(info)info.textContent=row?(row.editable?"Editable":"Bulk update (appended at TEP completion)"):"";
  if(!TMCUR){document.getElementById("tmrows").innerHTML="";document.getElementById("tmempty").hidden=false;return;}
  api("/api/tm-entries?tm="+encodeURIComponent(TMCUR)+"&q="+encodeURIComponent(q)).then(function(d){
    var rows=(d&&d.rows)||[];renderTMrows(rows);
  }).catch(function(){renderTMrows([]);});
}
function renderTMrows(rows){
  var tb=document.getElementById("tmrows");var row=curTMrow();var ed=(row&&row.editable);
  document.getElementById("tmcount").textContent=rows.length?(rows.length+" items"):"";
  document.getElementById("tmempty").hidden=rows.length>0;
  tb.innerHTML=rows.map(function(r){
    var act=ed?('<button class="edit" type="button" data-act="tmedit">Edit</button><button class="edit" type="button" data-act="tmdel" style="margin-left:4px">Delete</button>'):'<span class="meta">Bulk update</span>';
    return '<tr data-src="'+esc(r.src)+'" data-tgt="'+esc(r.tgt)+'">'
      +'<td class="ti">'+esc(r.src)+'</td><td class="ti">'+esc(r.tgt)+'</td>'
      +'<td class="meta">'+esc(tmDate(r.changedate))+'</td><td class="act">'+act+'</td></tr>';
  }).join("");
}
function openTmEdit(src,tgt){
  var row=curTMrow();if(!row||!row.editable)return;
  var m=el("div","modal");m.appendChild(el("h2",null,src?"Edit a TM entry":"Add a TM entry"));
  var bd=el("div","bd");
  function fld(label,val){var f=el("div","fld");f.appendChild(el("label",null,label));var ta=el("textarea");ta.value=val||"";f.appendChild(ta);bd.appendChild(f);return ta;}
  var enI=fld("EN (source)",src);var jaI=fld("JA (translation)",tgt);
  m.appendChild(bd);
  var ft=el("div","ft");var ok=el("button","primary",src?"Save":"Add");var c=el("button","ghost","Cancel");
  ok.onclick=function(){
    var body={tm:TMCUR,old_src:src||"",old_tgt:tgt||"",src:enI.value,tgt:jaI.value};
    ok.disabled=true;
    api("/api/tm-save",{method:"POST",body:JSON.stringify(body)}).then(function(r){
      closeOvl();toast(r&&r.ok?"TM updated (backup created)":("Update failed:"+((r&&r.error)||"Unknown")));loadTMEntries();
    }).catch(function(e){ok.disabled=false;toast("Communication error: "+e);});
  };
  c.onclick=closeOvl;ft.appendChild(ok);ft.appendChild(c);m.appendChild(ft);overlay(m);
}
(function(){
  var sel=document.getElementById("tmsel");if(sel)sel.addEventListener("change",function(){TMCUR=sel.value;loadTMEntries();});
  var q=document.getElementById("tmq");if(q)q.addEventListener("input",function(){clearTimeout(window._tmqT);window._tmqT=setTimeout(loadTMEntries,250);});
  var add=document.getElementById("tmaddbtn");if(add)add.addEventListener("click",function(){var row=curTMrow();if(!row||!row.editable){toast("Select an editable TM");return;}openTmEdit("","");});
  var tb=document.getElementById("tmrows");if(tb)tb.addEventListener("click",function(e){
    var b=e.target.closest("button[data-act]");if(!b)return;var tr=b.closest("tr");if(!tr)return;
    var src=tr.getAttribute("data-src"),tgt=tr.getAttribute("data-tgt");
    if(b.getAttribute("data-act")==="tmedit"){openTmEdit(src,tgt);}
    else if(b.getAttribute("data-act")==="tmdel"){
      if(!confirm("Delete this TM entry?\\n"+src+" → "+tgt))return;
      api("/api/tm-delete",{method:"POST",body:JSON.stringify({tm:TMCUR,src:src,tgt:tgt})}).then(function(r){toast(r&&r.ok?"Deleted (backup created)":("Deletion failed:"+((r&&r.error)||"Unknown")));loadTMEntries();});
    }
  });
})();

// ===== Parent tab: Project / TM Match Explorer (substructure kept within each tab) =====
// ===== Parent tab: Project + a project-name tab for each opened article (multiple allowed) =====
var LS_TEP="dtm-tep-tabs";    // [{id,url,title}]
var LS_ACT="dtm-ptab-active"; // "proj" | "tep:<id>" | "demo"
function tepTabs(){try{return JSON.parse(localStorage.getItem(LS_TEP)||"[]")||[];}catch(e){return[];}}
function tepTabsSave(a){try{localStorage.setItem(LS_TEP,JSON.stringify(a));}catch(e){}}
function ptabActive(){try{return localStorage.getItem(LS_ACT)||"proj";}catch(e){return "proj";}}
function ptabActiveSave(v){try{localStorage.setItem(LS_ACT,v);}catch(e){}}
function renderPTabs(){
  var bar=document.getElementById("ptabs");if(!bar)return;
  var act=ptabActive();
  var html='<button class="ptab" data-ptab="proj" type="button" aria-pressed="'+(act==="proj")+'">Project'+(KT.served?'<span class="pop" data-popurl="/" data-popwin="0" title="Open in a separate tab">⧉</span><span class="pop" data-popurl="/" data-popwin="1" title="Open in a separate window">⧈</span>':'')+'</button>';
  var tabs=KT.served?tepTabs():[];
  if(tabs.length){
    tabs.forEach(function(t){var w="tep:"+t.id;
      html+='<button class="ptab" data-ptab="'+esc(w)+'" type="button" aria-pressed="'+(act===w)+'" title="'+esc((t.title||"")+" — analysis and Pre-translation done / work is auto-saved")+'"><span class="lbl">'+esc(t.title||"(Untitled)")+'</span><span class="pop" data-popurl="'+esc(t.url)+'" data-popwin="0" title="Open in a separate tab">⧉</span><span class="pop" data-popurl="'+esc(t.url)+'" data-popwin="1" title="Open in a separate window">⧈</span><span class="x" data-close="'+esc(t.id)+'" title="Close">×</span></button>';});
  } else if(KT.served){
    html+='<button class="ptab" data-ptab="demo" type="button" aria-pressed="'+(act==="demo")+'">TM-Match-Explorer</button>';
  }
  bar.innerHTML=html;
}
function viewIdFor(which){ if(which==="demo")return "tepview-__demo__"; if(which.indexOf("tep:")===0)return "tepview-"+which.slice(4); return ""; }
function ensureView(id,url){
  var box=document.getElementById("tepviews");if(!box||document.getElementById("tepview-"+id))return;
  var v=document.createElement("div");v.id="tepview-"+id;v.className="tepview";v.hidden=true;
  // Hint/Reload/Separate tab/“Save and close” has been moved to the header of the TEP window (inside the iframe). This is the iframe only.
  v.innerHTML='<iframe class="tepframe"></iframe>';
  box.appendChild(v);
  v.querySelector("iframe").src=url;
}
function ensureDemo(){
  var box=document.getElementById("tepviews");if(!box||document.getElementById("tepview-__demo__"))return;
  var v=document.createElement("div");v.id="tepview-__demo__";v.className="tepview";v.hidden=true;
  v.innerHTML='<iframe class="tepframe" src="/explorer"></iframe>';
  box.appendChild(v);
}
// TEP window(iframe, same-origin)exposed to close the current tab via “Save and close” from
window.closeActiveTEP=function(){var a=ptabActive();if(a.indexOf("tep:")===0)closeTEP(a.slice(4));};
function showPTab(which){
  ptabActiveSave(which);
  var proj=document.getElementById("ptab-proj");if(proj)proj.hidden=(which!=="proj");
  if(which==="demo")ensureDemo();
  var box=document.getElementById("tepviews");var tvid=viewIdFor(which);
  if(box)Array.prototype.forEach.call(box.children,function(v){v.hidden=(v.id!==tvid);});
  renderPTabs();
}
function openTEP(id,url,title){
  if(!KT.served)return;
  var tabs=tepTabs(),i=-1;
  tabs.forEach(function(t,k){if(t.id===id)i=k;});
  if(i<0){tabs.push({id:id,url:url,title:title||id});}
  else{tabs[i].url=url; if(title)tabs[i].title=title;}
  tepTabsSave(tabs);
  var ex=document.getElementById("tepview-"+id);
  if(ex){var fr=ex.querySelector("iframe"); if(fr)fr.src=url;}  // Existing views reload to the latest content (reflected after re-running)
  else{ensureView(id,url);}
  showPTab("tep:"+id);
}
function closeTEP(id){
  var tabs=tepTabs().filter(function(t){return t.id!==id;});tepTabsSave(tabs);
  var v=document.getElementById("tepview-"+id);if(v)v.remove();
  if(ptabActive()==="tep:"+id){showPTab(tabs.length?("tep:"+tabs[tabs.length-1].id):"demo");}
  else{renderPTabs();}
}
document.getElementById("ptabs").addEventListener("click",function(e){
  var pop=e.target.closest(".pop");if(pop){e.stopPropagation();var pu=pop.getAttribute("data-popurl")||"/";var pw=pop.getAttribute("data-popwin")==="1";window.open(pu,"_blank",pw?"noopener,popup,width=1200,height=800":"noopener");return;}
  var x=e.target.closest(".x");if(x){e.stopPropagation();closeTEP(x.getAttribute("data-close"));return;}
  var b=e.target.closest(".ptab");if(!b)return;showPTab(b.getAttribute("data-ptab"));
});
// Article “Open” → display in the project-name tab (server mode). file:// stays a separate tab as before.
(function(){var rowsEl=document.getElementById("rows");if(!rowsEl)return;
  rowsEl.addEventListener("click",function(e){
    var a=e.target.closest("a.open");if(!a)return;
    if(KT.served){e.preventDefault();var href=a.getAttribute("href");var m=href.match(/[?&]id=([^&]+)/);var id=m?decodeURIComponent(m[1]):href;openTEP(id,href,a.getAttribute("data-title")||"");}
  });
})();
// Open the intermediate output’s TEP by absolute path (without making it a separate project /article?path= served via)
function tepKey(s){var h=0;for(var i=0;i<(s||"").length;i++){h=(h*31+s.charCodeAt(i))|0;}return "f"+(h>>>0).toString(36);}
function openTEPbyPath(path,label){
  if(!KT.served||!path)return;
  openTEP(tepKey(path),"/article?path="+encodeURIComponent(path),label||path);
}
// Auto-display the article produced by the run in the project-name tab (produced=[{title,html}]）
function openProduced(projName,produced){
  if(!KT.served||!produced||!produced.length)return;
  produced.forEach(function(a){
    var ti=(a&&a.title)||"";var html=(a&&a.html)||"";
    if(!html)return;
    var label=(produced.length>1)?((projName||"")+" ／ "+ti):(projName||ti);
    openTEPbyPath(html,label);
  });
}
function fmtSize(n){if(n==null)return "";if(n<1024)return n+" B";if(n<1048576)return (n/1024).toFixed(1)+" KB";return (n/1048576).toFixed(1)+" MB";}
// “Details”: Expand/collapse a subsection below the project row (work summary + intermediate outputs in the _Details folder)
function toggleDetails(pid,btn){
  var row=document.getElementById("detrow-"+pid),panel=document.getElementById("detpanel-"+pid);
  if(!row||!panel)return;
  var opening=row.hidden;
  row.hidden=!opening;
  if(btn)btn.setAttribute("aria-pressed",opening?"true":"false");
  if(opening){
    panel.innerHTML='<div class="empty">Loading…</div>';
    api("/api/details?id="+encodeURIComponent(pid)).then(function(d){renderDetails(pid,panel,d);})
      .catch(function(e){panel.innerHTML='<div class="empty">Load error: '+esc(String(e))+'</div>';});
  }
}
function renderDetails(pid,panel,d){
  if(!d||!d.ok){panel.innerHTML='<div class="empty">Could not get details'+(d&&d.error?("："+esc(d.error)):"")+'</div>';return;}
  var s=d.summary||{},arts=s.artifacts||[],h='';
  h+='<h3>Work summary</h3><div class="sumline">';
  h+='Status: <b>'+esc(s.status||"-")+'</b> / Source <b>'+(s.sources||0)+'</b> items / Main TM <b>'+esc(s.main_tm||"Not set")+'</b> ／ Product TM <b>'+(s.product_tm?"Yes":"No")+'</b> / Sub TM <b>'+(s.sub_tms||0)+'</b> items';
  if(s.main_tm_path)h+='<br>Main TM: <span class="dpath">'+esc(s.main_tm_path)+'</span>';
  if(s.product_tm_path)h+='<br>Product TM: <span class="dpath">'+esc(s.product_tm_path)+'</span>';
  (s.sub_tms_paths||[]).forEach(function(t){h+='<br>Sub TM: <span class="dpath">'+esc(t)+'</span>';});
  if(s.last_run)h+='<br>Last run: <b>'+esc(s.last_run)+'</b>';
  if(arts.length){var seg=0,mt=0;arts.forEach(function(x){seg+=(x.segs||0);mt+=(x.mt||0);});
    h+='<br>Generated article: <b>'+arts.length+'</b> items (total '+seg+' Segments / of which MT '+mt+'）';}
  h+='</div>';
  h+='<div class="ebar"><span style="color:var(--muted)">Intermediate outputs (_dtm):</span> <span class="dpath">'+esc(d.details_dir||"")+'</span> <button type="button" class="detopen" data-path="'+esc(d.details_dir||"")+'">Open the folder</button></div>';
  if(!d.files||!d.files.length){
    h+='<div class="empty">No intermediate outputs yet. When you Run, the analysis and Pre-translation results (working file and others) are saved here.</div>';
  }else{
    h+='<div class="flist">';
    d.files.forEach(function(f){
      h+='<div class="frow"><span class="fn">';
      h+=f.is_tep?('<a class="tep" data-path="'+esc(f.path)+'">'+esc(f.name)+(f.is_tep?' <span style="font-weight:400;color:var(--muted)">(open and edit)</span>':'')+'</a>'):esc(f.name);
      h+='</span><span class="fm">'+esc(fmtSize(f.size))+(f.mtime?("　"+esc(f.mtime)):"")+'</span>';
      h+='<a class="reveal" data-reveal="'+esc(f.path)+'" title="Open the save location">Open</a></div>';
    });
    h+='</div>';
  }
  panel.innerHTML=h;
}
// “Output”: Select the destination (2_For review / 3_Final / (any folder) then output
function openExportChoice(pid,btn){
  if(!KT.served)return;
  var chosen={mode:"final",dest:"review",path:""};
  var m=el("div","modal");m.appendChild(el("h2",null,"Output"));
  var bd=el("div","bd");
  // --- Output type (3 choices) ---
  bd.appendChild(el("p",null,"Output type:"));
  var mwrap=el("div","fld");
  [["final","(1) Final translation in the same format as the source (TEP result = includes human edits, no TM reference)"],
   ["xliff","(2) Output as XLIFF (one per source file)"],
   ["test","(3) Draft translation with TM and MT → source-format test version (automatic pre-translation only, a pre-edit starting point)"]
  ].forEach(function(o){
    var lab=el("label","toggle2");lab.style.display="block";lab.style.margin="7px 0";
    var r=el("input");r.type="radio";r.name="exmode";r.value=o[0];if(o[0]==="final")r.checked=true;
    lab.appendChild(r);lab.appendChild(document.createTextNode(" "+o[1]));mwrap.appendChild(lab);
    r.onclick=function(){chosen.mode=o[0];};
  });
  bd.appendChild(mwrap);
  // --- Destination ---
  bd.appendChild(el("p",null,"Destination folder:"));
  var info=el("p",null,"Note: the file name is auto-generated ((1)=originalname-ja / (3)=originalname-test / (2)=originalname.xliff). If the same name exists, -2,Append -3… so existing files are not overwritten. The source itself is not overwritten either.");
  info.style.cssText="color:var(--muted);font-size:12px;margin:-4px 0 4px";bd.appendChild(info);
  var wrap=el("div","fld");
  [["review","2_For review (default)"],["final","3_Final"],["other","Select another folder…"]].forEach(function(o){
    var lab=el("label","toggle2");lab.style.display="block";lab.style.margin="7px 0";
    var r=el("input");r.type="radio";r.name="exdest";r.value=o[0];if(o[0]==="review")r.checked=true;
    lab.appendChild(r);lab.appendChild(document.createTextNode(" "+o[1]));wrap.appendChild(lab);
    r.onclick=function(){chosen.dest=o[0];if(o[0]==="other"){openBrowser("dir",chosen.path||"",function(dir){chosen.path=dir;pc.textContent="Select: "+dir;pc.hidden=false;});}};
  });
  bd.appendChild(wrap);
  var pc=el("div","dpath");pc.hidden=true;pc.style.margin="4px 0 0";bd.appendChild(pc);
  m.appendChild(bd);
  var ft=el("div","ft");var go=el("button","primary","Output");
  go.onclick=function(){
    var body={id:pid,mode:chosen.mode};
    if(chosen.dest==="final")body.out_path="3_Final";
    else if(chosen.dest==="other"){if(!chosen.path){toast("Select a folder");return;}body.out_path=chosen.path;}
    else body.out_path="2_For review";
    closeOvl();
    toast("Outputting…");
    api("/api/export",{method:"POST",body:JSON.stringify(body)}).then(function(r){
      if(r&&r.ok){
        var nm=(r.names&&r.names.length)?("："+r.names.join(", ")):"";
        toast("Output done ("+(r.out_dir||"")+"）"+nm);
      }else{toast("Output failed:"+((r&&r.error)||"Unknown error"));}
    }).catch(function(err){toast("Communication error: "+err);});
  };
  ft.appendChild(go);var c=el("button","ghost","Cancel");c.onclick=closeOvl;ft.appendChild(c);
  m.appendChild(ft);overlay(m);
}
// Initialize: Restore tabs and show the active one
(function(){ renderPTabs();
  var tabs=KT.served?tepTabs():[]; tabs.forEach(function(t){ensureView(t.id,t.url);});
  var act=ptabActive();
  if(act.indexOf("tep:")===0 && !tabs.some(function(t){return "tep:"+t.id===act;}))act="proj";
  if(act==="demo"&&!KT.served)act="proj";
  showPTab(act);
})();

// ===== TM backup (manual-confirm style, no automatic writes) =====
var BKCFG={enabled:false,freq:"never",last:"",dir:""}, BKTARGETS=[];
function bkLoad(){
  if(!KT.served)return;
  api("/api/backup-config").then(function(r){
    if(!r||!r.ok)return;
    BKCFG=r.cfg||BKCFG; BKTARGETS=r.targets||[];
    var on=document.getElementById("bkon");if(on)on.checked=!!BKCFG.enabled;
    var fq=document.getElementById("bkfreq");if(fq)fq.value=BKCFG.freq||"never";
    var ls=document.getElementById("bklast");if(ls)ls.textContent=(BKCFG.last?("Last: "+BKCFG.last):"Not done")+"/ target "+BKTARGETS.length+" TMs";
  }).catch(function(){});
}
function bkSaveCfg(){
  var on=document.getElementById("bkon"), fq=document.getElementById("bkfreq");
  api("/api/backup-config",{method:"POST",body:JSON.stringify({enabled:!!(on&&on.checked),freq:(fq?fq.value:"never")})})
    .then(function(r){if(r&&r.ok){BKCFG=r.cfg;bkLoad();}}).catch(function(){});
}
function bkRunPick(){
  // Confirm the destination in the native dialog (default = last folder) → run backup
  pick("dir",false).then(function(r){
    var dir="";
    if(r&&r.available===false){toast("Available only in server mode");return;}
    if(r&&r.paths&&r.paths.length)dir=r.paths[0];
    if(!dir)return;
    toast("Backing up… (target "+BKTARGETS.length+" TMs)");
    api("/api/backup-run",{method:"POST",body:JSON.stringify({dir:dir})}).then(function(d){
      if(d&&d.ok){toast("Backup complete: "+(d.copied||[]).length+" TMs → "+d.folder);bkLoad();}
      else{toast("Backup failed:"+((d&&d.error)||"Unknown"));}
    }).catch(function(err){toast("Communication error: "+err);});
  }).catch(function(err){toast("Selection error: "+err);});
}
(function(){
  var on=document.getElementById("bkon");if(on)on.addEventListener("change",bkSaveCfg);
  var fq=document.getElementById("bkfreq");if(fq)fq.addEventListener("change",bkSaveCfg);
  var nb=document.getElementById("bknow");if(nb)nb.addEventListener("click",bkRunPick);
})();
// At startup: If due, confirm creation (not created automatically)
function bkMaybePrompt(){
  if(!KT.served)return;
  api("/api/backup-config").then(function(r){
    if(!r||!r.ok||!r.due)return;
    BKCFG=r.cfg||BKCFG; BKTARGETS=r.targets||[];
    if(confirm("Time for a TM backup (last: "+(BKCFG.last||"Not done")+"）。\n target "+BKTARGETS.length+" Back up the TMs now?\n (choose the destination in the next dialog)"))
      bkRunPick();
  }).catch(function(){});
}

// ===== Cloud(OneDrive)TM: Save to the specified folder/load from (per file or folder) =====
var CLOUDDIR="", CLOUDTMX=[];
// Create/For the edit dialog: Let the user pick a .tmx in the cloud folder via an inline select, onPick(path) return as
function cloudInline(cbox,onPick){
  api("/api/cloud-config").then(function(r){
    if(!r||!r.ok||!r.cloud_dir){toast("Cloud TM folder not set (set it in the TM tab)");return;}
    var list=r.tmx||[];if(!list.length){toast("No .tmx in the cloud");return;}
    cbox.innerHTML="";var sel=el("select");var o0=el("option",null,"(Select from cloud)");o0.value="";sel.appendChild(o0);
    list.forEach(function(t){var o=el("option",null,t.name);o.value=t.path;sel.appendChild(o);});
    sel.onchange=function(){if(sel.value)onPick(sel.value);};
    cbox.appendChild(sel);
  }).catch(function(e){toast("Communication error: "+e);});
}
function cloudLoad(){
  if(!KT.served)return;
  api("/api/cloud-config").then(function(r){
    if(!r||!r.ok)return;
    CLOUDDIR=r.cloud_dir||""; CLOUDTMX=r.tmx||[];
    var e=document.getElementById("clouddir");if(e)e.textContent=CLOUDDIR?(CLOUDDIR+"（"+CLOUDTMX.length+" TMs)"):"(Not set)";
  }).catch(function(){});
}
function cloudSetDir(){
  pick("dir",false).then(function(r){
    if(r&&r.available===false){toast("Available only in server mode");return;}
    var dir=(r&&r.paths&&r.paths.length)?r.paths[0]:"";if(!dir)return;
    api("/api/cloud-config",{method:"POST",body:JSON.stringify({cloud_dir:dir})}).then(function(d){
      if(d&&d.ok){toast("Cloud TM folder set");cloudLoad();}
      else{toast("Setting failed:"+((d&&d.error)||"Unknown"));}
    }).catch(function(err){toast("Communication error: "+err);});
  }).catch(function(err){toast("Selection error: "+err);});
}
function cloudCopy(src,dst,folder,label,after){
  api("/api/tm-copy",{method:"POST",body:JSON.stringify({src:src,dst_dir:dst,folder:!!folder,label:label})}).then(function(d){
    if(d&&d.ok){toast("Cloud"+label+"Done: "+(d.copied||[]).length+" TMs");cloudLoad();if(after)after();}
    else{toast("Cloud"+label+"Failed:"+((d&&d.error)||"Unknown"));}
  }).catch(function(err){toast("Communication error: "+err);});
}
function openCloud(){
  if(!CLOUDDIR){toast("Specify the cloud TM folder first with “Change”");return;}
  const sh=modalShell("Cloud TM operations");
  sh.bd.appendChild(el("div","hint","Cloud TM folder: "+CLOUDDIR+"(Assumes a OneDrive shared folder. Syncing is left to OneDrive)"));
  function row(label,hint,fn){const f=el("div","fld");const b=el("button","primary",label);b.style.alignSelf="flex-start";b.onclick=fn;f.appendChild(b);if(hint)f.appendChild(el("div","hint",hint));return f;}
  // Save: Selected TM → cloud
  sh.bd.appendChild(row("Save the selected TM to the cloud","The TM selected in the TM tab ("+((window.TMCUR&&TMCUR.split(/[\\\\/]/).pop())||"Not selected")+") copy to the cloud folder (overwrite).",function(){
    if(!window.TMCUR){toast("Select a TM in the TM tab");return;}
    cloudCopy(TMCUR, CLOUDDIR, false, "Save");
  }));
  // Save: Local folder → cloud (per folder)
  sh.bd.appendChild(row("Save the whole folder to the cloud","Copy all .tmx in the chosen folder to the cloud (overwrite).",function(){
    pick("dir",false).then(function(r){var dir=(r&&r.paths&&r.paths.length)?r.paths[0]:"";if(!dir)return;cloudCopy(dir, CLOUDDIR, true, "Save");}).catch(function(err){toast("Selection error: "+err);});
  }));
  // Load: Cloud .tmx → local folder
  const lf=el("div","fld");lf.appendChild(el("label",null,"Load from cloud (select a .tmx → copy to the destination folder)"));
  const sel=el("select");(CLOUDTMX.length?CLOUDTMX:[{name:"(No .tmx in the cloud)",path:""}]).forEach(function(t){const o=el("option",null,t.name);o.value=t.path;sel.appendChild(o);});lf.appendChild(sel);
  const rb=el("button","primary","Load this file");rb.style.alignSelf="flex-start";
  rb.onclick=function(){const sp=sel.value;if(!sp){toast("No .tmx in the cloud");return;}pick("dir",false).then(function(r){var dir=(r&&r.paths&&r.paths.length)?r.paths[0]:"";if(!dir)return;cloudCopy(sp, dir, false, "Load");}).catch(function(err){toast("Selection error: "+err);});};
  lf.appendChild(rb);sh.bd.appendChild(lf);
  // Load: Entire cloud folder → local folder
  sh.bd.appendChild(row("Load the whole folder","Copy all .tmx in the cloud folder to a chosen local folder.",function(){
    pick("dir",false).then(function(r){var dir=(r&&r.paths&&r.paths.length)?r.paths[0]:"";if(!dir)return;cloudCopy(CLOUDDIR, dir, true, "Load");}).catch(function(err){toast("Selection error: "+err);});
  }));
  const close=el("button","ghost","Close");close.onclick=closeOvl;
  sh.ft.appendChild(close);sh.m.appendChild(sh.ft);overlay(sh.m);
}
(function(){
  var cs=document.getElementById("cloudset");if(cs)cs.addEventListener("click",cloudSetDir);
  var cb=document.getElementById("cloudbtn");if(cb)cb.addEventListener("click",openCloud);
})();

if(KT.served){document.body.classList.add("served");var _tw=document.getElementById("toolswrap");if(_tw)_tw.hidden=false;var _tabs=document.getElementById("tabs");if(_tabs)_tabs.hidden=false;refresh();bkMaybePrompt();}
</script></body></html>"""
    uscfg = json.dumps(uistate or {}, ensure_ascii=False)
    ushim = UISTATE_SHIM if served else ""
    return (tpl.replace("__DATA__", data).replace("__COLS__", colmeta)
               .replace("__KTCFG__", ktcfg).replace("__VER__", VERSION)
               .replace("__UISTATE__", uscfg).replace("__UISTATE_SHIM__", ushim))

if a.cmd == "add":
    if not a.html:
        ap.error("--html required")
    t, s, m = meta_from_todo(a.html)
    upsert(projects, a.html, title=a.title or t, source=a.source or s,
           mt=a.mt if a.mt is not None else m, segs=a.segs)
    save(a.store, projects)
    print("registered:", a.html)

elif a.cmd == "add-batch":
    if not a.combined or not os.path.exists(a.combined):
        ap.error("--combined <combined.mt-todo.json> required")
    data = json.load(open(a.combined, encoding="utf-8-sig"))
    n = 0
    for art in data.get("articles", []):
        html = art.get("html", "")
        if not html:
            continue
        upsert(projects, html, title=art.get("title"), source=art.get("source"),
               segs=art.get("segs"), mt=art.get("mt"))
        n += 1
    save(a.store, projects)
    print("registered %d project(s) from batch" % n)

elif a.cmd == "create":
    pid = make_id(projects)
    projects.append({
        "id": pid, "type": "project", "name": a.name or pid, "status": "Created",
        "sources": [], "main_tm": "", "product_tm": "", "sub_tms": [],
        "created": now(), "updated": now(),
    })
    save(a.store, projects)
    print(pid)

elif a.cmd == "add-source":
    p = find_by_id(projects, a.id)
    if not p or not a.path:
        print("ERROR: project not found or --path missing")
    else:
        p.setdefault("sources", []).append({"kind": (a.kind or "file"), "path": a.path})
        p["updated"] = now(); save(a.store, projects)
        print("added source (%s): %s" % (a.kind, a.path))

elif a.cmd == "set-main-tm":
    p = find_by_id(projects, a.id)
    if not p:
        print("ERROR: project not found")
    else:
        p["main_tm"] = a.path; p["updated"] = now(); save(a.store, projects)
        print("main TM set:", a.path)

elif a.cmd == "set-product-tm":
    p = find_by_id(projects, a.id)
    if not p:
        print("ERROR: project not found")
    else:
        p["product_tm"] = a.path; p["updated"] = now(); save(a.store, projects)
        print("product TM set:", a.path or "(cleared)")

elif a.cmd == "add-sub-tm":
    p = find_by_id(projects, a.id)
    if not p or not a.path:
        print("ERROR: project not found or --path missing")
    else:
        p.setdefault("sub_tms", []).append(a.path); p["updated"] = now(); save(a.store, projects)
        print("sub TM added:", a.path)

elif a.cmd == "new-tm":
    if not a.path:
        print("ERROR: --path required")
    elif os.path.exists(a.path):
        print("already exists:", a.path)
    else:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(a.path)), exist_ok=True)
            open(a.path, "w", encoding="utf-8", newline="\n").write(EMPTY_TMX)
            print("created empty TMX:", a.path)
        except Exception as e:
            print("ERROR creating TMX:", e)

elif a.cmd == "show":
    p = find_by_id(projects, a.id)
    if not p:
        print("ERROR: project not found:", a.id)
    else:
        print("  Project: %s  [%s]  id=%s" % (p.get("name", ""), p.get("status", ""), p.get("id", "")))
        srcs = p.get("sources", [])
        print("  Source: %d items" % len(srcs))
        for i, s in enumerate(srcs, 1):
            print("    %d. (%s) %s" % (i, s.get("kind", ""), s.get("path", "")))
        print("  Main TM: %s" % (p.get("main_tm", "") or "(Not set)"))
        print("  Product TM: %s" % (p.get("product_tm", "") or "(Not set)"))
        subs = p.get("sub_tms", [])
        print("  Sub TM: %d items" % len(subs))
        for i, s in enumerate(subs, 1):
            print("    %d. %s" % (i, s))
        print("  Output destination: %s" % (p.get("out_dir", "") or "(Not set)"))
        print("  Assignee: %s" % (p.get("assignee", "") or "(Not set)"))
        print("  Due date  : %s" % (p.get("due", "") or "(Not set)"))
        print("  Note  : %s" % (p.get("memo", "") or ""))

elif a.cmd == "srcs":
    p = find_by_id(projects, a.id)
    s = p.get("sources", []) if p else []
    if not s:
        print("   (No source added)")
    else:
        for i, x in enumerate(s, 1):
            print("   %d. (%s) %s" % (i, x.get("kind", ""), x.get("path", "")))

elif a.cmd == "subs":
    p = find_by_id(projects, a.id)
    s = p.get("sub_tms", []) if p else []
    if not s:
        print("   (No Sub TM added)")
    else:
        for i, x in enumerate(s, 1):
            print("   %d. %s" % (i, x))

elif a.cmd == "undo-source":
    p = find_by_id(projects, a.id)
    if p and p.get("sources"):
        rm = p["sources"].pop(); p["updated"] = now(); save(a.store, projects)
        print("Cancel(Source):", rm.get("path", ""))
    else:
        print("No source to remove")

elif a.cmd == "undo-sub-tm":
    p = find_by_id(projects, a.id)
    if p and p.get("sub_tms"):
        rm = p["sub_tms"].pop(); p["updated"] = now(); save(a.store, projects)
        print("Cancel(Sub TM):", rm)
    else:
        print("No Sub TM to remove")

elif a.cmd == "set-outdir":
    p = find_by_id(projects, a.id)
    if p:
        p["out_dir"] = a.path; p["updated"] = now(); save(a.store, projects)
        print("Output destination:", a.path)
    else:
        print("ERROR: project not found")

elif a.cmd == "set-assignee":
    p = find_by_id(projects, a.id)
    if p:
        p["assignee"] = a.assignee; p["updated"] = now(); save(a.store, projects)
        print("Assignee:", a.assignee)
    else:
        print("ERROR: project not found")

elif a.cmd == "list":
    ps = ordered(projects)
    if a.active:
        ps = [p for p in ps if p.get("status") != "Done"]
    if a.status:
        ps = [p for p in ps if p.get("status") == a.status]
    if not ps:
        print("  (No matching projects)")
    else:
        for i, p in enumerate(ordered(projects), 1):
            if p not in ps:
                continue
            info = []
            if p.get("type") == "project":
                info.append("Source %d" % len(p.get("sources", [])))
                info.append("Sub TM %d" % len(p.get("sub_tms", [])))
            if p.get("segs") is not None: info.append("seg %s" % p["segs"])
            if p.get("mt") is not None:   info.append("MT %s" % p["mt"])
            extra = []
            if p.get("due"):  extra.append("Due date %s" % p["due"])
            if p.get("memo"): extra.append("memo:%s" % (p["memo"][:20]))
            nm = (p.get("title") or p.get("name") or "")
            print("  [%2d] %-5s %-26s %s  %s  %s"
                  % (i, p.get("status", ""), nm[:26],
                     p.get("updated", ""), " ".join(info), " ".join(extra)))

elif a.cmd == "get":
    ps = ordered(projects)
    if 1 <= a.index <= len(ps):
        print(ps[a.index - 1].get("html", ""))

elif a.cmd == "set-status":
    ps = ordered(projects)
    if 1 <= a.index <= len(ps) and a.status:
        ps[a.index - 1]["status"] = a.status
        save(a.store, projects)
        print("status set:", a.status)
    else:
        print("invalid index/status")

elif a.cmd == "set-memo":
    if a.id:
        p = find_by_id(projects, a.id)
        if p: p["memo"] = a.memo or ""; p["updated"] = now(); save(a.store, projects); print("memo set")
        else: print("ERROR: project not found")
    else:
        ps = ordered(projects)
        if 1 <= a.index <= len(ps):
            ps[a.index - 1]["memo"] = a.memo or ""; save(a.store, projects); print("memo set")
        else: print("invalid index")

elif a.cmd == "set-due":
    if a.id:
        p = find_by_id(projects, a.id)
        if p: p["due"] = a.due or ""; p["updated"] = now(); save(a.store, projects); print("due set")
        else: print("ERROR: project not found")
    else:
        ps = ordered(projects)
        if 1 <= a.index <= len(ps):
            ps[a.index - 1]["due"] = a.due or ""; save(a.store, projects); print("due set")
        else: print("invalid index")

elif a.cmd == "remove":
    ps = ordered(projects)
    if 1 <= a.index <= len(ps):
        tgt = ps[a.index - 1]
        if a.delete_file:
            for f in (tgt.get("html", ""), tgt.get("html", "") + ".mt-todo.json"):
                try:
                    if f and os.path.exists(f):
                        os.remove(f)
                except Exception as e:
                    print("WARN: could not delete", f, e)
        projects = [p for p in projects if p is not tgt]
        save(a.store, projects)
        print("removed" + (" (+file deleted)" if a.delete_file else ""))
    else:
        print("invalid index")

elif a.cmd == "idof":
    # print the id of the N-th listed row, but only if it is a saved project definition
    ps = ordered(projects)
    if 1 <= a.index <= len(ps) and ps[a.index - 1].get("type") == "project":
        print(ps[a.index - 1].get("id", ""))

elif a.cmd == "run":
    res = run_project(projects, a.store, a.id, out_path=a.path, engine=a.engine,
                      template=a.template, cache_dir=a.cache_dir, log=print)
    if not res.get("ok"):
        print("ERROR:", res.get("error")); sys.exit(res.get("rc") or 1)
    print("DONE. Registered %d articles. combined mt-todo: %s"
          % (res.get("registered", 0), res.get("combined", "")))

elif a.cmd == "export":
    _mode = (a.mode or "final").lower()
    if _mode == "legacy-tm":
        res = export_project(projects, a.store, a.id, out_path=a.path, cache_dir=a.cache_dir,
                             mark_missing=a.mark_missing, log=print)
    else:
        res = export_tep_project(projects, a.store, a.id, mode=_mode, out_path=a.path, log=print)
    if not res.get("ok"):
        print("ERROR:", res.get("error")); sys.exit(res.get("rc") or 1)
    print("DONE. Output(%s):" % _mode, res.get("out_dir", ""),
          "／", ", ".join(res.get("names", []) or []) if res.get("names") else "")

elif a.cmd == "reinsert-json":
    out = a.out or (os.path.splitext(a.xliff)[0] + "_JA.json")
    res = reinsert_json(a.xliff, a.uidmap, out, json_path=a.path, confirmed_only=a.confirmed_only)
    if not res.get("ok"):
        print("ERROR:", res.get("error")); sys.exit(1)
    print("DONE. Translated JSON:", res["out"], "(applied %d / filled %s）"
          % (res["applied"], res.get("filled")))

elif a.cmd == "dashboard":
    out = a.out or os.path.join(HERE, "_projects.html")
    open(out, "w", encoding="utf-8", newline="\n").write(dashboard_html(projects))
    print(out)

elif a.cmd == "serve":
    import http.server, socket, webbrowser, secrets, urllib.parse, urllib.request, subprocess

    TOKEN = secrets.token_urlsafe(16)
    STORE = a.store
    TERMSTORE = a.term_store or default_term_store()
    ENGINE, TEMPLATE, CACHE = a.engine, a.template, (a.cache_dir or read_cfg().get("CACHE", ""))
    try:
        import tkinter as _tkcheck  # noqa: F401
        HAS_TK = True
    except Exception:
        HAS_TK = False

    def pick_native(kind, multiple):
        """Open the native Windows file/folder dialog; return {available, paths}."""
        if not HAS_TK:
            return {"available": False, "paths": []}
        try:
            r = subprocess.run([sys.executable, "-c", TK_PICK, kind, "1" if multiple else "0"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", timeout=600)
        except Exception as e:
            return {"available": True, "paths": [], "error": str(e)}
        if r.returncode == 2:
            return {"available": False, "paths": []}
        paths = [ln for ln in (r.stdout or "").splitlines() if ln.strip()]
        return {"available": True, "paths": paths}

    def new_tmx_native():
        """Choose a destination in the native save dialog, create a new empty TMX, and return it."""
        if not HAS_TK:
            return {"available": False}
        try:
            r = subprocess.run([sys.executable, "-c", TK_SAVE_TMX],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", timeout=600)
        except Exception as e:
            return {"available": True, "error": str(e)}
        if r.returncode == 2:
            return {"available": False}
        path = (r.stdout or "").strip()
        if not path:
            return {"available": True, "path": ""}   # Cancel
        if not path.lower().endswith(".tmx"):
            path += ".tmx"
        try:
            if not os.path.exists(path):
                open(path, "w", encoding="utf-8", newline="\n").write(EMPTY_TMX)
            return {"available": True, "ok": True, "path": path}
        except Exception as e:
            return {"available": True, "ok": False, "error": str(e)}

    def browse_roots():
        cfg = read_cfg(); seen = []; out = []
        def add(name, path):
            if path and os.path.isdir(path):
                ap_ = os.path.abspath(path)
                if ap_ not in seen:
                    seen.append(ap_); out.append({"name": name, "path": ap_})
        for key, label in (("UNIV", "University TM"), ("PROD", "Product TM")):
            v = cfg.get(key, "")
            if v:
                add(label + " ’s location", os.path.dirname(v))
        add("Source/Work", cfg.get("SDIR", "") or cfg.get("SRC", ""))
        add("Output", cfg.get("ODIR", ""))
        add("CAT tool", os.path.abspath(os.path.join(HERE, "..")))
        add("Home", os.path.expanduser("~"))
        return out

    def list_dir(d, kind):
        d = os.path.abspath(d) if d else (browse_roots()[0]["path"] if browse_roots() else os.path.expanduser("~"))
        dirs, files = [], []
        try:
            for name in sorted(os.listdir(d), key=str.lower):
                full = os.path.join(d, name)
                try:
                    isdir = os.path.isdir(full)
                except OSError:
                    continue
                if isdir:
                    dirs.append({"name": name, "path": full})
                else:
                    low = name.lower()
                    _EXT = {"tmx": (".tmx",), "source": (".mdx", ".md"),
                            "xliff": (".xliff", ".xlf"), "html": (".html", ".htm"),
                            "json": (".json", ".jsonl")}
                    exts = _EXT.get(kind)
                    if exts and not low.endswith(exts):
                        continue
                    files.append({"name": name, "path": full})
        except Exception as e:
            return {"error": str(e), "dir": d}
        parent = os.path.dirname(d)
        if parent == d:
            parent = ""
        return {"dir": d, "parent": parent, "dirs": dirs, "files": files, "roots": browse_roots()}

    def _reskin_article(content, p):
        """An optional (old) working file(HTML)re-skin to the latest template and return (SEG data reused).
        This lets articles generated with an old template always display in the latest UI. None on failure."""
        import re as _re
        def _bal(s, j):
            depth = 0; k = j; instr = False; esc = False; q = ''
            while k < len(s):
                c = s[k]
                if instr:
                    if esc: esc = False
                    elif c == '\\': esc = True
                    elif c == q: instr = False
                else:
                    if c == '"' or c == "'": instr = True; q = c
                    elif c == '[': depth += 1
                    elif c == ']':
                        depth -= 1
                        if depth == 0: return k
                k += 1
            return -1
        def _seg_span(s):
            i = s.find("const SEG = [")
            if i < 0: return (None, -1, -1)
            j = s.find("[", i); e = _bal(s, j)
            if e < 0: return (None, -1, -1)
            return (s[j:e + 1], i, e)
        try:
            seg, _si, _se = _seg_span(content)
            if not seg:
                return None
            tpl_path = TEMPLATE or os.path.join(HERE, "TM-Match-Explorer-demo.html")
            tpl = open(tpl_path, encoding="utf-8").read()
            tseg, ti, te = _seg_span(tpl)
            if tseg is None:
                return None
            semi = tpl.find(";", te)
            if semi < 0:
                return None
            out = tpl[:ti] + "const SEG = " + seg + tpl[semi:]
            title = (p.get("title") or p.get("name") or "") if p else ""
            out = out.replace('DomoStats Connector <span class="demoflag">DEMO</span>', _html.escape(title))
            mm = _re.search(r"const META = ([\s\S]*?);\s*/\*__META__\*/", content)
            if mm:
                meta_js = mm.group(1)
            else:
                pp = p or {}
                meta = {"source": {"name": os.path.basename(pp.get("source", "")), "path": pp.get("source", "")},
                        "output": {"name": os.path.basename(pp.get("html", "")), "path": pp.get("html", "")},
                        "tms": [], "project": {"name": pp.get("project", ""), "detail": ""}, "generated": ""}
                meta_js = json.dumps(meta, ensure_ascii=False)
            out = _re.sub(r"const META = [\s\S]*?;\s*/\*__META__\*/",
                          lambda m: "const META = " + meta_js + ";  /*__META__*/", out, count=1)
            return out
        except Exception:
            return None

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # quiet

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False)
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _auth(self):
            return self.headers.get("X-KT-Token", "") == TOKEN

        def _host_ok(self):
            """Guard against DNS rebinding: Host allows loopback only (empty is permitted = curl, etc.)."""
            h = (self.headers.get("Host", "") or "").strip()
            if not h:
                return True
            host = h.rsplit(":", 1)[0].strip().strip("[]").lower()
            return host in ("127.0.0.1", "localhost", "::1")

        def _serve_article(self, rid):
            """Serve a registered artifact HTML over http with the KT token injected,
            so its term pane can call /api/* (file:// Not possible when served). Limited to registered html.
            the content uses the generated .html**As-is**Serve it (no re-skinning = exactly matches the file)."""
            p = find_by_row_id(load(STORE), rid)
            hp = p.get("html", "") if p else ""
            if not (hp and os.path.isfile(hp)):
                self._send(404, {"error": "article not found"}); return
            try:
                content = open(hp, encoding="utf-8").read()
            except Exception as e:
                self._send(404, {"error": str(e)}); return
            kt = {"served": True, "token": TOKEN,
                  "doc": p.get("title", ""), "project": p.get("project", ""),
                  "pid": (p.get("id", "") if p else "")}
            self._send(200, _full_page(kt, STORE, content), "text/html; charset=utf-8")

        def _serve_article_path(self, path):
            """The working file of the intermediate output(HTML)serve by absolute path.
            the content uses the generated .html**As-is**Serve (only the KT token is added = exactly matches the file).
            Limited to paths under a known project root or the old Domo Translation Manager-out (safety measure)."""
            if not path:
                self._send(404, {"error": "article not found"}); return
            path = os.path.abspath(path)
            if not (os.path.isfile(path) and path.lower().endswith(".html")):
                self._send(404, {"error": "article not found"}); return
            projs = load(STORE)
            owner = None; art = None
            for pr in projs:
                for a in (pr.get("artifacts") or []):
                    if a.get("html") and os.path.abspath(a["html"]) == path:
                        owner = pr; art = a; break
                if owner:
                    break
            roots = []
            for pr in projs:
                s0 = _first_source_path(pr)
                if s0:
                    roots.append(os.path.abspath(project_root_for(s0)))
            roots.append(os.path.abspath(os.path.join(HERE, "..", "Domo Translation Manager-out")))
            allowed = any(r and (path == r or path.startswith(r + os.sep)) for r in roots)
            if not allowed:
                self._send(403, {"error": "forbidden"}); return
            try:
                content = open(path, encoding="utf-8").read()
            except Exception as e:
                self._send(404, {"error": str(e)}); return
            pseudo = {"title": (art.get("title") if art else
                                os.path.splitext(os.path.basename(path))[0]),
                      "name": (owner.get("name") if owner else ""),
                      "source": (art.get("source") if art else ""),
                      "html": path,
                      "project": (owner.get("name") if owner else "")}
            # Default search target for Concordance = The TM of the project this article belongs to (Main/Sub/Product）
            kt_tms = []
            if owner:
                _seen = set()
                for _p in ([owner.get("main_tm", ""), owner.get("product_tm", "")] + list(owner.get("sub_tms") or [])):
                    if _p and os.path.abspath(_p).lower() not in _seen and os.path.isfile(_p):
                        _seen.add(os.path.abspath(_p).lower())
                        kt_tms.append({"path": os.path.abspath(_p), "name": os.path.basename(_p)})
            kt = {"served": True, "token": TOKEN,
                  "doc": pseudo.get("title", ""), "project": pseudo.get("project", ""),
                  "pid": (owner.get("id", "") if owner else ""),
                  "tms": kt_tms}
            self._send(200, _full_page(kt, STORE, content), "text/html; charset=utf-8")

        def do_GET(self):
            if not self._host_ok():
                self._send(403, {"error": "bad host"}); return
            u = urllib.parse.urlparse(self.path)
            if u.path.startswith("/fonts/"):
                # Serve bundled fonts (no external CDN). Prevents traversal with basename-only + an extension whitelist.
                fn = os.path.basename(urllib.parse.unquote(u.path[7:]))
                if fn and (fn.endswith(".woff2") or fn.endswith(".css")):
                    fp = os.path.join(HERE, "fonts", fn)
                    if os.path.isfile(fp):
                        ctype = "font/woff2" if fn.endswith(".woff2") else "text/css; charset=utf-8"
                        try:
                            data = open(fp, "rb").read()
                            self.send_response(200)
                            self.send_header("Content-Type", ctype)
                            self.send_header("Content-Length", str(len(data)))
                            self.send_header("Cache-Control", "public, max-age=604800")
                            self.end_headers(); self.wfile.write(data); return
                        except Exception:
                            pass
                self._send(404, {"error": "not found"}); return
            if u.path in ("/", "/index.html"):
                self._send(200, dashboard_html(load(STORE), served=True, token=TOKEN,
                                               uistate=load_uistate(STORE)),
                           "text/html; charset=utf-8")
                return
            if u.path == "/article":
                q = urllib.parse.parse_qs(u.query)
                pth = q.get("path", [""])[0]
                if pth:
                    self._serve_article_path(pth)
                else:
                    self._serve_article(q.get("id", [""])[0])
                return
            if u.path == "/explorer":
                # Default display of the TM-Match-Explorer parent tab: Empty translation / summary (when there is no project)
                import re as _re
                tpl = TEMPLATE or os.path.join(HERE, "TM-Match-Explorer-demo.html")
                try:
                    content = open(tpl, encoding="utf-8").read()
                except Exception as e:
                    self._send(404, {"error": str(e)}); return
                # Empty the demo data (SEG=[], minimal META) = empty translation/Show the summary
                content = _re.sub(r"const SEG = \[[\s\S]*?\n\];", "const SEG = [];", content, count=1)
                _meta = {"source": {"name": "", "path": ""}, "output": {"name": "", "path": ""},
                         "tms": [], "project": {"name": "", "detail": ""}, "generated": "", "runMT": True,
                         "useNotapproved": True}
                content = _re.sub(r"const META = [\s\S]*?;\s*/\*__META__\*/",
                                  "const META = " + json.dumps(_meta, ensure_ascii=False) + ";  /*__META__*/",
                                  content, count=1)
                content = content.replace('DomoStats Connector <span class="demoflag">DEMO</span>', "(No project selected)")
                kt = {"served": True, "token": TOKEN, "doc": "", "project": "", "pid": "", "tms": []}
                self._send(200, _full_page(kt, STORE, content),
                           "text/html; charset=utf-8")
                return
            if u.path.startswith("/api/"):
                if not self._auth():
                    self._send(403, {"error": "forbidden"}); return
                if u.path == "/api/projects":
                    self._send(200, {"rows": build_rows(load(STORE), served=True)}); return
                if u.path == "/api/history":
                    self._send(200, {"rows": list(reversed(load_history(STORE)))}); return
                if u.path == "/api/details":
                    q = urllib.parse.parse_qs(u.query)
                    self._send(200, project_details(load(STORE), q.get("id", [""])[0])); return
                if u.path == "/api/browse":
                    q = urllib.parse.parse_qs(u.query)
                    self._send(200, list_dir(q.get("dir", [""])[0], q.get("kind", ["source"])[0])); return
                if u.path == "/api/terms":
                    q = urllib.parse.parse_qs(u.query)
                    seg = q.get("seg", [""])[0]
                    terms = load_terms(TERMSTORE)
                    self._send(200, {"rows": (terms_for_segment(terms, seg) if seg else terms)}); return
                if u.path == "/api/tm-list":
                    _wc = (urllib.parse.parse_qs(u.query).get("count", ["1"])[0] != "0")  # count=0 skips count calculation (for the dialog, instant response)
                    self._send(200, {"rows": tm_list_rows(load(STORE), with_count=_wc)}); return
                if u.path == "/api/tm-entries":
                    import tm_io
                    q = urllib.parse.parse_qs(u.query)
                    tm = q.get("tm", [""])[0]
                    if os.path.abspath(tm).lower() not in _tm_known_paths(load(STORE)):
                        self._send(403, {"error": "unknown TM"}); return
                    try:
                        rows = tm_io.search(tm, q.get("q", [""])[0], int(q.get("limit", ["500"])[0] or 500), *_tmx_langs(tm))
                        self._send(200, {"ok": True, "rows": rows})
                    except Exception as e:
                        self._send(200, {"ok": False, "error": str(e), "rows": []})
                    return
                if u.path == "/api/conc-status":
                    import tm_concordance
                    q = urllib.parse.parse_qs(u.query)
                    known = _tm_known_paths(load(STORE)); cd = _conc_cache_dir()
                    out = []
                    for tm in (q.get("tms", [""])[0] or "").split("\n"):
                        tm = tm.strip()
                        if not tm or os.path.abspath(tm).lower() not in known:
                            continue
                        out.append({"path": os.path.abspath(tm), "name": os.path.basename(tm),
                                    "built": tm_concordance.is_built(tm, cd)})
                    self._send(200, {"rows": out}); return
                if u.path == "/api/conc-search":
                    import tm_concordance
                    q = urllib.parse.parse_qs(u.query)
                    known = _tm_known_paths(load(STORE))
                    tms = [t.strip() for t in (q.get("tms", [""])[0] or "").split("\n")
                           if t.strip() and os.path.abspath(t.strip()).lower() in known]
                    res = tm_concordance.search(
                        tms, q.get("q", [""])[0], q.get("field", ["both"])[0],
                        q.get("case", ["0"])[0] == "1", q.get("regex", ["0"])[0] == "1",
                        q.get("mode", ["and"])[0], int(q.get("limit", ["300"])[0] or 300),
                        _conc_cache_dir())
                    self._send(200, res); return
                if u.path == "/api/load-edits":
                    q = urllib.parse.parse_qs(u.query)
                    art = q.get("art", [""])[0] or "untitled"
                    safe = ("".join(("_" if c in '\\/:*?"<>|' else c) for c in art)[:120]) or "untitled"
                    fp = os.path.join(os.path.dirname(os.path.abspath(STORE)), "_wip", safe + ".json")
                    if os.path.isfile(fp):
                        try:
                            rec = json.load(open(fp, encoding="utf-8"))
                            self._send(200, {"ok": True, "edits": rec.get("edits", {}),
                                             "confirms": rec.get("confirms", {}),
                                             "propagated": rec.get("propagated", {}),
                                             "savedAt": rec.get("savedAt", "")}); return
                        except Exception as e:
                            self._send(200, {"ok": False, "error": str(e)}); return
                    self._send(200, {"ok": True, "edits": {}, "confirms": {}, "propagated": {}, "savedAt": ""}); return
                if u.path == "/api/backup-config":
                    cfg = load_backup_cfg(STORE)
                    self._send(200, {"ok": True, "cfg": cfg, "freqs": list(_BACKUP_FREQS),
                                     "targets": backup_targets(load(STORE)),
                                     "due": backup_due(cfg)}); return
                if u.path == "/api/cloud-config":
                    cfg = load_cloud_cfg(STORE)
                    cd = cfg.get("cloud_dir", "")
                    self._send(200, {"ok": True, "cloud_dir": cd,
                                     "exists": bool(cd and os.path.isdir(cd)),
                                     "tmx": cloud_tmx_list(cd)}); return
                if u.path == "/api/check-done":
                    # Spelling/grammar check result _wip/<art>Read and return .check-done.jsonl
                    q = urllib.parse.parse_qs(u.query)
                    art = q.get("art", [""])[0] or "untitled"
                    safe = ("".join(("_" if c in '\\/:*?"<>|' else c) for c in art)[:120]) or "untitled"
                    fp = os.path.join(os.path.dirname(os.path.abspath(STORE)), "_wip", safe + ".check-done.jsonl")
                    rows = []
                    if os.path.isfile(fp):
                        try:
                            for line in open(fp, encoding="utf-8"):
                                line = line.strip()
                                if line:
                                    rows.append(json.loads(line))
                        except Exception as e:
                            self._send(200, {"ok": False, "error": str(e)}); return
                    self._send(200, {"ok": True, "rows": rows, "exists": os.path.isfile(fp)}); return
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok():
                self._send(403, {"error": "bad host"}); return
            u = urllib.parse.urlparse(self.path)
            if not u.path.startswith("/api/") or not self._auth():
                self._send(403, {"error": "forbidden"}); return
            try:
                n = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(n) or b"{}")
            except Exception as e:
                self._send(400, {"error": "bad request: %s" % e}); return
            if u.path == "/api/pick":
                self._send(200, pick_native(payload.get("kind", "source"),
                                            bool(payload.get("multiple")))); return
            if u.path == "/api/new-tmx":
                self._send(200, new_tmx_native()); return
            if u.path == "/api/save-edits":
                # Save TEP work in progress (edits, confirmations) to the server-side _wip/<art>Save to .json
                try:
                    wipdir = os.path.join(os.path.dirname(os.path.abspath(STORE)), "_wip")
                    os.makedirs(wipdir, exist_ok=True)
                    art = payload.get("art", "") or "untitled"
                    safe = ("".join(("_" if c in '\\/:*?"<>|' else c) for c in art)[:120]) or "untitled"
                    rec = {"art": art, "edits": payload.get("edits", {}) or {},
                           "confirms": payload.get("confirms", {}) or {},
                           "propagated": payload.get("propagated", {}) or {},
                           "savedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
                    json.dump(rec, open(os.path.join(wipdir, safe + ".json"), "w", encoding="utf-8"),
                              ensure_ascii=False, indent=1)
                    self._send(200, {"ok": True, "savedAt": rec["savedAt"]})
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
                return
            if u.path == "/api/lt":
                # LanguageTool local server(127.0.0.1:LT_PORT)a same-origin proxy to.
                # Avoid browser CORS + keep sensitive text local(Hub → LT)only = no external transmission.
                try:
                    text = payload.get("text", "") or ""
                    lang = payload.get("language", "auto") or "auto"
                    data = urllib.parse.urlencode({"language": lang, "text": text,
                                                   "level": payload.get("level", "default") or "default"}).encode("utf-8")
                    rq = urllib.request.Request("http://127.0.0.1:%d/v2/check" % LT_PORT, data=data,
                                                headers={"Content-Type": "application/x-www-form-urlencoded"})
                    with urllib.request.urlopen(rq, timeout=12) as rr:
                        self._send(200, rr.read().decode("utf-8"), "application/json; charset=utf-8")
                except Exception as e:
                    self._send(200, {"ok": False, "error": "LanguageTool not running or communication failed: %s" % e})
                return
            if u.path == "/api/check-todo":
                # For spelling/grammar check: Source EN + current target JA to _wip/<art>Write to .check-todo.json
                try:
                    wipdir = os.path.join(os.path.dirname(os.path.abspath(STORE)), "_wip")
                    os.makedirs(wipdir, exist_ok=True)
                    art = payload.get("art", "") or "untitled"
                    safe = ("".join(("_" if c in '\\/:*?"<>|' else c) for c in art)[:120]) or "untitled"
                    items = payload.get("items", []) or []
                    rec = {"art": art,
                           "savedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                           "instructions": (payload.get("instructions") or
                                            ("Check each item: the en (source) for spelling and grammar, and the ja (target) for typos, "
                                             "grammar, and unnatural phrasing. Write the results to <safe>.check-done.jsonl in the same "
                                             'folder, one JSON object per line: {"i":index,"issues":[{"field":"en|ja","msg":"issue","suggest":"suggested fix"}]} '
                                             "(items with no issues are omitted).")),
                           "items": items}
                    fp = os.path.join(wipdir, safe + ".check-todo.json")
                    json.dump(rec, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                    self._send(200, {"ok": True, "path": fp, "count": len(items)})
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
                return
            if u.path == "/api/open-app":
                # Open the current article in “app mode (--app)” = address bar/Bookmark/A frameless window with no tabs (maximizes the work area).
                try:
                    url = (payload.get("url") or "").strip()
                    pu = urllib.parse.urlparse(url)
                    if pu.scheme not in ("http", "https") or (pu.hostname not in ("127.0.0.1", "localhost", "::1")):
                        self._send(200, {"ok": False, "error": "local http(s) Only URLs are allowed"}); return
                    cands = [
                        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                    ]
                    exe = next((p for p in cands if os.path.isfile(p)), "")
                    if not exe:
                        self._send(200, {"ok": False, "error": "Edge/Chrome executable not found"}); return
                    subprocess.Popen([exe, "--app=" + url, "--window-size=1500,950"])  # List form, no shell
                    self._send(200, {"ok": True}); return
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)}); return
            if u.path == "/api/start-lt":
                # Manually start LanguageTool (fixed bat, no user input). Does nothing if it is already running on 8081.
                try:
                    import socket as _sk
                    _s = _sk.socket(); _s.settimeout(0.3)
                    try:
                        _s.connect(("127.0.0.1", LT_PORT)); _s.close()
                        self._send(200, {"ok": True, "already": True}); return
                    except Exception:
                        try: _s.close()
                        except Exception: pass
                    bat = os.path.join(HERE, "Start-LanguageTool.bat")
                    if not os.path.isfile(bat):
                        self._send(200, {"ok": False, "error": "Start-LanguageTool.bat not found"}); return
                    os.startfile(bat)   # Launch the fixed path in a separate window (equivalent to a double-click, shell/no arguments)
                    self._send(200, {"ok": True, "already": False}); return
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)}); return
            if u.path == "/api/open":
                # The summary’s “Open save location”: Specified path (file/Open the save location of (folder) in Explorer
                tgt = payload.get("path", "") or ""
                try:
                    folder = tgt if os.path.isdir(tgt) else os.path.dirname(tgt)
                    if folder and os.path.isdir(folder):
                        os.startfile(folder)  # Windows: Open in Explorer
                        self._send(200, {"ok": True, "opened": folder})
                    else:
                        self._send(200, {"ok": False, "error": "folder not found: %s" % (folder or tgt)})
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
                return
            if u.path == "/api/filecompare":
                self._send(200, filecompare_run(target=payload.get("target", ""),
                                                current=payload.get("current", ""),
                                                results=payload.get("results", ""),
                                                label=payload.get("label", ""),
                                                translatable_only=bool(payload.get("translatable_only")),
                                                capture=True)); return
            if u.path == "/api/versioncheck":
                self._send(200, versioncheck_run(en=payload.get("en", ""),
                                                 ja=payload.get("ja", ""),
                                                 published=payload.get("published", ""),
                                                 results=payload.get("results", ""),
                                                 no_tm=bool(payload.get("no_tm")),
                                                 capture=True)); return
            if u.path == "/api/create":
                projs = load(STORE)
                pid = create_project_full(projs, payload.get("name", ""),
                                          sources=payload.get("sources", []),
                                          main_tm=payload.get("main_tm", ""),
                                          product_tm=payload.get("product_tm", ""),
                                          sub_tms=payload.get("sub_tms", []),
                                          run_mt=payload.get("run_mt", True),
                                          use_notapproved=payload.get("use_notapproved", True),
                                          auto_inject_mt=payload.get("auto_inject_mt", True),
                                          tgt_lang=payload.get("tgt_lang", "ja-JP"),
                                          src_lang=payload.get("src_lang", "en-US"))
                save(STORE, projs)
                log_history(STORE, "Create project", "Source: %d" % len(payload.get("sources", []) or []), payload.get("name", ""))
                self._send(200, {"id": pid}); return
            if u.path == "/api/run":
                projs = load(STORE)
                res = run_project(projs, STORE, payload.get("id", ""), engine=ENGINE,
                                  template=TEMPLATE, cache_dir=CACHE, log=lambda *x: None,
                                  capture=True)
                if res.get("ok"):
                    log_history(STORE, "Run (analysis + Pre-translation)", "Generated: %d" % (res.get("registered", 0)), res.get("project", ""))
                self._send(200, res); return
            if u.path == "/api/export":
                projs = load(STORE)
                _pid = payload.get("id", "")
                _pn = (find_by_id(projs, _pid) or {}).get("name", "")
                _mode = (payload.get("mode", "") or "final").lower()
                if _mode == "legacy-tm":
                    res = export_project(projs, STORE, _pid,
                                         out_path=payload.get("out_path", ""), cache_dir=CACHE,
                                         mark_missing=bool(payload.get("mark_missing")),
                                         log=lambda *x: None, capture=True)
                else:
                    res = export_tep_project(projs, STORE, _pid, mode=_mode,
                                             out_path=payload.get("out_path", ""),
                                             log=lambda *x: None)
                if res.get("ok"):
                    _lbl = {"final": "Output (1) final version", "test": "Output (3) test version",
                            "xliff": "Output (2) XLIFF", "legacy-tm": "Output(Apply TM)"}.get(_mode, "Output")
                    _cnt = len(res.get("outs", []) or ([res.get("out")] if res.get("out") else []))
                    log_history(STORE, _lbl, "%s (%s items)" % (res.get("out_dir", ""), _cnt), _pn)
                self._send(200, res); return
            if u.path == "/api/set-status":
                projs = load(STORE)
                _p = find_by_row_id(projs, payload.get("id", ""))
                _pn = (_p or {}).get("name", "")
                _new = payload.get("status", "")
                # Done can be set only via TEP completion (write-back to the TM). A manual not-done → done is rejected.
                if _new == "Done" and (not _p or _p.get("status") != "Done"):
                    self._send(200, {"ok": False, "error":
                        "Done is set by TEP completion (writing confirmed translations back to the TM). Run TEP completion in the editor."}); return
                log_history(STORE, "Change status", "→ %s" % _new, _pn)
                self._send(200, update_field(projs, STORE, payload.get("id", ""),
                                             "status", _new)); return
            if u.path == "/api/set-memo":
                projs = load(STORE)
                self._send(200, update_field(projs, STORE, payload.get("id", ""),
                                             "memo", payload.get("memo", ""))); return
            if u.path == "/api/set-due":
                projs = load(STORE)
                self._send(200, update_field(projs, STORE, payload.get("id", ""),
                                             "due", payload.get("due", ""))); return
            if u.path == "/api/remove":
                projs = load(STORE)
                _pn = (find_by_row_id(projs, payload.get("id", "")) or {}).get("name", "")
                log_history(STORE, "Delete project", ("Delete the file too" if payload.get("delete_file") else "Store only"), _pn)
                self._send(200, remove_project(projs, STORE, payload.get("id", ""),
                                               bool(payload.get("delete_file")))); return
            if u.path == "/api/inject":
                _r = inject_mt_run(payload.get("mode", "single"),
                                   html=payload.get("html", ""), mt=payload.get("mt", ""),
                                   combined_todo=payload.get("combined_todo", ""),
                                   combined_mt=payload.get("combined_mt", ""), capture=True)
                log_history(STORE, "Apply MT", os.path.basename(payload.get("html", "") or payload.get("combined_todo", "")))
                self._send(200, _r); return
            if u.path == "/api/prebuild":
                self._send(200, prebuild_index(payload.get("univ", ""), prod=payload.get("prod", ""),
                                               cache_dir=payload.get("cache_dir", "") or CACHE,
                                               rebuild=bool(payload.get("rebuild")), capture=True)); return
            if u.path == "/api/writeback":
                _wb = writeback_run(xliff=payload.get("xliff", []),
                                    xliff_dir=payload.get("xliff_dir", ""),
                                    master=payload.get("master", ""),
                                    project_tmx=payload.get("project_tmx", ""),
                                    customer=payload.get("customer", ""),
                                    dry_run=bool(payload.get("dry_run", True)),
                                    backup=True, capture=True)
                if not payload.get("dry_run", True):
                    log_history(STORE, "TM write-back", payload.get("customer", "") or "Master")
                self._send(200, _wb); return
            if u.path == "/api/tep-complete":
                # Write confirmed rows (plus unconfirmed ones at TEP completion) back individually to their source TM. Called from editor.
                # complete=True (TEP completion button) → set status to Done.
                # complete=False (save in progress/“Yes” to save and close) → only write back, do not mark Done.
                projs = load(STORE)
                proj = find_by_row_id(projs, payload.get("pid", ""))
                if not proj:
                    self._send(200, {"ok": False, "error": "Project not found"}); return
                entries = payload.get("entries", []) or []
                _complete = payload.get("complete", True)
                try:
                    res = tep_complete_run(proj, entries, backup=True)
                except Exception as e:
                    import traceback; traceback.print_exc()
                    self._send(200, {"ok": False, "error": "Error during write-back: %s" % e}); return
                if res.get("ok"):
                    nm = proj.get("name", "") or proj.get("id", "")
                    art = payload.get("art", "") or nm
                    if _complete:
                        log_history(STORE, "TEP completion",
                                    "%s confirmed %d → %d TMs" % (art, res.get("confirmed", 0), len(res.get("written", []))),
                                    nm)
                        update_field(projs, STORE, proj.get("id", ""), "status", "Done")
                    else:
                        log_history(STORE, "TM write-back(In progress)",
                                    "%s approved %d → %d TMs" % (art, res.get("approved", 0), len(res.get("written", []))),
                                    nm)
                self._send(200, res); return
            if u.path == "/api/backup-config":
                cfg = load_backup_cfg(STORE)
                freq = payload.get("freq", cfg.get("freq", "never"))
                if freq not in _BACKUP_FREQS:
                    freq = "never"
                cfg["enabled"] = bool(payload.get("enabled", cfg.get("enabled", False)))
                cfg["freq"] = freq
                save_backup_cfg(STORE, cfg)
                self._send(200, {"ok": True, "cfg": cfg}); return
            if u.path == "/api/backup-run":
                try:
                    res = backup_run(STORE, load(STORE), payload.get("dir", ""))
                    if res.get("ok"):
                        log_history(STORE, "TM backup",
                                    "%d items → %s" % (len(res.get("copied", [])), res.get("folder", "")))
                    self._send(200, res)
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
                return
            if u.path == "/api/cloud-config":
                cfg = load_cloud_cfg(STORE)
                cd = payload.get("cloud_dir", cfg.get("cloud_dir", ""))
                if cd and not os.path.isdir(cd):
                    self._send(200, {"ok": False, "error": "Folder not found"}); return
                cfg["cloud_dir"] = cd
                save_cloud_cfg(STORE, cfg)
                self._send(200, {"ok": True, "cloud_dir": cd, "tmx": cloud_tmx_list(cd)}); return
            if u.path == "/api/tm-copy":
                try:
                    res = tm_copy_run(payload.get("src", ""), payload.get("dst_dir", ""),
                                      folder=bool(payload.get("folder")))
                    if res.get("ok"):
                        _lbl = payload.get("label", "Copy")
                        log_history(STORE, "TM cloud" + _lbl,
                                    "%d items → %s" % (len(res.get("copied", [])), res.get("dst_dir", "")))
                        cfg = load_cloud_cfg(STORE)
                        cfg["last"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        save_cloud_cfg(STORE, cfg)
                    self._send(200, res)
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
                return
            if u.path == "/api/set-tms":
                projs = load(STORE)
                proj = find_by_row_id(projs, payload.get("id", ""))
                if not proj:
                    self._send(200, {"ok": False, "error": "Project not found"}); return
                if "main_tm" in payload:    proj["main_tm"] = payload.get("main_tm", "") or ""
                if "product_tm" in payload: proj["product_tm"] = payload.get("product_tm", "") or ""
                if "sub_tms" in payload:    proj["sub_tms"] = [t for t in (payload.get("sub_tms") or []) if t]
                proj["updated"] = now()
                save(STORE, projs)
                log_history(STORE, "Change TM", os.path.basename(proj.get("main_tm", "") or ""), proj.get("name", ""))
                self._send(200, {"ok": True, "main_tm": proj.get("main_tm", ""),
                                 "product_tm": proj.get("product_tm", ""), "sub_tms": proj.get("sub_tms", [])}); return
            if u.path == "/api/set-autoinject":
                projs = load(STORE)
                proj = find_by_row_id(projs, payload.get("id", ""))
                if not proj:
                    self._send(200, {"ok": False, "error": "Project not found"}); return
                proj["auto_inject_mt"] = bool(payload.get("auto_inject_mt", True))
                proj["updated"] = now()
                save(STORE, projs)
                log_history(STORE, "MT re-apply setting", ("ON" if proj["auto_inject_mt"] else "OFF"), proj.get("name", ""))
                self._send(200, {"ok": True, "auto_inject_mt": proj["auto_inject_mt"]}); return
            if u.path == "/api/glossary":
                self._send(200, glossary_run(source=payload.get("source", []),
                                             source_dir=payload.get("source_dir", ""),
                                             html=payload.get("html", []), xliff=payload.get("xliff", []),
                                             xliff_dir=payload.get("xliff_dir", ""),
                                             confirmed_only=bool(payload.get("confirmed_only")),
                                             tmx=payload.get("tmx", ""), product_tmx=payload.get("product_tmx", ""),
                                             cache_dir=payload.get("cache_dir", "") or CACHE,
                                             out=payload.get("out", ""), capture=True)); return
            if u.path == "/api/reveal":
                pth = payload.get("path", "")
                try:
                    tgt = pth if os.path.isdir(pth) else os.path.dirname(pth)
                    os.startfile(tgt)   # Windows: open the folder in Explorer
                    self._send(200, {"ok": True}); return
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)}); return
            if u.path == "/api/term-save":
                terms = load_terms(TERMSTORE)
                rec = term_save(terms, payload)
                save_terms(TERMSTORE, terms)
                log_history(STORE, ("Edit term" if payload.get("id") else "Add term"),
                            "%s → %s" % (payload.get("source", ""), payload.get("target", "")))
                self._send(200, {"ok": True, "term": rec}); return
            if u.path == "/api/term-delete":
                terms = load_terms(TERMSTORE)
                n = term_delete(terms, payload.get("id", ""))
                save_terms(TERMSTORE, terms)
                log_history(STORE, "Delete term", payload.get("id", ""))
                self._send(200, {"ok": True, "deleted": n}); return
            if u.path in ("/api/tm-save", "/api/tm-delete"):
                import tm_io
                tm = payload.get("tm", "")
                ap = os.path.abspath(tm)
                rows = tm_list_rows(load(STORE), with_count=False)
                row = next((r for r in rows if r["path"].lower() == ap.lower()), None)
                if not row:
                    self._send(403, {"error": "unknown TM"}); return
                if not row.get("editable"):
                    self._send(200, {"ok": False, "error": "This TM cannot be edited individually (bulk update only, size exceeded)"}); return
                try:
                    if u.path == "/api/tm-save":
                        res = tm_io.update(ap, payload.get("old_src", ""), payload.get("old_tgt", ""),
                                           payload.get("src", ""), payload.get("tgt", ""), *_tmx_langs(ap))
                        if res.get("ok"):
                            log_history(STORE, "Edit TM", "%s: %s → %s" % (row["name"], payload.get("src", ""), payload.get("tgt", "")))
                    else:
                        res = tm_io.delete(ap, payload.get("src", ""), payload.get("tgt", ""), *_tmx_langs(ap))
                        if res.get("ok"):
                            log_history(STORE, "Delete a TM entry", "%s: %s" % (row["name"], payload.get("src", "")))
                    self._send(200, res)
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
                return
            if u.path == "/api/conc-build":
                import tm_concordance
                known = _tm_known_paths(load(STORE)); cd = _conc_cache_dir()
                results = []
                for tm in (payload.get("tms") or []):
                    if os.path.abspath(tm).lower() not in known:
                        results.append({"path": tm, "name": os.path.basename(tm), "ok": False, "error": "unknown TM"}); continue
                    try:
                        r = tm_concordance.build(tm, cd, *_tmx_langs(tm))
                        results.append({"path": os.path.abspath(tm), "name": os.path.basename(tm),
                                        "ok": r.get("ok"), "count": r.get("count"), "error": r.get("error", "")})
                    except Exception as e:
                        results.append({"path": tm, "name": os.path.basename(tm), "ok": False, "error": str(e)})
                _okn = [r["name"] for r in results if r.get("ok")]
                if _okn:
                    log_history(STORE, "Build the Concordance index", "、".join(_okn))
                self._send(200, {"results": results}); return
            if u.path == "/api/uistate-set":
                # localStorage("dtm-*") server-side mirror (restores state even in another browser)
                try:
                    uistate_set(STORE, payload.get("key", ""), payload.get("value", None))
                    self._send(200, {"ok": True})
                except Exception as e:
                    self._send(200, {"ok": False, "error": str(e)})
                return
            if u.path == "/api/history-save":
                self._send(200, {"ok": history_update(STORE, payload.get("id", ""), payload)}); return
            if u.path == "/api/history-delete":
                self._send(200, {"ok": True, "deleted": history_delete(STORE, payload.get("id", ""))}); return
            if u.path == "/api/term-export":
                terms = load_terms(TERMSTORE)
                fmt = (payload.get("fmt") or "tsv").lower()
                out = payload.get("out", "") or os.path.join(
                    os.path.dirname(TERMSTORE), "terms-export." + fmt)
                try:
                    res = export_terms(terms, out, fmt)
                except Exception as e:
                    res = {"ok": False, "error": str(e)}
                self._send(200, res); return
            if u.path == "/api/term-extract":
                import tempfile
                outp = os.path.join(tempfile.mkdtemp(prefix="kt_ext_"), "g")
                res = glossary_run(source=payload.get("source", []), html=payload.get("html", []),
                                   xliff=payload.get("xliff", []), xliff_dir=payload.get("xliff_dir", ""),
                                   confirmed_only=bool(payload.get("confirmed_only")),
                                   cache_dir=CACHE, out=outp, capture=True)
                cands = []
                if res.get("ok"):
                    try:
                        d = json.load(open(outp + ".json", encoding="utf-8-sig"))
                        cands = [{"source": t.get("en", ""), "target": t.get("ja", ""),
                                  "type": t.get("type", "")} for t in d.get("terms", []) if t.get("en")]
                    except Exception as e:
                        res = {"ok": False, "error": "Failed to load candidates: %s" % e}
                self._send(200, {"ok": res.get("ok", False), "error": res.get("error", ""),
                                 "candidates": cands}); return
            self._send(404, {"error": "not found"})

    port = a.port
    for cand in range(a.port, a.port + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", cand)); port = cand; break
            except OSError:
                continue
    url = "http://127.0.0.1:%d/" % port
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("=" * 54)
    print(" Launch the Domo Translation Manager dashboard (server mode)")
    print("   %s" % url)
    print("   The browser opens automatically. You can create and run from the browser.")
    print("   To exit, press Ctrl+C in this window.")
    print("=" * 54, flush=True)
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n Stopped.")
    finally:
        httpd.server_close()
