# -*- coding: utf-8 -*-
"""Format-aware extract / apply for ROUND-TRIP translation output.

The analysis engine (tm_match_analysis.py) throws away document structure when it
segments text for TM matching, so it cannot rebuild a translated file. This module is
the position-preserving layer used by doc_export.py to emit a translated copy *in the
original format*:

  extract(path) -> [ {"uid": <stable anchor>, "text": <translatable text>} , ... ]
  apply(path, out_path, trans)  -> writes a translated copy; for every unit whose uid
                                   is in `trans`, that unit's text is replaced by the
                                   translation, and everything else is preserved.

Implemented: .txt (line-based) / .json (delegated to json_io, {n} protection) / .docx (python-docx;
paragraphs/table cells segmented by sentence; hyperlinks and bold/italic/underline protected as {n}) /
.xlsx (openpyxl, string cells).
Not implemented: .pptx (python-pptx not installed), PDF, legacy binaries. Each extractor's uid scheme
must be stable so apply() can re-identify the same unit.
"""
import os


# ---------- plain text (.txt) ----------
# A unit is one non-blank line (uid = "l<lineindex>"). apply() re-reads the original,
# preserves blank lines / indentation / newline style, and swaps in each translation.
def _txt_newline(raw):
    return "\r\n" if "\r\n" in raw else "\n"


def _txt_extract(path):
    raw = open(path, encoding="utf-8-sig").read()
    nl = _txt_newline(raw)
    units = []
    for i, ln in enumerate(raw.split(nl)):
        if ln.strip():
            units.append({"uid": "l%d" % i, "text": ln.strip()})
    return units


def _txt_apply(path, out_path, trans):
    raw = open(path, encoding="utf-8-sig").read()
    nl = _txt_newline(raw)
    lines = raw.split(nl)
    for i, ln in enumerate(lines):
        uid = "l%d" % i
        if uid in trans and ln.strip():
            lead = ln[:len(ln) - len(ln.lstrip())]   # keep the line's indentation
            lines[i] = lead + trans[uid]
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    # newline="" so we control the line separator exactly (no CRLF doubling)
    open(out_path, "w", encoding="utf-8", newline="").write(nl.join(lines))


# ---------- Domo app content (.json)  [delegated to json_io] ----------
def _json_extract(path):
    import json_io
    return json_io.extract(path)

def _json_apply(path, out_path, trans):
    import json_io
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    return json_io.apply(path, out_path, trans)


# ---------- Word (.docx)  [python-docx] ----------
# Segment paragraphs by sentence and protect inline elements (hyperlinks, bold/italic/underline)
# as {n} placeholders. Split on sentence-final . ! ? 。！？ plus semicolons ; ；
# (never inside a {n} span). uid = "<paragraph uid>#<sentence slot>". apply uses the same function
# to recompute {n} assignments from the source docx, joins the translation per paragraph and
# restores runs/hyperlinks. Hyperlinks are read via iter_inner_content() (p.runs does not include
# hyperlink runs).
import re as _re

_DOCX_SENT_DELIM = ".!?。！？;；"

# Fonts for the output (target) docx: Latin = Open Sans; East-Asian = per target language.
# Applied only to OUTPUT runs (the source document is read-only and unchanged). Other run
# formatting (size/color/bold etc.) is preserved. For non-CJK targets no East-Asian font is
# forced (Word's default East-Asian font applies).
_DOCX_LATIN_FONT = "Open Sans"
_DOCX_EA_FONT = "Yu Gothic"   # default East-Asian font (Japanese targets)
_EA_FONT = _DOCX_EA_FONT      # active East-Asian font; set per target language, "" disables EA forcing


def _ea_font_for(tgt_lang):
    """Pick the East-Asian output font for a target language ("" = do not force one)."""
    t = (tgt_lang or "").lower()
    if t.startswith("ja"): return "Yu Gothic"
    if t.startswith("zh"): return "Microsoft YaHei"
    if t.startswith("ko"): return "Malgun Gothic"
    return ""


def _docx_force_fonts(relm, latin=None, ea=None):
    """Set/override rFonts on a <w:r> element's rPr (ascii/hAnsi = Latin, eastAsia = target).
    Does not touch other formatting such as size/color/bold. When the East-Asian font is empty,
    the eastAsia attribute is left alone."""
    try:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        latin = latin or _DOCX_LATIN_FONT
        ea = _EA_FONT if ea is None else ea
        rpr = relm.find(qn("w:rPr"))
        if rpr is None:
            rpr = OxmlElement("w:rPr"); relm.insert(0, rpr)
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts"); rpr.insert(0, rf)
        rf.set(qn("w:ascii"), latin); rf.set(qn("w:hAnsi"), latin)
        if ea:
            rf.set(qn("w:eastAsia"), ea)
    except Exception:
        pass

def _docx_iter(doc):
    """Enumerate (uid, paragraph) in a stable order (body -> table cells). Same order in extract/apply = matching uid."""
    for i, p in enumerate(doc.paragraphs):
        yield ("p%d" % i, p)
    for ti, tbl in enumerate(doc.tables):
        for ri, row in enumerate(tbl.rows):
            for ci, cell in enumerate(row.cells):
                for pi, p in enumerate(cell.paragraphs):
                    yield ("t%d_%d_%d_%d" % (ti, ri, ci, pi), p)

def _rpr_of(relm):
    """Return a deep copy of <w:rPr> (run formatting) from a <w:r> element (None if absent)."""
    import copy
    from docx.oxml.ns import qn
    try:
        rp = relm.find(qn("w:rPr"))
        return copy.deepcopy(rp) if rp is not None else None
    except Exception:
        return None

def _docx_para_tokens(p):
    """paragraph -> (text_with_{n}, display_tags, open_info, base_rpr).
    display_tags: n(str) -> chip display label (<a>/</a>/<b> etc.).
    open_info: n(int) -> {"kind":"a","href":..,"rpr":<rPr>} or {"kind":"fmt","fmt":(b,i,u),"rpr":<rPr>} (open only).
    base_rpr: <w:rPr> of the paragraph's first run (default formatting for plain text = keeps font/size/color).
    A closing {n} is a number not in open_info. iter_inner_content processes runs + hyperlinks in order."""
    try:
        from docx.text.run import Run
    except Exception:
        Run = None
    try:
        from docx.text.hyperlink import Hyperlink
    except Exception:
        Hyperlink = None

    # items: ("plain", text, rpr) | ("fmt",(b,i,u),text,rpr) | ("link", href, text, rpr)
    items = []
    if hasattr(p, "iter_inner_content"):
        for c in p.iter_inner_content():
            if Hyperlink is not None and isinstance(c, Hyperlink):
                t = c.text or ""
                if t == "":
                    continue
                href = c.address or ""
                rpr = _rpr_of(c.runs[0]._element) if getattr(c, "runs", None) else None
                if href:
                    items.append(("link", href, t, rpr))
                else:
                    items.append(("plain", t, rpr))     # anchor-only etc. -> text only
            else:  # Run
                t = getattr(c, "text", "") or ""
                if t == "":
                    continue
                f = (bool(getattr(c, "bold", False)), bool(getattr(c, "italic", False)),
                     bool(getattr(c, "underline", False)))
                rpr = _rpr_of(c._element)
                items.append(("fmt", f, t, rpr) if f != (False, False, False) else ("plain", t, rpr))
    else:  # backward compatible (no iter_inner_content): runs only
        for r in p.runs:
            t = r.text or ""
            if t == "":
                continue
            f = (bool(r.bold), bool(r.italic), bool(r.underline))
            rpr = _rpr_of(r._element)
            items.append(("fmt", f, t, rpr) if f != (False, False, False) else ("plain", t, rpr))

    base_rpr = items[0][-1] if items else None   # rPr of the paragraph's first run (default formatting for plain text)

    # Merge consecutive plain / identical fmt (links stay separate). Keep the first rpr.
    merged = []
    for it in items:
        if it[0] == "plain" and merged and merged[-1][0] == "plain":
            merged[-1] = ("plain", merged[-1][1] + it[1], merged[-1][2])
        elif it[0] == "fmt" and merged and merged[-1][0] == "fmt" and merged[-1][1] == it[1]:
            merged[-1] = ("fmt", it[1], merged[-1][2] + it[2], merged[-1][3])
        else:
            merged.append(it)

    def _fname(f):
        return "".join(k for k, v in zip("biu", f) if v) or "x"
    parts = []; tags = {}; open_info = {}; n = 0
    for it in merged:
        if it[0] == "plain":
            parts.append(it[1])
        elif it[0] == "fmt":
            f, t, rpr = it[1], it[2], it[3]
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "<%s>" % _fname(f); open_info[n] = {"kind": "fmt", "fmt": f, "rpr": rpr}
            parts.append(t)
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "</%s>" % _fname(f)
        else:  # link
            href, t, rpr = it[1], it[2], it[3]
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "<a>"; open_info[n] = {"kind": "a", "href": href, "rpr": rpr}
            parts.append(t)
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "</a>"
    return ("".join(parts), tags, open_info, base_rpr)

def _docx_split_sentences(text, open_info):
    """Split text into sentences. Break on sentence-final .!?。！？ and semicolons ;；, but only where
    the {n} open/close depth is 0 (never inside a span). The delimiter stays with the preceding
    sentence; whitespace immediately after it is dropped."""
    out = []; depth = 0; i = 0; n = len(text); start = 0
    while i < n:
        c = text[i]
        if c == "{":
            m = _re.match(r"\{(\d+)\}", text[i:])
            if m:
                num = int(m.group(1))
                if num in open_info:
                    depth += 1
                elif depth > 0:
                    depth -= 1
                i += m.end(); continue
        if depth == 0 and c in _DOCX_SENT_DELIM:
            j = i + 1; k = j
            while k < n and text[k].isspace():
                k += 1
            if k > j or j >= n:          # whitespace after the delimiter, or end of text
                out.append(text[start:j]); start = k; i = k; continue
        i += 1
    if start < n:
        out.append(text[start:])
    return [s for s in out if s.strip()]

def _docx_extract(path):
    import docx
    doc = docx.Document(path)
    out = []
    for base, p in _docx_iter(doc):
        text, tags, open_info, _base = _docx_para_tokens(p)
        if not text.strip():
            continue
        sents = _docx_split_sentences(text, open_info)
        for slot, sent in enumerate(sents):
            st = sent.strip()
            if not st:
                continue
            tg = {k: v for k, v in tags.items() if ("{%s}" % k) in st}
            out.append({"uid": "%s#%d" % (base, slot), "text": st, "tags": tg})
    return out

def _docx_add_hyperlink(p, text, href, rpr):
    """Append an external hyperlink run at the end of paragraph p (direct oxml). rpr = <w:rPr> of the
    original link run (keeps color/underline/font etc.). Falls back to a normal run on failure."""
    try:
        import copy
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        r_id = p.part.relate_to(href, RT.HYPERLINK, is_external=True)
        hyper = OxmlElement("w:hyperlink"); hyper.set(qn("r:id"), r_id)
        run = OxmlElement("w:r")
        if rpr is not None:
            run.append(copy.deepcopy(rpr))                 # keep the original link's formatting
        else:
            rPr = OxmlElement("w:rPr")                      # fallback (standard link style)
            u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rPr.append(u)
            col = OxmlElement("w:color"); col.set(qn("w:val"), "0563C1"); rPr.append(col)
            run.append(rPr)
        _docx_force_fonts(run)                             # output fonts (Latin Open Sans / East-Asian per target)
        t = OxmlElement("w:t"); t.set(qn("xml:space"), "preserve"); t.text = text
        run.append(t); hyper.append(run); p._p.append(hyper)
        return True
    except Exception:
        p.add_run(text); return False

def _docx_rebuild(p, merged_text, open_info, base_rpr):
    """Restore the joined translation (with {n}) into runs/hyperlinks using the source p's open_info + rPr (formatting).
    Plain text keeps the base_rpr (the paragraph's first-run formatting = font/size/color) by cloning it."""
    import copy
    active = []; chunks = []; pos = 0
    txt = merged_text or ""
    for m in _re.finditer(r"\{(\d+)\}", txt):
        pre = txt[pos:m.start()]
        if pre:
            chunks.append((list(active), pre))
        num = int(m.group(1))
        if num in open_info:
            active.append(open_info[num])
        elif active:
            active.pop()
        pos = m.end()
    tail = txt[pos:]
    if tail:
        chunks.append((list(active), tail))
    if not chunks:
        chunks = [([], "")]
    # Remove existing run / hyperlink children (keep pPr = paragraph formatting / line spacing)
    for ch in list(p._p):
        tag = ch.tag
        if tag.endswith("}r") or tag.endswith("}hyperlink"):
            p._p.remove(ch)
    for infos, t in chunks:
        link = next((x for x in infos if x.get("kind") == "a"), None)
        # Use the inner span's rPr (or base_rpr = plain default formatting if none)
        spanrpr = None
        for x in infos:
            if x.get("rpr") is not None:
                spanrpr = x["rpr"]
        rpr = spanrpr if spanrpr is not None else base_rpr
        if link and link.get("href"):
            _docx_add_hyperlink(p, t, link["href"], (link.get("rpr") if link.get("rpr") is not None else rpr))
        else:
            nr = p.add_run(t)
            if rpr is not None:
                nr._element.insert(0, copy.deepcopy(rpr))   # clone original formatting (size/color/bold etc.)
            else:                                           # fallback: b/i/u flags only
                b = any(x.get("kind") == "fmt" and x["fmt"][0] for x in infos)
                i2 = any(x.get("kind") == "fmt" and x["fmt"][1] for x in infos)
                u = any(x.get("kind") == "fmt" and x["fmt"][2] for x in infos)
                if b: nr.bold = True
                if i2: nr.italic = True
                if u: nr.underline = True
            _docx_force_fonts(nr._element)                  # output fonts (Latin Open Sans / East-Asian per target)

def _docx_apply(path, out_path, trans):
    import docx
    doc = docx.Document(path)
    for base, p in _docx_iter(doc):
        text, tags, open_info, base_rpr = _docx_para_tokens(p)
        if not text.strip():
            continue
        sents = [s.strip() for s in _docx_split_sentences(text, open_info)]
        sents = [s for s in sents if s]
        parts = []; any_tr = False
        for slot in range(len(sents)):
            uid = "%s#%d" % (base, slot)
            tr = trans.get(uid)
            if tr is not None and str(tr).strip():
                parts.append(tr); any_tr = True
            else:
                parts.append(sents[slot])      # keep untranslated sentences as source (including {n})
        if not any_tr:
            continue                            # if the paragraph has no translation at all, leave the source
        _docx_rebuild(p, "".join(parts), open_info, base_rpr)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    doc.save(out_path)


# ---------- Excel (.xlsx)  [openpyxl] ----------
def _xlsx_extract(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=False)
    out = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v.strip() and not v.lstrip().startswith("="):
                    out.append({"uid": "%s!%s" % (ws.title, cell.coordinate), "text": v.strip()})
    return out

def _xlsx_apply(path, out_path, trans):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=False)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                uid = "%s!%s" % (ws.title, cell.coordinate)
                if uid in trans and isinstance(v, str) and v.strip() and not v.lstrip().startswith("="):
                    cell.value = trans[uid]
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb.save(out_path)


# ---------- registry ----------
REGISTRY = {
    ".txt":  {"extract": _txt_extract,  "apply": _txt_apply,  "label": "text"},
    ".json": {"extract": _json_extract, "apply": _json_apply, "label": "Domo app JSON"},
    ".docx": {"extract": _docx_extract, "apply": _docx_apply, "label": "Word"},
    ".xlsx": {"extract": _xlsx_extract, "apply": _xlsx_apply, "label": "Excel"},
}


def supported(ext):
    return (ext or "").lower() in REGISTRY


def supported_exts():
    return sorted(REGISTRY.keys())


def extract(path):
    return REGISTRY[os.path.splitext(path)[1].lower()]["extract"](path)


def apply(path, out_path, trans, tgt_lang=None):
    global _EA_FONT
    if tgt_lang is not None:
        _EA_FONT = _ea_font_for(tgt_lang)
    return REGISTRY[os.path.splitext(path)[1].lower()]["apply"](path, out_path, trans)
