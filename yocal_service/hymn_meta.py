"""Hymn tone/melody table (issue #86): the sources store -> yocal_rules/data/hymn_meta.yaml (committed; titles only, no text).

    python -m yocal_service.hymn_meta build     # after `python -m yocal_service.texts ingest`
    python -m yocal_service.hymn_meta check     # ids whose sources disagree on tone or melody

Per hymn id: `dcs` = the mode / model melody (Greek incipit) / group the DCS page prints before the hymn's group (texts.ingest_dcs_page),
`anca` = each ANCA file's heading tone and English melody name (anca_texts.ingest_vespers `obs`; READ headings' `tone`).
Per melody (Greek incipit): its tone, DCS key and English names by source (ANCA names are attached through ids DCS also names).
Parish observations are hand-entered in yocal_rules/data/hymn_meta_parish.yaml. Resolution and precedence: yocal_rules.melody.
"""
from __future__ import annotations

import os
import sys

import yaml

from yocal_rules import hymns, melody
from yocal_rules.rules import DATA

from . import texts

OUT = os.path.join(DATA, "hymn_meta.yaml")
HEADER = """# Tone and model melody per hymn id, as each source prints them (issue #86). GENERATED: python -m yocal_service.hymn_meta build
# (from the private sources store; titles only, no hymn text). Parish observations: hymn_meta_parish.yaml (hand-entered).
# Resolution (parish > DCS > ANCA) and conflicts: yocal_rules/melody.py. Tones 1-8 (pl.1 = 5, pl.2 = 6, grave = 7, pl.4 = 8).
"""


def build(tx: texts.Texts) -> dict:
    hy, mel = {}, {}
    for key, r in sorted(tx.rows["dcs"].items()):
        if not (r.get("mode") or r.get("melody")):
            continue
        topic, field = key.split("|", 1)
        hid = hymns.id_from_dcs(topic, field)
        if not hid:
            continue
        e = {k: v for k, v in (("tone", r.get("mode")), ("melody", r.get("melody")), ("group", r.get("group")), ("seen", r["seen"])) if v}
        old = hy.get(hid, {}).get("dcs")
        if old and old["seen"] > e["seen"]:
            continue
        hy.setdefault(hid, {})["dcs"] = e
        if r.get("melody"):
            m = mel.setdefault(r["melody"], {"tone": r.get("mode"), "en": {}})
            if r.get("melody_en"):
                m["en"]["dcs"] = r["melody_en"]
    for hid, r in sorted(tx.rows["anca"].items()):
        # READ (Liturgy) headings: tone only, a melody not reliably printed -> `src: READ` (no idiomelon claim)
        obs = r.get("obs") or ([{"seen": r["seen"], "tone": r["tone"], "src": "READ"}] if r.get("tone") else [])
        if not obs:
            continue
        hy.setdefault(hid, {})["anca"] = obs
        g = (hy[hid].get("dcs") or {}).get("melody")
        for o in obs:
            if g and o.get("melody_en"):
                names = mel[g]["en"].setdefault("anca", [])
                if o["melody_en"] not in names:
                    names.append(o["melody_en"])
    return {"melodies": dict(sorted(mel.items())), "hymns": dict(sorted(hy.items()))}


def write(data: dict, path: str = OUT):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(HEADER)
        yaml.safe_dump(data, fh, allow_unicode=True, sort_keys=False, width=200, default_flow_style=None)
    melody.table.cache_clear()
    melody.info.cache_clear()


def check() -> dict:
    """Ids (in the table) whose sources disagree: {id: [conflict, ...]}."""
    return {hid: i["conflicts"] for hid in sorted(melody.table()["hymns"]) if (i := melody.info(hid))["conflicts"]}


def report(conf: dict) -> str:
    L = [f"## Tone / melody conflicts between sources ({len(conf)})", ""]
    L += [f"- `{hid}`: {'; '.join(c)}" for hid, c in conf.items()]
    return "\n".join(L) + "\n"


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if a[:1] == ["build"]:
        d = build(texts.load())
        write(d)
        print(f"{OUT}: {len(d['hymns'])} hymn ids, {len(d['melodies'])} melodies")
    elif a[:1] == ["check"]:
        print(report(check()))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
