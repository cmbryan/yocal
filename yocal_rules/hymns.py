"""Hymn identities for resolved slots: Rules + calendar facts -> the hymns a slot needs, by id (data/hymns.yaml).

The ids are what the text/music store is keyed by, so a hymn saved once serves every date the Rules appoint it.
Nothing here reads ANCA or the DCS; `dcs_keys` only names where a DCS page would hold the same hymn (for harvesting).
A slot the Rules have not yet given structured hymns for returns None (the service shows it as a gap).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from .calfacts import MAJOR_FIXED, MAJOR_MOVABLE
from .rules import DATA

MOVABLE_BASE = 71  # AGES Triodion/Pentecostarion day numbers: tr.d001 = Publican (-70), pe.d071 = Pascha (0)


@dataclass(frozen=True)
class Hymn:
    id: str
    label: str
    tone: int | None = None
    kind: str = ""  # apolytikion | kontakion | prokeimenon | alleluia | communion
    meta: dict = field(default_factory=dict, compare=False, hash=False)


@lru_cache(maxsize=1)
def table() -> dict:
    return yaml.safe_load(open(os.path.join(DATA, "hymns.yaml"), encoding="utf-8"))


# ------------------------------------------------------------------ calendar -> book locations
_FEAST_DATE = {v[0]: k for k, v in MAJOR_FIXED.items()}
_FEAST_P = {v[0]: k for k, v in MAJOR_MOVABLE.items()}


_PERIOD_DATE = {"entrance_theotokos": "11-21", "nativity_forerunner": "06-24", "peter_paul": "06-29", "beheading": "08-29",
                "procession_cross": "08-01", "conception": "12-09"}  # calfacts.FEAST_PERIODS keys that are not Major feast ids


def feast_base(name: str) -> str | None:
    """Major feast / feast-period id ('dormition', 'ascension', 'nativity_forerunner', ...) -> 'men/08-15' | 'mov/39'."""
    if name in _PERIOD_DATE:
        return f"men/{_PERIOD_DATE[name]}"
    if name in _FEAST_DATE:
        return f"men/{_FEAST_DATE[name]}"
    if name in _FEAST_P:
        return f"mov/{_FEAST_P[name]}"
    return None


FOREFEAST_DAY = {"nativity": "12-20", "theophany": "01-02", "presentation": "02-01", "annunciation": "03-24", "transfiguration": "08-05",
                 "dormition": "08-14", "nativity_theotokos": "09-07", "elevation": "09-13", "entrance_theotokos": "11-20"}


def forefeast_base(f: dict) -> str | None:
    """In a forefeast period: the Menaion day whose troparion/kontakion is the forefeast's (first day of the forefeast)."""
    fp = (f.get("feast_period") or "").split(":")
    return f"men/{FOREFEAST_DAY[fp[1]]}" if len(fp) == 2 and fp[0] == "forefeast" and fp[1] in FOREFEAST_DAY else None


def day_feast(f: dict) -> str | None:
    """The feast whose hymns the day takes: the Major feast itself, else the feast of a fore/after-feast period."""
    if f.get("major_feast"):
        return feast_base(f["major_feast"])
    fp = (f.get("feast_period") or "").split(":")
    return feast_base(fp[1]) if len(fp) == 2 else None


def saint_base(f: dict) -> str:
    return f"men/{f.get('menaion_key') or f['mmdd']}"


NAMED = [("Forefathers", "forefathers"), ("before the Nativity", "before_nativity"), ("fter the Nativity", "after_nativity"),
         ("before the Theophany", "before_theophany"), ("fter the Theophany", "after_theophany"), ("before the Elevation", "before_elevation"),
         ("fter the Elevation", "after_elevation"), ("Sunday of All Saints", "all_saints"), ("Fathers of the", "fathers")]


def named(f: dict) -> str | None:
    """Stable slug of a named Sunday (its own hymns), from the calendar designation; Sundays of the Fathers by council."""
    desig = f"{f.get('desig') or ''} {f.get('desig_g') or ''}"
    slug = next((s for sub, s in NAMED if sub in desig), None)
    if slug == "all_saints" and re.search(r"All Saints of \w", desig):
        return None  # regional All Saints Sundays take the tone's
    return (f.get("named_sunday") or slug) if slug == "fathers" else slug


def _name(f: dict) -> str:
    return f.get("principal_name") or "the saint of the day"


_BOOK = {"oct": "Octoechos", "men": "Menaion", "mov": "Triodion/Pentecostarion", "lit": "Liturgy", "hor": "Horologion", "named": "Sunday"}


def label(hid: str, f: dict) -> str:
    """Readable default label for a hymn id ('men/05-21/apolytikion' -> 'Apolytikion — Menaion 05-21')."""
    parts = hid.split("/")
    kind = re.sub(r"(\d+)$", r" \1", parts[-1]).title()
    if parts[0] == "oct":
        return f"Resurrectional {kind} (Tone {parts[1][1:]})"
    where = parts[1]
    if parts[0] == "mov":
        p = int(where)
        where = "Pascha" if p == 0 else f"Pascha {p:+d} days"
    return f"{kind} — {_BOOK.get(parts[0], parts[0])} {where}"


# ------------------------------------------------------------------ slot -> hymns
def _explicit(fill: dict, f: dict) -> list | None:
    """A Rule may list its hymns: `hymns: [{id: 'men/{mmdd}/apolytikion', label: '...', tone: 4}]` ({fact} placeholders)."""
    if "hymns" not in fill:
        return None
    fx = {**f, "named": named(f) or f.get("named_sunday")}  # {named}: the named Sunday's slug (its own hymns)
    sub = lambda s: re.sub(r"{(\w+)}", lambda m: str(fx.get(m.group(1), m.group(0))), s) if isinstance(s, str) else s
    out = []
    for h in fill["hymns"]:
        h = h if isinstance(h, dict) else {"id": h}
        hid = sub(h["id"])
        kind = h.get("kind") or re.sub(r"\d+$", "", hid.rsplit("/", 1)[-1])
        out.append(Hymn(hid, sub(h.get("label") or label(hid, f)), h.get("tone"), kind))
    return out


def apolytikia(fill: dict, f: dict) -> list | None:
    if fill.get("parts"):
        return None  # free-text parts (proper days): the Rule needs `hymns:`
    out = []
    if fill.get("res_tone"):
        t = int(fill["res_tone"])
        out.append(Hymn(f"oct/t{t}/sun/apolytikion", f"Resurrectional Apolytikion (Tone {t})", t, "apolytikion"))
    if fill.get("feast"):
        if f.get("feast_period_saint"):
            out.append(Hymn(f"{saint_base(f)}/apolytikion", f"Apolytikion of {_name(f)}", None, "apolytikion"))
        fb = forefeast_base(f) or day_feast(f)
        if not fb:
            return None
        what = "forefeast" if forefeast_base(f) else "feast"
        out.append(Hymn(f"{fb}/apolytikion", f"Apolytikion of the {what} ({f.get('fore_after') or f.get('major_feast')})", None, "apolytikion"))
    elif fill.get("saint"):
        out.append(Hymn(f"{saint_base(f)}/apolytikion", f"Apolytikion of {_name(f)}", None, "apolytikion"))
    return out


def kontakion(fill: dict, f: dict) -> list | None:
    kind = fill.get("kind")
    hid = table()["kontakion"].get(kind)
    if not hid and kind == f.get("major_feast"):
        fb = day_feast(f)
        hid = f"{fb}/kontakion" if fb else None
    if not hid:
        return None
    tone = fill.get("tone")
    label = "Kontakion of the Theotokos (“O Protection of Christians”)" if kind == "ordinary_theotokos" else f"Kontakion ({kind.replace('_', ' ')})"
    return [Hymn(hid, label + (f" (Tone {tone})" if tone else ""), tone, "kontakion")]


def prokeimenon(fill: dict, f: dict) -> list | None:
    owner = fill.get("owner")
    if owner == "saint":
        return [Hymn(f"{saint_base(f)}/prokeimenon", f"Prokeimenon of {_name(f)}", None, "prokeimenon")]
    if owner == "feast":
        fb = day_feast(f)
        return [Hymn(f"{fb}/prokeimenon", "Prokeimenon of the feast", None, "prokeimenon")] if fb else None
    if owner == "sunday" and fill.get("proper"):
        ns = named(f)
        if not ns:
            return None
        return [Hymn(f"named/{ns}/prokeimenon", f"Prokeimenon ({f.get('desig_g') or f.get('desig')})", None, "prokeimenon")]
    if owner == "sunday" and f.get("tone") and not fill.get("parts"):
        t = int(f["tone"])
        return [Hymn(f"lit/sun/t{t}/prokeimenon", f"Prokeimenon (Tone {t})", t, "prokeimenon")]
    return None


def alleluia(fill: dict, f: dict) -> list | None:
    t = fill.get("tone")
    return [Hymn(f"lit/sun/t{int(t)}/alleluia", f"The Alleluia (Tone {t})", int(t), "alleluia")] if t else None


def communion(fill: dict, f: dict) -> list | None:
    kind = fill.get("kind")
    hid = table()["communion"].get(kind)
    if kind == "feast":
        fb = day_feast(f)
        hid = f"{fb}/communion" if fb else None
    if not hid:
        return None
    label = "Communion Hymn (Sunday)" if kind == "praise_the_lord" else f"Communion Hymn ({kind.replace('_', ' ')})"
    return [Hymn(hid, label, None, "communion")]


# ---- festal Liturgy hymns: antiphons, entrance hymn, trisagion, megalynarion. [] = the parish booklet's ordinary text stands.
def day_feast_name(f: dict) -> str | None:
    """'pentecost', 'entrance_theotokos', ... : the Major feast of the day, else the feast of its fore/after-feast period."""
    if f.get("major_feast"):
        return f["major_feast"]
    fp = (f.get("feast_period") or "").split(":")
    return fp[1] if len(fp) == 2 else None


def _refrain2(fill: dict, f: dict) -> str | None:
    """Hymn id of the 2nd-antiphon / entrance-hymn refrain phrase; None = the booklet's ('risen from the dead')."""
    r = fill.get("refrain2") or "resurrection"
    if r == "resurrection":
        return None
    if r == "feast":
        r = day_feast_name(f)
    return f"lit/refrain2/{r}" if r else None


def antiphons(fill: dict, f: dict) -> list | None:
    """Festal antiphons 1-3 (verses of the feast; refrain 1 the booklet's, refrain 2 `refrain2`, refrain 3 `refrain3` or the feast's troparion)."""
    if fill.get("kind") == "ordinary":
        return []
    of = fill.get("of") or day_feast(f)
    if not of:
        return None
    r3 = fill.get("refrain3") or f"{of}/apolytikion"
    refr = {1: None, 2: _refrain2(fill, f), 3: r3}
    return [Hymn(f"{of}/antiphon{n}", f"The {['First', 'Second', 'Third'][n - 1]} Antiphon ({label(of + '/x', f).split('— ')[-1]})", None,
                 "antiphon", {"n": n, "refrain": refr[n]}) for n in (1, 2, 3)]


def eisodikon(fill: dict, f: dict) -> list | None:
    if fill.get("kind") in ("sunday", "weekday", None):
        return []  # "Come, let us worship" (booklet)
    of = fill.get("of") or day_feast(f)
    if not of:
        return None
    return [Hymn(f"{of}/eisodikon", "The Entrance Hymn of the feast", None, "eisodikon", {"refrain": _refrain2({"refrain2": fill.get("ending", "resurrection")}, f)})]


def trisagion(fill: dict, f: dict) -> list | None:
    k = fill.get("kind")
    if k in ("trisagion", None):
        return []
    return [Hymn(f"lit/trisagion/{k}", {"baptized": "“As many as have been baptized into Christ”", "cross": "“Before your Cross”"}.get(k, k)
                 + " (in place of the Trisagion)", None, "trisagion")]


def megalynarion(fill: dict, f: dict) -> list | None:
    k = fill.get("kind")
    if k in ("axion", None):
        return []  # "It is truly meet" (booklet)
    if k == "in_thee_rejoiceth":
        return [Hymn("lit/megalynarion/basil", "Megalynarion of the Liturgy of St Basil (“In you rejoices”)", None, "megalynarion")]
    of = fill.get("of") or day_feast(f)
    return [Hymn(f"{of}/megalynarion", "Megalynarion of the feast (in place of “It is truly meet”)", None, "megalynarion")] if of else None


# ---- Sunday Matins (yocal_rules.assemble service "matins"). Tone-dependent parts; the fixed Matins texts are lit/matins/*.
def matins_prokeimenon(fill: dict, f: dict) -> list | None:
    """The resurrectional prokeimenon of the week's tone (DCS psMA.sunday.mN.prokeimenon; Matins differs from the Liturgy's psLI key)."""
    t = fill.get("tone") or f.get("tone")
    if fill.get("kind") != "resurrectional" or not t:
        return None
    return [Hymn(f"oct/t{int(t)}/sun/prokeimenon", f"Prokeimenon (Tone {int(t)})", int(t), "prokeimenon")]


def matins_apolytikia(fill: dict, f: dict) -> list | None:
    """The apolytikia after God is the Lord, then the Theotokion: the week's tone's after the Resurrection's alone; after a saint's or feast's it
    follows that hymn's tone (not modelled: a visible gap). A named Sunday's Rule lists its own hymns (its troparion at Both now, no Theotokion)."""
    out = apolytikia(fill, f)
    if not out:
        return out
    if len(out) == 1 and fill.get("res_tone"):
        t = int(fill["res_tone"])
        return out + [Hymn(f"oct/t{t}/sun/theotokion", f"Resurrectional Theotokion (Tone {t})", t, "theotokion")]
    return out + [Hymn(f"{saint_base(f)}/theotokion", "Theotokion", None, "theotokion")]


def matins_kontakion(fill: dict, f: dict) -> list | None:
    """Resurrectional kontakion and oikos of the week's tone (Octoechos). `both` (ANCA 2026): those, then the day's feast
    kontakion (men/MM-DD/kontakion); no feast hymn mapped -> None (a gap, not a silent omission)."""
    kind = fill.get("kind")
    t = fill.get("tone") or f.get("tone")
    if kind not in ("resurrectional", "both") or not t:
        return None
    t = int(t)
    out = [Hymn(f"oct/t{t}/sun/kontakion", f"Kontakion (Tone {t})", t, "kontakion"),
           Hymn(f"oct/t{t}/sun/oikos", f"Oikos (Tone {t})", t, "kontakion")]
    if kind == "both":
        ns = None if day_feast(f) else named(f)
        if ns == "forefathers":  # Typikon p.127: the Resurrection's after ode 3, then the Forefathers' after ode 6
            return out + [Hymn(f"named/{ns}/{k}", f"{k.title()} of the Forefathers", None, "kontakion") for k in ("kontakion", "oikos")]
        base = day_feast(f) or (f"named/{ns}" if ns else saint_base(f))
        out.insert(0, Hymn(f"{base}/kontakion", "Kontakion of the feast", None, "kontakion"))  # the feast's first (ANCA ORTHROS 2026-11-22, parish booklet)
    return out


# the psalm verses before the Lauds stichera (DCS psMA.lauds.stichologia.vNN, counted down from the end of Ps 150); 4 Resurrection + 4 feast:
# res: v06..v03, feast: v02, v01, then the feast's own two verses (DCS psVE.mMM.dDD.aposverse).
_LAUDS_VERSES_4_4 = ["06", "05", "04", "03", "02", "01"]


def _verse(hid: str, label: str) -> Hymn:
    return Hymn(hid, label, None, "verse")


# named Sundays whose Lauds block is the Sunday's own, not the calendar saint's
_SUNDAY_BLOCKS = ("fathers", "forefathers", "before_nativity", "before_theophany", "all_saints")


def _lauds_base(others: list, f: dict) -> str | None:
    """Hymn-id base of the one non-resurrectional Lauds block, only where its owner is certain (feast or calendar saint).

    Fill `other` gives counts, not owners, so guessing from the date silently picks the wrong hymns. None (a visible gap) for:
    - two or more blocks: which is the Sunday's, the feast's or the saint's is not stated;
    - forefeast: the Rule appoints the forefeast's stichera, not the feast's. TODO: `forefeast_base()` (used for apolytikia)
      may serve, once confirmed that the first forefeast day's stichera are sung on a later forefeast Sunday;
    - Triodion / Lent / Pentecostarion: the block is the movable Sunday's. TODO: give those their own ids (`mov/…`);
    - named Sundays outside a feast period (Fathers, Forefathers, …): the block is the Sunday's.
    """
    period = (f.get("feast_period") or "").split(":")[0]
    if len(others) != 1 or period == "forefeast":
        return None
    if f.get("major_feast"):
        return day_feast(f)
    if f.get("season") != "ordinary":
        return None
    if period:  # afterfeast / leavetaking
        return day_feast(f)
    if named(f) == "forefathers":
        return "named/forefathers"
    if (named(f) or "").startswith(_SUNDAY_BLOCKS):
        return None
    return saint_base(f)


def matins_praises(fill: dict, f: dict) -> list | None:
    """Lauds stichera: `res` resurrectional (Octoechos Lauds1..n) then each `other` block of the feast / saint (Menaion Lauds1..n),
    then Glory (eothinon: its Doxastikon + Theotokion; other: the feast's Glory sticheron). Psalm verses are added for the 4+4 shape.
    A block whose owner is not certain (see `_lauds_base`) makes the whole slot None (a visible gap)."""
    t = f.get("tone")
    if not t or not fill.get("res"):
        return None
    t, n = int(t), int(fill["res"])
    others = fill.get("other") or []
    bases = [_lauds_base(others, f)] if others else []
    if None in bases:
        return None
    shape44 = n == 4 and others == [4]
    verses = list(_LAUDS_VERSES_4_4) if shape44 or (n == 8 and not others) else []
    out = [_verse("lit/matins/lauds/opening", "Praises")]
    for k in range(1, n + 1):
        if verses:
            out.append(_verse(f"lit/matins/lauds/verse/{verses.pop(0)}", "Verse"))
        elif n == 8 and not others:  # the 7th and 8th: the two verses of the Resurrection
            out.append(_verse(f"lit/matins/lauds/resverse/{k - 6}", "Verse"))
        out.append(Hymn(f"oct/t{t}/sun/lauds{k}", f"Lauds sticheron {k} (Tone {t})", t, "praises"))
    for cnt, b in zip(others, bases):
        for k in range(1, cnt + 1):
            if shape44:  # feast verses: the last two Ps 150 verses, then the feast's own two
                own = f"{b}/laudsverse{k - 2}" if b.startswith("named/") else f"{b}/aposverse{k - 2}"
                if verses:
                    out.append(_verse(f"lit/matins/lauds/verse/{verses.pop(0)}", "Verse"))
                elif f.get("feast_period") or b.startswith("named/"):  # a plain saint's own two verses are not modelled
                    out.append(_verse(own, "Verse"))
            out.append(Hymn(f"{b}/lauds{k}", f"Lauds sticheron {k} of the feast / saint", None, "praises"))
    glory = fill.get("glory")
    if glory == "eothinon" and f.get("eothinon"):  # Glory: the Doxastikon of the Eothinon (DCS eo.eNN); Now: the Theotokion
        e = int(f["eothinon"])
        out.append(Hymn(f"eothinon/{e:02d}/doxastikon", f"Doxastikon of Eothinon {e}", None, "praises"))
        out.append(Hymn("lit/matins/lauds/theotokion", "Theotokion", None, "praises"))  # not per Eothinon: the booklets print “You are supremely blessed” under Eothinon 1 and 3 alike
    elif glory == "other" and bases:
        out.append(Hymn(f"{bases[-1]}/laudsglory", "Glory sticheron of the feast", None, "praises"))
        if f.get("weekday") == "Sunday" and not f.get("major_feast") and not f.get("feast_period"):  # Now: “Most blessed” (Typikon p.127)
            out.append(Hymn("lit/matins/lauds/theotokion", "Theotokion", None, "praises"))
    elif glory is None and others:
        pass  # Glory unstated by the Rule (praises.yaml: left unstated unless the Typikon says): nothing is guessed
    return out


def matins_exapostilaria(fill: dict, f: dict) -> list | None:
    """Exaposteilaria after “Holy is the Lord” (Typikon Ch I s5 XIV p.30): the Eothinon's (resurrection), then the feast's when the Rule says.
    kinds: res | res_feast (Eothinon, feast) | res_feast2 (Eothinon, feast twice: Theotokos feast / leavetaking)."""
    k = fill.get("kind")
    e = f.get("eothinon")
    if k not in ("res", "res_feast", "res_feast2", "res_forefathers") or not e:
        return None
    out = [Hymn(f"eothinon/{int(e):02d}/exaposteilarion", f"Exapostilarion of Eothinon {int(e)}", None, "exapostilarion")]
    if k == "res":
        out.append(Hymn(f"eothinon/{int(e):02d}/theotokion", "Theotokion", None, "exapostilarion"))
    elif k == "res_forefathers":
        out += [Hymn(f"named/forefathers/{i}", lab, None, "exapostilarion") for i, lab in (
            ("exapostilarion", "Exapostilarion of the Forefathers"), ("exapostilarion2", "Another for the Forefathers"),
            ("exapostilarion_theotokion", "Theotokion"))]
    else:
        fb = day_feast(f)
        if not fb:
            return None
        out += [Hymn(f"{fb}/exapostilarion", "Exapostilarion of the feast", None, "exapostilarion")] * (2 if k == "res_feast2" else 1)
    return out


def matins_synaxarion(fill: dict, f: dict) -> list | None:
    """The Synaxarion of the calendar date (plain reading, after the kontakia; text: ANCA ORTHROS)."""
    return [Hymn(f"men/{f['mmdd']}/synaxarion", "Synaxarion", None, "synaxarion")] if fill.get("kind") == "menaion" else None


def matins_canon(fill: dict, f: dict) -> list | None:
    """The Sunday canon: the week's tone's resurrectional canon (Octoechos; DCS has no text, so a gap until saved)."""
    t = fill.get("tone") or f.get("tone")
    if fill.get("kind") != "resurrectional" or not t:
        return None
    return [Hymn(f"oct/t{int(t)}/sun/canon", f"Canon (Tone {int(t)})", int(t), "canon")]


def matins_megalynarion(fill: dict, f: dict) -> list | None:
    """Matins Ode 9. `more_honorable`: the Magnificat with “More honorable” (the booklet's fixed text) -> []. `feast_ode9` / `more_honorable_then_ode9`:
    the feast's 9th ode with its magnification (the same text as the Liturgy megalynarion, id <feast>/megalynarion; a gap until saved)."""
    k = fill.get("kind")
    if k == "more_honorable":
        return []
    if k not in ("feast_ode9", "more_honorable_then_ode9"):
        return None
    hs = megalynarion({"kind": "feast", "of": fill.get("of")}, f)
    return [Hymn(h.id, "9th ode of the feast with its megalynaria", h.tone, h.kind, {**h.meta, "kind": k}) for h in hs] if hs else hs


def hypakoe(f: dict) -> list | None:
    """Resurrectional hypakoe of the week's tone (not a Rules slot: the booklet's Hypakoë is the week's tone, calendar fact)."""
    t = f.get("tone")
    return [Hymn(f"oct/t{int(t)}/sun/hypakoe", f"Hypakoë (Tone {int(t)})", int(t), "hypakoe")] if t else None


# ---- Great Vespers: Lity and Artoklasia (issue #88). Order: DCS skeleton 'lity', Typikon Ch I p.14, ANCA LITART.
def litia(fill: dict, f: dict) -> list | None:
    """`litia: true` -> the Lity hymns of the feast (idiomela, then Glory/Now) and the two fixed Artoklasia hymns.
    Idiomela: `<base>/lity1..N` when hymns.yaml `lity:` gives the feast's count, else `<base>/lity` (all of them, count not
    yet located). `litia: false` -> [] (no Lity at this Vespers)."""
    if not fill.get("litia"):
        return []
    of = fill.get("of") or day_feast(f)
    if not of:
        return None
    ent = (table().get("lity") or {}).get(of) or {}
    n = ent.get("idiomela")
    out = ([Hymn(f"{of}/lity{k}", f"Lity idiomelon {k}", None, "lity") for k in range(1, n + 1)] if n
           else [Hymn(f"{of}/lity", "Lity idiomela of the feast", None, "lity")])
    if ent.get("now"):  # Glory and Now are two hymns
        out += [Hymn(f"{of}/doxastikonlity", "Lity: Glory", None, "doxastikon"), Hymn(f"{of}/doxastikonlitynow", "Lity: Both now", None, "doxastikon")]
    else:
        out.append(Hymn(f"{of}/doxastikonlity", "Lity: Glory, Both now", None, "doxastikon"))
    out.append(Hymn("lit/vespers/theotoke_parthene", "“O Virgin Theotokos, rejoice” (censing of the loaves)", None, "artoklasia"))
    out.append(Hymn("lit/vespers/artoklasia_ps33", "“Rich men turned poor” (after the blessing of the loaves)", None, "artoklasia",
                    {"priest": 1, "choir": 2}))  # Typikon Ch I p.14, DCS skeleton lity, ANCA LITART: priest once, choir twice
    return out


SLOTS = {"vespers.litia": litia, "matins.hypakoe": lambda fill, f: hypakoe({**f, "tone": fill.get("tone") or f.get("tone")}), "liturgy.apolytikia": apolytikia, "liturgy.kontakion": kontakion, "liturgy.prokeimenon": prokeimenon,
         "liturgy.antiphons": antiphons, "liturgy.eisodikon": eisodikon, "liturgy.trisagion": trisagion, "liturgy.megalynarion": megalynarion,
         "liturgy.alleluia": alleluia, "liturgy.communion": communion,
         "matins.apolytikia": matins_apolytikia, "matins.prokeimenon": matins_prokeimenon, "matins.kontakion": matins_kontakion,
         "matins.praises": matins_praises, "matins.canon": matins_canon, "matins.megalynarion": matins_megalynarion,
         "matins.exapostilaria": matins_exapostilaria, "matins.synaxarion": matins_synaxarion,
         "vespers.apolytikia": apolytikia}


def for_slot(slot: str, res, f: dict) -> list | None:
    """Resolution of `slot` -> [Hymn] in order; None when the Rule gives no structured hymns (or the slot is missing)."""
    if res is None or res.status == "missing":
        return None
    ex = _explicit(res.fill, f)
    if ex is not None:
        return ex
    fn = SLOTS.get(slot)
    return fn(res.fill, f) if fn else None


# ------------------------------------------------------------------ dismissal (rules + calendar, no hymn text)
PHRASES = {"resurrection": "he who rose from the dead"}  # Typikon Ch I s4 p.17-18; other characteristic phrases: to be entered


# the Theotokos clause of the dismissal on a Theotokos feast and during its fore/after-feast period: “… his all-pure and holy Mother, whose <X> we now celebrate”
# (ANCA Liturgy Variables, every year 2018-2025: Entrance 2018-11-25 .., Nativity 2018-09-09 .., Dormition 2018-08-19 .., Annunciation 2018-03-25)
THEOTOKOS_CLAUSE = {"entrance": "Entrance into the Holy of Holies", "entrance_theotokos": "Entrance into the Holy of Holies",
                    "nativity_theotokos": "Nativity", "dormition": "Dormition and translation into the heavens", "annunciation": "Annunciation"}


def dismissal(dis, phrase, f: dict) -> dict:
    """liturgy.dismissal + liturgy.dismissal_phrase resolutions -> {phrase, phrase_known, author, saints}."""
    pf = (phrase.fill if phrase and phrase.status != "missing" else {}) or {}
    df = (dis.fill if dis and dis.status != "missing" else {}) or {}
    p = pf.get("phrase") or ("resurrection" if f.get("weekday") == "Sunday" else None)
    saints = None
    if df.get("saint_named") and named(f) == "forefathers" and df.get("named_as", "").startswith("the Sunday"):
        saints = "the holy Forefathers"
    elif df.get("saint_named"):
        na = df.get("named_as", "")
        saints = (f.get("desig_g") or f.get("desig")) if na.startswith("the Sunday") else (f.get("dismissal_saint") or f.get("principal_name"))
    clause = pf.get("clause")
    return {"phrase_kind": p, "phrase": PHRASES.get(p), "clause": clause, "clause_text": THEOTOKOS_CLAUSE.get(day_feast_name(f) or "") if clause == "theotokos" else None,
            "author": df.get("author") or f.get("liturgy_author"), "saints": saints or None}


# ------------------------------------------------------------------ id -> DCS keys (harvest/lookup only)
def dcs_keys(hid: str) -> list:
    """Hymn id -> candidate DCS key lists: [[part, ...], ...] (alternatives, each the hymn's parts in order; a part may be a list to join)."""
    alts = []
    dcs_tab = table().get("dcs", {})
    if hid in dcs_tab and not dcs_tab[hid]:
        return []  # `id: []`: DCS holds no copy of this hymn (its key there is another hymn)
    over = dcs_tab.get(hid)
    if over:
        alts.append(over)
    m = re.fullmatch(r"oct/t(\d)/sun/(apolytikion|kontakion)", hid)
    if m:
        alts.append([f"oc.m{m.group(1)}.d1|oc{'VE' if m.group(2) == 'apolytikion' else 'MA'}.{m.group(2).title()}.text"])
    m = re.fullmatch(r"men/(\d\d)-(\d\d)/([a-z]+)(\d*)", hid)
    if m:
        mm, dd, k, n = m.groups()
        if k in ("apolytikion", "kontakion"):
            alts.append([f"me.m{mm}.d{dd}|me*.{k.title()}{n or 1}.text"])
        elif k in ("prokeimenon", "alleluia"):
            alts.append([f"menaion.verses|psLI.m{mm}.d{dd}.{k}.v{i}.text" for i in (1, 2, 3)])
        elif k == "communion":
            alts.append([f"menaion.verses|psLI.m{mm}.d{dd}.communion.v1.text"])
        elif k in ("lauds", "exapostilarion", "laudsglory"):  # Matins stichera of the feast / saint (DCS Menaion Matins page)
            name = {"lauds": f"Lauds{n}", "exapostilarion": "Exaposteilarion1", "laudsglory": "LaudsGlory"}[k]
            alts.append([f"me.m{mm}.d{dd}|meMA.{name}.text"])
        elif k == "aposverse":  # the feast's own psalm verses before its Lauds stichera
            alts.append([f"menaion.verses|psVE.m{mm}.d{dd}.aposverse.v{n}.text"])
        elif k == "antiphon":  # festal antiphon n: its verses (refrains are rendered from the booklet + refrain2)
            alts.append([f"menaion.verses|psLI.m{mm}.d{dd}.antiphon{n}.v{i}.text" for i in range(1, 9)])
        elif k == "eisodikon":
            alts.append([f"menaion.verses|psLI.m{mm}.d{dd}.entrance.v{i}.text" for i in (1, 2)])
    m = re.fullmatch(r"men/(\d\d)-(\d\d)/doxastikonlity(now)?", hid)
    if m:  # Lity Glory/Now of the feast (DCS meVE.LityGlory / LityBoth; a feast with one doxastikon has LityBoth only)
        mm, dd, now = m.groups()
        alts += [[f"me.m{mm}.d{dd}|meVE.LityBoth.text"]] if now else [[f"me.m{mm}.d{dd}|meVE.LityGlory.text"], [f"me.m{mm}.d{dd}|meVE.LityBoth.text"]]
    m = re.fullmatch(r"mov/(-?\d+)/([a-z]+)(\d*)", hid)
    if m:
        p, k, num = int(m.group(1)), m.group(2), m.group(3)
        b, n = ("tr" if p < 0 else "pe"), p + MOVABLE_BASE
        if k in ("apolytikion", "kontakion", "troparion", "hypakoe"):
            alts.append([f"{b}.d{n:03d}|{b}*.{k.title()}{num or 1}.text"])
            if not num:
                alts.append([f"{b}.d{n:03d}|{b}*.{k.title()}.text"])
        elif k == "communion":
            alts += [[f"movable.verses|psLI.{b}.d{n:03d}.communion.v1.text"], [f"{b}.d{n:03d}|{b}LI.CommunionHymn.text"]]
        elif k in ("prokeimenon", "alleluia"):
            alts.append([f"movable.verses|psLI.{b}.d{n:03d}.{k}.v{i}.text" for i in (1, 2, 3)])
        elif k == "antiphon":
            alts.append([f"movable.verses|psLI.{b}.d{n:03d}.antiphon{num}.v{i}.text" for i in range(1, 9)])
        elif k == "eisodikon":
            alts.append([f"movable.verses|psLI.{b}.d{n:03d}.entrance.v{i}.text" for i in (1, 2)])
    m = re.fullmatch(r"oct/t(\d)/sun/(oikos|hypakoe|lauds\d)", hid)
    if m:  # Octoechos Matins parts of the tone's page (oc.mN.d1 ocMA.<Name>)
        name = {"oikos": "Oikos", "hypakoe": "Hypakoe"}.get(m.group(2), m.group(2).replace("lauds", "Lauds"))
        alts.append([f"oc.m{m.group(1)}.d1|ocMA.{name}.text"])
    m = re.fullmatch(r"eothinon/(\d+)/doxastikon", hid)
    if m:
        alts.append([f"eo.e{int(m.group(1)):02d}|eo.Doxasticon.text"])
    m = re.fullmatch(r"eothinon/(\d+)/theotokion", hid)
    if m:
        alts.append([f"eo.e{int(m.group(1)):02d}|eo.Theotokion.text"])
    m = re.fullmatch(r"eothinon/(\d+)/exaposteilarion", hid)
    if m:
        alts.append([f"eo.e{int(m.group(1)):02d}|eo.Exaposteilarion.text"])
    m = re.fullmatch(r"oct/t(\d)/sun/prokeimenon", hid)
    if m:
        alts.append([f"liturgical.verses|psMA.sunday.m{m.group(1)}.prokeimenon.v{i}.text" for i in (1, 2)])
    m = re.fullmatch(r"lit/sun/t(\d)/(prokeimenon|alleluia)", hid)
    if m:
        alts.append([f"liturgical.verses|psLI.sunday.m{m.group(1)}.{m.group(2)}.v{i}.text" for i in (1, 2, 3)])
    if hid == "lit/matins/lauds/theotokion":
        alts.append(["oc.m2.d1|ocMA.Kathisma23.text"])  # “You are supremely blessed, O Virgin Theotokos” (DCS 2026-11-22 Matins)
    m = re.fullmatch(r"lit/matins/lauds/verse/(\d\d)", hid)
    if m:
        alts.append([f"liturgical.verses|psMA.lauds.stichologia.v{m.group(1)}.text"])
    m = re.fullmatch(r"oct/t(\d)/sun/theotokion", hid)
    if m:
        alts.append([f"oc.m{m.group(1)}.d1|ocVE.ApolTheotokionVM.text"])
    m = re.fullmatch(r"lit/matins/lauds/resverse/(\d)", hid)
    if m:
        alts.append([f"liturgical.verses|psMA.resurrectional.laudsverse.v{m.group(1)}.text"])
    if hid == "lit/matins/lauds/opening":
        alts.append([f"liturgical.verses|psMA.lauds.v{i}.text" for i in (1, 2)])
    m = re.fullmatch(r"lit/refrain2/(\w+)", hid)
    if m:  # the phrase of the 2nd-antiphon / entrance-hymn refrain ("who sat on a donkey's colt.")
        alts.append([f"prayers|pr.antiphon2.{REFRAIN2_DCS.get(m.group(1), m.group(1))}.text"])
    m = re.fullmatch(r"lit/trisagion/(\w+)", hid)
    if m:
        alts.append([f"liturgical.verses|psLI.trisagion{m.group(1)}.text"])
    return alts


# our feast ids -> DCS refrain names (prayers|pr.antiphon2.<name>.text)
REFRAIN2_DCS = {"nativity": "christmas", "theophany": "epiphany", "presentation": "meeting", "palm_sunday": "palm"}


# ------------------------------------------------------------------ DCS key -> hymn id (answer key: which hymns a DCS page prints)
def _overrides() -> dict:
    """Override keys -> id (first key of a multi-key part names the hymn; its other keys -> '' = skip)."""
    out = {}
    for hid, parts in (table().get("dcs") or {}).items():
        keys = [k for p in parts for k in (p if isinstance(p, list) else [p])]
        if not keys:  # `id: []`: no DCS copy
            continue
        out[keys[0]] = hid
        for k in keys[1:]:
            out.setdefault(k, "")
    return out


def id_from_dcs(topic: str, field_: str) -> str | None:
    """AGES/DCS key -> our hymn id, or None for keys that are not a variable hymn ('' = part of a hymn already named)."""
    key = f"{topic}|{field_}"
    if key in (table().get("dcs_ignore") or []):
        return None
    for k, hid in _overrides().items():
        if re.fullmatch(re.escape(k).replace(r"\*", ".*"), key):
            return hid
    num = lambda n: "" if n in ("", "1") else n
    m = re.fullmatch(r"(menaion|movable)\.verses\|psLI\.(?:m(\d\d)\.d(\d\d)|(tr|pe)\.d(\d{3}))\.(antiphon\d|entrance)\.v1\.text", key)
    if m:
        base = f"men/{m.group(2)}-{m.group(3)}" if m.group(1) == "menaion" else f"mov/{int(m.group(5)) - MOVABLE_BASE}"
        return f"{base}/{'eisodikon' if m.group(6) == 'entrance' else m.group(6)}"
    m = re.fullmatch(r"liturgical\.verses\|psLI\.trisagion(\w+?)\.text", key)
    if m:
        return f"lit/trisagion/{m.group(1)}"
    m = re.fullmatch(r"oc\.m(\d)\.d1\|oc\w+\.(Apolytikion|Kontakion)\.text", key)
    if m:
        return f"oct/t{m.group(1)}/sun/{m.group(2).lower()}"
    m = re.fullmatch(r"me\.m(\d\d)\.d(\d\d)\|me\w+\.(Apolytikion|Kontakion)(\d+)\.text", key)
    if m:
        return f"men/{m.group(1)}-{m.group(2)}/{m.group(3).lower()}{num(m.group(4))}"
    m = re.fullmatch(r"(tr|pe)\.d(\d{3})\|\w+\.(Apolytikion|Kontakion|Troparion|Hypakoe)(\d*)\.text", key)
    if m:
        return f"mov/{int(m.group(2)) - MOVABLE_BASE}/{m.group(3).lower()}{num(m.group(4))}"
    m = re.fullmatch(r"(tr|pe)\.d(\d{3})\|\w+LI\.CommunionHymn\.text", key)
    if m:
        return f"mov/{int(m.group(2)) - MOVABLE_BASE}/communion"
    m = re.fullmatch(r"liturgical\.verses\|psLI\.sunday\.m(\d)\.(prokeimenon|alleluia)\.v1\.text", key)
    if m:
        return f"lit/sun/t{m.group(1)}/{m.group(2)}"
    m = re.fullmatch(r"menaion\.verses\|psLI\.m(\d\d)\.d(\d\d)\.(prokeimenon|alleluia|communion)\.v1\.text", key)
    if m:
        return f"men/{m.group(1)}-{m.group(2)}/{m.group(3)}"
    m = re.fullmatch(r"movable\.verses\|psLI\.(tr|pe)\.d(\d{3})\.(prokeimenon|alleluia|communion)\.v1\.text", key)
    if m:
        return f"mov/{int(m.group(2)) - MOVABLE_BASE}/{m.group(3)}"
    return None
