# -*- coding: utf-8 -*-
"""TMX index builder with an on-disk cache.

Builds the matching index (exact_target / ice_ctx / inv / keys / product_terms)
and stores it to a pickle keyed by a fingerprint of the input TMX files
(abs path + size + mtime). If the TMX set is unchanged the index is loaded from
disk in seconds instead of re-parsing hundreds of MB of XML.

The produced index content does not depend on this caching, so analysis output
is unchanged -- the cache is a pure speed-up.
"""
import os, re, io, sys, json, time, pickle, hashlib
import xml.etree.ElementTree as ET

# Bump when the index schema or normalization below changes, to auto-invalidate
# any cache written by an older build.
FORMAT_VERSION = "dtm-idx-5"

TOKCAP = 4000
TERM_MAXTOK = 4            # Product entries with <= this many tokens are UI terms

XTAG = re.compile(r"<[^>]+>")

def norm(s):
    s = XTAG.sub(" ", s or "")
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"[*_`#>|~]", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s

def h(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:12]

# stopwords / function words: too noisy to be useful glossary hints as single tokens
STOP = frozenset("""a an the this that these those and or but of to in on at by for with from as is
are was were be been being it you your we our they their he she his her him them i me my
do does did done has have had having will would can could should may might must not no yes if then
than so such about into over under out up down off here there when where which who whom whose
what how why all any each every some more most other per via etc""".split())

def term_ok(k, ja):
    """Accept a Product entry as a glossary term only if it is genuinely term-like."""
    if not ja or len(ja) > 24:
        return False
    toks = k.split()
    if not (1 <= len(toks) <= TERM_MAXTOK):
        return False
    if len(toks) == 1:
        if toks[0] in STOP or len(toks[0]) < 3:
            return False
    return True


class Index:
    """Container for the matching index. Picklable."""
    __slots__ = ("exact_target", "exact_hist", "ice_ctx", "inv", "keys", "product_terms", "src_tm", "src_status", "meta")
    def __init__(self):
        self.exact_target = {}   # norm_src -> target text (newest when multiple versions)
        self.exact_hist = {}     # norm_src -> [{"ja": target, "date": changedate, "tm": path, "status": s}, ...] version history ("ja" = target text, legacy field name)
        self.ice_ctx = {}        # norm_src -> set of (prev_hash, next_hash)
        self.inv = {}            # token -> list of key ids (capped)
        self.keys = []           # id -> norm_src
        self.product_terms = {}  # norm_en (<=4 tok) -> {"en": surface, "ja": target}
        self.src_tm = {}         # norm_src -> absolute path of the source TMX for the chosen target (used to route TEP write-back)
        self.src_status = {}     # norm_src -> x-xtm-status of the chosen target (approved/notapproved/"") = used for the confidence indicator
        self.meta = {}           # build info (version, tmx list, timing)

# Pin the pickled class to module "tm_index" even when this file is run as a
# script (__main__), so a cache written by `python tm_index.py` unpickles fine
# from `import tm_index` in tm_match_analysis.py / inject_mt.py.
Index.__module__ = "tm_index"


def _index_tmx(idx, path, is_product, use_notapproved=True, log=print, src_pref="en", tgt_pref="ja"):
    exact_target = idx.exact_target; ice_ctx = idx.ice_ctx
    inv = idx.inv; keys = idx.keys; product_terms = idx.product_terms
    exact_hist = idx.exact_hist; src_tm = idx.src_tm; src_status = idx.src_status
    abspath = os.path.abspath(path)
    strip = lambda t: t.split("}")[-1]
    n_tu = 0
    context = ET.iterparse(path, events=("end",))
    for ev, el in context:
        tag = strip(el.tag)
        if tag != "tu":
            continue
        n_tu += 1
        en = ja = None; prev = nxt = ""; status = ""
        date = el.attrib.get("changedate") or el.attrib.get("creationdate") or ""
        for ch in el:
            ct = strip(ch.tag)
            if ct == "prop":
                pt = ch.attrib.get("type", "")
                if pt == "x-previous-source-text": prev = ch.text or ""
                elif pt == "x-next-source-text": nxt = ch.text or ""
                elif pt == "x-xtm-status": status = (ch.text or "").strip()
            elif ct == "tuv":
                lang = ch.attrib.get("{http://www.w3.org/XML/1998/namespace}lang") or ch.attrib.get("lang") or ""
                seg = "".join("".join(s.itertext()) for s in ch if strip(s.tag) == "seg")
                if lang.lower().startswith(src_pref): en = seg
                elif lang.lower().startswith(tgt_pref): ja = seg
        # When "use notapproved" is OFF, do not index notapproved TUs (exclude them from pre-translation candidates).
        if (not use_notapproved) and status == "notapproved":
            el.clear(); continue
        if en is not None and ja is not None:
            k = norm(en)
            if k:
                # Accumulate version history (deduplicate identical targets, keep the newest date).
                # build_index later replaces exact_target for multi-version keys with the newest date (newest-wins).
                hist = exact_hist.setdefault(k, [])
                rec = None
                for r in hist:
                    if r["ja"] == ja:
                        rec = r; break
                if rec is None:
                    hist.append({"ja": ja, "date": date, "tm": abspath, "status": status})
                elif date > rec["date"]:
                    rec["date"] = date; rec["tm"] = abspath; rec["status"] = status
                if k not in exact_target:
                    exact_target[k] = ja; src_tm[k] = abspath; src_status[k] = status
                    kid = len(keys); keys.append(k)
                    for tok in set(k.split()):
                        lst = inv.setdefault(tok, [])
                        if len(lst) < TOKCAP: lst.append(kid)
                elif is_product and len(k.split()) <= TERM_MAXTOK:
                    exact_target[k] = ja; src_tm[k] = abspath; src_status[k] = status
                if prev or nxt:
                    ice_ctx.setdefault(k, set()).add((h(norm(prev)), h(norm(nxt))))
                if is_product:
                    toks = k.split()
                    if 1 <= len(toks) <= TERM_MAXTOK and k not in product_terms and term_ok(k, ja):
                        product_terms[k] = {"en": XTAG.sub(" ", en).strip(), "ja": ja}
        el.clear()
        if n_tu % 100000 == 0:
            log("  ", os.path.basename(path), "TU", n_tu, "keys", len(keys))
    log("  done", os.path.basename(path), "TU", n_tu, "keys", len(keys))
    return n_tu


def _spec_fingerprint(specs, use_notapproved=True, src_lang="en", tgt_lang="ja"):
    """specs = list of (path, is_product). Fingerprint = version + each file's
    abspath + size + mtime_ns + role + use_notapproved flag + language pair.
    Any TMX change, flag change, or language-pair change -> different fingerprint
    (ON/OFF and each target language get their own cache)."""
    parts = [FORMAT_VERSION, "unapp=%d" % int(bool(use_notapproved)),
             "lang=%s>%s" % ((src_lang or "en").lower(), (tgt_lang or "ja").lower())]
    for path, is_product in specs:
        st = os.stat(path)
        parts.append("%s|%d|%d|%d" % (os.path.abspath(path).lower(),
                                      st.st_size, st.st_mtime_ns, int(is_product)))
    blob = "\n".join(parts)
    return hashlib.md5(blob.encode("utf-8")).hexdigest()[:16]


def build_index(specs, use_notapproved=True, log=print, src_lang="en", tgt_lang="ja"):
    """Build a fresh Index from specs = list of (path, is_product)."""
    idx = Index()
    src_pref = (src_lang or "en")[:2].lower(); tgt_pref = (tgt_lang or "ja")[:2].lower()
    t0 = time.time()
    for path, is_product in specs:
        role = "Product" if is_product else "primary"
        log("indexing %s TMX (streaming): %s" % (role, os.path.basename(path)))
        try:
            _index_tmx(idx, path, is_product, use_notapproved=use_notapproved, log=log, src_pref=src_pref, tgt_pref=tgt_pref)
        except ET.ParseError as _pe:
            # Do not stop the whole analysis on malformed XML (corrupt TM): keep what was indexed so far and continue.
            log("  WARN: TMX stopped early due to malformed XML: %s (%s). Using what was indexed so far and continuing."
                % (os.path.basename(path), _pe))
    # For source texts that accumulated multiple versions, adopt the newest-date target in exact_target (newest-wins).
    # Single-version keys (the majority) are unchanged (first-wins / Product overwrite).
    multi = 0
    for k, hist in idx.exact_hist.items():
        if len(hist) > 1:
            best = max(hist, key=lambda r: (r.get("date") or ""))
            if best.get("date") and idx.exact_target.get(k) != best["ja"]:
                idx.exact_target[k] = best["ja"]; multi += 1
            # Sync the chosen target's source TM and status (for write-back routing / confidence indicator)
            if best.get("tm"):
                idx.src_tm[k] = best["tm"]
            idx.src_status[k] = best.get("status", "")
    idx.meta = {
        "version": FORMAT_VERSION,
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
        "build_seconds": round(time.time() - t0, 1),
        "tmx": [{"path": p, "is_product": ip, "size": os.path.getsize(p)} for p, ip in specs],
        "unique_keys": len(idx.keys),
        "product_terms": len(idx.product_terms),
    }
    log("TMX done. unique keys: %d | product terms: %d | %.1fs"
        % (len(idx.keys), len(idx.product_terms), idx.meta["build_seconds"]))
    return idx


def load_or_build(specs, cache_dir, no_cache=False, rebuild=False, use_notapproved=True, log=print, src_lang="en", tgt_lang="ja"):
    """Return an Index for specs, using the on-disk cache when possible.

    specs           : list of (path, is_product)
    cache_dir       : folder holding idx_<fp>.pkl (+ .json sidecar)
    no_cache        : build in memory, do not read or write the cache
    rebuild         : ignore any existing cache entry and rebuild (then save)
    use_notapproved : when False, notapproved TUs are excluded from the index
                      (ON/OFF uses separate caches)
    src_lang/tgt_lang : source/target language codes (matched on the first 2
                      characters; default en/ja preserves the original
                      English->Japanese behavior)
    """
    fp = _spec_fingerprint(specs, use_notapproved, src_lang, tgt_lang)
    if no_cache:
        log("cache: disabled (--no-cache); building in memory")
        return build_index(specs, use_notapproved=use_notapproved, log=log, src_lang=src_lang, tgt_lang=tgt_lang)

    os.makedirs(cache_dir, exist_ok=True)
    pkl = os.path.join(cache_dir, "idx_%s.pkl" % fp)
    side = os.path.join(cache_dir, "idx_%s.json" % fp)

    if os.path.exists(pkl) and not rebuild:
        t0 = time.time()
        try:
            with open(pkl, "rb") as f:
                idx = pickle.load(f)
            if getattr(idx, "meta", {}).get("version") == FORMAT_VERSION:
                log("cache HIT: %s (%.1f MB) loaded in %.1fs | keys %d"
                    % (os.path.basename(pkl), os.path.getsize(pkl) / 1e6,
                       time.time() - t0, len(idx.keys)))
                return idx
            log("cache STALE (version mismatch); rebuilding")
        except Exception as e:
            log("cache unreadable (%s); rebuilding" % e)

    log("cache MISS: building index for fingerprint %s" % fp)
    idx = build_index(specs, use_notapproved=use_notapproved, log=log, src_lang=src_lang, tgt_lang=tgt_lang)
    try:
        t0 = time.time()
        with open(pkl, "wb") as f:
            pickle.dump(idx, f, protocol=pickle.HIGHEST_PROTOCOL)
        with open(side, "w", encoding="utf-8") as f:
            json.dump({"fingerprint": fp, **idx.meta}, f, ensure_ascii=False, indent=1)
        log("cache SAVED: %s (%.1f MB) in %.1fs"
            % (os.path.basename(pkl), os.path.getsize(pkl) / 1e6, time.time() - t0))
    except Exception as e:
        log("WARNING: could not write cache (%s); continuing without saving" % e)
    return idx


if __name__ == "__main__":
    # CLI to pre-build / inspect the cache without running an analysis.
    import argparse
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    ap = argparse.ArgumentParser(description="Build or inspect the Domo Translation Manager TMX index cache.")
    ap.add_argument("--tmx", required=True, help="primary TM (University)")
    ap.add_argument("--product-tmx", dest="product_tmx", default="")
    ap.add_argument("--cache-dir", required=True)
    ap.add_argument("--rebuild", action="store_true", help="force rebuild even if cached")
    ap.add_argument("--src-lang", dest="src_lang", default="en", help="source language code (default en)")
    ap.add_argument("--tgt-lang", dest="tgt_lang", default="ja", help="target language code (default ja)")
    a = ap.parse_args()
    specs = [(a.tmx, False)]
    if a.product_tmx:
        specs.append((a.product_tmx, True))
    idx = load_or_build(specs, a.cache_dir, rebuild=a.rebuild, src_lang=a.src_lang, tgt_lang=a.tgt_lang)
    print("ready. keys:", len(idx.keys), "product terms:", len(idx.product_terms))
