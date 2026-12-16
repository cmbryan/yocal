"""ANCA ORTHROS (Sunday Matins) text -> hymn ids, from each block's own heading (never from our Rules).

Two things DCS does not carry in full: the Synaxarion (`men/<mm-dd>/synaxarion`, the plain reading of the calendar date) and the
Resurrectional stichera of the Praises that the Octoechos page leaves out (`oct/t<N>/sun/lauds<k>`, k = the verse number within the
"For the Resurrection from the Octoechos in Tone N" block). Anything the heading does not name unambiguously is skipped and counted.
"""
from __future__ import annotations

import datetime as dt
import glob
import os
import re

TONES = {w: i for i, w in enumerate("ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT".split())}
PAGE = re.compile(r"^\s*[A-Z][a-z]+ \d{1,2}, \d{4}\s+Orthros \d+")  # running page header
HEAD = re.compile(r"^\s*([A-Z0-9’'(),.*\- ]{14,})\s*$")  # an all-caps heading line


def _lines(txt: str) -> list:
    return [l for l in txt.split("\n") if not PAGE.match(l)]


def _indent(l: str) -> int:
    return len(l) - len(l.lstrip())


def synaxarion(lines: list) -> list:
    """Paragraphs under 'THE SYNAXARION (Plain Reading)': prose paragraphs, and the centred 'Verses' group."""
    i = next((k for k, l in enumerate(lines) if re.match(r"^\s*THE SYNAXARION\b", l)), None)
    if i is None:
        return []
    paras, cur, kind = [], [], None
    for l in lines[i + 1:]:
        if HEAD.match(l) and not re.match(r"^\s*VERSES?\s*$", l, re.I):
            break
        t = l.strip()
        if not t:
            continue
        if t.lower() == "verses":  # the centred label: a break before the verse group
            if cur:
                paras.append(" ".join(cur))
            cur, kind = [], None
            continue
        k = "verse" if _indent(l) >= 15 else "prose"
        new_par = k != kind or (k == "prose" and _indent(l) >= 4)  # a first-line indent starts a paragraph
        if new_par and cur:
            paras.append(" ".join(cur))
            cur = []
        cur.append(t)
        kind = k
    if cur:
        paras.append(" ".join(cur))
    return [p for p in paras if p.lower() != "verses"]


def res_lauds(lines: list) -> tuple:
    """-> (tone, {k: sticheron}) of the 'For the Resurrection from the Octoechos in Tone N' block of the Praises, else (None, {})."""
    i = next((k for k, l in enumerate(lines) if re.match(r"^\s*AINOI \(PRAISES\)", l)), None)
    if i is None:
        return None, {}
    j = next((k for k in range(i + 1, len(lines)) if re.match(r"^\s*For the Resurrection from the Octoechos in Tone (\w+)", lines[k])), None)
    if j is None:
        return None, {}
    tone = TONES.get(re.match(r"^\s*For the Resurrection from the Octoechos in Tone (\w+)", lines[j]).group(1).upper())
    out, k, cur = {}, None, []

    def flush():
        if k and cur:
            # the psalm verse runs to the first line that ends a sentence; the sticheron is the rest
            end = next((n for n, x in enumerate(cur) if re.search(r"[.!?]\s*$", x)), None)
            if end is not None and cur[end + 1:]:
                out[k] = re.sub(r"\s+", " ", " ".join(x.strip() for x in cur[end + 1:])).strip()

    for l in lines[j + 1:]:
        if re.match(r"^\s*For the [A-Z]", l) or HEAD.match(l):  # the next block (the feast's) or the Glory
            break
        m = re.match(r"^\s*Verse (\d+)\.\s*(.*)$", l)
        if m:
            flush()
            k, cur = int(m.group(1)), ([m.group(2)] if m.group(2) else [])
        elif l.strip() and k:
            cur.append(l)
    flush()
    return tone, out


def ingest(con, put, cache: str) -> dict:
    n = {"files": 0, "synaxarion": 0, "lauds": 0}
    for fn in sorted(glob.glob(os.path.join(cache, "anca-*-ORTHROS.txt"))):
        m = re.search(r"anca-(\d{4}-\d\d-\d\d)-ORTHROS\.txt$", fn)
        txt = open(fn, encoding="utf-8", errors="ignore").read()
        if not m or not txt.strip():
            continue
        day = m.group(1)
        d, origin, lines = dt.date.fromisoformat(day), f"ANCA ORTHROS {day}", _lines(txt)
        n["files"] += 1
        syn = synaxarion(lines)
        if syn:
            put(con, "anca", f"men/{d:%m-%d}/synaxarion", "\n\n".join(syn), origin, day, label="THE SYNAXARION (Plain Reading)")
            n["synaxarion"] += 1
        tone, st = res_lauds(lines)
        for k, t in st.items():
            put(con, "anca", f"oct/t{tone}/sun/lauds{k}", t, origin, day, label=f"For the Resurrection from the Octoechos in Tone {tone}", tone=tone)
            n["lauds"] += 1
    return n
