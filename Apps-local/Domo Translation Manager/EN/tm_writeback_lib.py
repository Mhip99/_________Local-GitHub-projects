# -*- coding: utf-8 -*-
"""Shared TM write-back logic (no side effects, no argparse dependency).

The core of accumulative TMX merging, used by both `tm_writeback.py` (CLI) and
`projects.py` TEP completion (/api/tep-complete). Importing it has no side
effects such as argument parsing or stdout replacement.

Accumulative: multiple versions (past translations) of the same source text are
kept as a version list, and a new confirmed translation is **appended as a new
<tu> while keeping the existing ones** (not overwritten). If the same translation
already exists, only its changedate is updated. The TMX format is byte-for-byte
identical to `tm_writeback.py`.
"""
import os, html, time
import xml.etree.ElementTree as ET

_strip = lambda t: t.split("}")[-1]


def _text_of(el):
    return "".join(el.itertext()) if el is not None else ""


def xesc(s):
    return html.escape(s or "", quote=False)


def load_tmx(path, src_lang="en-US", tgt_lang="ja-JP"):
    """Read an existing TMX as src -> [ {tgt,prev,next,creationdate,changedate}, ... ].
    Accumulative: keep all <tu> for the same source text (past translations) as a version list (identical tgt is deduplicated)."""
    od = {}
    if not os.path.exists(path):
        return od
    try:
        root = ET.parse(path).getroot()
    except Exception:
        # A corrupt/unreadable TMX is treated as new (the caller rewrites it).
        return od
    for tu in root.iter():
        if _strip(tu.tag) != "tu":
            continue
        en = ja = None; prev = nxt = ""; status = ""
        cdate = tu.attrib.get("creationdate", ""); chdate = tu.attrib.get("changedate", "")
        for ch in tu:
            ct = _strip(ch.tag)
            if ct == "prop":
                pt = ch.attrib.get("type", "")
                if pt == "x-previous-source-text": prev = _text_of(ch)
                elif pt == "x-next-source-text": nxt = _text_of(ch)
                elif pt == "x-xtm-status": status = (_text_of(ch) or "").strip()
            elif ct == "tuv":
                lang = ch.attrib.get("{http://www.w3.org/XML/1998/namespace}lang") or ch.attrib.get("lang") or ""
                seg = "".join(_text_of(s) for s in ch if _strip(s.tag) == "seg")
                if lang.lower().startswith(src_lang[:2]): en = seg
                elif lang.lower().startswith(tgt_lang[:2]): ja = seg
        if en is not None and ja is not None:
            lst = od.setdefault(en.strip(), [])
            found = None
            for v in lst:
                if v["tgt"] == ja:
                    found = v; break
            if found is None:
                lst.append({"tgt": ja, "prev": prev, "next": nxt, "status": status,
                            "creationdate": cdate, "changedate": chdate})
            else:
                if chdate > found.get("changedate", ""): found["changedate"] = chdate
                if prev and not found.get("prev"): found["prev"] = prev
                if nxt and not found.get("next"): found["next"] = nxt
                if status and not found.get("status"): found["status"] = status
    return od


def write_tmx(path, od, src_lang="en-US", tgt_lang="ja-JP"):
    now = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<tmx version="1.4">',
             '  <header creationtool="Domo Translation Manager" creationtoolversion="7.0" segtype="sentence" '
             'o-tmf="Domo Translation Manager" adminlang="en-US" srclang="%s" datatype="plaintext"/>' % src_lang,
             '  <body>']
    for src, versions in od.items():
        # Output the version list for each source text as multiple <tu>, oldest to newest (each version keeps its own dates).
        for v in sorted(versions, key=lambda x: (x.get("changedate") or x.get("creationdate") or "")):
            chdate = v.get("changedate") or now
            cdate = v.get("creationdate") or chdate
            lines.append('    <tu creationdate="%s" changedate="%s" creationid="Domo Translation Manager-TEP">' % (cdate, chdate))
            if v.get("prev"):
                lines.append('      <prop type="x-previous-source-text">%s</prop>' % xesc(v["prev"]))
            if v.get("next"):
                lines.append('      <prop type="x-next-source-text">%s</prop>' % xesc(v["next"]))
            if v.get("status"):
                lines.append('      <prop type="x-xtm-status">%s</prop>' % xesc(v["status"]))
            lines.append('      <tuv xml:lang="%s"><seg>%s</seg></tuv>' % (src_lang, xesc(src)))
            lines.append('      <tuv xml:lang="%s"><seg>%s</seg></tuv>' % (tgt_lang, xesc(v["tgt"])))
            lines.append('    </tu>')
    lines += ['  </body>', '</tmx>', '']
    open(path, "w", encoding="utf-8", newline="\n").write("\n".join(lines))


def merge_entries(path, entries, src_lang="en-US", tgt_lang="ja-JP", dry_run=False):
    """Accumulatively merge entries = [{src,tgt,prev?,next?}, ...] into the existing TMX and write it out.
    Keep existing translations and append each new confirmed translation as a version (not overwritten). An identical translation only updates changedate.
    Returns: {existing, before, after, added, refreshed}. If dry_run=True, nothing is written."""
    existing = os.path.exists(path)
    now = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    od = load_tmx(path, src_lang, tgt_lang)
    before = sum(len(v) for v in od.values()); added = refreshed = 0
    for e in entries:
        src = (e.get("src") or "").strip()
        tgt = (e.get("tgt") or "").strip()
        if not src or not tgt:
            continue
        lst = od.setdefault(src, [])
        ver = None
        for v in lst:
            if v["tgt"] == tgt:
                ver = v; break
        if ver is None:
            lst.append({"tgt": tgt, "prev": e.get("prev", ""), "next": e.get("next", ""),
                        "status": (e.get("status") or ""),
                        "creationdate": now, "changedate": now})
            added += 1
        else:
            ver["changedate"] = now
            if e.get("prev") and not ver.get("prev"): ver["prev"] = e["prev"]
            if e.get("next") and not ver.get("next"): ver["next"] = e["next"]
            if e.get("status"): ver["status"] = e["status"]   # update to the latest approval status
            refreshed += 1
    after = sum(len(v) for v in od.values())
    if not dry_run and (added or refreshed):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        write_tmx(path, od, src_lang, tgt_lang)
    return {"existing": existing, "before": before, "after": after,
            "added": added, "refreshed": refreshed}


def _tu_block(src, tgt, src_lang, tgt_lang, prev="", next="", status="", now=None):
    now = now or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out = ['    <tu creationdate="%s" changedate="%s" creationid="Domo Translation Manager-TEP">' % (now, now)]
    if prev:   out.append('      <prop type="x-previous-source-text">%s</prop>' % xesc(prev))
    if next:   out.append('      <prop type="x-next-source-text">%s</prop>' % xesc(next))
    if status: out.append('      <prop type="x-xtm-status">%s</prop>' % xesc(status))
    out.append('      <tuv xml:lang="%s"><seg>%s</seg></tuv>' % (src_lang, xesc(src)))
    out.append('      <tuv xml:lang="%s"><seg>%s</seg></tuv>' % (tgt_lang, xesc(tgt)))
    out.append('    </tu>')
    return "\n".join(out)


def append_tus(path, entries, src_lang="en-US", tgt_lang="ja-JP", dry_run=False):
    """Append new <tu> to a huge TMX (e.g. XTM) **without reading it all in**.
    Existing TUs are never modified (append-only, no deduplication, by caller agreement).
    Near-atomic method: insert just before the trailing `</body>` and re-append `</body></tmx>`.
    entries = [{src,tgt,prev?,next?,status?}]. Returns: {added}."""
    rows = []
    now = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    for e in entries:
        src = (e.get("src") or "").strip(); tgt = (e.get("tgt") or "").strip()
        if not src or not tgt:
            continue
        rows.append(_tu_block(src, tgt, src_lang, tgt_lang,
                              e.get("prev", ""), e.get("next", ""), (e.get("status") or ""), now))
    if not rows:
        return {"added": 0}
    if dry_run:
        return {"added": len(rows)}
    if not os.path.exists(path):
        # If it does not exist, create a minimal TMX first, then append.
        write_tmx(path, {}, src_lang, tgt_lang)
    # Find the position of the trailing close tag (read only the last few hundred bytes).
    # NOTE: the offset must be computed "in raw bytes". Deriving the length via a
    #   UTF-8 decode->re-encode would shift the point just before `</body>` when the
    #   4096-byte boundary falls in the middle of a multibyte character, corrupting
    #   `</body>` on append (e.g. `</tu></bo    <tu...>`).
    with open(path, "r+b") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        tail_len = min(size, 4096)
        f.seek(size - tail_len)
        tail_bytes = f.read()                     # raw bytes (not decoded)
        bidx = tail_bytes.rfind(b"</body>")
        if bidx < 0:
            raise ValueError("append_tus: </body> not found: %s" % os.path.basename(path))
        # Insertion point (byte offset into the whole file) = just before </body> (determined in bytes)
        cut = (size - tail_len) + bidx
        block = ("\n".join(rows) + "\n  </body>\n</tmx>\n")
        f.seek(cut)
        f.write(block.encode("utf-8"))
        f.truncate()
    return {"added": len(rows)}
