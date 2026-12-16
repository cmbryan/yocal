"""Vespers stichera: ids, verses, tones and model melodies (issue #86). No hymn text: synthetic placeholders only."""
import datetime as dt
import os

import pytest

from yocal_rules import compare, hymns, melody, render
from yocal_rules.rules import Resolution

HAS_DB = os.path.exists("db/yocal/YOCal_Master.db")
PARADOX, BRAVE, REJOICE, GIVEN = "Ὢ τοῦ παραδόξου θαύματος", "Ὡς γενναῖον ἐν Μάρτυσι", "Χαίροις ἀσκητικῶν", "Ἔδωκας σημείωσιν"


@pytest.mark.parametrize("label,want", [("Mode 1.", 1), ("Mode pl. 4.", 8), ("Mode pl. 1.", 5), ("Grave Mode.", 7),
                                        ("Plagal of the Second Mode", 6), ("For the Entrance in Tone Four", 4), ("Stichera", None)])
def test_mode_of(label, want):
    assert melody.mode_of(label) == want


@pytest.mark.parametrize("n,have,extra,want", [(4, 3, 0, [1, 1, 2, 3]), (6, 4, 0, [1, 1, 2, 2, 3, 4]), (6, 3, 0, [1, 1, 2, 2, 3, 3]),
                                               (6, 3, 3, [1, 2, 3, 4, 5, 6]), (4, 3, 3, [1, 1, 2, 3]), (4, None, 0, [1, 2, 3, 4]),
                                               (3, 4, 0, [1, 2, 3])])
def test_spread_repeats_from_the_first(n, have, extra, want):
    assert hymns.spread(n, have, extra) == want


def T(topic, field, text="x"):
    return {"kind": "text", "topic": topic, "field": field, "text": text}


def test_dcs_context_groups():
    rows = [{"kind": "designation", "text": "Resurrectional Stichera. Mode pl. 4."}, T("titles", "ti.sourceOctoechos"),
            {"kind": "designation", "text": "Sticheron 1."}, T("liturgical.verses", "psVE.stichologia.v10.text"), T("oc.m8.d1", "ocVE.Stichera1.text"),
            {"kind": "designation", "text": "Sticheron 2."}, T("oc.m8.d1", "ocVE.Stichera2.text"),
            {"kind": "designation", "text": "For the Feast."}, T("titles", "ti.sourceMenaion"), T("miscellanea", "misc.Mode1", "Mode 1."),
            T("he.a.m1", "heAU.OTouParadoxouThavmatos.name", "Marvel."), T("he.a.m1", "heAU.OTouParadoxouThavmatos.greekname", PARADOX + "."),
            T("liturgical.verses", "psVE.stichologia.v04.text"), T("me.m11.d21", "meVE.Stichera01.text"),
            T("liturgical.verses", "psVE.stichologia.v03.text"), T("me.m11.d21", "meVE.Stichera02.text"),
            T("titles", "ti.Glory"), T("titles", "ti.sourceMenaion"), T("miscellanea", "misc.Mode8", "Mode pl. 4."), T("me.m11.d21", "meVE.SticGlory.text"),
            T("titles", "ti.BothNow"), T("miscellanea", "misc.Mode8"), {"kind": "designation", "text": "The First Theotokion of the Mode."},
            T("oc.m8.d1", "ocVE.SticTheotokion.text")]
    got = {r["field"]: c for r, c in melody.dcs_context(rows)}
    assert got["ocVE.Stichera2.text"]["mode"] == 8 and "melody" not in got["ocVE.Stichera2.text"]
    assert got["meVE.Stichera02.text"]["mode"] == 1 and got["meVE.Stichera02.text"]["melody"] == PARADOX
    assert got["meVE.Stichera02.text"]["melody_key"] == "he.a.m1|heAU.OTouParadoxouThavmatos"
    assert got["meVE.SticGlory.text"] == {"mode": 8}  # a new group: no melody (idiomelon)
    assert got["ocVE.SticTheotokion.text"]["mode"] == 8


ANCA = """
           “LORD, I HAVE CRIED” IN TONE ONE (KAZAN)
Verse 7. Let thine ears be attentive.

                    For the Feast in Tone One (**Placeholder melody**)
Verse 6. If thou shouldest mark iniquities, O Lord, O Lord, who shall stand? For with thee there
is forgiveness.
Alpha first hymn text, * which runs on
to a second line.

Verse 5. A short verse.
Alpha first hymn text, * which runs on to a second line.

November 21                        Great Vespers 3                 Somewhere
Verse 4. Another verse.
Beta second hymn text.
                    Also for the Feast in Tone Four
Verse 3. Verse three.
Gamma third hymn text.
                 DOXASTICON FOR THE FEAST IN TONE EIGHT
Glory to the Father and to the Son and to the Holy Spirit, both now and ever, and unto ages of
ages. Amen.
Delta doxastikon text.

                          GLADSOME LIGHT (CHANT)
Choir: Gladsome
         THE APOSTICHA FOR THE FEAST IN TONE FIVE (**Another melody**)
Epsilon first apostichon.

Verse 1. The first aposticha verse.
Zeta second apostichon.
                    DOXASTICON FOR THE FEAST IN TONE SIX
Glory to the Father and to the Son and to the Holy Spirit.
Eta doxastikon.

         THE HYMN OF ST. SIMEON THE GOD-RECEIVER
"""


def test_anca_groups_headings():
    gs = melody.anca_groups(ANCA)
    got = [(g["section"], g["kind"], g["owner"], g["tone"], g["melody_en"], [(h["verse"], h["text"][:5]) for h in g["hymns"]]) for g in gs]
    assert got == [
        ("lihc", "stichera", "THE FEAST", 1, "Placeholder melody", [(6, "Alpha"), (5, "Alpha"), (4, "Beta ")]),
        ("lihc", "stichera", "THE FEAST", 4, None, [(3, "Gamma")]),
        ("lihc", "doxastikon", "THE FEAST", 8, None, [(None, "Delta")]),
        ("aposticha", "aposticha", "THE FEAST", 5, "Another melody", [(None, "Epsil"), (1, "Zeta ")]),
        ("aposticha", "doxastikon", "THE FEAST", 6, None, [(None, "Eta d")]),
    ]
    assert gs[0]["hymns"][0]["text"] == "Alpha first hymn text, * which runs on to a second line."  # psalm verse and page header dropped


@pytest.mark.parametrize("hid,key", [
    ("men/11-21/lihc1", "me.m11.d21|meVE.Stichera01.text"), ("men/11-21/doxastikonvespers", "me.m11.d21|meVE.SticGlory.text"),
    ("men/11-21/aposticha3", "me.m11.d21|meVE.Aposticha3.text"), ("men/11-21/doxastikonaposticha", "me.m11.d21|meVE.AposGlory.text"),
    ("men/12-06/doxastikonapostichanow", "me.m12.d06|meVE.AposBoth.text"), ("named/forefathers/lihc2", "me.m12.dFF|meVE.Stichera02.text"),
    ("oct/t7/sun/lihc4", "oc.m7.d1|ocVE.Stichera4.text"), ("oct/t7/sun/theotokionvespers", "oc.m7.d1|ocVE.SticTheotokion.text"),
    ("oct/t2/sun/theotokionaposticha", "oc.m2.d1|ocVE.AposTheotokion.text"), ("oct/t8/sun/aposticha2", "oc.m8.d1|ocVE.Aposticha2.text"),
])
def test_vespers_ids_dcs_roundtrip(hid, key):
    assert hymns.dcs_keys(hid)[-1] == [key]
    assert hymns.id_from_dcs(*key.split("|")) == hid


def test_verse_ids_dcs_keys():
    assert hymns.dcs_keys("lit/vespers/stichologia6") == [["liturgical.verses|psVE.stichologia.v06.text"]]
    assert hymns.dcs_keys("men/11-21/aposverse1") == [["menaion.verses|psVE.m11.d21.aposverse.v1.text"]]
    assert hymns.dcs_keys("lit/vespers/aposverse/saturday2") == [["liturgical.verses|psVE.saturday.aposverse.v2.text"]]


@pytest.fixture
def table(monkeypatch):
    t = {"melodies": {"M": {"tone": 1, "en": {"dcs": "Dcs name", "anca": ["Anca name"], "parish": "Parish name"}}},
         "hymns": {"men/01-01/lihc1": {"dcs": {"tone": 1, "melody": "M"}, "anca": [{"tone": 1, "melody_en": "Anca name", "seen": "a"}]},
                   "men/01-01/lihc2": {"dcs": {"tone": 6}, "anca": [{"tone": 6, "seen": "a"}, {"tone": 2, "seen": "b"}]},
                   "men/01-01/lihc3": {"anca": [{"tone": 8, "melody_en": "Anca name", "seen": "a"}]},
                   "men/01-01/lihc4": {"anca": [{"tone": 4, "seen": "a"}]},
                   "men/01-01/lihc5": {"anca": [{"tone": 1, "melody_en": "The original melody", "seen": "a"}]},
                   "men/01-01/lihc6": {"parish": {"tone": 5}, "dcs": {"tone": 1}}}}
    monkeypatch.setattr(melody, "table", lambda: t)
    melody.info.cache_clear()
    yield t
    melody.info.cache_clear()


def test_info_precedence_and_conflicts(table):
    i = melody.info("men/01-01/lihc1")
    assert (i["tone"], i["melody"], i["melody_en"], i["idiomelon"], i["conflicts"]) == (1, "M", "Parish name", False, [])
    i = melody.info("men/01-01/lihc2")
    assert i["tone"] == 6 and i["idiomelon"] is True and i["conflicts"] == ["tone: dcs 6 (); anca 6 (a); anca 2 (b)"]
    i = melody.info("men/01-01/lihc3")  # ANCA name of a tone-1 melody printed with tone 8: not mapped, shown as printed
    assert (i["tone"], i["melody"], i["melody_en"], i["conflicts"]) == (8, None, "Anca name", [])
    assert melody.info("men/01-01/lihc4")["idiomelon"] is None  # ANCA omitting a melody line is no evidence
    assert melody.info("men/01-01/lihc5")["automelon"] is True
    assert melody.info("men/01-01/lihc6")["tone"] == 5  # parish > DCS
    assert melody.info("oct/t3/sun/lihc1")["tone"] == 3 and melody.info("oct/t3/sun/lihc1")["idiomelon"] is True
    assert melody.phrase(1, "M", "Parish name") == "Tone 1, to M (Parish name)"
    assert melody.phrase(8, None, "Anca name") == "Tone 8, to “Anca name”"


def test_music_diffs(table):
    h = [hymns.with_music(hymns.Hymn(f"men/01-01/lihc{k}", "x", None, "sticheron", {"at": "sticheron"})) for k in (1, 1)] + \
        [hymns.with_music(hymns.Hymn("men/01-01/lihc2", "x", None, "doxastikon", {"at": "glory_now"}))]
    anca = {"music": [{"kind": "stichera", "tone": 1, "melody_en": "Anca name", "heading": "h1"},
                      {"kind": "doxastikon", "tone": 2, "melody_en": None, "heading": "h2"}]}
    assert compare.music_diffs(h, anca, "anca") == ["men/01-01/lihc2: tone ours 6 / ANCA 2 (h2)"]
    assert compare.music_diffs(h, {"music": {"men/01-01/lihc1": (1, "N")}}, "dcs") == ["men/01-01/lihc1: melody ours M / DCS N"]


def R(slot, fill):
    return Resolution(slot, "explicit", {"id": "r"}, fill)


F = {"mmdd": "11-15", "menaion_key": "11-15", "tone": 7, "principal_name": "St X", "major_feast": "", "feast_period": "",
     "saint_has_glory": True, "desig": "", "desig_g": "", "named_sunday": None}


def test_lihc_without_parts_and_proper_days():
    hs = hymns.for_slot("vespers.lihc.stichera", R("vespers.lihc.stichera", {"res": 7, "other": [3]}), {**F, "saint_has_glory": False})
    assert [h.meta["verse"] for h in hs[:10]] == list(range(10, 0, -1))
    assert [h.id for h in hs[10:]] == ["oct/t7/sun/theotokionvespers"] and hs[10].meta["at"] == "glory_now"  # no Glory: Glory, Now dogmatikon
    assert hymns.for_slot("vespers.lihc.stichera", R("vespers.lihc.stichera", {"res": 6, "other": [4], "parts": ["free text"]}), F) is None


@pytest.mark.skipif(not HAS_DB, reason="needs calendar DB")
def test_entrance_eve_2026_11_20():
    """Issue #86 table: Friday eve of the Entrance (feast Saturday 2026-11-21)."""
    from yocal_rules import assemble
    r = assemble.build("vespers", dt.date(2026, 11, 20))
    res = {s: x for s, _, x in r.slots}
    li = hymns.for_slot("vespers.lihc.stichera", res["vespers.lihc.stichera"], r.facts)
    got = [(h.id, h.meta.get("verse"), h.tone, h.meta.get("melody"), h.meta.get("idiomelon")) for h in li]
    assert got == [(f"men/11-21/lihc{k}", 7 - k, 1, PARADOX, False) for k in (1, 2, 3)] + \
                  [(f"men/11-21/lihc{k}", 7 - k, 4, BRAVE, False) for k in (4, 5, 6)] + \
                  [("men/11-21/doxastikonvespers", None, 8, None, True)]
    assert li[-1].meta["at"] == "glory_now" and li[0].meta["verse_id"] == "lit/vespers/stichologia6"
    ap = hymns.for_slot("vespers.aposticha", res["vespers.aposticha"], r.facts)
    got = [(h.id, h.meta.get("verse"), h.meta.get("verse_id"), h.tone, h.meta.get("melody")) for h in ap]
    assert got == [("men/11-21/aposticha1", 0, None, 5, REJOICE), ("men/11-21/aposticha2", 1, "men/11-21/aposverse1", 5, REJOICE),
                   ("men/11-21/aposticha3", 2, "men/11-21/aposverse2", 5, REJOICE), ("men/11-21/doxastikonaposticha", None, None, 6, None)]
    ap_ = hymns.for_slot("vespers.apolytikia", res["vespers.apolytikia"], r.facts)
    assert [(h.id, h.tone) for h in ap_] == [("men/11-21/apolytikion", 4)]
    doc = "\n".join(render.describe("vespers.lihc.stichera", res["vespers.lihc.stichera"], r.facts))
    assert f"Verses 6–4: stichera 1–3 of the feast — Tone 1, to {PARADOX} (" in doc
    assert f"Verses 3–1: stichera 4–6 of the feast — Tone 4, to {BRAVE} (" in doc
    assert "Glory, Now: Doxastikon of the feast — Tone 8 (idiomelon)" in doc
    assert f"Tone 5, to {REJOICE}" in "\n".join(render.describe("vespers.aposticha", res["vespers.aposticha"], r.facts))


@pytest.mark.skipif(not HAS_DB, reason="needs calendar DB")
def test_ordinary_saturday_2026_11_14():
    """Resurrectional stichera in the tone of the week (idiomela), then the Menaion's prosomia, Glory saint, Now dogmatikon."""
    from yocal_rules import assemble
    r = assemble.build("vespers", dt.date(2026, 11, 14))
    res = {s: x for s, _, x in r.slots}
    li = hymns.for_slot("vespers.lihc.stichera", res["vespers.lihc.stichera"], r.facts)
    got = [(h.id, h.meta.get("verse"), h.tone, h.meta.get("melody"), h.meta.get("idiomelon"), h.meta["at"]) for h in li]
    assert got == [(f"oct/t7/sun/lihc{k}", 11 - k, 7, None, True, "sticheron") for k in range(1, 7)] + \
                  [(f"men/11-15/lihc{k}", 5 - k, 4, GIVEN, False, "sticheron") for k in range(1, 5)] + \
                  [("men/11-15/doxastikonvespers", None, 2, None, True, "glory"), ("oct/t7/sun/theotokionvespers", None, 7, None, True, "now")]
