"""Matins Ode 9, exaposteilaria, synaxarion, Praises with the feast's stichera and verses (hymn ids; texts live in the sources store)."""
import datetime as dt
import os

import pytest

from yocal_rules import assemble, hymns

needs_db = pytest.mark.skipif(not os.path.exists("db/yocal/YOCal_Master.db"), reason="needs calendar DB")


def ids(date, slot, service="matins"):
    r = assemble.build(service, dt.date.fromisoformat(date))
    x = next(x for s, _, x in r.slots if s == slot)
    hs = hymns.for_slot(slot, x, r.facts)
    return x, None if hs is None else [h.id for h in hs]


@needs_db
def test_ode9_default_and_exceptions():
    assert ids("2026-11-22", "matins.megalynarion")[1] == []                                  # ordinary: the Magnificat (booklet text)
    assert ids("2026-08-23", "matins.megalynarion")[1] == ["men/08-15/megalynarion"]          # Dormition leavetaking: Magnificat, then the ode
    assert ids("2029-11-25", "matins.megalynarion")[1] == ["men/11-21/megalynarion"]          # Entrance leavetaking: only the ode
    assert ids("2027-05-09", "matins.megalynarion")[1] == ["mov/0/megalynarion"]              # Pentecostarion Sunday


@needs_db
def test_afterfeast_praises_exapostilaria_synaxarion_kontakion():
    _, p = ids("2026-11-22", "matins.praises")
    stichera = [i for i in p if "/lauds" in i and not any(x in i for x in ("verse", "theotokion", "opening"))]
    assert stichera == [f"oct/t8/sun/lauds{k}" for k in (1, 2, 3, 4)] + [f"men/11-21/lauds{k}" for k in (1, 2, 3, 4)]
    assert p[:3] == ["lit/matins/lauds/opening", "lit/matins/lauds/verse/06", "oct/t8/sun/lauds1"]                        # a verse before each sticheron
    assert p[-2:] == ["eothinon/03/doxastikon", "lit/matins/lauds/theotokion"]
    assert [i for i in p if "aposverse" in i] == ["men/11-21/aposverse1", "men/11-21/aposverse2"]
    assert ids("2026-11-22", "matins.exapostilaria")[1] == ["eothinon/03/exaposteilarion", "men/11-21/exapostilarion"]
    assert ids("2026-11-22", "matins.synaxarion")[1] == ["men/11-22/synaxarion"]
    assert ids("2026-11-22", "matins.kontakion")[1] == ["men/11-21/kontakion", "oct/t8/sun/kontakion", "oct/t8/sun/oikos"]   # the feast's first


@needs_db
def test_exapostilaria_undetermined_is_not_the_ordinary_sunday():
    assert ids("2027-05-09", "matins.exapostilaria")[1] is None                                # Pentecostarion Sunday: a gap, not the Eothinon alone
    assert ids("2026-11-15", "matins.exapostilaria")[1] == ["eothinon/02/exaposteilarion", "eothinon/02/theotokion"]      # ordinary Sunday


@needs_db
@pytest.mark.parametrize("date", [
    "2026-01-04", "2026-09-13",                  # forefeast: not the feast's own stichera
    "2026-02-15", "2026-03-01", "2026-05-03",    # Triodion / Lent / Pentecostarion: not the calendar saint's
    "2025-07-13",                                # named Sunday (Fathers)
    "2025-03-09",                                # two blocks
])
def test_praises_block_of_uncertain_owner_is_a_gap(date):
    assert ids(date, "matins.praises")[1] is None


@needs_db
def test_praises_ordinary_sunday_saint_block():
    assert "men/01-18/lauds1" in ids("2026-01-18", "matins.praises")[1]


@needs_db
def test_forefathers_sunday_matins_and_liturgy():
    d = "2026-12-13"
    assert ids(d, "matins.apolytikia")[1] == ["oct/t3/sun/apolytikion", "named/forefathers/apolytikion"]  # no Theotokion
    assert ids(d, "matins.kontakion")[1] == ["oct/t3/sun/kontakion", "oct/t3/sun/oikos", "named/forefathers/kontakion", "named/forefathers/oikos"]
    assert ids(d, "matins.exapostilaria")[1] == ["eothinon/06/exaposteilarion", "named/forefathers/exapostilarion",
                                                 "named/forefathers/exapostilarion2", "named/forefathers/exapostilarion_theotokion"]
    p = ids(d, "matins.praises")[1]
    assert p[-2:] == ["named/forefathers/laudsglory", "lit/matins/lauds/theotokion"]
    assert "named/forefathers/lauds4" in p and "named/forefathers/laudsverse2" in p
    assert ids(d, "liturgy.alleluia", "liturgy")[1] == ["named/forefathers/alleluia"]


@needs_db
def test_ordinary_sunday_apolytikion_theotokion_and_st_nicholas():
    assert ids("2026-11-29", "matins.apolytikia")[1] == ["oct/t1/sun/apolytikion", "oct/t1/sun/theotokion"]
    assert ids("2026-11-29", "matins.praises")[1][-6:-2] == ["lit/matins/lauds/resverse/1", "oct/t1/sun/lauds7", "lit/matins/lauds/resverse/2", "oct/t1/sun/lauds8"]
    assert ids("2026-12-06", "liturgy.communion", "liturgy")[1] == ["lit/communion/sunday"]                  # Typikon p.125: “Praise ye the Lord”
    assert ids("2026-12-06", "matins.kontakion")[1][0] == "men/12-06/kontakion"
