"""Compose one service for a date: parish template (choir PDF; Typika web page) + Rules -> hymn ids -> saved texts (texts.py) + music.
The Typika takes the Liturgy's Rules resolution (RULES_SERVICE) and has two forms (FORMS).

The Rules alone decide which hymn goes where (yocal_rules.hymns). ANCA/DCS pages are only text/music sources (saved once,
by hymn id) and answer keys. Festal antiphons / entrance hymn / trisagion / megalynarion: Rules too (festal_hymns).
Not yet converted (still read from the date's ANCA/DCS page): dcs_text, music.
"""
from __future__ import annotations

import datetime as dt
import re

from . import anca_read, db, music, template, texts
from yocal_rules import anca as rules_anca, assemble, calfacts, hymns, render

SERVICES = {"vespers": "Great Vespers", "matins": "Matins", "liturgy": "Divine Liturgy", "typika": "Typika", "agape": "Agape Vespers"}
DCS_PAGE = {"vespers": "ve"}  # DCS service page read for music (and dcs_text); default the Liturgy page "li"
ANCA_KIND = {"vespers": "VESP"}  # ANCA document whose links are music candidates; default "READ"
RULES_SERVICE = {"typika": "liturgy"}  # the Typika has no Rules of its own: same dates and variable parts as the Liturgy
FORMS = {"typika": ("church", "home")}  # first = default. church: prokeimenon/alleluia/Gospel responses (parish sheet); home: the web page as is


def rules_service(service: str) -> str:
    return RULES_SERVICE.get(service, service)
# hymn meta shown by /api/service (issue #86: tone/melody, the verse a sticheron is sung at)
HYMN_META = ("at", "verse", "verse_id", "melody", "melody_en", "idiomelon", "automelon", "music_conflicts")


# ------------------------------------------------------------------ day texts
class Day:
    """Texts for the date from ANCA (Liturgy Variables) and the DCS; every lookup says where it came from."""

    def __init__(self, date: dt.date, offline: bool, page: str = "li"):
        self.date = date
        txt = rules_anca.fetch(date, "READ", music.CACHE, offline)
        self.anca = anca_read.parse(txt) if txt else []
        self.dcs = music.dcs_rows(date, offline, page)
        self.dcs2 = music.dcs_rows(date, offline, "li2")  # readings half: prokeimenon / Alleluia verses (a Menaion proper when the day has one)

    def dtexts(self, topic_rx: str, field_rx: str) -> list:
        return [r["text"] for r in self.dcs if r["kind"] == "text" and re.search(topic_rx, r["topic"]) and re.search(field_rx, r["field"])]

    def dfirst(self, topic_rx: str, field_rx: str):
        t = self.dtexts(topic_rx, field_rx)
        return t[0] if t else None

    def ablocks(self, heading_rx: str) -> list:
        return anca_read.find(self.anca, heading_rx)


def _P(role, text, source, heading=None):
    return {"role": role, "text": text, "source": source, **({"heading": heading} if heading else {})}


_NT = {"Acts": "the Acts of the Apostles", "Romans": "the Epistle of St Paul to the Romans", "Galatians": "the Epistle of St Paul to the Galatians",
       "Ephesians": "the Epistle of St Paul to the Ephesians", "Philippians": "the Epistle of St Paul to the Philippians",
       "Colossians": "the Epistle of St Paul to the Colossians", "Titus": "the Epistle of St Paul to Titus", "Philemon": "the Epistle of St Paul to Philemon",
       "Hebrews": "the Epistle of St Paul to the Hebrews", "James": "the Epistle of St James", "Jude": "the Epistle of St Jude",
       "1 Corinthians": "the First Epistle of St Paul to the Corinthians", "2 Corinthians": "the Second Epistle of St Paul to the Corinthians",
       "1 Thessalonians": "the First Epistle of St Paul to the Thessalonians", "2 Thessalonians": "the Second Epistle of St Paul to the Thessalonians",
       "1 Timothy": "the First Epistle of St Paul to Timothy", "2 Timothy": "the Second Epistle of St Paul to Timothy",
       "1 Peter": "the First Epistle of St Peter", "2 Peter": "the Second Epistle of St Peter",
       "1 John": "the First Epistle of St John", "2 John": "the Second Epistle of St John", "3 John": "the Third Epistle of St John"}
_GOSPEL = {"Matthew": "St Matthew", "Mark": "St Mark", "Luke": "St Luke", "John": "St John"}


def _ref(ref: str) -> tuple:
    """'1 Corinthians 4:5-8' -> ('1 Corinthians', '4:5–8'); a composite 'Luke 14:16-24; Matthew 22:14' is announced by its first book."""
    ref = re.split(r";\s*(?=[1-3A-Z])", (ref or "").strip())[0]
    m = re.match(r"^(.*?)\s+(\d[\d:,\-–; .]*\S*)$", ref)
    return (m.group(1), m.group(2).replace("-", "–")) if m else (ref or "", "")


def _db_text(html: str) -> list:
    """yocal_lections text (HTML) -> paragraphs, without the leading '<em>reference</em><br>'."""
    t = re.sub(r"^\s*<em>.*?</em>\s*(<br\s*/?>)?", "", html or "", flags=re.S)
    out = []
    for p in re.split(r"(?:<br\s*/?>\s*){2,}", t):
        p = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|%", " ", re.sub(r"<br\s*/?>", " ", p))).strip()
        if p:
            out.append(p)
    return out


def v_epistle_intro(day: Day, f: dict, **_):
    """Epistle and Gospel text always come from the yocal database (yocal_lections), never from DCS/ANCA."""
    book, loc = _ref(f.get("epistle_ref"))
    if not book:
        return []
    return [_P("Reader", f"The reading is from {_NT.get(book, book)}! [{loc}]", "yocal")]


def v_epistle(day: Day, f: dict, **_):
    return [_P("Reader", p, "yocal") for p in _db_text(f.get("epistle_text"))]


def v_gospel_intro(day: Day, f: dict, **_):
    book, loc = _ref(f.get("gospel_ref"))
    if not book:
        return []
    n = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", f.get("explanatory_notes") or "")).strip()  # DB explanatory note on the reading (rubric)
    note = [_P("", n, "yocal")] if n else []
    return note + [_P("Deacon", f"The reading is from the Holy Gospel according to {_GOSPEL.get(book, book)}. [{loc}]", "yocal")]


def v_gospel(day: Day, f: dict, **_):
    return [_P("Deacon", p, "yocal") for p in _db_text(f.get("gospel_text"))]



# ------------------------------------------------------------------ hymns: Rules -> hymn ids -> saved texts (never "what ANCA/DCS print today")
SRC = {"parish": "parish", "dcs": "dcs_pending", "anca": "anca_pending"}
ALLELUIA = "Alleluia! Alleluia! Alleluia!"


def hymn_paras(h: hymns.Hymn, t: dict | None, role: str = "Choir") -> list:
    """One hymn's paragraphs from its saved text t (texts.get); a visible gap when the text is not saved yet."""
    if not t:
        return [{"role": "", "text": f"{h.label}: text not saved yet", "source": "gap", "heading": h.label, "hymn": h.id}]
    src = SRC[t["source"]]
    mk = lambda r, text, head=None: {"role": r, "text": text, "source": src, "credit": t["credit"], "hymn": h.id, **({"heading": head} if head else {})}
    ps = t["parts"]
    if h.kind == "prokeimenon":
        out = [_P("Deacon", "Let us attend!", "pdf"), mk("Reader", ps[0], h.label), mk("Choir", ps[0])]
        return out + ([mk("Reader", ps[1]), mk("Choir", ps[0])] if len(ps) > 1 else [])
    if h.kind == "alleluia":
        out = [mk("Choir", ALLELUIA, h.label)]
        for v in ps:
            out += [mk("Reader", v), mk("Choir", ALLELUIA)]
        return out
    if h.kind == "communion":
        if len(ps) > 1:  # refrain, then each verse (reader) answered by the refrain (parish booklet)
            ref = ps[0].rstrip(".") + ". " + "Alleluia. Alleluia. Alleluia."
            return [mk("Choir", ref, h.label)] + [x for v in ps[1:] for x in (mk("Reader", v), mk("Choir", ref))]
        return [mk("Choir", " ".join(ps).rstrip(".") + ". Alleluia, alleluia, alleluia.", h.label)]
    if h.kind == "verse":
        return [mk("Verse", p) for p in ps]
    if h.kind == "synaxarion":
        return [mk("Reader", p, h.label if i == 0 else None) for i, p in enumerate(ps)]
    return [mk(role, p, h.label if i == 0 else None) for i, p in enumerate(ps)]


def slot_paras(ctx: dict, slot: str, pick=None, as_paras=None) -> list:
    """Paragraphs for the hymns the Rules give a rules-engine slot; a gap paragraph if the Rule names no hymns yet.
    as_paras(h, t) -> paragraphs (default hymn_paras)."""
    hs = ctx["hymns"].get(slot)
    if hs is None:
        return []
    hs = pick(hs) if pick else hs
    out = []
    for h in hs:
        t = texts.get(ctx["con"], h.id, ctx["parish"])
        if t and t["pending"] and all(p["key"] != h.id for p in ctx["pending"]):
            ctx["pending"].append({"section": slot, "key": h.id, "heading": h.label, "source": t["source"]})
        out += (as_paras or hymn_paras)(h, t)
    return out


def v_res_apolytikion(day, f, ctx, **_):
    """Sung with the 3rd antiphon: the resurrectional apolytikion of the Rules' apolytikia."""
    return slot_paras(ctx, "liturgy.apolytikia", lambda hs: [h for h in hs if h.id.startswith("oct/")][:1])


def v_apolytikia(day, f, ctx, **_):
    return slot_paras(ctx, "liturgy.apolytikia")


def v_kontakion(day, f, ctx, **_):
    return slot_paras(ctx, "liturgy.kontakion")


def v_prokeimenon(day, f, ctx, **_):
    return slot_paras(ctx, "liturgy.prokeimenon")


def v_alleluia(day, f, ctx, **_):
    """Tone of the week (parish practice; Typikon Tone 2 is the shadowed Rule lit.alleluia.t2)."""
    return slot_paras(ctx, "liturgy.alleluia")


def v_communion_hymn(day, f, ctx, **_):
    return slot_paras(ctx, "liturgy.communion")


_YEARS = re.compile(r"\s*\((?:\d[^)]*|[^)]*\b(?:c\.|C)\b[^)]*)\)")  # '(299)', '(4th C)', '(c. 1000)'


_TITLES = "Holy|Righteous|Venerable|Great|Blessed|Glorious|Hiero-?martyrs?|Great-?martyrs?|Martyrs?|Confessors?|Apostles?|Prophets?|Monk-?martyrs?"


def dismissal_names(name: str) -> str:
    """Calendar commemoration -> dismissal wording: dates dropped, 'Holy Martyr X' -> 'the holy martyr X'."""
    n = _YEARS.sub("", name or "").strip(" .")
    m = re.match(rf"^((?:{_TITLES})(?:\s+(?:and\s+)?(?:{_TITLES}))*)\b(.*)$", n)
    return f"the {m.group(1).lower()}{m.group(2)}" if m else n


def v_dismissal(day, f, ctx, template_text: str = "", **_):
    """Parish template with the Rules' characteristic phrase, Liturgy author and saint(s) of the day (calendar)."""
    d = ctx["dismissal"]
    txt = template_text
    if not txt:
        return []
    if txt.startswith("May He (insert"):  # the Vespers booklet's wording
        return v_vespers_dismissal(d, txt)
    phrase = d["phrase"] or f"[characteristic phrase: {d['phrase_kind'] or 'to be determined'}]"
    txt = re.sub(r"May \[insert the appointed characteristic phrase\]", f"May {phrase}", txt)
    if d["saints"]:
        txt = re.sub(r"of N\., \[the saint\(s\) of the day\] whose memory we celebrate", f"of {dismissal_names(d['saints'])}, whose memory we celebrate", txt)
    else:
        txt = re.sub(r"of N\., \[the saint\(s\) of the day\] whose memory we celebrate and ", "and ", txt)
    saint = ("Basil the Great, archbishop of Cæsarea, whose Liturgy we have celebrated;" if d["author"] == "Basil the Great"
             else "John Chrysostom, archbishop of Constantinople, whose Liturgy we have celebrated;")
    txt = re.sub(r"John Chrysostom, archbishop of Constantinople; or Basil the Great,.*?we have celebrated;", saint, txt)
    if d.get("clause_text"):  # the feast named in the Theotokos clause (hymns.THEOTOKOS_CLAUSE)
        txt = re.sub(r"(his all pure and holy Mother),( by the power)", rf"\1, whose {d['clause_text']} we now celebrate,\2", txt)
    out = [_P("Priest", txt, "pdf+rules")]
    if d["clause"] not in (None, "none") and not (d.get("clause_text") and "we now celebrate" in txt):
        out.append(_P("", f"Also name the feast in the {d['clause']} clause (Rule liturgy.dismissal_phrase).", "gap"))
    return out


def v_vespers_dismissal(d: dict, txt: str) -> list:
    """Great Vespers Dismissal (Typikon Ch I s4 p.17: the Great Dismissal, same phrase and saint rules as Matins/Liturgy). The day's
    Rules are the Liturgy's for the same liturgical date (`liturgy.dismissal`, `liturgy.dismissal_phrase`); no author is named."""
    kind = d["phrase_kind"]
    if d["phrase"]:
        phrase = f"May {d['phrase']}"
    elif kind in (None, "plain", "none"):
        phrase = "May"
    else:
        phrase = f"May [characteristic phrase: {kind}]"
    txt = re.sub(r"^May He \(insert the appointed characteristic phrase\)", phrase, txt)
    if d["saints"]:
        txt = re.sub(r"of N\. \(the saint of the day\);", f"of {dismissal_names(d['saints'])};", txt)
    else:
        txt = re.sub(r", of N\. \(the saint of the day\);", ";", txt)
    if d.get("clause_text"):
        txt = re.sub(r"(His all-pure and all-immaculate holy Mother),", rf"\1, whose {d['clause_text']} we now celebrate,", txt)
    out = [_P("Priest", txt, "pdf+rules")]
    if d["clause"] not in (None, "none") and not (d.get("clause_text") and "we now celebrate" in txt):
        out.append(_P("", f"Also name the feast in the {d['clause']} clause (Rule liturgy.dismissal_phrase).", "gap"))
    return out


def fixed_paras(ctx: dict, hid: str, label: str) -> list:
    """A fixed Matins text (lit/matins/*): saved text by hymn id, no Rules slot; a visible gap until its DCS text is saved."""
    h = hymns.Hymn(hid, label, None, "fixed")
    t = texts.get(ctx["con"], hid, ctx["parish"])
    if t and t["pending"] and all(p["key"] != hid for p in ctx["pending"]):
        ctx["pending"].append({"section": hid, "key": hid, "heading": label, "source": t["source"]})
    return hymn_paras(h, t)


def v_matins_hypakoe(day, f, ctx, **_):
    """Hypakoë of the week's tone: the Rules slot (ordinary Sundays); else the calendar tone (the booklet's sample is Tone 6)."""
    if ctx["hymns"].get("matins.hypakoe") is None:
        ctx["hymns"]["matins.hypakoe"] = hymns.hypakoe(f) or []
    return slot_paras(ctx, "matins.hypakoe")


def katavasia_paras(ctx: dict, ode9: bool) -> list:
    """The katavasiae the Rules give: odes 1-8 (parts but the last) in the Canon section, the 9th ode's (last part) after the Magnificat."""
    out = []
    for h in ctx["hymns"].get("matins.katavasia") or []:
        t = texts.get(ctx["con"], h.id, ctx["parish"])
        if t and t["pending"] and all(p["key"] != h.id for p in ctx["pending"]):
            ctx["pending"].append({"section": "matins.katavasia", "key": h.id, "heading": h.label, "source": t["source"]})
        if t:
            t = {**t, "parts": t["parts"][-1:] if ode9 else t["parts"][:-1]}
        out += hymn_paras(h, t)
    return out


GLORY = "Glory to the Father, and to the Son, and to the Holy Spirit."
BOTH_NOW = "Both now and ever, and to the ages of ages. Amen."


def v_matins_doxology(day, f, ctx, **_):
    out = fixed_paras(ctx, "lit/matins/doxology", "Great Doxology")
    if f.get("season") == "ordinary" and f.get("weekday") == "Sunday":  # Violakis / parish booklets: “Today salvation” on every Sunday
        out += fixed_paras(ctx, "lit/matins/doxology/troparion", "Troparion after the Doxology")
    return out


def v_matins_ps50(day, f, ctx, **_):
    out = fixed_paras(ctx, "lit/matins/ps50", "Psalm 50")
    if f.get("season") != "ordinary":  # the Triodion has its own hymns here (not modelled)
        return out
    return (out + [_P("Choir", GLORY, "pdf")] + fixed_paras(ctx, "lit/matins/ps50/apostles", "At the intercession of the Apostles")
            + [_P("Choir", BOTH_NOW, "pdf")] + fixed_paras(ctx, "lit/matins/ps50/theotokos", "At the intercession of the Theotokos")
            + fixed_paras(ctx, "lit/matins/ps50/idiomelon", "Jesus, having risen from the grave"))


def v_matins_evlogetaria(day, f, ctx, **_):
    """DCS repeats the verse before every stanza; the last two (Trinity, Theotokos) take Glory / Both now, and Alleluia follows."""
    out = fixed_paras(ctx, "lit/matins/evlogetaria", "Resurrectional Evlogetaria")
    if len(out) == 12:
        out[8], out[10] = _P("Choir", GLORY, "pdf"), _P("Choir", BOTH_NOW, "pdf")
        out.append(_P("Choir", "Alleluia, Alleluia, Alleluia. Glory to you, O God. (x3) Our God and our Hope, glory to you!", "pdf"))
    return out


def v_matins_exapostilaria(day, f, ctx, **_):
    """Exaposteilaria the Rules appoint (Eothinon's, plus the feast's); a visible gap where the Rules do not decide yet."""
    if ctx["hymns"].get("matins.exapostilaria") is None:
        return [_P("", "Exaposteilaria of this day: not determined by the Rules yet", "gap")]
    return slot_paras(ctx, "matins.exapostilaria")


MATINS_RESOLVERS = {
    "matins.exapostilaria": v_matins_exapostilaria,
    "matins.evlogetaria": v_matins_evlogetaria,
    "matins.canon": lambda d, f, ctx, **k: slot_paras(ctx, "matins.canon") + katavasia_paras(ctx, False),  # canon troparia (when the Rules give any), then odes 1-8 of the katavasiae (Typikon schedule)
    "matins.katavasia9": lambda d, f, ctx, **k: katavasia_paras(ctx, True),
    "matins.apolytikia": lambda d, f, ctx, **k: slot_paras(ctx, "matins.apolytikia"),
    "matins.prokeimenon": lambda d, f, ctx, **k: slot_paras(ctx, "matins.prokeimenon"),
    "matins.kontakion": lambda d, f, ctx, **k: slot_paras(ctx, "matins.kontakion"),
    "matins.synaxarion": lambda d, f, ctx, **k: slot_paras(ctx, "matins.synaxarion"),
    "matins.praises": lambda d, f, ctx, **k: slot_paras(ctx, "matins.praises"),
    "matins.hypakoe": v_matins_hypakoe, "matins.doxology": v_matins_doxology, "matins.ps50": v_matins_ps50,
}


def _rules_slot(slot: str):
    return lambda d, f, ctx, **k: slot_paras(ctx, slot)


# Vespers slots (vespers_sections.yaml): each is the Rules slot of the same name; hymns from the store by id, a gap until the Rule names
# hymns. vespers.kathisma has no Rule yet (shown as a gap).
VESPERS_RESOLVERS = {s: _rules_slot(s) for s in ("vespers.kathisma", "vespers.lihc.stichera", "vespers.prokeimenon", "vespers.readings",
                                                 "vespers.litia", "vespers.aposticha", "vespers.apolytikia")}


# ------------------------------------------------------------------ Typika: the Liturgy's variable parts, said by a Reader (no clergy)
GLORY_TO_YOU = "Glory to you, Lord, glory to you."
_LAY = {"Choir": "People", "Deacon": "Reader", "Priest": "Reader"}  # the Typika has no clergy; the people answer


def lay_roles(paras: list) -> list:
    return [{**p, "role": _LAY.get(p["role"], p["role"])} for p in paras]


def _halves(t: str) -> tuple:
    """Refrain -> (first half, second half), split at the punctuation nearest its middle (else the middle word)."""
    t = t.strip()
    cuts = [m.end() for m in re.finditer(r"[,;:]\s", t)] or [m.start() for m in re.finditer(r"\s", t)]
    if not cuts:
        return t, ""
    c = min(cuts, key=lambda i: abs(i - len(t) / 2))
    return t[:c].strip().rstrip(",;:"), t[c:].strip()


def typika_prokeimenon_paras(h: hymns.Hymn, t: dict | None) -> list:
    """As the parish sheet: Reader announces it; refrain (Reader, People), verse(s), refrain; then 'first half …' / '… second half'.
    The tone is announced only when the hymn id carries it (a feast's prokeimenon need not be in the tone of the week)."""
    if not t:
        return hymn_paras(h, t)
    src = SRC[t["source"]]
    mk = lambda r, text, head=None: {"role": r, "text": text, "source": src, "credit": t["credit"], "hymn": h.id, **({"heading": head} if head else {})}
    refrain, verses = t["parts"][0], t["parts"][1:]
    out = [{"role": "Reader", "text": f"The Prokeimenon{f' in Tone {h.tone}' if h.tone else ''}.", "source": "typika", "heading": h.label},
           mk("Reader", refrain), mk("People", refrain)]
    for v in verses:
        out += [mk("Reader", v), mk("People", refrain)]
    a, b = _halves(refrain)
    return out + ([mk("Reader", f"{a} …"), mk("People", f"… {b}")] if b else [])


def t_prokeimenon(day, f, ctx, **_):
    return slot_paras(ctx, "liturgy.prokeimenon", as_paras=typika_prokeimenon_paras)


def t_epistle_intro(day, f, ctx, **_):
    return [{**p, "text": re.sub(r"! \[", ". [", p["text"])} for p in v_epistle_intro(day, f)]


def t_gospel_intro(day, f, ctx, **_):
    ps = lay_roles(v_gospel_intro(day, f))
    return ps + ([_P("People", GLORY_TO_YOU, "typika")] if ps and ctx.get("form") == "church" else [])


def t_gospel(day, f, ctx, **_):
    ps = lay_roles(v_gospel(day, f))
    return ps + ([_P("People", GLORY_TO_YOU, "typika")] if ps and ctx.get("form") == "church" else [])


TYPIKA_RESOLVERS = {
    "prokeimenon": t_prokeimenon, "epistle_intro": t_epistle_intro, "gospel_intro": t_gospel_intro, "gospel": t_gospel,
    "alleluia": lambda d, f, ctx, **k: lay_roles(v_alleluia(d, f, ctx)),
    # the page has the kontakion and apolytikia in normal type: the Reader's
    "kontakion": lambda d, f, ctx, **k: slot_paras(ctx, "liturgy.kontakion", as_paras=lambda h, t: hymn_paras(h, t, "Reader")),
    "apolytikia": lambda d, f, ctx, **k: slot_paras(ctx, "liturgy.apolytikia", as_paras=lambda h, t: hymn_paras(h, t, "Reader")),
}
TYPIKA_SLOTS = ("liturgy.apolytikia", "liturgy.kontakion", "liturgy.prokeimenon", "liturgy.epistle", "liturgy.alleluia", "liturgy.gospel",
                "liturgy.megalynarion")  # the Liturgy slots the Typika uses (never antiphons / entrance hymn / trisagion / communion / dismissal)

RESOLVERS = {
    **MATINS_RESOLVERS, **VESPERS_RESOLVERS, "res_apolytikion": v_res_apolytikion, "apolytikia": v_apolytikia, "kontakion": v_kontakion, "prokeimenon": v_prokeimenon,
    "epistle_intro": v_epistle_intro, "epistle": v_epistle, "alleluia": v_alleluia, "gospel_intro": v_gospel_intro, "gospel": v_gospel,
    "communion_hymn": v_communion_hymn, "dismissal": v_dismissal,
}
# which rules-engine slot explains each variable slot (for the caption)
ENGINE_SLOT = {"res_apolytikion": "liturgy.apolytikia", "apolytikia": "liturgy.apolytikia", "kontakion": "liturgy.kontakion",
               "prokeimenon": "liturgy.prokeimenon", "epistle_intro": "liturgy.epistle", "epistle": "liturgy.epistle",
               "alleluia": "liturgy.alleluia", "gospel_intro": "liturgy.gospel", "gospel": "liturgy.gospel",
               "dismissal": "liturgy.dismissal", "communion_hymn": "liturgy.communion",
               **{k: k for k in MATINS_RESOLVERS}, "matins.katavasia9": "matins.katavasia", **{k: k for k in VESPERS_RESOLVERS}}


# ------------------------------------------------------------------ music
def attach_music(con, date, day: Day, sec_cfg: list, service: str, fetch: bool) -> list:
    anc = music.anca_candidates(date, (ANCA_KIND.get(service, "READ"),), offline=not fetch)
    dcs = music.dcs_candidates(day.dcs)
    items = []
    for cfg in sec_cfg:
        cands = music.match(cfg, anc, dcs)
        assets = music.record(con, service, date, cfg["key"], cfg["title"], cands) if cands else music.previous_refs(con, service, cfg["key"])
        for a in assets[: music.MAX_PREFETCH if fetch else 0]:
            if not a["cached"] and not a["error"]:
                music.fetch_asset(con, a["id"])
        items.append({"key": cfg["key"], "title": cfg["title"], "assets": [music.asset_info(con, a["id"]) for a in assets]})
    return items


# ------------------------------------------------------------------ festal hymns (Rules -> replace booklet blocks)
def _bmatch(b: dict, m: dict) -> bool:
    return all(re.search(rx, str(b.get(k) if k != "slot" else b.get("slot") or "") or "") for k, rx in m.items())


_RISEN = "risen from the dead"


def _text(ctx: dict, hid: str, slot: str, label: str):
    """Saved text of a hymn id (texts.get), recording a pending translation; None if not saved."""
    t = texts.get(ctx["con"], hid, ctx["parish"])
    if t and t["pending"] and all(p["key"] != hid for p in ctx["pending"]):
        ctx["pending"].append({"section": slot, "key": hid, "heading": label, "source": t["source"]})
    return t


def _src(t: dict) -> dict:
    return {"source": SRC[t["source"]], "credit": t["credit"]}


def _swap_phrase(booklet: str, phrase: str) -> str | None:
    """Booklet refrain/ending with 'risen from the dead' replaced by the feast's phrase ('who sat on a donkey's colt.').
    A phrase that is a whole refrain ('Save us, O good Comforter.') replaces the booklet's 'Save us, O Son of God, …' head."""
    if _RISEN not in booklet:
        return None
    head, tail = booklet.split(_RISEN, 1)
    phrase = phrase.strip().rstrip(".")
    if phrase.lower().startswith("save us"):
        return phrase + tail
    return head + phrase + tail


def _refrain_para(ctx: dict, booklet: str, rid: str | None, slot: str) -> dict:
    """Refrain paragraph: the booklet's when rid is None, else the booklet's frame with the phrase saved under rid."""
    if not rid:
        return {"role": "Refrain", "text": booklet, "source": "pdf"}
    t = _text(ctx, rid, slot, "Refrain of the feast")
    txt = _swap_phrase(booklet, " ".join(t["parts"])) if t else None
    if not txt:
        return {"role": "Refrain", "text": f"Refrain of the feast: text not saved yet ({rid})", "source": "gap", "hymn": rid}
    return {"role": "Refrain", "text": txt, "hymn": rid, **_src(t)}


def antiphon_paras(ctx: dict, h: hymns.Hymn, booklet_refrain: str) -> list:
    """Festal antiphon: each verse of the feast followed by its refrain (1: booklet; 2: booklet frame + feast phrase; 3: a troparion)."""
    n, rid = h.meta["n"], h.meta.get("refrain")
    slot = "liturgy.antiphons"
    t = _text(ctx, h.id, slot, h.label)
    if not t:
        return [{"role": "", "text": f"{h.label}: verses not saved yet", "source": "gap", "heading": h.label, "hymn": h.id}]
    if n == 3:
        rt = _text(ctx, rid, slot, "Refrain (troparion)") if rid else None
        refr = ({"role": "Refrain", "text": rt["parts"][0], "hymn": rid, **_src(rt)} if rt else
                {"role": "Refrain", "text": f"Refrain: troparion not saved yet ({rid})", "source": "gap", "hymn": rid})
    else:
        refr = _refrain_para(ctx, booklet_refrain, rid, slot)
    out = []
    for i, v in enumerate(t["parts"]):
        out += [{"role": "Verse", "text": v, "hymn": h.id, **_src(t), **({"heading": h.label} if i == 0 else {})}, dict(refr)]
    if n == 1:
        out += [{"role": "Verse", "text": "Glory... Now...", "source": "pdf"}, dict(refr)]
    return out


def eisodikon_paras(ctx: dict, h: hymns.Hymn, booklet: str) -> list:
    """Festal entrance verse(s) + the booklet's ending ('O Son of God risen from the dead, save us …'), phrase of the feast if any."""
    slot = "liturgy.eisodikon"
    t = _text(ctx, h.id, slot, h.label)
    ending = booklet.split(". ", 1)[1] if ". " in booklet else booklet
    if h.meta.get("refrain"):
        p = _refrain_para(ctx, ending, h.meta["refrain"], slot)
        if p["source"] == "gap":
            return [{"role": "Choir", "text": f"{h.label}: ending of the feast not saved yet", "source": "gap", "heading": h.label, "hymn": h.id}]
        ending = p["text"]
    if not t:
        return [{"role": "Choir", "text": f"{h.label}: verse not saved yet", "source": "gap", "heading": h.label, "hymn": h.id}]
    return [{"role": "Choir", "text": " ".join(t["parts"]) + " " + ending, "heading": h.label, "hymn": h.id, **_src(t)}]


def festal_hymns(ctx: dict, sec_id: str, blocks: list, cfgs: list, captions: dict) -> list:
    """Replace booklet blocks by the festal hymns the Rules appoint (liturgy_sections.yaml `festal_hymns` says where).
    A slot whose hymns are [] (the booklet's ordinary text) or None (no structured hymns) leaves the booklet as it is."""
    for c in cfgs:
        if c["section"] != sec_id:
            continue
        hs = ctx["hymns"].get(c["slot"]) or []
        if c.get("n"):
            hs = [h for h in hs if h.meta.get("n") == c["n"]]
        if c.get("meta"):  # e.g. {kind: feast_ode9}: only for the Rule's fill of that kind
            hs = [h for h in hs if all(h.meta.get(k) == v for k, v in c["meta"].items())]
        if c.get("except"):  # hymn ids this service never places (the Typika: St Basil's megalynarion, no Liturgy being served)
            hs = [h for h in hs if not re.search(c["except"], h.id)]
        if not hs:
            continue
        dropped = [b for b in blocks if any(_bmatch(b, m) for m in c.get("drop", []))]
        if c["slot"] == "liturgy.antiphons":
            refr = next((b["text"] for b in dropped if b.get("role") == "Refrain"), "")
            paras = antiphon_paras(ctx, hs[0], refr)
        elif c["slot"] == "liturgy.eisodikon":
            paras = eisodikon_paras(ctx, hs[0], next((b["text"] for b in dropped if b.get("role") == "Choir"), ""))
        else:
            paras = slot_paras(ctx, c["slot"])
        new = {"t": "variable", "slot": f"{sec_id}_festal", "caption": captions.get(c["slot"], []), "paragraphs": paras,
               "missing": not paras or all(p["source"] == "gap" for p in paras)}
        out, idx = [], None
        for b in blocks:
            if b in dropped:
                idx = len(out) if idx is None else idx
                continue
            out.append(b)
        if idx is None and c.get("before"):  # nothing dropped: insert before the first block matching `before`
            idx = next((i for i, b in enumerate(out) if _bmatch(b, c["before"])), None)
        idx = len(out) if idx is None else idx
        ins = ([{"t": "line", **c["lead"]}] if c.get("lead") else []) + [new]
        blocks = out[:idx] + ins + out[idx:]
    return blocks


# ------------------------------------------------------------------ compose
def _match(cond, v) -> bool:
    if isinstance(cond, list) and len(cond) == 2 and all(isinstance(x, (int, float)) for x in cond):
        return v is not None and cond[0] <= v <= cond[1]
    return v in cond if isinstance(cond, list) else v == cond


def applies(when, ctx: dict) -> bool:
    """`when`: list of alternatives (OR); each a dict fact -> [lo,hi] | list of values | value (AND); `[{}]` = always."""
    return any(all(_match(c, ctx.get(k)) for k, c in alt.items()) for alt in when)


def slot_shown(spec: dict, res: dict) -> bool:
    """`when_slot` (the Rules resolve that slot) and `when_fill` ({attr: value} the slot's fill must carry, e.g. litia: true)."""
    sl = spec.get("when_slot")
    if sl and sl not in res:
        return False
    return all((res[sl].fill or {}).get(k) == v for k, v in (spec.get("when_fill") or {}).items()) if sl else True


def block_shown(b: dict, ctx: dict, res: dict) -> bool:
    """Block-level condition (template `block_when:`): slot/fill from the Rules and/or calendar facts (`when`, as for seasonal blocks)."""
    return slot_shown(b, res) and (applies(b["when"], ctx) if b.get("when") else True)


def inline_seasonal(b: dict) -> list:
    """Seasonal block -> plain blocks: outer brackets and any leading condition phrase removed, tagged with its label."""
    bs = [dict(x) for x in b["blocks"]]
    bs[0]["text"] = re.sub(b.get("strip") or r"^\[", "", bs[0]["text"]).strip()
    bs[-1]["text"] = re.sub(r"\]\s*$", "", bs[-1]["text"]).strip()
    if bs[0]["t"] == "line" and not bs[0]["text"]:
        bs = bs[1:]
    for x in bs:
        x["seasonal"] = b.get("label") or "seasonal"
    return bs


def compose(date: dt.date, service: str = "liturgy", db_path: str | None = None, offline: bool = False, fetch_music: bool = True,
            form: str | None = None) -> dict:
    """form: the Typika's church (default) | home form; ignored by services with one form."""
    if service not in SERVICES:
        raise ValueError(f"service {service!r} not supported yet; available: {', '.join(SERVICES)}")
    forms = FORMS.get(service)
    if forms:
        form = form or forms[0]
        if form not in forms:
            raise ValueError(f"form {form!r} not available for {service}: choose from {', '.join(forms)}")
    else:
        form = None
    result = assemble.build(rules_service(service), date, calfacts.DEFAULT_DB)  # raises OutOfScope for dates this service is not served
    built = template.available(service)  # services with an extracted text template; the others show the engine only
    tpl = template.load(service) if built else {"sections": [], "source": ""}
    f = result.facts
    slots = [(s, m, x) for s, m, x in result.slots if service != "typika" or s in TYPIKA_SLOTS]
    engine = {s: {"label": m["label"], "status": x.status, "lines": render.describe(s, x, f), "fill": x.fill, "rule": (x.rule or {}).get("id")} for s, m, x in slots}
    pages = any(s.get("music") or s.get("dcs_text") for s in tpl["sections"])
    day = Day(date, offline, DCS_PAGE.get(service, "li")) if pages else None  # the date's ANCA/DCS pages: only for music and dcs_text (none in the Typika)
    con = db.connect(db_path)
    ctx = dict(f)
    seasonal, pending = [], []
    res = {s: x for s, _, x in slots}
    dres = (res.get("liturgy.dismissal"), res.get("liturgy.dismissal_phrase"))
    if service == "vespers":  # Typikon Ch I s4 p.17: one Great Dismissal rule for Vespers, Matins, Liturgy: use the Liturgy Rules of the same liturgical day
        try:
            lit = {s: (m, x) for s, m, x in assemble.build("liturgy", calfacts.liturgical_date(service, date), calfacts.DEFAULT_DB).slots}
        except assemble.OutOfScope:
            lit = {}
        dres = tuple(lit[k][1] if k in lit else None for k in ("liturgy.dismissal", "liturgy.dismissal_phrase"))
        for k in ("liturgy.dismissal", "liturgy.dismissal_phrase"):
            if k in lit:
                x = lit[k][1]
                engine[k] = {"label": f"{lit[k][0]['label']} (the day's Liturgy Rule)", "status": x.status, "lines": render.describe(k, x, f), "fill": x.fill, "rule": (x.rule or {}).get("id")}
    hctx = {"con": texts.load(), "parish": texts.parish_texts(), "pending": pending, "form": form,
            "hymns": {s: hymns.for_slot(s, x, f) for s, x in res.items()},
            "dismissal": hymns.dismissal(*dres, f)}
    hymn_cfgs = template.festal_cfgs(service)
    resolvers = {**RESOLVERS, **TYPIKA_RESOLVERS} if service == "typika" else RESOLVERS
    captions = {s: [c.lstrip("- ").strip() for c in e["lines"]] for s, e in engine.items()}
    sections = []
    for sec in tpl["sections"]:
        if sec.get("exclude") or sec.get("form", form) != form or not slot_shown(sec, res):  # other form, or a feast-only part not appointed today
            continue
        blocks = []
        for b in sec["blocks"]:
            if b.get("form", form) != form or (b["t"] != "seasonal" and not block_shown(b, ctx, res)):
                continue
            if b["t"] == "seasonal" and b.get("when"):
                ok = applies(b["when"], ctx)
                seasonal.append({"section": sec["id"], "label": b.get("label", ""), "applied": ok})
                if ok:
                    blocks.extend(inline_seasonal(b))
                continue
            if b["t"] != "slot":
                blocks.append(b)
                continue
            fn = resolvers.get(b["slot"])
            paras = fn(day, f, ctx=hctx, engine=engine, template_text=b.get("template", "")) if fn else []
            cap = [c.lstrip("- ").strip() for c in engine.get(ENGINE_SLOT.get(b["slot"], ""), {}).get("lines", [])]
            if not cap and not paras:
                cap = ["No Rule decides this part yet."]
            blocks.append({"t": "variable", "slot": b["slot"], "caption": cap, "paragraphs": paras, "missing": not paras})
        blocks = festal_hymns(hctx, sec["id"], blocks, hymn_cfgs, captions)
        if service == "typika":
            blocks = [{**b, "paragraphs": lay_roles(b["paragraphs"])} if b["t"] == "variable" else b for b in blocks]
        if sec.get("dcs_text") and sum(b["t"] == "line" for b in blocks) < 3:
            rx = re.compile(sec["dcs_text"], re.I)
            grab, on = [], False
            for r in day.dcs:
                if r["kind"] == "heading":
                    on = bool(rx.search(r["text"]))
                elif on and r["kind"] == "text" and r["field"].endswith(".text") and not r["topic"].startswith(("actors", "rubrical")):
                    grab.append(_P("", r["text"], "dcs"))
            if grab:
                blocks.append({"t": "variable", "slot": f"{sec['id']}_text", "caption": ["Text from the GOA Digital Chant Stand (the parish booklet gives this part as music only)"], "paragraphs": grab, "missing": False})
        sections.append({"id": sec["id"], "title": sec["title"], "optional": sec["optional"], "blocks": blocks,
                         "music": attach_music(con, date, day, sec["music"], service, fetch_music) if sec["music"] else []})
    names = render._items(f["other_commem"]) if f["other_commem"] else []
    return {
        "service": service, "service_title": SERVICES[service], "date": date.isoformat(), "weekday": date.strftime("%A"),
        "heading": f"{f['desig']}" + (f" · Tone {f['tone']}" if f["tone"] else "") + (f" · Eothinon {f['eothinon']}" if f["eothinon"] else ""),
        "gospel_designation": f.get("desig_g") or "", "principal": f.get("principal_name") or "", "commemorations": names, "uk_commemorations": f.get("uk_commem") or "",
        "tone": f["tone"], "template_source": tpl["source"], "complete": bool(f["in_slice"]), "incomplete_reasons": f.get("slice_reasons") or [],
        "engine": engine, "sections": sections, "seasonal": seasonal, "translations_pending": pending,
        "hymns": {s: [{"id": h.id, "label": h.label, **({"tone": h.tone} if h.tone else {}), **{k: h.meta[k] for k in HYMN_META if k in h.meta}}
                      for h in hs] for s, hs in hctx["hymns"].items() if hs}, "liturgy_author": f.get("liturgy_author"),
        "notes": ([f"Full text for {SERVICES[service]} is not built yet: showing the rules resolution (engine) only."] if not built else []) + ([f"Liturgy of St. {f['liturgy_author']}: the booklet text is St. John Chrysostom's. The priest's prayers differ; the Cherubic Hymn and the rest of the choir text are unchanged (Typikon, general rules IX)."] if f.get("liturgy_author") == "Basil the Great" and service == "liturgy" else []),
        "form": form, "forms": list(forms or []), "rules_service": rules_service(service),
        "sources": {"template": "Parish Typika web page (yorkorthodox.org)" if service == "typika" else "Parish choir booklet (PDF)",
                    "variable_text": "Rules -> hymn ids -> saved texts (parish, else GOA DCS / ANCA wording pending a parish translation)",
                    "music": "ANCA service-text links, GOA Digital Chant Stand"},
    }
