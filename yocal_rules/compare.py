"""Slot-by-slot comparison of resolved Rules against an Answer key (ANCA, DCS keys-only).

States: match | diff | not_in_key (Rule resolved, key silent on the slot) | key_only (key has it, Rule missing)
        | no_key (no file/page for the date) | n/a (Rule missing and key silent).
Diff classes: ANCA diff on explicit/inferred Rule with no Divergence-log entry = `unexplained` (blocking);
DCS diff = `unreviewed DCS diff` (non-blocking) unless logged.
"""
from __future__ import annotations

import glob
import os
from dataclasses import dataclass, field

import yaml

from . import hymns
from .refs import norm_ref
from .rules import DATA


@dataclass
class Cmp:
    source: str  # anca | dcs
    state: str
    key: dict | None = None
    details: list = field(default_factory=list)
    cls: str = ""  # '', unexplained, unreviewed, or Divergence-log class
    entry: dict | None = None
    music: list = field(default_factory=list)  # tone / model-melody differences (issue #86): non-blocking notes

    @property
    def blocking(self):
        return self.source == "anca" and self.cls == "unexplained"


def load_divergence(data_dir: str = DATA):
    """All data/divergence*.yaml files (one file per area keeps edits separate)."""
    out = []
    for p in sorted(glob.glob(os.path.join(data_dir, "divergence*.yaml"))):
        out += yaml.safe_load(open(p, encoding="utf-8")) or []
    return out


def _val_eq(attr, ours, theirs):
    if attr == "ref":
        return norm_ref(ours) == norm_ref(theirs)
    if attr == "other":  # structure of the non-resurrectional blocks is not reliably printed: compare totals
        return sum(ours) == sum(theirs)
    return ours == theirs


def _subset_eq(spec: dict, actual: dict) -> bool:
    return all(k in actual and _val_eq(k, v, actual[k]) for k, v in spec.items())


def _find_entry(log, slot, source, facts, service, ours, theirs):
    """Class-scoped Divergence-log entry: scope = context facts (date, mmdd, service or any fact), plus optional
    `ours` / `theirs` (dict or list of alternatives) the two sides are expected to show."""
    ctx = {**facts, "service": service}
    for e in log:
        slots = e["slot"] if isinstance(e["slot"], list) else [e["slot"]]
        if slot not in slots or e["source"] != source:
            continue
        if not all(ctx.get(k) in v if isinstance(v, list) else ctx.get(k) == v for k, v in e.get("scope", {}).items()):
            continue
        if "ours" in e and not _subset_eq(e["ours"], ours):
            continue
        if "theirs" in e:
            alts = e["theirs"] if isinstance(e["theirs"], list) else [e["theirs"]]
            if not any(_subset_eq(a, theirs) for a in alts):
                continue
        return e
    return None


def _runs(hs: list) -> list:
    """Our hymns -> groups as a source heads them: consecutive stichera of one book base with one tone and melody, then each
    Glory / Now hymn: [(at, tone, melody, [ids])]."""
    out = []
    for h in hs:
        at = h.meta.get("at", "sticheron")
        k = (at, h.id.rsplit("/", 1)[0], h.tone, h.meta.get("melody"))
        if at == "sticheron" and out and out[-1][0] == k:
            out[-1][1].append(h.id)
        else:
            out.append((k, [h.id]))
    return [(k[0], k[2], k[3], ids) for k, ids in out]


def music_diffs(ours: list, kv: dict, source: str) -> list:
    """Tone / model melody of our hymns vs the key's (non-blocking). DCS: per hymn id it prints ({id: (mode, melody)}).
    ANCA: per heading group in print order ([{kind, tone, melody_en}]), stichera groups against our runs, then Glory/Now."""
    from . import melody
    out = []
    if source == "dcs":
        for h in {h.id: h for h in ours}.values():
            t, g = (kv.get("music") or {}).get(h.id, (None, None))
            if t and h.tone and t != h.tone:
                out.append(f"{h.id}: tone ours {h.tone} / DCS {t}")
            if g != h.meta.get("melody") and (g or t):
                out.append(f"{h.id}: melody ours {h.meta.get('melody') or 'idiomelon'} / DCS {g or 'idiomelon'}")
        return out
    groups = kv.get("music") or []
    by_id = {h.id: h for h in ours}
    mine = _runs(ours)
    pairs = list(zip([r for r in mine if r[0] == "sticheron"], [g for g in groups if g["kind"] in ("stichera", "aposticha")])) + \
        list(zip([r for r in mine if r[0] != "sticheron"], [g for g in groups if g["kind"] in ("doxastikon", "theotokion")]))
    for (at, tone, mel, ids), g in pairs:
        h = by_id[ids[0]]
        what = ids[0] if len(ids) == 1 else f"{ids[0]}..{ids[-1].rsplit('/', 1)[1]}"
        if g["tone"] and tone and g["tone"] != tone:
            out.append(f"{what}: tone ours {tone} / ANCA {g['tone']} ({g['heading']})")
        if not g["melody_en"]:
            continue  # ANCA often omits the melody line: no evidence either way
        ours_names = [melody._norm(n) for src in melody.PRECEDENCE for n in melody._names(melody.table()["melodies"].get(mel) or {}, src)] \
            + [melody._norm(h.meta.get("melody_en") or "")]
        if melody.AUTOMELON.search(g["melody_en"]):
            if not h.meta.get("automelon"):
                out.append(f"{what}: ours {mel or h.meta.get('melody_en') or 'no melody'} / ANCA automelon")
        elif melody._norm(g["melody_en"]) not in ours_names:
            out.append(f"{what}: melody ours {mel or h.meta.get('melody_en') or ('idiomelon' if h.meta.get('idiomelon') else 'unknown')} / ANCA '{g['melody_en']}'")
    return out


def compare(res, key: dict | None, source: str, facts, service, log):
    """res: rules.Resolution; key: slot->attrs dict for the date ({} or None => no key). Adds `music` notes (non-blocking)."""
    c = _compare(res, key, source, facts, service, log)
    kv = (key or {}).get(res.slot) or {}
    if kv.get("music") and res.status != "missing":
        c.music = music_diffs(hymns.for_slot(res.slot, res, facts) or [], kv, source)
    return c


def _compare(res, key: dict | None, source: str, facts, service, log):
    if not key:
        return Cmp(source, "no_key")
    kv = key.get(res.slot)
    if res.status == "missing":
        return Cmp(source, "key_only" if kv else "n/a", kv)
    if kv is None:
        return Cmp(source, "not_in_key")
    diffs, compared = [], 0
    for a, v in res.fill.items():
        if a == "hymns" or v in (None, "?") or a not in kv or kv[a] is None:
            continue
        compared += 1
        if source == "dcs" and a == "owner" and (v, kv[a]) == ("feast", "saint"):
            continue  # DCS's Menaion key for the date can't tell a feast from a saint; on a feast day it is the feast's
        if not _val_eq(a, v, kv[a]):
            diffs.append(f"{a}: ours {v} / {source.upper()} {kv[a]}")
    ours = hymns.for_slot(res.slot, res, facts)  # None = no structured hymns; [] = the booklet's ordinary text
    ours_h = [h.id for h in ours or []]
    if kv.get("hymns") and ours is not None:  # the hymns themselves (DCS keys name them): ids, order ignored
        compared += 1
        if set(ours_h) != set(kv["hymns"]):
            diffs.append(f"hymns: ours {ours_h} / {source.upper()} {kv['hymns']}")
    if not compared:
        return Cmp(source, "not_in_key", kv)
    if not diffs:
        return Cmp(source, "match", kv)
    c = Cmp(source, "diff", kv, diffs)
    c.entry = _find_entry(log, res.slot, source, facts, service, res.fill, kv)
    c.cls = f"divergence:{c.entry['class']}" if c.entry else ("unexplained" if source == "anca" else "unreviewed")
    return c
