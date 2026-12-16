"""Tone and model melody of each hymn, by hymn id (issue #86): properties of the hymn (Menaion, Octoechos, ...), never of a date.

Committed data (titles only, no hymn text):
  data/hymn_meta.yaml         generated: the tone/melody each source prints for an id (`python -m yocal_service.hymn_meta build`)
  data/hymn_meta_parish.yaml  hand-entered from parish booklet score headings (locator per entry)
`info(hid)` resolves an id: tone and English melody name by precedence parish > DCS > ANCA (as texts); an Octoechos id carries
its tone (`oct/t{N}/...`). Canonical melody key = the Greek incipit of the model melody (automelon); a tone printed without a
melody = idiomelon. Sources that disagree are kept: `info(...)["conflicts"]` (texts verify, supplement).

Parsers shared by the text ingest (yocal_service) and the comparison (compare.py): `dcs_context` (DCS page: the mode and melody
lines printed before each hymn group), `anca_groups` (ANCA Vespers headings "For the Entrance in Tone One (**O strange wonder**)").
Tone numbering 1-8: pl.1 = 5, pl.2 = 6, grave = 7, pl.4 = 8.
"""
from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache

import yaml

from .rules import DATA

PRECEDENCE = ("parish", "dcs", "anca")
TONE_WORDS = {w: i for i, w in enumerate("ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT".split())}
_PLAGAL = {"first": 5, "second": 6, "fourth": 8, "1": 5, "2": 6, "4": 8}


def mode_of(label: str):
    """'... Mode 4.' -> 4; 'Mode pl. 4.' / 'Plagal of the First Mode' -> 8 / 5; 'Grave Mode' -> 7; 'in Tone Eight' -> 8; else None."""
    s = label or ""
    m = re.search(r"\bMode pl\.?\s*([124])\b", s, re.I) or re.search(r"\bPlagal (?:of the )?(First|Second|Fourth) Mode", s, re.I)
    if m:
        return _PLAGAL[m.group(1).lower()]
    if re.search(r"\bGrave Mode", s, re.I):
        return 7
    m = re.search(r"\bMode (\d)\b", s)
    if m:
        return int(m.group(1))
    m = re.search(r"\bin tone (\w+)", s, re.I)
    return TONE_WORDS.get(m.group(1).upper()) if m else None


# ------------------------------------------------------------------ DCS: mode + melody lines before a hymn group
_VERSE_TOPIC = re.compile(r"(liturgical|menaion|movable)\.verses$|ps$|bible$")
_BOOK_TOPIC = re.compile(r"(me|oc|tr|pe|eo|ho|he\.[a-z])\.")
_SAME_GROUP = re.compile(r"^(Sticheron|Verse)\b")


def dcs_context(rows) -> list:
    """DCS page rows in order ({kind: designation|heading|text, topic, field, text}; dcs_page.parse) -> [(row, ctx)] for each
    hymn text row of a service book (me/oc/tr/pe/eo/ho/he topics). ctx = {mode, melody, melody_en, melody_key, group} as far as
    the page prints them before the hymn's group. A group ends at the first header row (designation, `titles|ti.*`, mode line)
    after a hymn; psalm verses and 'Sticheron N.' designations inside a group do not end it."""
    out, ctx, fresh = [], {}, True

    def new():
        nonlocal ctx, fresh
        if not fresh:
            ctx, fresh = {}, True

    for r in rows:
        kind = r.get("kind")
        if kind in ("designation", "heading"):
            if _SAME_GROUP.match(r.get("text", "")):
                continue
            new()
            ctx["group"] = r["text"]
            m = mode_of(r["text"])
            if m:
                ctx["mode"] = m
            continue
        if kind != "text":
            continue
        t, f, text = r["topic"], r["field"], r.get("text", "")
        if t == "titles" and f.startswith("ti."):
            new()
            continue
        m = re.fullmatch(r"misc\.Mode(\d)", f) if t == "miscellanea" else None
        if m:
            new()
            ctx["mode"] = int(m.group(1))
            continue
        if re.fullmatch(r"he\.a\.m\d", t) and f.endswith((".name", ".greekname")):
            ctx["melody_key"] = f"{t}|{f.rsplit('.', 1)[0]}"
            ctx["melody" if f.endswith(".greekname") else "melody_en"] = unicodedata.normalize("NFC", text.strip().rstrip(".").strip())
            continue
        if not f.endswith(".text") or _VERSE_TOPIC.match(t):
            continue
        if _BOOK_TOPIC.match(t):
            out.append((r, dict(ctx)))
        fresh = False
    return out


# ------------------------------------------------------------------ ANCA Vespers (VESP, Abbr): headings name tone + melody
SECTIONS = {  # section -> (start, end) regexes over the Vespers text; #88 adds the Lity here
    "lihc": (r"“(?:O )?LORD,? I HAVE CRIED” IN TONE|We chant .O Lord, I Have Cried", r"GLADSOME LIGHT|O GLADSOME|\n\s*4\.\)"),
    "aposticha": (r"(?m)^\s*(?:THE )?APOSTICHA (?:FOR|OF) ", r"SIMEON|TRISAGION PRAYERS|\n\s*7\.\)"),
}
_HEAD = re.compile(r"^\s{8,}((?:Also )?[Ff]or (?:the|St|Ss|Sts|Saint|Holy|Our)\b.*|FOR .*?\bIN TONE \w+.*)$|"
                   r"^\s*((?:THE )?(?:DOXASTICON|THEOTOKION|DOGMATIKON|APOSTICHA)\b.*)$")
_SUBTONE = re.compile(r"^\s{8,}In Tone (\w+)\s*(\(\*\*.+\*\*\))?\s*$")  # 'In Tone Two' inside a group: the tone changes
_MEL = re.compile(r"\(\*\*(.+?)\*\*\)")
_PAGE = re.compile(r"^\s*[A-Z][a-z]+ \d{1,2}(?:, \d{4})?\s{3,}\S.*\s{3,}\S")  # running header/footer: 'November 21   Great Vespers 3   ...'
_STOP = re.compile(r"^\s*(?:•|Deacon:|Priest:|Choir:|People:|Reader:|\d+\.\))")


def _kind(h: str) -> str:
    u = h.upper()
    return ("doxastikon" if "DOXASTICON" in u else "theotokion" if re.search(r"THEOTOKION|DOGMATIKON", u)
            else "aposticha" if u.startswith(("APOSTICHA", "THE APOSTICHA")) else "stichera")


def _owner(h: str) -> str:
    """Owner phrase of a heading, upper case: 'For the Entrance in Tone One' -> 'THE ENTRANCE'."""
    u = re.sub(r"\(.*?\)", " ", h.upper())
    m = re.search(r"\b(?:FOR|OF)\s+(.*?)(?:\s+(?:FROM THE OCTOECHOS\s+)?IN (?:THE )?(?:TONE|EIGHT TONES).*)?$", u.strip())
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ("RESURRECTION" if "OCTOECHOS" in u else "")


def _body(lines: list) -> list:
    """Lines under one heading -> [{verse, text}] hymns: 'Verse N.' starts a hymn (its psalm verse runs to the first line ending
    a sentence); 'Glory to the Father ...'/'Both now ...' up to 'Amen.' is dropped; the first hymn may have no verse."""
    hymns, cur, in_verse, in_doxa = [], None, False, False
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        m = re.match(r"Verse (\d+)\.\s*(.*)", s)
        if m:
            cur = {"verse": int(m.group(1)), "text": []}
            hymns.append(cur)
            in_verse = not re.search(r"[.!?;:]['’”]?$", m.group(2))
            continue
        if in_verse:
            in_verse = not re.search(r"[.!?]['’”]?$", s)
            continue
        if (cur is None or not cur["text"]) and re.match(r"(Glory to the Father|Both now)", s):
            in_doxa = not s.endswith("Amen.") and not s.endswith("Holy Spirit.")
            continue
        if in_doxa:
            in_doxa = not s.endswith("Amen.")
            continue
        if s.startswith("(") and s.endswith(")"):
            continue
        if cur is None:
            cur = {"verse": None, "text": []}
            hymns.append(cur)
        cur["text"].append(s)
    return [{"verse": h["verse"], "text": re.sub(r"\s+", " ", " ".join(h["text"])).strip()} for h in hymns if h["text"]]


def anca_groups(txt: str) -> list:
    """ANCA Vespers text -> [{section, heading, kind, owner, also, tone, melody_en, hymns: [{verse, text}]}] in print order.
    kind: stichera | aposticha | doxastikon | theotokion. Only the sections in SECTIONS are read."""
    out = []
    for sec, (a, b) in SECTIONS.items():
        m = re.search(a, txt)
        if not m:
            continue
        rest = txt[m.start():]
        e = re.search(b, rest[10:])
        span = rest[: e.start() + 10] if e else rest
        lines = [ln for ln in span.splitlines() if not _PAGE.match(ln)]
        cur = None
        i = 0
        while i < len(lines):
            ln = lines[i]
            h = _HEAD.match(ln)
            st = _SUBTONE.match(ln)
            if st and cur is not None:
                cur = {**cur, "tone": TONE_WORDS.get(st.group(1).upper()), "_lines": [], "also": True,
                       "melody_en": st.group(2)[3:-3].strip() if st.group(2) else None}
                out.append(cur)
            elif h and not re.search(r"I HAVE CRIED", ln, re.I):
                head = (h.group(1) or h.group(2)).strip()
                if not re.search(r"tone", head, re.I) and i + 1 < len(lines) and re.match(r"\s*IN TONE", lines[i + 1]):
                    i += 1
                    head += " " + lines[i].strip()
                if not _MEL.search(head) and i + 1 < len(lines) and re.fullmatch(r"\s*\(\*\*.+\*\*\)\s*", lines[i + 1]):
                    i += 1
                    head += " " + lines[i].strip()
                mel = _MEL.search(head)
                cur = {"section": sec, "heading": re.sub(r"\s+", " ", head), "kind": _kind(head), "owner": _owner(head),
                       "also": head.upper().startswith("ALSO"), "tone": mode_of(head), "melody_en": mel.group(1).strip() if mel else None,
                       "_lines": []}
                if "EIGHT TONES" in head.upper():
                    cur["tone"] = None
                out.append(cur)
            elif cur is not None:
                if _STOP.match(ln):
                    cur = None
                else:
                    cur["_lines"].append(ln)
            i += 1
    for g in out:
        g["hymns"] = _body(g.pop("_lines"))
    return out


# ------------------------------------------------------------------ the committed table
@lru_cache(maxsize=1)
def table() -> dict:
    """{'melodies': {greek: {...}}, 'hymns': {id: {dcs: {...}, anca: [{...}], parish: {...}}}} (generated + parish files)."""
    def load(name):  # NFC: Greek typed by hand (tonos) and DCS's (oxia) compare equal
        p = os.path.join(DATA, name)
        return (yaml.safe_load(unicodedata.normalize("NFC", open(p, encoding="utf-8").read())) or {}) if os.path.exists(p) else {}
    gen, par = load("hymn_meta.yaml"), load("hymn_meta_parish.yaml")
    hy = {k: dict(v) for k, v in (gen.get("hymns") or {}).items()}
    for hid, v in (par.get("hymns") or {}).items():
        hy.setdefault(hid, {})["parish"] = v
    mel = {k: dict(v) for k, v in (gen.get("melodies") or {}).items()}
    for g, v in (par.get("melodies") or {}).items():  # parish English names of melodies
        e = mel.setdefault(g, {})
        e["en"] = {**(e.get("en") or {}), "parish": v["en"]}
    return {"melodies": mel, "hymns": hy}


def _melody_by_name(name: str, src: str, tone=None):
    """ANCA / a parish booklet print only an English melody name: -> the Greek key, when exactly one melody of that tone is known
    under that name for that source (names are attached to melodies through ids the DCS also names). A name printed with another
    tone stays unmapped (one incipit can head model melodies in two tones)."""
    n = _norm(name)
    hits = [g for g, v in table()["melodies"].items() if any(_norm(x) == n for x in _names(v, src))
            and not (tone and v.get("tone") and v["tone"] != tone)]
    return hits[0] if len(hits) == 1 else None


def _names(m: dict, src: str) -> list:
    v = (m.get("en") or {}).get(src)
    return v if isinstance(v, list) else [v] if v else []


def _norm(s: str) -> str:
    return re.sub(r"[^a-z ]", "", (s or "").lower()).strip()


def observations(hid: str) -> list:
    """[(source, tone, melody_gr, melody_en, where, melody_stated)] the sources print for this id (parish, dcs, each ANCA file).
    melody_stated: the source prints a melody line wherever there is one (DCS, parish scores); ANCA only when it names one (its
    headings often omit it: Feb 1 prosomia), so ANCA alone never makes a hymn an idiomelon."""
    e = table()["hymns"].get(hid) or {}
    out = []
    p = e.get("parish")
    if p:
        g = p.get("melody") or (_melody_by_name(p["melody_en"], "parish", p.get("tone")) if p.get("melody_en") else None)
        out.append(("parish", p.get("tone"), g, p.get("melody_en"), p.get("locator", "parish booklet"), True))
    d = e.get("dcs")
    if d:
        out.append(("dcs", d.get("tone"), d.get("melody"), None, d.get("seen", ""), True))
    for a in e.get("anca") or []:
        g = _melody_by_name(a["melody_en"], "anca", a.get("tone")) if a.get("melody_en") else None
        out.append(("anca", a.get("tone"), g, a.get("melody_en"), a.get("seen", ""), bool(a.get("melody_en"))))  # ANCA may omit a melody line
    return out


def _id_tone(hid: str):
    m = re.match(r"oct/t(\d)/", hid)
    return int(m.group(1)) if m else None


@lru_cache(maxsize=4096)
def info(hid: str) -> dict:
    """-> {tone, melody (Greek incipit) | None, melody_en, idiomelon (True/False/None = unknown), sources, conflicts}."""
    obs = observations(hid)
    idt = _id_tone(hid)
    tones = [(s, t) for s, t, *_ in obs if t]
    tone = idt or next((t for s, t in sorted(tones, key=lambda x: PRECEDENCE.index(x[0]))), None)
    conflicts = []
    seen_t = {t for _, t in tones} | ({idt} if idt else set())
    if len(seen_t) > 1:
        conflicts.append("tone: " + "; ".join(f"{s} {t} ({w})" for s, t, _, _, w, _ in obs if t) + (f"; id {idt}" if idt else ""))
    stated = [o for o in sorted(obs, key=lambda o: PRECEDENCE.index(o[0])) if o[1] and o[5]]  # print a tone and any melody line
    auto = [o for o in stated if o[3] and AUTOMELON.search(o[3])]  # ANCA '(**The original melody**)': the hymn is its own model
    named_ = [o for o in stated if o[3] and not AUTOMELON.search(o[3])]
    melody = next((g for src in PRECEDENCE for s, t, g, en, w, _ in obs if s == src and g), None)
    printed = [(s, g or en) for s, t, g, en, w, _ in stated]
    if (melody or named_) and any(not x for s, x in printed):
        conflicts.append("melody: " + "; ".join(f"{s} {x or 'idiomelon'}" for s, x in printed))
    gs = {g for s, t, g, en, w, _ in obs if g}
    if len(gs) > 1:
        conflicts.append("melody: " + "; ".join(sorted(gs)))
    mt = (table()["melodies"].get(melody) or {}).get("tone") if melody else None
    if mt and tone and mt != tone:
        conflicts.append(f"tone {tone} but the melody {melody} is tone {mt}")
    if melody or named_:
        idiomelon = False
    elif stated:
        idiomelon = not auto
    else:  # Octoechos stichera with no source yet: idiomela of the tone (issue #86)
        idiomelon = True if idt and re.search(r"/(lihc\d+|aposticha\d+|theotokion\w+)$", hid) else None
    en = melody_name(melody) if melody else (named_[0][3] if named_ else None)  # a name no source maps to Greek yet: shown as printed
    return {"tone": tone, "melody": melody, "melody_en": en, "idiomelon": idiomelon, "automelon": bool(auto) and not (melody or named_),
            "sources": [o[0] for o in obs], "conflicts": conflicts}


def melody_name(greek: str) -> str | None:
    """English display name of a melody: parish > DCS > ANCA (the first of each source's names)."""
    m = table()["melodies"].get(greek) or {}
    return next((n[0] for src in PRECEDENCE if (n := _names(m, src))), None)


AUTOMELON = re.compile(r"original melody|automelon|its own melody", re.I)


def phrase(tone, melody=None, melody_en=None, idiomelon=None, automelon=None) -> str:
    """'Tone 1, to Ὢ τοῦ παραδόξου θαύματος (Marvel at the wondrous paradox)' | 'Tone 6, to “Having laid up all their hope”'
    (no Greek known yet) | 'Tone 8 (idiomelon)' | 'Tone 1 (automelon)' | 'Tone 8' | ''."""
    if not tone:
        return ""
    s = f"Tone {tone}"
    if melody:
        return s + f", to {melody}" + (f" ({melody_en})" if melody_en else "")
    if melody_en:
        return s + f", to “{melody_en}”"
    return s + (" (automelon)" if automelon else " (idiomelon)" if idiomelon else "")
