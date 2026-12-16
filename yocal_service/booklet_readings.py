"""Prokeimena and Alleluia verses from the parish choir booklets (previous years' full services).

Text is third-party/parish copyright: it is extracted into git-ignored local/booklet_readings.json, with the booklet named as the source.
A booklet's Sunday tone is in its file name ('... TONE 7.pdf'). Selection for a date (see `select`):
  * ordinary: the item whose tone equals the Sunday's tone (and the booklet's own Sunday tone), so saint/feast items are skipped;
  * occasion: items whose tone differs from the booklet's Sunday tone are kept as occasion items (Forefathers, Sunday before the Nativity).

    python -m yocal_service.booklet_readings PDF [PDF ...]
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local")
PATH = os.path.join(LOCAL, "booklet_readings.json")
ROLE = re.compile(r"^(Reader|Choir|Deacon|Priest):\s*(.*)$")


def _lines(pdf: str) -> list:
    return subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout.split("\n")


def _section(lines: list, start_rx: str, stop_rx: str) -> tuple:
    """-> (heading, [(role, text)]) for the LAST heading matching start_rx (the Liturgy, after the Hours/Matins), up to stop_rx."""
    idx = [i for i, l in enumerate(lines) if re.match(start_rx, l.strip())]
    if not idx:
        return None, []
    i = idx[-1]
    head, out = lines[i].strip(), []
    for l in lines[i + 1:]:
        t = l.strip()
        if re.search(stop_rx, t):
            break
        m = ROLE.match(t)
        if m:
            out.append([m.group(1), m.group(2)])
        elif t and out and not re.search(r"[œ˙&]|^\W*$", t) and len(l) - len(l.lstrip()) >= 4 and not t.startswith(("The reader", "Soft", "Mode ", "Alleluia before")):
            out[-1][1] += " " + t
    return head, [(r, re.sub(r"\s*The Gospel\s*$", "", re.sub(r"\s+", " ", x)).strip()) for r, x in out]  # a wrapped page heading can trail the last line


# Variable hymns printed as prose under a heading: heading -> hymn id. {t} = tone in the heading, {mmdd} = the booklet's date, {e} = its Eothinon.
_HEADINGS = [
    (r"Resurrectional Apolytikion \(Tone (?P<t>\d)\)", "oct/t{t}/sun/apolytikion"),
    (r"Resurrectional Theotokion \(Tone (?P<t>\d)\)", "oct/t{t}/sun/theotokion"),
    (r"Apolytikion of the Forefathers\b.*", "named/forefathers/apolytikion"),
    (r"Apolytikion of (?:St|Saint)\b.*", "men/{mmdd}/apolytikion"),
    (r"Kontakion (?:of Preparation for Christ.s|for the) Nativity\b.*", "men/12-20/kontakion"),
    (r"Resurrectional Kontakion for Tone (?P<t>\d).*", "oct/t{t}/sun/kontakion"),
    (r"Oikos for Tone (?P<t>\d).*", "oct/t{t}/sun/oikos"),
    (r"Kontakion for the Forefathers\b.*", "named/forefathers/kontakion"),
    (r"Oikos for the Forefathers\b.*", "named/forefathers/oikos"),
    (r"Hypako\S+ \(Tone (?P<t>\d)\)", "oct/t{t}/sun/hypakoe"),
    (r"Eothinon (?P<e>\d+) \(Tone \d\)", "eothinon/{e:02d}/exaposteilarion"),
    (r"For the Forefathers \(Tone \d\)", "named/forefathers/exapostilarion"),
    (r"Another for the Forefathers \(Tone \d\)", "named/forefathers/exapostilarion2"),
]


def _prose(lines: list, i: int) -> list:
    """Role-prefixed paragraphs that follow line i: [(role, text)]; a continuation is an indented line without notation."""
    out = []
    for l in lines[i + 1:]:
        t = l.strip()
        m = ROLE.match(t)
        if m:
            out.append([m.group(1), m.group(2)])
        elif out and t and len(l) - len(l.lstrip()) >= 4 and re.match(r"[\w‘’“\"'(*]", t) and not re.search(r"[œ˙&]|^(Glory ?[….]|REPEAT|Now and|FIRST|SECOND|THIRD|Translation|Melody)", t) \
                and not any(re.fullmatch(rx, t) for rx, _ in _HEADINGS) and len(l) - len(l.lstrip()) < 20:
            out[-1][1] += " " + t
        elif t:
            break
    return [(r, re.sub(r"(\w)- (?=[a-z])", r"\1", re.sub(r"\s+", " ", x.replace(" * ", " "))).strip()) for r, x in out]


def _join(lines: list) -> str:
    return re.sub(r"(\w)- (?=\w)", r"\1-", " ".join(lines))  # a line broken at a hyphen ("virgin-/martyr")


def _synaxarion(lines: list) -> list:
    i = next((k for k, l in enumerate(lines) if l.strip() == "The Synaxarion in plain reading"), None)
    paras, cur = [], []
    for l in lines[i + 1:] if i is not None else []:
        t = l.strip()
        if t.startswith("At the conclusion"):
            break
        m = ROLE.match(t)
        if (m or t == "Verses") and cur:
            paras.append(_join(cur))
            cur = []
        if t and not re.fullmatch(r"\d+", t):
            cur.append(m.group(2) if m else t)
    return paras + ([_join(cur)] if cur else [])


def hymn_texts(lines: list, mmdd: str, sunday_tone: int) -> dict:
    """Hymn id -> parts, for every variable hymn the booklet prints as prose."""
    out, eothinon, forefathers = {}, None, any(l.strip().startswith("Kontakion for the Forefathers") for l in lines)
    lit = next((k for k, l in enumerate(lines) if "DIVINE LITURGY OF" in l), len(lines))
    for i, l in enumerate(lines):
        head = l.strip()
        for rx, hid in _HEADINGS:
            m = re.fullmatch(rx, head)
            if not m:
                continue
            g = m.groupdict()
            e = int(g["e"]) if g.get("e") else None
            paras = [t for r, t in _prose(lines, i) if r in ("Choir", "Reader")]
            if paras:
                eothinon = e or eothinon
                out.setdefault(hid.format(t=g.get("t"), e=e, mmdd=mmdd), paras[:1])
        if head.startswith("Theotokion (Tone") and i < lit and not any(x.strip().startswith("Doxastikon.") for x in lines[:i]):  # later ones are the Praises'
            prev = next((h for h in reversed(list(out)) if "exapost" in h), None)
            paras = [t for r, t in _prose(lines, i) if r == "Choir"]
            if paras and prev and prev.startswith("named/"):
                out.setdefault("named/forefathers/exapostilarion_theotokion", paras[:1])
            elif paras and prev:
                out.setdefault(prev.replace("exaposteilarion", "theotokion"), paras[:1])
        if head.startswith("Doxastikon.") and eothinon:
            paras = [t for r, t in _prose(lines, i) if r == "Choir"]
            if paras:
                out["named/forefathers/laudsglory" if forefathers else f"eothinon/{eothinon:02d}/doxastikon"] = paras[:1]
        m = re.fullmatch(r"Prokeimenon \(Tone (\d)\)", head)
        if m and i < lit and int(m.group(1)) == sunday_tone:  # Matins (the Liturgy's is taken from the last heading, above)
            paras = [t for r, t in _prose(lines, i) if r == "Reader"]
            if len(paras) > 1:
                out[f"oct/t{sunday_tone}/sun/prokeimenon"] = paras[:2]
        if re.match(r"The Koinonikon: Communion Hymn", head):
            block = "\n".join(lines[i + 1:i + 14])
            parts = [re.sub(r"\s+", " ", x).strip() for x in re.findall(r"(?:Refrain|Verse \d):(.*?)(?=Verse \d:|COMMUNION HYMN|\Z)", block, re.S)]
            if parts and "everlasting remembrance" in parts[0]:
                out["lit/communion/common/remembrance"] = parts
    syn = _synaxarion(lines)
    if syn:
        out[f"men/{mmdd}/synaxarion"] = syn
    return out


def extract(pdf: str) -> dict:
    base = os.path.basename(pdf)
    m = re.match(r"(\d\d)(\d\d)(\d\d) .*TONE (\d)", base)
    lines = _lines(pdf)
    out = {"booklet": base, "date": f"20{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None, "sunday_tone": int(m.group(4)) if m else None}
    h, p = _section(lines, r"^(The )?Prokeimenon\b.*", r"^Deacon: Wisdom|^The Epistle")
    if p:
        tone = re.search(r"Tone (\d)", h)
        out["prokeimenon"] = {"title": h, "tone": int(tone.group(1)) if tone else None, "lines": [list(x) for x in p if x[0] in ("Reader", "Choir")]}
    h, p = _section(lines, r"^(The )?Alleluia( \(Tone \d\))?$|^The Alleluia\b.*", r"^Priest:|^Deacon:")
    if p:
        tone = re.search(r"Tone (\d)", h)
        out["alleluia"] = {"title": h, "tone": int(tone.group(1)) if tone else out["sunday_tone"], "lines": [list(x) for x in p if x[0] in ("Reader", "Choir")]}
    if out["date"]:
        out["hymns"] = hymn_texts(lines, out["date"][5:], out["sunday_tone"])
    # Sunday koinonikon with its verses (the booklet's “Normally on a Sunday it is:” text): refrain, then the reader's verses
    h, p = _section(lines, r"^The Communion of the Clergy\b.*", r"^The Pre-Communion|^Pre-Communion")
    if p and p[0][0] == "Choir" and p[0][1].startswith("Praise the Lord from the heavens"):
        out["communion"] = {"title": h, "tone": None, "lines": [list(x) for x in p if x[0] in ("Reader", "Choir")]}
    return out


def build(pdfs: list):
    items = [extract(p) for p in pdfs]
    os.makedirs(LOCAL, exist_ok=True)
    json.dump(items, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for i in items:
        print(i["date"], "tone", i["sunday_tone"], "| prokeimenon:", (i.get("prokeimenon") or {}).get("title"), "| alleluia:", (i.get("alleluia") or {}).get("title"))
    print("->", PATH)


def load() -> list:
    return json.load(open(PATH, encoding="utf-8")) if os.path.exists(PATH) else []


def select(kind: str, f: dict) -> dict | None:
    """Booklet item for `kind` ('prokeimenon'|'alleluia') on the date described by facts f, or None."""
    desig = f"{f.get('desig','')} {f.get('desig_g','')}"
    occasion = "Forefathers" if "Forefathers" in desig else "Before the Nativity" if "before the nativity" in desig.lower() else None
    for it in load():
        x = it.get(kind)
        if not x or not x["lines"]:
            continue
        ordinary = x["tone"] == it["sunday_tone"]
        title = x["title"]
        if occasion and not ordinary and (("Forefathers" in title and kind == "prokeimenon") or kind == "alleluia" and it["date"].endswith("12-21") and occasion == "Before the Nativity"):
            return {**x, "booklet": it["booklet"], "date": it["date"], "occasion": True}
        if occasion == "Forefathers" and kind == "prokeimenon" and "Forefathers" in title:
            return {**x, "booklet": it["booklet"], "date": it["date"], "occasion": True}
        if not occasion and ordinary and x["tone"] == f.get("tone") and "Forefathers" not in title and not (kind == "alleluia" and f.get("tone") != x["tone"]):
            return {**x, "booklet": it["booklet"], "date": it["date"]}
    return None


if __name__ == "__main__":
    build(sys.argv[1:]) if len(sys.argv) > 1 else print(__doc__)
