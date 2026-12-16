"""ANCA 'Liturgy Variables' (READ) texts -> hymn ids, from each block's own heading (never from our Rules).

The heading names the hymn ("KONTAKION OF ENTRANCE OF THE THEOTOKOS IN TONE FOUR"); the calendar DB is used only to find the
Menaion date of a saint the heading names (the file date's principal commemoration). Anything the heading does not name
unambiguously is skipped and counted, never guessed.
"""
from __future__ import annotations

import datetime as dt
import glob
import os
import re
import unicodedata
from collections import Counter

from . import anca_read

KIND = {"APOLYTIKION": "apolytikion", "KONTAKION": "kontakion", "KOINONIKON": "communion", "MEGALYNARION": "megalynarion",
        "EISODIKON": "eisodikon", "HYPAKOE": "hypakoe"}
TONES = {w: i for i, w in enumerate("ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT".split())}

# owner phrase (substring of the heading's "OF/FOR ..." part, normalised) -> id base. First match wins: specific before general.
MOVABLE = [("GREGORY PALAMAS", -35), ("JOHN CLIMACUS", -21), ("JOHN OF THE LADDER", -21), ("MARY OF EGYPT", -14), ("MID-PENTECOST", 24), ("THOMAS SUNDAY", 7), ("SUNDAY OF THOMAS", 7), ("ANTI-PASCHA", 7), ("JOSEPH OF ARIMATH", 14), ("MYRRH-BEAR", 14), ("MYRRHBEAR", 14), ("PARALYTIC", 21), ("SAMARITAN", 28),
           ("BLIND", 35), ("ASCENSION", 39), ("FATHERS OF THE FIRST", 42), ("PENTECOST", 49), ("PASCHA", 0), ("PALM SUNDAY", -7),
           ("LAZARUS", -8), ("FORGIVENESS", -49), ("LAST JUDGMENT", -56), ("PRODIGAL", -63), ("PUBLICAN", -70),
           ("FIRST SUNDAY OF GREAT LENT", -42), ("SECOND SUNDAY OF GREAT LENT", -35), ("THIRD SUNDAY OF GREAT LENT", -28),
           ("FOURTH SUNDAY OF GREAT LENT", -21), ("FIFTH SUNDAY OF GREAT LENT", -14)]
NAMED = [(r"ALL SAINTS OF ANTIOCH", "all_saints_antioch"), (r"ALL SAINTS OF NORTH AMERICA", "all_saints_north_america"),
         (r"SUNDAY BEFORE (THE )?NATIVITY", "before_nativity"), (r"SUNDAY AFTER (THE )?NATIVITY", "after_nativity"), (r"FOREFATHERS", "forefathers"),
         (r"SUNDAY BEFORE (THE )?(THEOPHANY|EPIPHANY)", "before_theophany"), (r"SUNDAY AFTER (THE )?(THEOPHANY|EPIPHANY)", "after_theophany"),
         (r"SUNDAY BEFORE (THE )?(ELEVATION|EXALTATION)", "before_elevation"), (r"SUNDAY AFTER (THE )?(ELEVATION|EXALTATION)", "after_elevation")]
FIXED = [("PREPARATION OF CHRIST", "12-20"), ("THEOTOKOS' NATIVITY", "09-07"), ("FOREFEAST OF THE NATIVITY OF THE THEOTOKOS", "09-07"),
         ("FOREFEAST OF THE NATIVITY", "12-20"), ("FOREFEAST OF THE NATIVITY OF CHRIST", "12-20"), ("FOREFEAST OF CHRIST", "12-20"),
         ("FOREFEAST OF THEOPHANY", "01-02"), ("FOREFEAST OF THE THEOPHANY", "01-02"), ("FOREFEAST OF THE ENTRANCE", "11-20"),
         ("FOREFEAST OF THE NATIVITY OF THE THEOTOKOS", "09-07"), ("FOREFEAST OF THE DORMITION", "08-14"),
         ("FOREFEAST OF THE TRANSFIGURATION", "08-05"), ("FOREFEAST OF THE ELEVATION", "09-13"), ("FOREFEAST OF THE MEETING", "02-01"),
         ("FOREFEAST OF THE PRESENTATION", "02-01"), ("FOREFEAST OF THE ANNUNCIATION", "03-24"),
         ("NATIVITY OF THE THEOTOKOS", "09-08"), ("NATIVITY OF JOHN", "06-24"), ("NATIVITY OF THE FORERUNNER", "06-24"),
         ("NATIVITY OF CHRIST", "12-25"), ("ENTRANCE OF THE THEOTOKOS", "11-21"), ("ENTRANCE OF THE MOST HOLY THEOTOKOS", "11-21"),
         ("CIRCUMCISION", "01-01"), ("THEOPHANY", "01-06"), ("MEETING OF", "02-02"), ("PRESENTATION OF CHRIST", "02-02"),
         ("PRESENTATION OF OUR LORD", "02-02"), ("ANNUNCIATION", "03-25"), ("TRANSFIGURATION", "08-06"),
         ("DORMITION OF RIGHTEOUS ANNA", "07-25"), ("DORMITION OF ST ANNA", "07-25"), ("DORMITION OF ANNA", "07-25"), ("DORMITION", "08-15"),
         ("ELEVATION", "09-14"), ("EXALTATION", "09-14"), ("PLACING OF THE ROBE", "07-02"), ("PLACING OF THE SASH", "08-31"),
         ("PLACING OF THE BELT", "08-31"), ("PROPHET ELIAS", "07-20"), ("PROPHET ELIJAH", "07-20"), ("ARCHANGEL", "11-08"),
         ("THREE HIERARCHS", "01-30"), ("SYNAXIS OF JOHN THE BAPTIST", "01-07"), ("SYNAXIS OF THE FORERUNNER", "01-07"),
         ("BEHEADING", "08-29"), ("PETER AND PAUL", "06-29"), ("CONSTANTINE AND HELEN", "05-21"), ("HOLY CROSS", "09-14"),
         ("PRESENTATION", "02-02"), ("ENTRANCE", "11-21")]  # Vespers headings: 'For the Entrance' (after 'FOREFEAST OF THE ENTRANCE')
COMMON = {"APOSTLE": "apostle", "APOSTLES": "apostle", "HIERARCH": "hierarch", "HIERARCHS": "hierarch", "MARTYR": "martyr",
          "MARTYRS": "martyr", "THEOTOKOS": "theotokos", "RIGHTEOUS": "righteous"}  # koinonikon "FOR THE APOSTLE": a common hymn
STOP = set(("SAINT ST ST. SS SS. STS HOLY GREAT GREATMARTYR GREAT-MARTYR MARTYR MARTYRS APOSTLE APOSTLES EVANGELIST FATHER FATHERS AMONG "
            "SAINTS BISHOP ARCHBISHOP WONDERWORKER VENERABLE RIGHTEOUS GLORIOUS PROPHET CONFESSOR MOTHER HIEROMARTYR OUR THE AND OF "
            "FOR WITH ALL HIS HER THEIR EQUAL-TO-THE-APOSTLES PATRIARCH NEW").split())
SUNDAY_PLAIN = re.compile(r"SUNDAY (AFTER PENTECOST|OF (LUKE|MATTHEW))")  # the tone's prokeimenon


def _norm(s: str) -> str:
    s = re.sub(r"\([^)]*\)", " ", s.upper()).replace("’", "'").replace("ST.", "ST ")
    return re.sub(r"\s+", " ", s).strip(" .")


def _tone(h: str):
    m = re.search(r"IN TONE (\w+)", h)
    return TONES.get(m.group(1)) if m else None


def saint_date(owner: str, facts: dict) -> tuple:
    """Owner phrase naming a saint -> (menaion date, None) when it names the file date's principal commemoration; else (None, reason)."""
    toks = {t for t in re.findall(r"[A-Z][A-Z'\-]{3,}", owner) if t not in STOP}
    if not toks:
        return None, "saint: no distinctive name"
    words = lambda s: set(re.findall(r"[A-Z][A-Z'\-]{3,}", _norm(unicodedata.normalize("NFKD", s or "").replace("Œ", "OE").replace("œ", "oe"))))
    same = lambda a, b: any(x[:5] == y[:5] for x in a for y in b)  # spelling variants: Theodosios/Theodosius, Paraskeva/Parasceva
    if same(toks, words(facts.get("principal_name"))):
        return facts.get("menaion_key") or facts["mmdd"], None
    if same(toks, words(facts.get("other_commem"))):
        return None, "saint: not the principal commemoration (numbering unknown)"
    return None, "saint: not in the calendar for the date"


def owner_base(owner: str, facts_fn) -> tuple:
    """Owner phrase -> (id base like 'men/11-21' | 'mov/7' | 'named/forefathers', None) or (None, reason)."""
    if re.search(r"\b(MONDAY|TUESDAY|WEDNESDAY|THURSDAY|FRIDAY|SATURDAY|DAY BEFORE|DAY AFTER)\b", owner) and "LAZARUS" not in owner:
        return None, "weekday proper (not a Sunday/feast hymn id)"
    for sub, p in MOVABLE:
        if sub in owner and not (sub == "PENTECOST" and "SUNDAY AFTER" in owner):
            return f"mov/{p}", None
    if owner.strip() == "ALL SAINTS":
        return "mov/56", None
    for rx, slug in NAMED:
        if re.search(rx, owner):
            return f"named/{slug}", None
    for sub, mmdd in FIXED:
        if sub in owner:
            return f"men/{mmdd}", None
    facts = facts_fn()
    if facts is None:
        return None, "saint: date not in the calendar DB"
    if "FATHERS" in owner:  # which Sunday of the Fathers: by the file's own date (season/month), not by our Rules
        if 0 < facts["pascha_days"] < 50:
            return "mov/42", None
        fc = {"07": "fathers_4th_council", "10": "fathers_7th_council"}.get(facts["mmdd"][:2])
        return (f"named/{fc}", None) if fc else (None, "fathers: which council not named")
    if re.fullmatch(r"(THE )?(FEAST|LEAVE-TAKING( OF THE FEAST)?)", owner):  # "of the feast": the feast the calendar has on that date
        from yocal_rules.hymns import day_feast
        fb = day_feast(facts)
        return (fb, None) if fb else (None, "feast: no feast in the calendar for the date")
    d, why = saint_date(owner, facts)
    return (f"men/{d}", None) if d else (None, why)


_HEAD = re.compile(r"^(?:THE )?(?:(PASCHAL|RESURRECTIONAL|ORDINARY) )?(APOLYTIKION|KONTAKION|KOINONIKON|MEGALYNARION|EISODIKON|HYPAKOE)"
                   r"(?: \(COMMUNION HYMN\))?(?: (?:OF|FOR) (.*?))?(?: IN TONE \w+)?$")


def heading_id(heading: str, sub: list, facts_fn, file_tone=None) -> tuple:
    """One READ block -> (hymn id, None) or (None, reason it is skipped)."""
    raw = heading.upper()
    h = _norm(re.sub(r"\(COMMUNION HYMN\)", "", raw))
    h = re.sub(r"\b(CHANT|CHORAL)\b", "", h).strip()
    if h.startswith(("ST BASIL LITURGY MEGALYNARION",)):
        return "lit/basil/megalynarion", None
    if h == "THE EPISTLE" or h.startswith("THE EPISTLE"):
        return _prokeimenon(sub, facts_fn, file_tone)
    m = _HEAD.match(h)
    if not m:
        return None, "not a hymn heading"
    adj, kind_w, owner = m.group(1), m.group(2), (m.group(3) or "").strip()
    kind, tone = KIND[kind_w], _tone(h)
    if adj == "RESURRECTIONAL" and kind == "apolytikion" and tone:
        return f"oct/t{tone}/sun/apolytikion", None
    if adj == "ORDINARY" and kind == "kontakion":
        return ("hor/kontakion/protection", None) if tone == 2 else (None, "ordinary kontakion not in tone 2")
    if adj == "PASCHAL" and kind == "apolytikion":
        return "mov/0/troparion", None
    if kind == "kontakion" and "SUNDAYS IN GREAT LENT" in owner:
        return "men/03-25/kontakion", None  # the Lenten Sunday kontakion: "To thee, the Champion Leader"
    if not owner:
        return None, f"{kind}: no owner named"
    if kind == "communion" and owner.replace("THE ", "") in COMMON:
        return f"lit/communion/common/{COMMON[owner.replace('THE ', '')]}", None
    if "ORDINARY SUNDAYS" in owner or "ORDINARY WEEKDAYS" in owner:
        return None, f"{kind}: ordinary (fixed text)"
    base, why = owner_base(owner, facts_fn)
    if not base:
        return None, f"{kind}: {why}"
    if base == "mov/0" and kind == "apolytikion":
        kind = "troparion"
    return f"{base}/{kind}", None


def _prokeimenon(sub: list, facts_fn, file_tone) -> tuple:
    """The Epistle block's subtitle names whose prokeimenon it prints: '(For the 24th Sunday after Pentecost)', '(For St. X)'."""
    owner = _norm(" ".join(sub).replace("(", " ").replace(")", " ").replace("*", " ")).removeprefix("FOR ").removeprefix("THE ").strip()
    if not owner:
        return None, "prokeimenon: owner not printed"
    if SUNDAY_PLAIN.search(owner) and "GREAT LENT" not in owner:
        return (f"lit/sun/t{file_tone}/prokeimenon", None) if file_tone else (None, "prokeimenon: tone unknown")
    base, why = owner_base(owner, facts_fn)
    return (f"{base}/prokeimenon", None) if base else (None, f"prokeimenon: {why}")


def prokeimenon_parts(body: list) -> list:
    """Epistle block text before 'The Reading ...' -> [refrain, verse]."""
    pre = re.split(r"\bThe Reading\b", " ".join(body), maxsplit=1, flags=re.I)[0].strip()
    parts = re.split(r"(?<=[.!?])\s+", pre, maxsplit=1)
    return [p.strip() for p in parts if p.strip()]


def hymn_text(hid: str, body: list) -> str:
    keep = [p for p in body if not p.startswith(("**", "Priest:", "Deacon:")) and "Copyright" not in p]
    if hid.endswith("/communion"):  # the Alleluia is added when shown
        keep = [re.sub(r"(\s*Alleluia[.!,]?)+\s*$", "", p, flags=re.I).strip() for p in keep]
    return "\n\n".join(p for p in keep if p)


# Saints' communion hymns are class commons (ANCA prints them under 'FOR THE SAINT/APOSTLE/HIERARCHS/...'): keyed by the text itself.
COMMON_TEXT = [(r"^His (sound|voice) hath gone (forth|out)", "apostle"), (r"^Their (sound|voice|proclamation) (hath )?(gone|went) (forth|out)", "apostles"),
               (r"everlasting remembrance|remembered for ever", "remembrance"), (r"maketh His angels spirits|makes His angels spirits", "angels")]


def is_tone_prokeimenon(tx, tone: int, text: str) -> bool:
    """The Sunday prokeimenon of the tone (other saved copies: parish booklet, DCS), in another translation or the same."""
    from .harvest import sim, toks
    from .texts import get
    t = get(tx, f"lit/sun/t{tone}/prokeimenon", parish={}, principal=None)
    return bool(t) and t["source"] != "anca" and sim(toks(text.split("\n\n")[0]), toks(t["parts"][0])) >= TONE_SAME


TONE_SAME = 0.6  # refrain overlap; below it, shared words ('Lord', 'people', 'bless') make different psalms look alike


def common_communion(text: str):
    """Communion hymn text -> 'lit/communion/common/<class>' when it is one of the saints' commons, else None."""
    return next((f"lit/communion/common/{c}" for rx, c in COMMON_TEXT if re.search(rx, text, re.I)), None)


# ------------------------------------------------------------------ Litia and Artoklasia (LITART) files (#88)
# The file's title names whose Lity it is; its headings name the Lity doxastika and the two Artoklasia hymns. File date = the
# eve, so the owner is looked up on the next day. Several commemorations in the title -> skipped (whose doxastikon is unclear).
_LITART_FOOT = re.compile(r"Litia/Artoklasia \d|Copyright|Holy Transfiguration|Pentecostarion, The Octoechos|authorization of Holy|may not be|^Monastery,")
_LITART_NOT_OWNER = re.compile(r"^(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day, \w+ \d|\w+ \d\d?$|(?:The )?Service of the Litia|The Litia and Artoklasia of|\(served on)", re.I)
_LITY_HEAD = re.compile(r"^(?:THE )?(?:FIRST |SECOND )?DOXASTIC(?:ON|A)(?: (?:&|AND) THEOTOKION)? (?:AT|OF) (?:THE )?LITIA PROCESSION\b")
_GLORY = re.compile(r"^Glory to the Father,? and to the Son,? and to the Holy Spirit[;.,]?\s*(both now and ever,? and unto ages of ages[.,]? Amen\.?)?\s*", re.I)
_NOW = re.compile(r"^Both now and ever,? and unto ages of ages[.,]? Amen\.?\s*", re.I)
_ROLE = re.compile(r"^(Clergy|Choir|Priest|Deacon|Reader|People):\s*")
FIXED_LITART = {"THEOTOKION": "lit/vespers/theotoke_parthene", "TROPARION": "lit/vespers/artoklasia_ps33"}


def litart_owner(title: list, facts_fn) -> tuple:
    """Title lines -> (id base, None) when they name one owner; (None, reason) otherwise."""
    lines = [_norm(l) for l in title if not _LITART_NOT_OWNER.search(l)]
    if not lines:
        return None, "litart: no title"
    base, why = owner_base(" ".join(lines), facts_fn)
    each = {b for b, _ in (owner_base(l, facts_fn) for l in lines)}
    if not base or (len(lines) > 1 and each != {base}):  # every title line must name the same owner
        return None, f"litart: owner unclear ({why or 'several commemorations'})"
    return base, None


def _paras(lines: list) -> list:
    out, cur = [], []
    for l in lines + [""]:
        if l:
            cur.append(_ROLE.sub("", l))
        elif cur:
            out.append(re.sub(r"\s+", " ", " ".join(cur)).strip())
            cur = []
    return out


def litart_blocks(txt: str, facts_fn) -> tuple:
    """LITART text -> ([(hymn id, text, heading, tone)], Counter of skips)."""
    st, out = Counter(), []
    raw = [l.replace("\uf0b7", "•").rstrip() for l in txt.split("\n") if not _LITART_FOOT.search(l)]  # \uf0b7: Symbol-font bullet
    strip = [l.strip() for l in raw]
    first = next((i for i, t in enumerate(strip) if t.startswith("•") or (t and anca_read._is_heading(re.sub(r"\([^)]*\)", "", t)))), len(strip))
    base, why = litart_owner([t for t in strip[:first] if t], facts_fn)
    art = next((i for i, t in enumerate(strip) if t.upper() == "THE ARTOKLASIA"), len(strip))
    lit = next((i for i, t in enumerate(strip) if t.upper() == "THE LITIA"), art)
    # Lity doxastika: from the first DOXASTICON/A heading to the end of its section (rubric bullet/paragraph or 'The Litia')
    head = next((i for i in range(first, lit) if _LITY_HEAD.match(strip[i])), None)
    if head is None:
        st["litart: no doxastikon heading" if any("LITIA PROCESSION" in t for t in strip[:lit]) else "litart: no Lity hymns printed"] += 1
    elif not base:
        st[why] += 1
    else:
        tone = _tone(_norm(strip[head]))
        lines, sub_tone, tones = [], None, {}
        i = head
        while i < lit and not strip[i].startswith(("•", "After the Litia")):
            t = strip[i]
            i += 1
            sub = re.fullmatch(r"For .+? in Tone (\w+)\.?", t, re.I)
            owner_line = re.fullmatch(r"For .{2,70}", t) and len(raw[i - 1]) - len(raw[i - 1].lstrip()) >= 15  # centred 'For St. Nicholas'
            other_head = t and anca_read._is_heading(re.sub(r"\([^)]*\)", "", t))  # e.g. 'THEOTOKION IN TONE SIX (BP BASIL)'
            if sub or _LITY_HEAD.match(t) or owner_line or other_head:  # (sub)headings: whose hymn, which tone
                sub_tone = (TONES.get(sub.group(1).upper()) if sub else _tone(_norm(t)) if _LITY_HEAD.match(t) else None) or sub_tone
                lines.append("")
                continue
            if _GLORY.match(t) or _NOW.match(t):  # a doxology starts a part
                lines.append("")
                tones["now" if _NOW.match(t) else ""] = sub_tone or tone
            lines.append(t)
        parts, cur = {"": [], "now": []}, ""
        for para in _paras(lines):
            if _NOW.match(para):
                cur = "now"
            elif _GLORY.match(para):
                cur = ""
            para = _NOW.sub("", _GLORY.sub("", para)).strip()
            if para:
                parts[cur].append(para)
        for suffix, part in parts.items():
            if part:
                out.append((f"{base}/doxastikonlity{suffix}", "\n\n".join(part), strip[head], tones.get(suffix, tone)))
    # Artoklasia: 'THEOTOKION IN TONE N' and 'TROPARION IN TONE N' after 'The Artoklasia' (fixed hymns)
    i = art
    while i < len(strip):
        t = re.sub(r"\s*\([^)]*\)", "", strip[i])
        m = re.fullmatch(r"(THEOTOKION|TROPARION) IN TONE (\w+)", t)
        if m:
            body, j = [], i + 1
            while j < len(strip) and not strip[j].startswith(("•", "Deacon:", "Great Vespers", "The following")) and not anca_read._is_heading(strip[j]):
                body.append(strip[j])
                j += 1
            text = " ".join(_paras(body))
            if text:
                out.append((FIXED_LITART[m.group(1)], text, strip[i], TONES.get(m.group(2))))
            i = j
            continue
        if anca_read._is_heading(t) and t.startswith(("THEOTOKION", "TROPARION")):
            st[f"litart: artoklasia heading not fixed ({t[:40]})"] += 1
        if t == "THE GREAT DISMISSAL":
            break
        i += 1
    return out, st


def ingest_litart(tx, put, cache: str, facts_for) -> Counter:
    """Every cached LITART file -> tx (source 'anca'): the feast's Lity doxastika and the Artoklasia hymns, keyed by heading."""
    st = Counter()
    for fn in sorted(glob.glob(os.path.join(cache, "anca-*-LITART.txt"))):
        txt = open(fn, encoding="utf-8").read()
        m = re.search(r"anca-(\d{4}-\d\d-\d\d)-LITART", fn)
        if not txt or not m:
            continue
        day = m.group(1)
        st["litart files"] += 1
        cache_f = {}
        facts_fn = lambda: cache_f.setdefault("f", facts_for(dt.date.fromisoformat(day) + dt.timedelta(days=1)))  # the eve's file: the next day's Lity
        blocks, skips = litart_blocks(txt, facts_fn)
        st.update(skips)
        for hid, text, heading, tone in blocks:
            put(tx, "anca", hid, text, f"ANCA Litia and Artoklasia {day}", day, label=re.sub(r"\s+", " ", heading), tone=tone)
            st["litart stored"] += 1
    return st


def ingest(tx, put, cache: str, facts_for) -> Counter:
    """Every cached READ file -> tx (source 'anca', key = hymn id). facts_for(date) -> calendar facts or None."""
    st = Counter()
    for fn in sorted(glob.glob(os.path.join(cache, "anca-*-READ.txt"))):
        txt = open(fn, encoding="utf-8").read()
        m = re.search(r"anca-(\d{4}-\d\d-\d\d)-READ", fn)
        if not txt or not m:
            continue
        day = m.group(1)
        st["files"] += 1
        blocks = anca_read.parse(txt)
        cache_f = {}
        facts_fn = lambda: cache_f.setdefault("f", facts_for(dt.date.fromisoformat(day)))
        res = [b for b in blocks if re.match(r"RESURRECTIONAL APOLYTIKION", b["heading"].upper())]
        file_tone = _tone(_norm(res[0]["heading"])) if res else None
        for b in blocks:
            hid, why = heading_id(b["heading"], b["sub"], facts_fn, file_tone)
            if not hid and "KOINONIKON" in b["heading"].upper() and b["body"]:  # 'FOR THE SAINT', 'FOR ST. XENIA': a common, by its text
                hid = common_communion(hymn_text("x/communion", b["body"]))
            if not hid:
                if why != "not a hymn heading":
                    st[f"skip: {why}"] += 1
                continue
            text = "\n\n".join(prokeimenon_parts(b["body"])) if hid.endswith("/prokeimenon") else hymn_text(hid, b["body"])
            if not text:
                st["skip: empty body"] += 1
                continue
            if (hid.endswith("/communion") or "/communion/common/" in hid) and not hid.startswith("mov/"):
                hid = common_communion(text) or hid
            if hid.endswith("/prokeimenon") and not hid.startswith("lit/sun/") and file_tone and is_tone_prokeimenon(tx, file_tone, text):
                hid = f"lit/sun/t{file_tone}/prokeimenon"  # printed under a saint's subtitle but it is the tone's (e.g. 2018-11-11)
                st["prokeimenon: tone's under a saint subtitle"] += 1
            put(tx, "anca", hid, text, f"ANCA Liturgy Variables {day}", day, label=re.sub(r"\s+", " ", b["heading"]).strip(),
                tone=_tone(_norm(b["heading"])))
            st["stored"] += 1
    return st


# ------------------------------------------------------------------ Vespers stichera (issue #86): VESP files and the Vespers part of Abbr
ORIGIN_FILE = {"ANCA Liturgy Variables": "READ", "ANCA Great Vespers": "VESP", "ANCA Abbr. Rubrics": "Abbr",
               "ANCA Litia and Artoklasia": "LITART", "ANCA ORTHROS": "ORTHROS"}
VE_KIND = {("lihc", "stichera"): "lihc", ("lihc", "doxastikon"): "doxastikonvespers", ("lihc", "theotokion"): "theotokionvespers",
           ("aposticha", "aposticha"): "aposticha", ("aposticha", "stichera"): "aposticha",
           ("aposticha", "doxastikon"): "doxastikonaposticha", ("aposticha", "theotokion"): "theotokionaposticha"}
CLASS_OWNER = re.compile(r"^(THE )?(HOLY )?(SAINTS?|MARTYRS?|GREAT-?MARTYRS?|HIERARCHS?|APOSTLES?|PROPHETS?|VENERABLE|RIGHTEOUS|"
                         r"UNMERCENARIES|CONFESSORS?|HIEROMARTYRS?|ARCHANGELS?|ANGELS)$")


def origin_file(origin: str) -> str | None:
    """Row origin 'ANCA Great Vespers 2026-11-20' -> its cache file name 'anca-2026-11-20-VESP.txt' (None if not an ANCA file)."""
    for pre, kind in ORIGIN_FILE.items():
        m = re.fullmatch(re.escape(pre) + r" (\d{4}-\d\d-\d\d)", origin or "")
        if m:
            return f"anca-{m.group(1)}-{kind}.txt"
    return None


def vespers_base(g: dict, facts_fn) -> tuple:
    """ANCA Vespers heading group -> (id base, None) or (None, reason). The heading names the owner: the Resurrection (Octoechos,
    by the heading's tone), a feast or saint (owner_base), 'the After-feast' (the day's Menaion, as hymns.stichera_base), or a class
    of saints ('the Martyrs', 'the Saints': the commemoration of the day, the only one ANCA heads that way)."""
    owner = g["owner"].replace("’", "'")
    if owner in ("RESURRECTION", "THE RESURRECTION") or (g["kind"] == "theotokion" and owner in ("", "RESURRECTION")):
        return (f"oct/t{g['tone']}/sun", None) if g["tone"] else (None, "resurrection: no tone")
    if not owner:
        return None, "no owner"
    if re.search(r"AFTER-?FEAST|FORE-?FEAST|LEAVE-?TAKING", owner) or CLASS_OWNER.match(owner):
        f = facts_fn()
        if f is None:
            return None, "saint: date not in the calendar DB"
        from yocal_rules.hymns import day_feast, saint_base
        if f.get("major_feast") and not CLASS_OWNER.match(owner):
            return day_feast(f), None
        return saint_base(f), None
    base, why = owner_base(owner, facts_fn)
    if base and base.startswith("mov/"):
        return None, "movable: Triodion/Pentecostarion stichera not numbered yet"
    f = facts_fn() if base else None
    if f and f.get("feast_period") and not f.get("major_feast"):
        from yocal_rules.hymns import day_feast
        if base == day_feast(f):  # 'Doxasticon for the Entrance' on 2026-11-21: Nov 22's own Glory 'of the feast', not the eve's
            return None, "feast named in its fore/after-feast period: the feast's own hymn or the day's"
    return base, why


def _same(a: str, b: str) -> bool:
    return a == b or a.endswith("(repeat above)") or re.sub(r"\W", "", a)[:60] == re.sub(r"\W", "", b)[:60]


def vespers_hymns(txt: str, facts_fn) -> tuple:
    """One ANCA Vespers text -> ([(hymn id, text, tone, melody_en, heading)], Counter of skips). Stichera are numbered in print
    order per owner (a repeat of the previous text is the same sticheron sung again); doxastika/theotokia are one hymn each."""
    from yocal_rules import melody
    out, st, count, last, owners = [], Counter(), {}, {}, {}
    for g in melody.anca_groups(txt):
        kind = VE_KIND.get((g["section"], g["kind"]))
        if not kind or not g["hymns"]:
            continue
        base, why = vespers_base(g, facts_fn)
        if not base:
            st[f"skip: {why}"] += 1
            continue
        who = re.sub(r"^THE ", "", g["owner"])
        if owners.setdefault((base, kind), who) != who:  # two owners of one id base (Jan 1: Circumcision, St Basil): numbering unknown
            st["skip: second owner of one id base"] += 1
            continue
        if kind in ("lihc", "aposticha"):
            for h in g["hymns"]:
                prev = last.get((base, kind))
                if prev is not None and _same(h["text"], prev):
                    continue
                count[(base, kind)] = count.get((base, kind), 0) + 1
                last[(base, kind)] = h["text"]
                out.append((f"{base}/{kind}{count[(base, kind)]}", h["text"], g["tone"], g["melody_en"], g["heading"]))
        else:
            out.append((f"{base}/{kind}", "\n\n".join(h["text"] for h in g["hymns"]), g["tone"], g["melody_en"], g["heading"]))
    return out, st


def ingest_vespers(tx, put, cache: str, facts_for) -> Counter:
    """Every cached Vespers file (VESP; the Vespers part of Abbr, keyed by the Sunday) -> tx (source 'anca', key = hymn id).
    Each row keeps every file's tone/melody heading (`obs`: [{seen, tone, melody_en}]) so a disagreement between files stays visible."""
    from yocal_rules.anca import split_abbr
    st, rows = Counter(), {}
    files = [(fn, "VESP") for fn in glob.glob(os.path.join(cache, "anca-*-VESP.txt"))] + \
            [(fn, "Abbr") for fn in glob.glob(os.path.join(cache, "anca-*-Abbr.txt"))]
    for fn, kind in sorted(files):
        txt = open(fn, encoding="utf-8").read()
        m = re.search(r"anca-(\d{4}-\d\d-\d\d)-", fn)
        if not txt or not m:
            continue
        d = dt.date.fromisoformat(m.group(1))
        sunday = d + dt.timedelta(days=1) if kind == "VESP" else d  # the liturgical day the Vespers belong to
        eve = (sunday - dt.timedelta(days=1)).isoformat()
        if kind == "Abbr":
            txt = split_abbr(txt)[0]
        st[f"files {kind}"] += 1
        cache_f = {}
        facts_fn = lambda: cache_f.setdefault("f", facts_for(sunday))
        hs, skips = vespers_hymns(txt, facts_fn)
        st.update(skips)
        origin = f"{'ANCA Great Vespers' if kind == 'VESP' else 'ANCA Abbr. Rubrics'} {m.group(1)}"
        for hid, text, tone, mel, head in hs:
            r = rows.setdefault(hid, {"obs": []})
            o = {"seen": eve, "tone": tone, "melody_en": mel}
            if {k: v for k, v in o.items() if v} not in [{k: v for k, v in x.items() if v} for x in r["obs"]]:
                r["obs"].append(o)
            if eve >= r.get("seen", ""):
                r.update(text=text, origin=origin, seen=eve, label=head)
    for hid, r in rows.items():
        obs = sorted(({k: v for k, v in o.items() if v} for o in r["obs"]), key=lambda o: o["seen"])
        put(tx, "anca", hid, r["text"], r["origin"], r["seen"], label=r["label"], tone=obs[-1].get("tone"), obs=obs)
        st["stored"] += 1
    return st
