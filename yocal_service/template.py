"""Extract a service's fixed text (Divine Liturgy, Matins, Vespers, Typika) into a section/block template: the parish choir PDF
or the parish Typika web page (`format: html` in the section map).

The PDF mixes text with embedded notation; notation noise is filtered out. Output goes to a local,
git-ignored JSON (the source text is copyrighted and must not be committed).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from html.parser import HTMLParser

import yaml

HERE = os.path.dirname(__file__)
LOCAL = os.path.join(HERE, "local")
# service -> (section map, extracted template, begin/end markers are in the map as `begin:` / `end:`)
CONFIGS = {s: os.path.join(HERE, "data", f"{s}_sections.yaml") for s in ("liturgy", "matins", "vespers", "typika")}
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


_CFG = {}


def config(service: str = "liturgy") -> dict:
    if service not in _CFG:
        _CFG[service] = yaml.safe_load(open(CONFIGS[service], encoding="utf-8"))
    return _CFG[service]


def festal_cfgs(service: str = "liturgy") -> list:
    """Where the festal hymns the Rules appoint replace template blocks (`festal_hymns:` of the service's section map)."""
    return config(service).get("festal_hymns", []) if service in CONFIGS else []


def build(pdf: str, config: str = CONFIG, service: str = "liturgy") -> dict:
    cfg = yaml.safe_load(open(config, encoding="utf-8"))
    if cfg.get("format") == "html":
        return build_html(pdf, cfg, service)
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


# ------------------------------------------------------------------ web page (the parish Typika)
RED = re.compile(r"#993300", re.I)  # the page's rubric colour
_SKIP = ("h1", "h2", "h3", "h4", "h5", "h6", "script", "style")


class _Runs(HTMLParser):
    """Linear walk of the page's `.entry-content`: paragraphs -> lines (split at <br>) -> runs (text, bold, red).
    A walk, not a tree: the page's tags are often unbalanced (unclosed <p>, text outside any <p>)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paras, self.para = [], None
        self.on = self.depth = self.skip = self.bold = 0
        self.red = []

    def _close(self):
        if self.para:
            self.paras.append(self.para)
        self.para = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div":
            if self.on:
                self.depth += 1
            elif "entry-content" in (a.get("class") or "").split():
                self.on = self.depth = 1
            return
        if not self.on:
            return
        if tag in _SKIP:
            self._close()
            self.skip += 1
        elif tag == "p":
            self._close()
            self.bold, self.red = 0, []  # formatting never runs across paragraphs
        elif tag == "br":
            if self.para is not None:
                self.para.append([])
        elif tag in ("strong", "b"):
            self.bold += 1
        elif tag == "span":
            self.red.append(bool(RED.search(a.get("style") or "")))

    def handle_endtag(self, tag):
        if tag == "div" and self.on:
            self.depth -= 1
            if not self.depth:
                self._close()
                self.on = 0
            return
        if not self.on:
            return
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "p":
            self._close()
        elif tag in ("strong", "b"):
            self.bold = max(0, self.bold - 1)
        elif tag == "span" and self.red:
            self.red.pop()

    def handle_data(self, data):
        if not self.on or self.skip or (self.para is None and not data.strip()):
            return
        if self.para is None:
            self.para = [[]]
        self.para[-1].append((data, self.bold > 0, any(self.red)))


def _ws(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def _line_segments(runs: list) -> list:
    """One line's runs -> [(role, text)]: bold = People (everyone), normal type = Reader. Red marks ('+', '(x3)') and
    punctuation-only runs go with the text before them (at the start of a line: with the text after them)."""
    segs, pre = [], ""
    for text, bold, red in runs:
        if red or not re.search(r"[A-Za-z]", text):
            if segs:
                segs[-1][1] += text
            else:
                pre += text
            continue
        role = "People" if bold else "Reader"
        if segs and segs[-1][0] == role:
            segs[-1][1] += text
        else:
            segs.append([role, pre + text])
            pre = ""
    return [(r, _ws(t)) for r, t in segs if _ws(t)]


def html_items(html: str) -> list:
    """Page -> flat items {kind: heading|rubric|line, role, text, para}. A line wholly in the rubric colour is a heading when it
    opens a paragraph that has more lines, else a rubric."""
    p = _Runs()
    p.feed(html)
    p.close()
    p._close()
    items = []
    for n, para in enumerate(p.paras):
        lines = [ln for ln in para if _ws("".join(t for t, _, _ in ln))]
        for i, ln in enumerate(lines):
            if all(red for t, _, red in ln if t.strip()):
                items.append({"kind": "heading" if i == 0 and len(lines) > 1 else "rubric", "text": _ws("".join(t for t, _, _ in ln)), "para": n})
                continue
            for role, t in _line_segments(ln):
                prev = items[-1] if items else None
                if prev and prev["kind"] == "line" and prev["para"] == n and prev["role"] == role:
                    prev["text"] += "\n" + t  # the verses of one paragraph stay one block, a verse per line
                else:
                    items.append({"kind": "line", "role": role, "text": t, "para": n})
    return items


def _span_items(items: list, spans: list) -> list:
    """Replace item ranges by slot markers. Span: {after|start: regex (default: the section's first item), until: regex (default: end), slot}."""
    for sp in spans or []:
        rx = sp.get("after") or sp.get("start")
        begin = 0
        if rx:
            i = next((k for k, it in enumerate(items) if it["kind"] != "slot" and re.search(rx, it["text"])), None)
            if i is None:
                print(f"warning: span {sp['slot']}: {rx} not found", file=sys.stderr)
                continue
            begin = i + 1 if "after" in sp else i
        u = re.compile(sp["until"]) if sp.get("until") else None
        end = next((j for j in range(begin, len(items)) if u and items[j]["kind"] != "slot" and u.search(items[j]["text"])), len(items))
        items = items[:begin] + [{"kind": "slot", "slot": sp["slot"]}] + items[end:]
    return items


def read_source(src: str) -> str:
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": "yocal-chant-stand"})
        return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    return open(src, encoding="utf-8").read()


def build_html(src: str, cfg: dict, service: str) -> dict:
    """Web page -> template. Section anchors and variable spans come from the section map; every variable span (that week's
    readings, kontakion, apolytikia) becomes a slot, so any week's page gives the same template."""
    items = html_items(read_source(src))
    anchors, pos = [], 0
    for sc in cfg["sections"]:
        if not sc.get("start"):
            anchors.append((sc, None))  # no page text: a section made of slots only
            continue
        rx = re.compile(sc["start"])
        i = next((k for k in range(pos, len(items)) if rx.search(items[k]["text"])), None)
        if i is None:
            print(f"warning: anchor for {sc['id']} not found ({sc['start']})", file=sys.stderr)
            continue
        anchors.append((sc, i))
        pos = i + 1
    sections = []
    for k, (sc, i) in enumerate(anchors):
        body = []
        if i is not None:
            end = next((j for _, j in anchors[k + 1:] if j is not None), len(items))
            body = items[i if sc.get("keep_first") else i + 1:end]
        if sc.get("replace"):
            rep = sc["replace"]
            body = [{"kind": "slot", "slot": s} for s in ([rep] if isinstance(rep, str) else rep)]
        blocks, seen = [], set()
        for it in _span_items(body, sc.get("spans")):
            if it["kind"] == "slot":
                blocks.append({"t": "slot", "slot": it["slot"]})
                continue
            if sc.get("dedupe") and it["text"] in seen:  # the page sometimes repeats a paragraph
                continue
            seen.add(it["text"])
            b = {"t": "line", "role": it["role"], "text": it["text"]} if it["kind"] == "line" else {"t": it["kind"], "text": it["text"]}
            form = next((c["form"] for c in cfg.get("forms", []) if re.search(c["match"], it["text"])), None)
            blocks.append({**b, "form": form} if form else b)
        sections.append({"id": sc["id"], "title": sc["title"], "optional": bool(sc.get("optional")), "exclude": False, "blocks": blocks,
                         "music": sc.get("music", []), "dcs_text": None, **({"form": sc["form"]} if sc.get("form") else {})})
    return {"source": src if re.match(r"https?://", src) else os.path.basename(src), "service": service, "sections": sections}


def load(service: str = "liturgy") -> dict:
    path = TEMPLATES[service]
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} missing: run `python -m yocal_service.build_template <PDF> --service {service}`")
    return json.load(open(path, encoding="utf-8"))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(f"usage: python -m yocal_service.build_template PDF|URL|HTML [--service {'|'.join(CONFIGS)}] [--out FILE]", file=sys.stderr)
        return 1
    service = argv[argv.index("--service") + 1] if "--service" in argv else "liturgy"
    out = argv[argv.index("--out") + 1] if "--out" in argv else TEMPLATES[service]
    t = build(argv[0], CONFIGS[service], service)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(t, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = sum(len(s["blocks"]) for s in t["sections"])
    print(f"{out}: {len(t['sections'])} sections, {n} blocks")
    return 0
