"""Typika: template from the parish web page (synthetic fixture, no copyrighted text) + the Liturgy's Rules resolution."""
import datetime as dt
import json
import os

import pytest

from yocal_service import compose, template

FIXTURE = os.path.join(os.path.dirname(__file__), "data", "typika_fixture.html")
DB = "db/yocal/YOCal_Master.db"
needs_db = pytest.mark.skipif(not os.path.exists(DB), reason="needs calendar DB")


@pytest.fixture(autouse=True)
def _isolated_sources(tmp_path, monkeypatch):
    """Never read or write the real sources store: texts come from an empty tmp store (every hymn a gap)."""
    monkeypatch.setenv("YOCAL_SOURCES", str(tmp_path / "sources"))


@pytest.fixture
def tpl(tmp_path, monkeypatch):
    """The fixture page built into a tmp template, used by compose instead of local/typika_template.json."""
    t = template.build(FIXTURE, template.CONFIGS["typika"], "typika")
    path = tmp_path / "typika_template.json"
    path.write_text(json.dumps(t), encoding="utf-8")
    monkeypatch.setitem(template.TEMPLATES, "typika", str(path))
    return t


def _texts(t):
    for s in t["sections"]:
        for b in s["blocks"]:
            yield b.get("text", "")


def test_builder_finds_sections_and_drops_week_variables(tpl):
    ids = [s["id"] for s in tpl["sections"]]
    assert ids == ["opening", "typical_psalms", "beatitudes", "prokeimenon", "epistle", "alleluia", "gospel", "heavenly_choir", "creed",
                   "penitential", "lords_prayer", "kontakion", "hours", "psalm_33", "apolytikia", "theotokion", "dismissal"]
    assert not [x for x in _texts(tpl) if "WEEKVAR" in x]  # that week's variables (and h3/h4, sidebar, comments) are gone
    sec = {s["id"]: s for s in tpl["sections"]}
    slots = lambda i: [b["slot"] for b in sec[i]["blocks"] if b["t"] == "slot"]
    assert slots("epistle") == ["epistle_intro", "epistle"] and slots("gospel") == ["gospel_intro", "gospel"]
    assert sec["prokeimenon"]["form"] == sec["alleluia"]["form"] == "church" and slots("prokeimenon") == ["prokeimenon"]
    assert [b["t"] for b in sec["kontakion"]["blocks"]] == ["slot", "line"] and sec["kontakion"]["blocks"][1]["text"] == "Lord, have mercy. (x40)"
    ap = sec["apolytikia"]["blocks"]  # the Rules' apolytikia, then the parish patron's (fixed; the page's duplicate dropped)
    assert [b["t"] for b in ap] == ["slot", "heading", "line"] and ap[2]["text"] == "Patron placeholder text."
    rub = [b for b in sec["beatitudes"]["blocks"] if b["t"] == "rubric"]
    assert rub[0]["form"] == "home" and rub[0]["text"].startswith("The Epistle and Gospel are said")
    # bold = People (everyone), normal type = Reader; red marks stay with their text; verses of one paragraph stay one block
    op = sec["opening"]["blocks"]
    assert [b["t"] for b in op[:2]] == ["rubric", "rubric"]
    assert [(b.get("role"), b["text"]) for b in op[2:5]] == [("Reader", "+ Opening prayer one. (x3)"), ("Reader", "+ Doxology line."), ("People", "Amen.")]
    assert sec["typical_psalms"]["blocks"][:2] == [{"t": "heading", "text": "Psalm 102"}, {"t": "line", "role": "People", "text": "First psalm verse one.\nFirst psalm verse two."}]
    assert [(b["role"], b["text"]) for b in sec["theotokion"]["blocks"]] == [("People", "Theotokion placeholder.\n+ Second theotokion line.")]
    assert [b["role"] for b in sec["heavenly_choir"]["blocks"]] == ["Reader", "People"]


def test_prokeimenon_said_as_the_parish_sheet():
    from yocal_rules import hymns
    h = hymns.Hymn("lit/sun/t1/prokeimenon", "Prokeimenon (Tone 1)", 1, "prokeimenon")
    t = {"parts": ["Refrain first half, refrain second half.", "Verse."], "source": "parish", "credit": "x", "pending": False}
    ps = compose.typika_prokeimenon_paras(h, t)
    assert [(p["role"], p["text"]) for p in ps] == [
        ("Reader", "The Prokeimenon in Tone 1."), ("Reader", t["parts"][0]), ("People", t["parts"][0]), ("Reader", "Verse."),
        ("People", t["parts"][0]), ("Reader", "Refrain first half …"), ("People", "… refrain second half.")]
    assert compose.typika_prokeimenon_paras(hymns.Hymn("x", "P", None, "prokeimenon"), t)[0]["text"] == "The Prokeimenon."  # no tone guessed
    assert compose._halves("O Lord, save your people, and bless your inheritance.") == ("O Lord, save your people", "and bless your inheritance.")


def _compose(date, form=None):
    return compose.compose(dt.date.fromisoformat(date), "typika", offline=True, fetch_music=False, form=form)


def _variables(d):
    return {b["slot"]: b["paragraphs"] for s in d["sections"] for b in s["blocks"] if b["t"] == "variable"}


@needs_db
def test_typika_forms(tpl):
    church, home = _compose("2026-11-29"), _compose("2026-11-29", "home")
    assert church["form"] == "church" and home["form"] == "home" and church["forms"] == ["church", "home"] and church["rules_service"] == "liturgy"
    cv, hv = _variables(church), _variables(home)
    assert {"prokeimenon", "alleluia"} <= set(cv) and not {"prokeimenon", "alleluia"} & set(hv)
    assert [h["id"] for h in church["hymns"]["liturgy.prokeimenon"]] == ["lit/sun/t1/prokeimenon"]
    glory = lambda v: [p for k in ("gospel_intro", "gospel") for p in v[k] if p["text"] == compose.GLORY_TO_YOU]
    assert len(glory(cv)) == 2 and not glory(hv)
    rubric = lambda d: [b for s in d["sections"] for b in s["blocks"] if b["t"] == "rubric" and "said, not chanted" in b["text"]]
    assert not rubric(church) and len(rubric(home)) == 1
    assert cv["epistle_intro"][0]["text"].endswith("Ephesians. [5:8–19]") and "[18:18–27]" in cv["gospel_intro"][0]["text"]
    assert [h["id"] for h in church["hymns"]["liturgy.kontakion"]] == ["men/12-20/kontakion"]
    assert cv["kontakion"][0]["hymn"] == "men/12-20/kontakion" and cv["apolytikia"][0]["hymn"] == "oct/t1/sun/apolytikion"  # gaps: tmp store is empty
    roles = {p["role"] for d in (church, home) for v in _variables(d).values() for p in v} | {b.get("role") for d in (church, home) for s in d["sections"] for b in s["blocks"]}
    assert not roles & {"Deacon", "Priest", "Choir"}  # no clergy in the Typika
    with pytest.raises(ValueError):
        _compose("2026-11-29", "cathedral")


@needs_db
def test_typika_never_festal_antiphons_and_theotokion_follows_megalynarion(tpl):
    from yocal_rules import assemble, hymns
    lit = {s: hymns.for_slot(s, x, r.facts) for r in [assemble.build("liturgy", dt.date(2026, 11, 22))] for s, _, x in r.slots}
    assert lit["liturgy.antiphons"]  # the Liturgy has festal antiphons that day ...
    d = _compose("2026-11-22")
    assert "liturgy.antiphons" not in d["hymns"] and "liturgy.antiphons" not in d["engine"]  # ... the Typika keeps the Typical Psalms
    sec = {s["id"]: s for s in d["sections"]}
    assert sec["typical_psalms"]["blocks"][0] == {"t": "heading", "text": "Psalm 102"} and "beatitudes" in sec
    assert [b["t"] for b in sec["theotokion"]["blocks"]] == ["line"]  # ordinary Sunday: the page's Theotokion
    p = _compose("2026-05-03")  # Paralytic: the Rule gives the feast's megalynarion
    th = {s["id"]: s for s in p["sections"]}["theotokion"]["blocks"]
    assert [b["t"] for b in th] == ["variable"] and th[0]["slot"] == "theotokion_festal" and th[0]["paragraphs"][0]["hymn"] == "mov/0/megalynarion"
    assert all(not s.endswith("_festal") or s == "theotokion_festal" for s in _variables(p))
    b = _compose("2026-03-15")  # Lent 3: the Rule gives St Basil's megalynarion (his Liturgy) -> the Typika keeps the page's Theotokion
    assert [h["id"] for h in b["hymns"]["liturgy.megalynarion"]] == ["lit/megalynarion/basil"]
    assert [x["t"] for x in {s["id"]: s for s in b["sections"]}["theotokion"]["blocks"]] == ["line"]


@needs_db
def test_api_typika(tmp_path, monkeypatch, tpl):
    monkeypatch.setenv("YOCAL_MUSIC_DB", str(tmp_path / "m.db"))
    from yocal_service.app import create_app
    c = create_app().test_client()
    sv = {s["id"]: s for s in c.get("/api/services").get_json()}
    assert sv["typika"]["title"] == "Typika" and sv["typika"]["forms"] == ["church", "home"] and sv["liturgy"]["forms"] == []
    assert c.get("/api/service?date=2026-11-29&service=typika&offline=1").get_json()["form"] == "church"
    d = c.get("/api/service?date=2026-11-29&service=typika&offline=1&form=home").get_json()
    assert d["form"] == "home" and all(s["music"] == [] for s in d["sections"])
    assert c.get("/api/service?date=2026-11-29&service=typika&form=x").status_code == 400
    assert c.get("/api/service?date=2026-11-30&service=typika").status_code == 422
    for q in ("date=2026-11-23&dir=next", "date=2026-11-23&dir=prev"):
        assert c.get(f"/api/adjacent?service=typika&{q}").get_json()["date"] == c.get(f"/api/adjacent?service=liturgy&{q}").get_json()["date"]


def test_ui_has_typika_form_toggle():
    from yocal_service.app import create_app
    html = create_app().test_client().get("/").get_data(as_text=True)
    assert 'id="formw" hidden' in html and 'id="form"' in html and "&form=${state.form}" in html
