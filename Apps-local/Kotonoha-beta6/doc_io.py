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

実装済み: .txt（行単位）／.json（json_io 委譲・{n} 保護）／.docx（python-docx・段落/表セルを
文単位にセグメント化。ハイパーリンク・太字/斜体/下線を {n} 保護）／.xlsx（openpyxl・文字列セル）。
未実装: .pptx（python-pptx 未導入）、
PDF・レガシーバイナリ。各 extractor の uid 体系は安定させ、apply() が同じ unit を再特定できること。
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


# ---------- Domo アプリ コンテンツ (.json)  [json_io に委譲] ----------
def _json_extract(path):
    import json_io
    return json_io.extract(path)

def _json_apply(path, out_path, trans):
    import json_io
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    return json_io.apply(path, out_path, trans)


# ---------- Word (.docx)  [python-docx] ----------
# 段落を「文単位」にセグメント化し、インライン要素（ハイパーリンク・太字/斜体/下線）を
# {n} プレースホルダで保護する。文末 . ! ? 。！？ に加えてセミコロン ; ； でも区切る
# （{n} スパンの内側では区切らない）。uid = "<段落uid>#<文slot>"。apply は同じ関数で
# ソース docx から {n} 割り当てを再計算し、段落ごとに訳文を結合して run/ハイパーリンクを復元。
# ハイパーリンクは iter_inner_content() で取得（p.runs は hyperlink run を含まないため）。
import re as _re

_DOCX_SENT_DELIM = ".!?。！？;；"

def _docx_iter(doc):
    """(uid, paragraph) を安定順に列挙（本文→表セル）。extract/apply で同一順＝uid 一致。"""
    for i, p in enumerate(doc.paragraphs):
        yield ("p%d" % i, p)
    for ti, tbl in enumerate(doc.tables):
        for ri, row in enumerate(tbl.rows):
            for ci, cell in enumerate(row.cells):
                for pi, p in enumerate(cell.paragraphs):
                    yield ("t%d_%d_%d_%d" % (ti, ri, ci, pi), p)

def _docx_para_tokens(p):
    """paragraph -> (text_with_{n}, display_tags, open_info)。
    display_tags: n(str)->チップ表示ラベル（<a>/</a>/<b> 等）。
    open_info: n(int)->{"kind":"a","href":..} または {"kind":"fmt","fmt":(b,i,u)}（open のみ）。
    close の {n} は open_info に無い番号。iter_inner_content で run+hyperlink を順に処理。"""
    try:
        from docx.text.run import Run
    except Exception:
        Run = None
    try:
        from docx.text.hyperlink import Hyperlink
    except Exception:
        Hyperlink = None

    # items: ("plain", text) | ("fmt",(b,i,u),text) | ("link", href, text)
    items = []
    if hasattr(p, "iter_inner_content"):
        for c in p.iter_inner_content():
            if Hyperlink is not None and isinstance(c, Hyperlink):
                t = c.text or ""
                if t == "":
                    continue
                href = c.address or ""
                if href:
                    items.append(("link", href, t))
                else:
                    items.append(("plain", t))         # アンカーのみ等はテキストのみ
            else:  # Run
                t = getattr(c, "text", "") or ""
                if t == "":
                    continue
                f = (bool(getattr(c, "bold", False)), bool(getattr(c, "italic", False)),
                     bool(getattr(c, "underline", False)))
                items.append(("fmt", f, t) if f != (False, False, False) else ("plain", t))
    else:  # 後方互換（iter_inner_content なし）: run のみ
        for r in p.runs:
            t = r.text or ""
            if t == "":
                continue
            f = (bool(r.bold), bool(r.italic), bool(r.underline))
            items.append(("fmt", f, t) if f != (False, False, False) else ("plain", t))

    # 連続する plain / 同一 fmt をまとめる（link は都度分ける）
    merged = []
    for it in items:
        if it[0] == "plain" and merged and merged[-1][0] == "plain":
            merged[-1] = ("plain", merged[-1][1] + it[1])
        elif it[0] == "fmt" and merged and merged[-1][0] == "fmt" and merged[-1][1] == it[1]:
            merged[-1] = ("fmt", it[1], merged[-1][2] + it[2])
        else:
            merged.append(it)

    def _fname(f):
        return "".join(k for k, v in zip("biu", f) if v) or "x"
    parts = []; tags = {}; open_info = {}; n = 0
    for it in merged:
        if it[0] == "plain":
            parts.append(it[1])
        elif it[0] == "fmt":
            f, t = it[1], it[2]
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "<%s>" % _fname(f); open_info[n] = {"kind": "fmt", "fmt": f}
            parts.append(t)
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "</%s>" % _fname(f)
        else:  # link
            href, t = it[1], it[2]
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "<a>"; open_info[n] = {"kind": "a", "href": href}
            parts.append(t)
            n += 1; parts.append("{%d}" % n); tags[str(n)] = "</a>"
    return ("".join(parts), tags, open_info)

def _docx_split_sentences(text, open_info):
    """text を文単位に分割。文末 .!?。！？ とセミコロン ;； で区切る。ただし {n} の
    open/close 深さが 0 の位置のみ（スパン内では区切らない）。区切り文字は前文に残し、
    直後の空白は捨てる。"""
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
            if k > j or j >= n:          # 区切り文字の後に空白、または文末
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
        text, tags, open_info = _docx_para_tokens(p)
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

def _docx_add_hyperlink(p, text, href, fmt):
    """段落 p の末尾に外部ハイパーリンク run を追加（oxml 直接）。失敗時は通常 run にフォールバック。"""
    try:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        r_id = p.part.relate_to(href, RT.HYPERLINK, is_external=True)
        hyper = OxmlElement("w:hyperlink"); hyper.set(qn("r:id"), r_id)
        run = OxmlElement("w:r"); rPr = OxmlElement("w:rPr")
        # ハイパーリンクらしい見た目（下線＋リンク色）＋書式
        u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rPr.append(u)
        col = OxmlElement("w:color"); col.set(qn("w:val"), "0563C1"); rPr.append(col)
        if fmt[0]:
            b = OxmlElement("w:b"); rPr.append(b)
        if fmt[1]:
            it = OxmlElement("w:i"); rPr.append(it)
        run.append(rPr)
        t = OxmlElement("w:t"); t.set(qn("xml:space"), "preserve"); t.text = text
        run.append(t); hyper.append(run); p._p.append(hyper)
        return True
    except Exception:
        nr = p.add_run(text)
        if fmt[0]: nr.bold = True
        if fmt[1]: nr.italic = True
        if fmt[2]: nr.underline = True
        return False

def _docx_rebuild(p, merged_text, open_info):
    """結合済み訳文（{n} 付き）を、ソース p の open_info で run/ハイパーリンクに復元。"""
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
    # 既存の run / hyperlink 子要素を除去（pPr は残す）
    for ch in list(p._p):
        tag = ch.tag
        if tag.endswith("}r") or tag.endswith("}hyperlink"):
            p._p.remove(ch)
    for infos, t in chunks:
        link = next((x for x in infos if x.get("kind") == "a"), None)
        b = any(x.get("kind") == "fmt" and x["fmt"][0] for x in infos)
        it = any(x.get("kind") == "fmt" and x["fmt"][1] for x in infos)
        u = any(x.get("kind") == "fmt" and x["fmt"][2] for x in infos)
        if link and link.get("href"):
            _docx_add_hyperlink(p, t, link["href"], (b, it, u))
        else:
            nr = p.add_run(t)
            if b: nr.bold = True
            if it: nr.italic = True
            if u: nr.underline = True

def _docx_apply(path, out_path, trans):
    import docx
    doc = docx.Document(path)
    for base, p in _docx_iter(doc):
        text, tags, open_info = _docx_para_tokens(p)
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
                parts.append(sents[slot])      # 未訳は原文（{n}込み）を維持
        if not any_tr:
            continue                            # 段落に訳が1つも無ければ原文のまま
        _docx_rebuild(p, "".join(parts), open_info)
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


def apply(path, out_path, trans):
    return REGISTRY[os.path.splitext(path)[1].lower()]["apply"](path, out_path, trans)
