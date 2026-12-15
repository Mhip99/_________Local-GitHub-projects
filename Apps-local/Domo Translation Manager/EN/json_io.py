# -*- coding: utf-8 -*-
"""Translation extraction / restoration for Domo app-content JSON (Domo Translation Manager round-trip layer).

Extracts the **display text** of Domo learning-app JSON
({"app_name", "pages":[{"name","displayName","fields":{...}}]})
(title/description/instructions/pinpoints/tasks/videos.subtext etc.; pages[].name is an internal key and is left as-is)
into block-level segments (<p>/<li>/<h*> etc.), and after translation puts them back into the JSON while
preserving the original structure and inline tags. Inline tags (<strong>/<span>/<a>/<br> etc.) are escaped to
**numbered placeholders {1}{2}...** and restored verbatim (= protected tags; shown as non-editable, movable chips
on the TEP screen).

  extract(path) -> [ {"uid": <stable position in JSON #slot>, "text": <text with placeholders>}, ... ]  (document order)
  apply(path, out_path, trans)  -> apply uid -> translation (with placeholders) to the original JSON and write the translated JSON

Segment granularity is "one block = one segment" (no sentence splitting = never crosses inline tags, 1:1 round-trip).
apply re-extracts the original JSON to get structure/tags, so it is robust to order shifts as long as uid mapping holds.
"""
import json, re
from html.parser import HTMLParser

# Fields to translate (under fields). pages[].name is an internal key and is excluded.
FIELD_KEYS = ("title", "description", "instructions")
LIST_FIELDS = {
    "pinpoints": ("header", "copy"),
    "tasks": ("label", "description", "copy"),
    "videos": ("subtext",),
    "modalVideos": ("title", "subtext", "caption"),
}

INLINE = {"strong", "b", "em", "i", "u", "span", "a", "code", "sub", "sup",
          "mark", "small", "br", "img", "wbr"}
BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
         "blockquote", "table", "thead", "tbody", "tr", "td", "th", "section", "header"}


class _Splitter(HTMLParser):
    """Split a field's HTML into "structure tokens" and "segment slots".
    tokens: [('struct', raw_html), ('seg', {'text':.., 'tags':{n:tag}}), ...]
    Inline elements are escaped to {n} placeholders inside the segment (tags holds the original tag strings)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tokens = []
        self._cur = []      # fragments of the current inline run (string or ('ph', n))
        self._tags = {}     # n -> original tag string
        self._n = 0

    def _flush(self):
        text = "".join(p if isinstance(p, str) else "{%d}" % p[1] for p in self._cur)
        if text.strip():
            self.tokens.append(("seg", {"text": re.sub(r"[ \t]+", " ", text).strip(),
                                        "tags": dict(self._tags)}))
        elif text:
            # whitespace only -> preserve as structure (keep layout)
            self.tokens.append(("struct", text))
        self._cur = []
        self._tags = {}
        self._n = 0

    def handle_starttag(self, tag, attrs):
        if tag in INLINE:
            self._n += 1
            self._tags[self._n] = self.get_starttag_text()
            self._cur.append(("ph", self._n))
        else:
            self._flush()
            self.tokens.append(("struct", self.get_starttag_text()))

    def handle_startendtag(self, tag, attrs):   # <br/> etc.
        if tag in INLINE:
            self._n += 1
            self._tags[self._n] = self.get_starttag_text()
            self._cur.append(("ph", self._n))
        else:
            self._flush()
            self.tokens.append(("struct", self.get_starttag_text()))

    def handle_endtag(self, tag):
        if tag in INLINE:
            if tag == "br":
                return
            self._n += 1
            self._tags[self._n] = "</%s>" % tag
            self._cur.append(("ph", self._n))
        else:
            self._flush()
            self.tokens.append(("struct", "</%s>" % tag))

    def handle_data(self, data):
        self._cur.append(data)

    def close(self):
        super().close()
        self._flush()


def split_field(html):
    """HTML string -> tokens (as above). Plain text (no tags) becomes a single seg."""
    p = _Splitter()
    p.feed(html or "")
    p.close()
    return p.tokens


def _restore(text, tags):
    """Restore {n} in the translated text to the original tags (restored as-is even if the translator reordered them)."""
    def sub(m):
        return tags.get(int(m.group(1)), "")
    return re.sub(r"\{(\d+)\}", sub, text or "")


def rebuild_field(tokens, trans_for_field):
    """Rebuild tokens into HTML. Each seg slot uses trans_for_field[slotidx] (translation if present, else source)."""
    out = []
    slot = 0
    for kind, val in tokens:
        if kind == "struct":
            out.append(val)
        else:  # seg
            tr = trans_for_field.get(slot)
            src_text = val["text"]
            out.append(_restore(tr if tr is not None else src_text, val["tags"]))
            slot += 1
    return "".join(out)


def _field_refs(j):
    """Enumerate fields to translate as (fieldpath, container_dict, key) (document order)."""
    refs = []
    if isinstance(j.get("app_name"), str):
        refs.append(("app_name", j, "app_name"))
    for pi, pg in enumerate(j.get("pages", []) or []):
        if isinstance(pg.get("displayName"), str):
            refs.append(("pages[%d].displayName" % pi, pg, "displayName"))
        f = pg.get("fields") or {}
        for k in FIELD_KEYS:
            if isinstance(f.get(k), str):
                refs.append(("pages[%d].fields.%s" % (pi, k), f, k))
        for lk, subkeys in LIST_FIELDS.items():
            for ii, item in enumerate(f.get(lk, []) or []):
                if not isinstance(item, dict):
                    continue
                for sk in subkeys:
                    if isinstance(item.get(sk), str):
                        refs.append(("pages[%d].fields.%s[%d].%s" % (pi, lk, ii, sk), item, sk))
    return refs


def extract(path):
    """Return segments to translate in document order: [{"uid","text"}]. uid = "<fieldpath>#<slot>"."""
    j = json.load(open(path, encoding="utf-8-sig"))
    out = []
    for fieldpath, container, key in _field_refs(j):
        tokens = split_field(container.get(key, ""))
        slot = 0
        for kind, val in tokens:
            if kind == "seg":
                out.append({"uid": "%s#%d" % (fieldpath, slot), "text": val["text"],
                            "tags": {str(n): t for n, t in val["tags"].items()}})
                slot += 1
    return out


def apply(path, out_path, trans):
    """Apply trans = {uid: translation (with placeholders)} to the original JSON and write the translated JSON."""
    import os
    j = json.load(open(path, encoding="utf-8-sig"))
    n_fill = 0
    for fieldpath, container, key in _field_refs(j):
        tokens = split_field(container.get(key, ""))
        per = {}
        slot = 0
        for kind, val in tokens:
            if kind == "seg":
                uid = "%s#%d" % (fieldpath, slot)
                if uid in trans and (trans[uid] or "").strip():
                    per[slot] = trans[uid]; n_fill += 1
                slot += 1
        if per:
            container[key] = rebuild_field(tokens, per)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    json.dump(j, open(out_path, "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    return {"filled": n_fill}


def supported_exts():
    return [".json"]
