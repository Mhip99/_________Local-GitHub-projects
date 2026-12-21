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

# 出力（ターゲット日本語版）docx のフォント：英数=Open Sans／日本語(東アジア)=游ゴシック。
# ※出力 run にのみ適用（ソース英語版は読むだけで不変）。他の run書式（サイズ/色/太字等）は保持。
_DOCX_LATIN_FONT = "Open Sans"
_DOCX_EA_FONT = "Yu Gothic"   # 游ゴシック

def _docx_force_fonts(relm, latin=None, ea=None):
    """<w:r> 要素の rPr に rFonts を設定/上書き（ascii/hAnsi=英数, eastAsia=日本語）。
    サイズ/色/太字などの他書式は触らない。"""
    try:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        latin = latin or _DOCX_LATIN_FONT; ea = ea or _DOCX_EA_FONT
        rpr = relm.find(qn("w:rPr"))
        if rpr is None:
            rpr = OxmlElement("w:rPr"); relm.insert(0, rpr)
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts"); rpr.insert(0, rf)
        rf.set(qn("w:ascii"), latin); rf.set(qn("w:hAnsi"), latin)
        rf.set(qn("w:eastAsia"), ea)
    except Exception:
        pass

def _docx_iter(doc):
    """(uid, paragraph) を安定順に列挙（本文→表セル）。extract/apply で同一順＝uid 一致。"""
    for i, p in enumerate(doc.paragraphs):
        yield ("p%d" % i, p)
    for ti, tbl in enumerate(doc.tables):
        for ri, row in enumerate(tbl.rows):
            for ci, cell in enumerate(row.cells):
                for pi, p in enumerate(cell.paragraphs):
                    yield ("t%d_%d_%d_%d" % (ti, ri, ci, pi), p)

def _rpr_of(relm):
    """<w:r> 要素から <w:rPr>（run書式）のディープコピーを返す（無ければ None）。"""
    import copy
    from docx.oxml.ns import qn
    try:
        rp = relm.find(qn("w:rPr"))
        return copy.deepcopy(rp) if rp is not None else None
    except Exception:
        return None

def _docx_para_tokens(p):
    """paragraph -> (text_with_{n}, display_tags, open_info, base_rpr)。
    display_tags: n(str)->チップ表示ラベル（<a>/</a>/<b> 等）。
    open_info: n(int)->{"kind":"a","href":..,"rpr":<rPr>} または {"kind":"fmt","fmt":(b,i,u),"rpr":<rPr>}（open のみ）。
    base_rpr: 段落先頭 run の <w:rPr>（プレーン文字の既定書式＝フォント/サイズ/色の保持用）。
    close の {n} は open_info に無い番号。iter_inner_content で run+hyperlink を順に処理。"""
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
                    items.append(("plain", t, rpr))     # アンカーのみ等はテキストのみ
            else:  # Run
                t = getattr(c, "text", "") or ""
                if t == "":
                    continue
                f = (bool(getattr(c, "bold", False)), bool(getattr(c, "italic", False)),
                     bool(getattr(c, "underline", False)))
                rpr = _rpr_of(c._element)
                items.append(("fmt", f, t, rpr) if f != (False, False, False) else ("plain", t, rpr))
    else:  # 後方互換（iter_inner_content なし）: run のみ
        for r in p.runs:
            t = r.text or ""
            if t == "":
                continue
            f = (bool(r.bold), bool(r.italic), bool(r.underline))
            rpr = _rpr_of(r._element)
            items.append(("fmt", f, t, rpr) if f != (False, False, False) else ("plain", t, rpr))

    base_rpr = items[0][-1] if items else None   # 段落先頭 run の rPr（プレーン文字の既定書式）

    # 連続する plain / 同一 fmt をまとめる（link は都度分ける）。rpr は先頭のものを保持。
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
    """段落 p の末尾に外部ハイパーリンク run を追加（oxml 直接）。rpr=元リンク run の <w:rPr>
    （色・下線・フォント等を保持）。失敗時は通常 run にフォールバック。"""
    try:
        import copy
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        r_id = p.part.relate_to(href, RT.HYPERLINK, is_external=True)
        hyper = OxmlElement("w:hyperlink"); hyper.set(qn("r:id"), r_id)
        run = OxmlElement("w:r")
        if rpr is not None:
            run.append(copy.deepcopy(rpr))                 # 元リンクの書式をそのまま保持
        else:
            rPr = OxmlElement("w:rPr")                      # フォールバック（標準リンク風）
            u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rPr.append(u)
            col = OxmlElement("w:color"); col.set(qn("w:val"), "0563C1"); rPr.append(col)
            run.append(rPr)
        _docx_force_fonts(run)                             # 出力フォント（英数Open Sans/日本語游ゴシック）
        t = OxmlElement("w:t"); t.set(qn("xml:space"), "preserve"); t.text = text
        run.append(t); hyper.append(run); p._p.append(hyper)
        return True
    except Exception:
        p.add_run(text); return False

def _docx_rebuild(p, merged_text, open_info, base_rpr):
    """結合済み訳文（{n} 付き）を、ソース p の open_info＋rPr（書式）で run/ハイパーリンクに復元。
    プレーン文字は base_rpr（段落先頭 run の書式＝フォント/サイズ/色）を複製して保持。"""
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
    # 既存の run / hyperlink 子要素を除去（pPr＝段落書式/行間は残す）
    for ch in list(p._p):
        tag = ch.tag
        if tag.endswith("}r") or tag.endswith("}hyperlink"):
            p._p.remove(ch)
    for infos, t in chunks:
        link = next((x for x in infos if x.get("kind") == "a"), None)
        # 内側スパンの rPr（無ければ base_rpr＝プレーン既定書式）を使う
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
                nr._element.insert(0, copy.deepcopy(rpr))   # 元書式（サイズ/色/太字等）を複製
            else:                                           # フォールバック: b/i/u フラグのみ
                b = any(x.get("kind") == "fmt" and x["fmt"][0] for x in infos)
                i2 = any(x.get("kind") == "fmt" and x["fmt"][1] for x in infos)
                u = any(x.get("kind") == "fmt" and x["fmt"][2] for x in infos)
                if b: nr.bold = True
                if i2: nr.italic = True
                if u: nr.underline = True
            _docx_force_fonts(nr._element)                  # 出力フォント（英数Open Sans/日本語游ゴシック）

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
                parts.append(sents[slot])      # 未訳は原文（{n}込み）を維持
        if not any_tr:
            continue                            # 段落に訳が1つも無ければ原文のまま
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


def apply(path, out_path, trans):
    return REGISTRY[os.path.splitext(path)[1].lower()]["apply"](path, out_path, trans)
