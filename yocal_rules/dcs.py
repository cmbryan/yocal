"""GOA Digital Chant Stand secondary key, keys only (no text kept): fetch -> data-key walk -> slot attributes.

URL: https://dcs.goarch.org/goa/dcs/h/s/YYYY/MM/DD/<code>/en/index.html ; `ve` on date D = Vespers served the evening of D.
Only ~2026 is online and pages can vanish, so a missing/empty page is a non-blocking `no key (DCS)`.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import urllib.error
import urllib.request

import yaml

from .rules import DATA

BASE = "https://dcs.goarch.org/goa/dcs/h/s"
UA = {"User-Agent": "yocal-rules/0.1"}
CODES = {"vespers": ["ve"], "matins": ["ma"], "liturgy": ["li", "h91", "li2"]}
KV = re.compile(r"<span class='kvp' data-key='([^']*)'>([^<]*)")


def url(date: dt.date, code: str) -> str:
    return f"{BASE}/{date:%Y/%m/%d}/{code}/en/index.html"


def fetch(date: dt.date, code: str, cache: str, offline: bool = False) -> str | None:
    os.makedirs(cache, exist_ok=True)
    fn = os.path.join(cache, f"dcs-{date.isoformat()}-{code}.html")
    if os.path.exists(fn):
        return open(fn, encoding="utf-8").read() or None
    if offline:
        return None
    try:
        html = urllib.request.urlopen(urllib.request.Request(url(date, code), headers=UA), timeout=40).read().decode("utf-8", "replace")
    except urllib.error.HTTPError:
        html = ""
    if html and not KV.search(html):  # empty shell (HTTP 200, no keys)
        html = ""
    open(fn, "w", encoding="utf-8").write(html)
    return html or None


def keys(html: str):
    """-> ordered [(topic, field, has_text)] for non-empty spans; topic has the language/provider suffix removed."""
    out = []
    for k, text in KV.findall(html):
        if not text.strip() or "|" not in k:
            continue
        topic, field = k.split("|", 1)
        out.append((re.sub(r"_[a-z]{2}_[A-Z]{2}_\w+$", "", topic), field))
    return out


def _first(ks, topic_re, field_re=".*"):
    for t, f in ks:
        m = re.match(topic_re, t)
        if m and re.match(field_re, f):
            return m
    return None


def _kmap():
    return yaml.safe_load(open(os.path.join(DATA, "dcs_map.yaml"), encoding="utf-8"))


def _apol(ks):
    r = {}
    m = _first(ks, r"he\.a\.m(\d)", r"heAU\.\w+\.text")
    if m:
        r["res_tone"] = int(m.group(1))
    r["saint"] = _first(ks, r"me\.m\d\d\.d\d\d", r"meVE\.Apolytikion1") is not None
    return r if "res_tone" in r else None


def _chapverse(html: str, topic_re: str):
    m = re.search(r"data-key='(%s)_[a-z]{2}_[A-Z]{2}_\w+\|[^']*chapverse'>([^<]*)" % topic_re, html)
    return m.group(2).strip() if m else None


def hymn_ids(ks) -> dict:
    """Liturgy page keys (in order) -> {slot: [hymn ids]}: apolytikia/kontakion between the Entrance hymn and the Trisagion,
    prokeimenon/alleluia/communion wherever printed. Ids from yocal_rules.hymns.id_from_dcs (no text)."""
    from .hymns import id_from_dcs
    out, region = {}, False
    for t, f in ks:
        if f.endswith("EntranceHymn.text") or f == "ti.EntranceHymn" or re.search(r"\.entrance\.v\d+\.text$", f):
            region = True
        elif "Trisagios" in f or f in ("ti.Prokeimenon", "ti.Epistle"):
            region = False
        hid = id_from_dcs(t, f)
        if not hid:
            continue
        kind = re.sub(r"\d+$", "", hid.rsplit("/", 1)[-1])
        slot = {"apolytikion": "liturgy.apolytikia", "troparion": "liturgy.apolytikia", "hypakoe": "liturgy.apolytikia",
                "kontakion": "liturgy.kontakion"}.get(kind) if region else None
        if "/communion/" in hid:
            slot = "liturgy.communion"
        slot = slot or {"prokeimenon": "liturgy.prokeimenon", "alleluia": "liturgy.alleluia", "communion": "liturgy.communion",
                        "antiphon": "liturgy.antiphons", "eisodikon": "liturgy.eisodikon", "megalynarion": "liturgy.megalynarion"}.get(kind)
        if hid.startswith("lit/trisagion/"):
            slot = "liturgy.trisagion"
        elif hid.startswith("lit/megalynarion/"):
            slot = "liturgy.megalynarion"
        if slot and hid not in out.setdefault(slot, []):
            out[slot].append(hid)
    return {s: v for s, v in out.items() if v}


VE_SLOT = {"lihc": "vespers.lihc.stichera", "doxastikonvespers": "vespers.lihc.stichera", "theotokionvespers": "vespers.lihc.stichera",
           "aposticha": "vespers.aposticha", "doxastikonaposticha": "vespers.aposticha", "theotokionaposticha": "vespers.aposticha"}


def vespers_hymns(html: str) -> dict:
    """Vespers page -> {slot: {hymns: [ids in order, repeats kept], music: {id: (mode, melody Greek | None)}}} (issue #86):
    the stichera ids the page prints (hymns.id_from_dcs) and the mode / model melody it prints before each group."""
    from .hymns import id_from_dcs
    from .melody import dcs_context
    rows = []
    for k, text in KV.findall(html):
        if not text.strip() or "|" not in k:
            continue
        topic, field = k.split("|", 1)
        topic = re.sub(r"_[a-z]{2}_[A-Z]{2}_\w+$", "", topic)
        rows.append({"kind": "designation", "text": text.strip()} if field.endswith(".title") else
                    {"kind": "text", "topic": topic, "field": field, "text": text.strip()})
    out = {}
    for r, c in dcs_context(rows):
        hid = id_from_dcs(r["topic"], r["field"])
        kind = re.sub(r"\d+$", "", (hid or "/").rsplit("/", 1)[1])
        slot = VE_SLOT.get(kind)
        if slot:
            e = out.setdefault(slot, {"hymns": [], "music": {}})
            e["hymns"].append(hid)
            e["music"][hid] = (c.get("mode"), c.get("melody"))
    return out


def _festal_vespers(ks) -> dict:
    """Weekday/festal Vespers with no Octoechos stichera: the Menaion's own stichera, aposticha, readings (me.mMM.dDD / le.pr.me.rN keys)."""
    k = {}
    n = len({f for t, f in ks if re.match(r"me\.m\d\d\.d\d\d$", t) and re.match(r"meVE\.Stichera\d+\.text", f)})
    if n:
        k["vespers.lihc.stichera"] = dict(res=0, other=[n], total=n)
    days = {m.group(1) for t, f in ks if (m := re.match(r"psVE\.prokeimenon\.(\w+)\.v\d", f))}
    if days == {"saturday"}:
        k["vespers.prokeimenon"] = dict(kind="lord_is_king")
    elif len(days) == 1:
        k["vespers.prokeimenon"] = dict(kind="daily")
    r = len({t for t, f in ks if re.match(r"le\.pr\.me\.r\d+$", t) and f == "leprVE.reading.text"})
    if r:
        k["vespers.readings"] = dict(count=r)
    if any(re.match(r"meVE\.Aposticha\d", f) for t, f in ks):
        k["vespers.aposticha"] = dict(owner="feast")
    if any(re.match(r"meVE\.Apolytikion1", f) for t, f in ks):
        k["vespers.apolytikia"] = dict(saint=True)
    return k


def _festal_matins(ks, html) -> dict:
    """Weekday/festal Matins with no Octoechos kontakion: the Menaion's own parts (me.mMM.dDD / le.go.ge.* keys)."""
    k = {}
    if any(re.match(r"meVE\.Apolytikion1", f) for t, f in ks):  # the festal Matins page prints the feast's apolytikion under the VE key
        k["matins.apolytikia"] = dict(saint=True)
    if any(re.match(r"meMA\.Kontakion\d", f) for t, f in ks):
        k["matins.kontakion"] = dict(kind="feast")
    n = len({f for t, f in ks if re.match(r"me\.m\d\d\.d\d\d$", t) and re.fullmatch(r"meMA\.Lauds\d+\.text", f)})
    if n:
        k["matins.praises"] = dict(res=0, other=[n], total=n)
    if any(f.startswith("ka.MM.Christmas") for t, f in ks):
        k["matins.katavasia"] = dict(of="nativity")
    ref = _chapverse(html, r"le\.go\.ge\.\w+")
    if ref:
        k["matins.eothinon_gospel"] = dict(ref=ref)  # the feast's Matins Gospel (no eothinon)
    return k


def parse(service: str, pages: dict):
    """pages: code -> html. -> (key dict slot->attrs, notes)."""
    k, notes = {}, []
    if service == "vespers":
        ks = keys(pages["ve"])
        res = len({f for t, f in ks if re.match(r"oc\.m\d\.d\d$", t) and re.match(r"ocVE\.Stichera\d+\.text", f)})
        if res:
            k["vespers.lihc.stichera"] = dict(res=res)
        a = _apol(ks)
        if a:
            k["vespers.apolytikia"] = a
        if any("prokeimenon.saturday" in f for t, f in ks):
            k["vespers.prokeimenon"] = dict(kind="lord_is_king")
        if not res:
            k.update(_festal_vespers(ks))
        for slot, v in vespers_hymns(pages["ve"]).items():  # which stichera the page prints, with their mode/melody (issue #86)
            k.setdefault(slot, {}).update(v)
    elif service == "matins":
        ks = keys(pages["ma"])
        m = _first(ks, r"oc\.m(\d)\.d1", r"ocMA\.Kathisma\d+")
        if m:
            k["matins.kathismata"] = dict(tone=int(m.group(1)))
        m = _first(ks, r"eo\.e(\d+)")
        if m:
            k["matins.eothinon_gospel"] = dict(number=int(m.group(1)))
        a = _apol(ks)
        if a:
            k["matins.apolytikia"] = a
        m = _first(ks, r"oc\.m(\d)\.d1", r"ocMA\.Kontakion")
        if m:
            k["matins.kontakion"] = dict(kind="resurrectional", tone=int(m.group(1)))
        for t, f in ks:  # Resurrectional prokeimenon of the week: psMA.sunday.mN.prokeimenon (N = tone)
            m = re.match(r"psMA\.sunday\.m(\d)\.prokeimenon\.", f)
            if m and t.startswith("liturgical.verses"):
                k["matins.prokeimenon"] = dict(kind="resurrectional", tone=int(m.group(1)))
                break
        lauds = len({(t, f) for t, f in ks if re.match(r"oc\.m\d\.d1$", t) and re.match(r"ocMA\.Lauds\d+\.text", f)})
        if lauds:
            k["matins.praises"] = dict(res=lauds)
        if "matins.kontakion" not in k:
            k.update(_festal_matins(ks, pages["ma"]))
    else:
        ks = keys(pages["li"])
        a = _apol(ks)
        if a:
            k["liturgy.apolytikia"] = a
        km = _kmap()["kontakion"]
        for t, f in ks:
            m = re.match(r"ho\.ho\d+$", t)
            kk = re.match(r"(hoTY\.Key\d+)\.text", f)
            if m and kk and kk.group(1) in km:
                k["liturgy.kontakion"] = dict(km[kk.group(1)])
                break
            if m and kk:
                notes.append(f"DCS kontakion key {kk.group(1)} not in dcs_map.yaml")
        ep = _first(ks, r"le\.ep\.(me|mc)", r"le(me|mc)LI\.Epistle\.chapverse")
        ref = _chapverse(pages["li"], r"le\.ep\.(?:me|mc)[\w.]*")
        if ep and ref:
            k["liturgy.epistle"] = dict(owner="saint" if ep.group(1) == "me" else "sunday", ref=ref)
        gref = _chapverse(pages["li"], r"le\.go\.(?:lu|mt|mk|jn|mc)[\w.]*")
        if gref:
            k["liturgy.gospel"] = dict(ref=gref)
        for slot, ids in hymn_ids(ks + (keys(pages["li2"]) if "li2" in pages else [])).items():  # which hymns the page prints (keys name them): compared with the Rules' hymn ids
            k.setdefault(slot, {})["hymns"] = ids
        if _first(ks, r"menaion\.verses", r"psLI\.m\d\d\.d\d\d\.prokeimenon"):
            k["liturgy.prokeimenon"] = dict(owner="saint")
        elif _first(ks, r"liturgical\.verses", r"psLI\.sunday\.m\d\.prokeimenon"):
            k["liturgy.prokeimenon"] = dict(owner="sunday")
    return k, notes


def key_for(service: str, date: dt.date, cache: str, offline: bool = False):
    """-> (key, [urls used], notes). Empty key => `no key (DCS)`."""
    pages, used, notes = {}, [], []
    for code in CODES[service]:
        h = fetch(date, code, cache, offline)
        if h:
            pages[code] = h
            used.append(url(date, code))
        elif code == CODES[service][0]:
            return {}, used, [f"DCS page unavailable: {url(date, code)}"]
    if service == "liturgy" and "h91" not in pages:
        notes.append("DCS h91 (readings for the day) unavailable")
    k, n = parse(service, pages)
    return k, used, notes + n
