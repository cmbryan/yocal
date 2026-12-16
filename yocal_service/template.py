"""Extract a service's fixed text (Divine Liturgy, Matins, Vespers) from a parish choir PDF into a section/block template.

The PDF mixes text with embedded notation; notation noise is filtered out. Output goes to a local,
git-ignored JSON (the PDF text is copyrighted and must not be committed).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import yaml

HERE = os.path.dirname(__file__)
LOCAL = os.path.join(HERE, "local")
# service -> (section map, extracted template, begin/end markers are in the map as `begin:` / `end:`)
CONFIGS = {s: os.path.join(HERE, "data", f"{s}_sections.yaml") for s in ("liturgy", "matins", "vespers")}
TEMPLATES = {s: os.path.join(LOCAL, f"{s}_template.json") for s in CONFIGS}
CONFIG, TEMPLATE = CONFIGS["liturgy"], TEMPLATES["liturgy"]


def available(service: str) -> bool:
    """A booklet template exists for `service` and has been extracted on this machine."""
    return service in TEMPLATES and os.path.exists(TEMPLATES[service])


ROLE = re.compile(r"^(Priest|Deacon|Choir|Reader|People|All|Chanter|Cantor|Bishop|Verse|Refrain|Right Choir|Left Choir)(?:/\w+)?:\s*(.*)$")
LITURGY_START = re.compile(r"THE DIVINE LITURGY OF ST JOHN CHRYSOSTOM")
SCORE_TITLE = re.compile(r"(Mode \d|Translation and score|Score by|Text by|, translator\b|Mode pl|Plagal|Di=|Pa=|Vu=|Ga=|Ke=|Zo=|Soft Chromatic|Diatonic|Chromatic|Enharmonic|©|Copyright|Permission|Translation by|Translation ©|Melody|Text GOA|Used by permission|Musical text|Transcribed|transcribed|Byzantine chant|Arranged by|Fourth Mode|Tone \d+/|Intonation|Adagio|Andante|Largo|Version \d|BACK TO|START HERE|START WITH|RESUME HERE|Right Choir sings|Left Choir|Antiochian Village|Archdiocese of North America|Hieromonk|Greek Orthodox Archdiocese)")
MUSIC_GLYPH = re.compile(r"[œ˙ŒΛχµϕψ¶º•ˆ˜]|[#!\"$%&]{2,}|(\b[kjnfdeCDGEF]\b ?){3,}")
SYLLABLES = re.compile(r"\S+ - \S+ - |\w+ - \w+\s{2,}|\w+-\w+ - ")
# Booklets that abbreviate speakers ('P:', 'D:'; config `roles:`) indent wrapped lines by only 3-4 columns and centre their headings
ABBR_ROLE = re.compile(r"^([A-Z]):\s*(.*)$")
STAGE = re.compile(r"^\(([A-Z][\w ]*)\):$")  # '(Loudly):' on its own line: the previous speaker continues
TERMINAL = re.compile(r"[.!?:;]['’\"”)\]]*$")
CUE = re.compile(r"(?<=\S)\s+(?:[A-Z]{2,}[!,.]?\s*(?:-\s*)?){2,}$")  # trailing choir cue in capitals ('x3   SETTING NEXT PAGE')
HEADING_INDENT = 20


def pdf_text(pdf: str) -> str:
    return subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout


def is_noise(line: str) -> bool:
    t = line.strip()
    if not t:
        return False  # blank lines are structure, kept
    if MUSIC_GLYPH.search(t) or SCORE_TITLE.search(t) or SYLLABLES.search(t):
        return True
    letters = sum(c.isalpha() for c in t)
    if letters < 0.6 * len(t.replace(" ", "")):
        return True
    if re.fullmatch(r"[A-G]( {2,}[A-G])*", t) or re.fullmatch(r"[A-Za-z]{1,2}", t):
        return True
    return False


def _indent(s: str) -> int:
    return len(s) - len(s.lstrip())


def anchor_lines(lines: list, sections: list) -> list:
    """-> [(section_cfg, line_index)] in order; each anchor searched after the previous one."""
    out, pos = [], 0
    for cfg in sections:
        rx = re.compile(cfg["start"])
        for i in range(pos, len(lines)):
            if rx.search(lines[i].strip()) and (cfg.get("raw_anchor") or not is_noise(lines[i])):  # raw_anchor: a heading that carries a mode/score tag
                out.append((cfg, i))
                pos = i + 1
                break
        else:
            print(f"warning: anchor for {cfg['id']} not found ({cfg['start']})", file=sys.stderr)
    return out


def _role(t: str, roles: dict | None):
    """-> (role, text) when the line opens a speaker's line ('Priest: ...', or 'P: ...' with `roles`), else None."""
    m = ROLE.match(t)
    if m:
        return m.group(1), m.group(2)
    m = ABBR_ROLE.match(t) if roles else None
    return (roles[m.group(1)], m.group(2)) if m and m.group(1) in roles else None


def blocks_from(lines: list, roles: dict | None = None) -> list:
    """Cleaned lines -> blocks: line (role,text) | rubric | note.
    `roles` (config, abbreviation -> role): the booklet writes 'P: ...'; a wrapped speaker line is indented >= 4 columns, or less when
    the line before stops mid-sentence; centred lines (headings, score titles) are dropped; trailing capitals cues are removed."""
    blocks, cur, prev_kept, last = [], None, False, ""
    cont = 4 if roles else 6

    def flush():
        nonlocal cur
        if cur:
            cur["text"] = re.sub(r"\bmer cy\b", "mercy", re.sub(r"\s+(?:ENTRANCE CHANT.*|[A-Z]{3,}(?: [A-Z]{3,})+|Ode ix\.|After the Gospel Reading\.|The Prayer For The Departed\d?|The troparia for the Departed.*)$", "", re.sub(r"\s+", " ", cur["text"].replace("ﬁ", "fi")))).strip()
            if cur["text"] or cur.get("role"):
                blocks.append(cur)
        cur = None

    for raw in lines:
        cue = re.fullmatch(r"@@CUE@@(.+)", raw.strip())
        if cue:  # a choir cue printed over the music ("Let us say with our whole soul..."), kept as a role-less line
            flush()
            blocks.append({"t": "line", "role": "", "text": cue.group(1)})
            prev_kept = False
            continue
        mk = re.fullmatch(r"@@SLOT:([\w.]+)@@", raw.strip())
        if mk:
            flush()
            blocks.append({"t": "slot", "slot": mk.group(1)})
            prev_kept = False
            continue
        if is_noise(raw):
            prev_kept = False
            continue
        t = raw.strip()
        if not t:
            prev_kept = False
            flush()
            continue
        ind = _indent(raw)
        if roles:
            t = CUE.sub("", t)
            if ind >= HEADING_INDENT:
                flush()
                prev_kept = False
                continue
            st = STAGE.match(t)
            if st and cur and cur["t"] == "line" and prev_kept:
                role = cur["role"]
                flush()
                cur, last = {"t": "line", "role": role, "text": f"({st.group(1)})"}, ""
                continue
        m = _role(t, roles)
        wrapped = prev_kept and cur and cur["t"] == "line" and (
            ind >= cont if not roles else ind > 0 and (ind >= cont or not TERMINAL.search(last) or not t[0].isupper()))
        last = t
        if m:
            flush()
            cur = {"t": "line", "role": m[0], "text": m[1]}
            prev_kept = True
        elif wrapped:
            cur["text"] += " " + t
        elif ind < 6 or not prev_kept:
            if cur and cur["t"] == "rubric" and prev_kept and ind < 6:
                cur["text"] += " " + t
            else:
                flush()
                cur = {"t": "rubric" if ind < 6 else "note", "text": t}
                prev_kept = True
        else:
            if cur:
                cur["text"] += " " + t
    flush()
    return blocks


def _keep(b: dict) -> bool:
    """Drop score/lyric fragments that survived the line filter; keep real rubrics."""
    if b["t"] in ("line", "slot"):
        return True
    t = b["text"]
    words = t.split()
    if t.startswith("[") and len(words) >= 6:  # bracketed seasonal rubric (may contain " - " dashes)
        return True
    if b["t"] == "note" or len(words) < 4 or "Translation" in t or len(re.findall(r"[/;\"]", t)) > 1 or t.endswith("-"):  # '-': score lyric cut mid-word
        return False
    if re.search(r"\w - \w|\w -\w|\w- \w| [A-Za-z] [A-Za-z] |[ΔΓκ]", t) or sum(len(w) == 1 and w.isalpha() and w not in "aIA" for w in words) > 1:
        return False
    return t[0].isupper() or t[0] in "[("


def clean_blocks(blocks: list) -> list:
    """Drop score fragments; an unlabelled prose paragraph (>= 8 words, sentence end) is kept as a role-less line."""
    out = []
    for b in blocks:
        if b["t"] == "note" and len(b["text"].split()) >= 8 and re.search(r"[.!?:;]$", b["text"]) and not re.search(r"\w - \w|[ΔΓκ]|[/;\"]", b["text"]):
            out.append({"t": "line", "role": "", "text": b["text"]})
        elif _keep(b):
            out.append(b)
    return out


def mark_cues(raw: list, cues: list | None) -> list:
    """Section `cues:` (regexes on the stripped line): matching lines are cue text, kept despite the music-noise filter.
    Several cues on one line (separated by wide gaps) are joined; a split "A men." becomes "Amen."."""
    if not cues:
        return raw
    rxs = [re.compile(c) for c in cues]
    out = []
    for ln in raw:
        t = re.sub(r"[\x00-\x08\x0b-\x1f]", " ", ln).strip()  # stray control glyphs from the notation font
        if t and not ln.startswith("@@") and any(rx.search(t) for rx in rxs):
            t = re.sub(r"^\d+\s+", "", t)
            t = re.sub(r"\bmer\s+cy\b", "mercy", re.sub(r"\bA\s+men\b", "Amen", re.sub(r"\s{3,}", " ", t)))
            out.append("@@CUE@@" + t)
        else:
            out.append(ln)
    return out


def apply_spans(raw: list, spans: list, kept: dict | None = None) -> list:
    """Replace line ranges by @@SLOT:name@@ markers (spans are config-defined); `keep: true` spans store their text in `kept`."""
    for sp in spans or []:
        a_rx = re.compile(sp.get("after") or sp["start"])
        u_rx = re.compile(sp["until"])
        for i, ln in enumerate(raw):
            if a_rx.search(ln.strip()):
                begin = i + 1 if "after" in sp else i
                for j in range(begin, len(raw)):
                    if u_rx.search(raw[j].strip()) and j > i:
                        if kept is not None and sp.get("keep"):
                            kept[sp["slot"]] = re.sub(r"\s+", " ", " ".join(x.strip() for x in raw[begin:j])).strip()
                        raw = raw[:begin] + [f"@@SLOT:{sp['slot']}@@"] + raw[j:]
                        break
                else:
                    raw = raw[:begin] + [f"@@SLOT:{sp['slot']}@@"]
                break
    return raw


def _bracket_blocks(blocks: list, conds: list | None = None) -> list:
    """Bracketed rubrics '[ ... ]' (one or several blocks) -> a 'seasonal' block.
    `conds` (config `seasonal:`) supplies each one's `when` condition / `label` / `strip`; unmatched ones get none (shown collapsed)."""
    out, buf = [], None

    def emit(bs):
        first = bs[0].get("text", "")
        c = next((c for c in conds or [] if re.search(c["match"], first)), {})
        out.append({"t": "seasonal", "blocks": bs, "when": c.get("when"), "label": c.get("label", ""), "strip": c.get("strip", "")})

    for b in blocks:
        txt = b.get("text", "")
        if buf is None and txt.startswith("[") and b["t"] != "slot":
            if txt.count("[") > txt.count("]"):
                buf = [b]
            elif any(re.search(c["match"], txt) for c in conds or []):
                emit([b])
            else:
                out.append(b)  # ordinary bracketed phrase, not a seasonal block
            continue
        if buf is not None:
            buf.append(b)
            if txt.rstrip().endswith("]") and txt.count("]") >= txt.count("["):
                emit(buf)
                buf = None
            continue
        out.append(b)
    if buf:
        out += buf
    return out


def tag_blocks(blocks: list, rules: list | None) -> list:
    """Section config `block_when:` [{match, when | when_slot | when_fill}]: tags the first-matching plain block (by its text) with the
    condition under which compose shows it (see compose.block_shown); untagged blocks are always shown."""
    for b in blocks:
        r = next((r for r in rules or [] if b["t"] != "slot" and re.search(r["match"], b.get("text", ""))), None)
        if r:
            b.update({k: r[k] for k in ("when", "when_slot", "when_fill", "label") if k in r})
    return blocks


_CFG = None


def config() -> dict:
    global _CFG
    if _CFG is None:
        _CFG = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    return _CFG


_MCFG = None


def festal_cfgs(service: str) -> list:
    """`festal_hymns:` placements of a service's section map (the Liturgy's in liturgy_sections.yaml, Matins' in matins_sections.yaml)."""
    global _MCFG
    if service == "matins":
        if _MCFG is None:
            _MCFG = yaml.safe_load(open(CONFIGS["matins"], encoding="utf-8"))
        return _MCFG.get("festal_hymns", [])
    return config().get("festal_hymns", [])


def build(pdf: str, config: str = CONFIG, service: str = "liturgy") -> dict:
    cfg = yaml.safe_load(open(config, encoding="utf-8"))
    lines = pdf_text(pdf).split("\n")
    begin = re.compile(cfg["begin"]) if cfg.get("begin") else LITURGY_START
    start = next(i for i, ln in enumerate(lines) if begin.search(ln))
    lines = lines[start:]
    if cfg.get("end"):  # the Matins booklet runs on into the Liturgy: stop at its first heading
        end_rx = re.compile(cfg["end"])
        lines = lines[:next((i for i, ln in enumerate(lines) if i and end_rx.search(ln)), len(lines))]
    anchors = anchor_lines(lines, cfg["sections"])
    sections = []
    for k, (sc, i) in enumerate(anchors):
        end = anchors[k + 1][1] if k + 1 < len(anchors) else len(lines)
        raw = lines[i + 1:end] if not sc.get("keep_first") else lines[i:end]
        if sc["start"].startswith(("^Deacon:", "^Priest:", "^Choir:")):
            raw = lines[i:end]  # the anchor line is itself text
        if sc.get("replace"):
            blocks = [{"t": "slot", "slot": r} for r in ([sc["replace"]] if isinstance(sc["replace"], str) else sc["replace"])]
            if sc.get("lead_rubric"):  # our own wording (the booklet's rubric is not in every week's booklet)
                blocks.insert(0, {"t": "rubric", "text": sc["lead_rubric"]})
        else:
            kept = {}
            if sc.get("skip"):  # score lyrics that repeat text printed elsewhere
                raw = [ln for ln in raw if not any(re.search(rx, ln.strip()) for rx in sc["skip"])]
            raw = apply_spans(mark_cues(raw, sc.get("cues")), sc.get("spans"), kept)
            blocks = _bracket_blocks(clean_blocks(blocks_from(raw, cfg.get("roles"))), cfg.get("seasonal"))
            tag_blocks(blocks, sc.get("block_when"))
            for b in blocks:
                if b["t"] == "slot" and b["slot"] in kept:
                    b["template"] = re.sub(r"^(?:Priest|P):\s*", "", kept[b["slot"]])
        sections.append({"id": sc["id"], "title": sc["title"], "optional": bool(sc.get("optional")), "exclude": bool(sc.get("exclude")), "blocks": blocks,
                         "music": sc.get("music", []), "dcs_text": sc.get("dcs_text"), **({k: sc[k] for k in ("when_slot", "when_fill") if sc.get(k)})})
    return {"source": os.path.basename(pdf), "service": service, "sections": sections}


def load(service: str = "liturgy") -> dict:
    path = TEMPLATES[service]
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} missing: run `python -m yocal_service.build_template <PDF> --service {service}`")
    return json.load(open(path, encoding="utf-8"))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(f"usage: python -m yocal_service.build_template PDF [--service {'|'.join(CONFIGS)}] [--out FILE]", file=sys.stderr)
        return 1
    service = argv[argv.index("--service") + 1] if "--service" in argv else "liturgy"
    out = argv[argv.index("--out") + 1] if "--out" in argv else TEMPLATES[service]
    t = build(argv[0], CONFIGS[service], service)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(t, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = sum(len(s["blocks"]) for s in t["sections"])
    print(f"{out}: {len(t['sections'])} sections, {n} blocks")
    return 0
