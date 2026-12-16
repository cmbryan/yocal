# yocal_rules

Generates the **Variable parts** of Saturday Great Vespers, Sunday Matins and Sunday Divine Liturgy (and, on Pascha, Agape Vespers) (placeholder hymn references, readings, tones) by evaluating cited **Rules** against the YOCal calendar, then reviews the result against the ANCA service texts and the GOA Digital Chant Stand (DCS). No hymn text is produced.

## Requirements
- Python 3.10+, `PyYAML`, `pytest` (tests). `pdftotext` (poppler-utils) on PATH for ANCA PDFs.
- Built calendar DB `db/yocal/YOCal_Master.db` (git-ignored; build with `db/*.py`, see `db/0_yocal_scripts_explained.txt`).
- Network only for the comparison step (ANCA, DCS over https). Use `--no-compare` or `--offline` otherwise.
- `pip install pyyaml pytest` (requirements.txt/requirements_dev.txt are updated where missing).

Run from the repo root.

## Usage
```
python -m yocal_rules 2026-10-31 vespers      # Saturday (the evening before the Sunday)
python -m yocal_rules 2026-11-01 matins
python -m yocal_rules 2026-11-01 liturgy --print
python -m yocal_rules weekend 2026-10-31      # all three + combined file; DATE = Saturday or any day Mon-Sun of that weekend
```
Options: `--out DIR` (default `build/service`), `--db`, `--cache DIR`, `--offline`, `--no-compare`, `--no-dcs`, `--no-anca`, `--strip-uk`, `--print`, `--fail-on-diff` (exit 2 on an unexplained ANCA diff). A summary line goes to stderr, file paths to stdout.
Mon-Fri dates in `weekend` resolve to the coming Saturday; a Sunday resolves to the day before.

## Outputs (in `--out`)
- `YYYY-MM-DD-<service>.md`: the **service document**. What the service needs only: Variable parts, no rules or provenance. Ends with a footer naming slots marked `[to be determined]`. `weekend` also writes `YYYY-MM-DD-weekend.md` (Saturday's date): the three documents concatenated under one heading.
- `YYYY-MM-DD-<service>-supplement.md`: the **supplement**, for the reviewer.
  - *Summary*: gate (BLOCKED = ANCA diff on an explicit/inferred Rule with no Divergence-log entry), slot counts by status, match/diff counts per source, cautions about the saint-has-Glory fact.
  - *Attention*: only what needs a look: diffs, key-only slots, missing Rules, inferred Rules, open Source conflicts.
  - *Slot detail*: per slot the chosen value, Rule id/status/tier (and any shadowed Rules), source + locator, ANCA and DCS verdicts.
  - *Calendar facts used*: the context facts the Rules saw.
  - *Comparison sources*: which ANCA/DCS files were used or why none.
  - Source conflicts: shown in Attention and in the Source/locator column (marked "Source conflict") where a Rule carries `conflict`.

## ANCA / DCS fetching
ANCA file names come from the committed `data/anca_pages.json`; PDFs are downloaded from antiochian.org, converted with `pdftotext -layout`, and cached. DCS pages (`dcs.goarch.org`) are read for hymn keys only. Default cache `~/.cache/yocal_rules` (override `--cache`). `--offline` uses cached files only (missing key = "no key"). Nothing downloaded is committed.

## Slice and out-of-scope behaviour
- Out of scope (exit 1, error message): other days or services, unless the date is a fixed Major feast.
- **In-slice means pattern-verified**: a `slices.yaml` key (e.g. `09-08:sunday`, `03-25:Wednesday`) is a pattern claim. Its Rules were verified against ANCA on a sample of years, listed per key as optional `verified_years` (items may be `{key: ..., verified_years: [...]}`), and are enabled for every other year with the same pattern. Facts `slice_verified_years` / `verified` and a one-line banner (`Verified against ANCA <years> (Rules pattern)` or `Pattern-enabled: no ANCA text for this year; verified in <years>`) show this; keys without a list (ordinary Sundays, seasons) show nothing.
- **In slice** = ordinary-season Sunday with no fixed Major feast and no fore/after-feast. Outside the slice (Triodion/Pentecostarion seasons, Major feasts, fore/after-feasts) the document is still produced, headed **Incomplete** with the reasons, and slots whose Rules are not yet written show `[to be determined]` (status `missing` in the supplement). Tone, readings and names from the calendar are still shown.
- `slices.yaml` `supported_fixed_major`: `mm-dd` enables a fixed Major feast on a weekday/Saturday; `mm-dd:sunday` enables its Sunday order (`data/rules/major_feasts_sunday.yaml`, ordinary season only): 09-08, 02-02, 11-21, 08-15, each verified against cached ANCA texts. `mm-dd:Weekday` (feast-day weekday) enables that feast's Matins/Liturgy only on that weekday (never its eve Vespers): `03-25:Monday` (ANCA 2019), `03-25:Wednesday` (ANCA 2026). `mm-dd:sunday@N` enables the Sunday order on the Sunday N days from Pascha, eve Vespers included: `03-25:sunday@-14` (Annunciation on Lent 5, ANCA 2018; `major_feasts_annunciation_lent5.yaml`). `01-01:sunday` enables Circumcision/St Basil on a Sunday (`major_feasts_jan1_sunday.yaml`; Typikon p.165-166, ANCA 2022-12-31 Vespers and 2023-01-01 only, so single-sample; the Epistle and Liturgy prokeimenon conflicts are accepted, others open). Nativity and Theophany on a **Monday** have Typikon-only Rules (p.145-148, p.174-176; `major_feasts_nat_thy_monday.yaml` plus Tue-Sat Rules widened with `feast_not_sunday`) but stay disabled (no ANCA text): Incomplete; `tests/yocal_rules/test_major_monday.py` runs the Rules without the slice gate (Rules never read `in_slice`). Transfiguration, Elevation (ANCA publishes no Sunday text: 2023-08-06/2025-09-14 liturgicday pages list none; cache files are 0 bytes), Nativity, Theophany, Presentation on a Triodion Sunday, and Annunciation on other Sundays stay Incomplete on a Sunday. A Sunday feast adds the `matins.evlogetaria` slot.
- `slices.yaml` `supported_pascha` lists the services enabled on Pascha day (season `pascha`, which is not in `supported_seasons`): `vespers` = Holy Saturday Vesperal Liturgy (Saturday date; Vespers part only), `matins`, `liturgy`, `agape` (Agape Vespers, a fourth service `python -m yocal_rules DATE agape`, Pascha Sunday only; the `weekend` command adds it on a Pascha weekend). Rules: `data/rules/pascha.yaml`; ANCA 2026 (Holy Saturday, Orthros outline, Liturgy), 2020/2024/2026 (Agape, 2024 with St George transferred to Bright Monday); single-sample, see `PASCHA_PLAN.md`. Not modelled: Midnight Office, Paschal Hours/Office, Compline, Bright Week, the Liturgy part of the Holy Saturday Vesperal Liturgy.
- `slices.yaml` `supported_major_eve_vespers` (`mm-dd:Weekday` of the eve) enables only the eve Great Vespers of a fixed Major feast, leaving that feast's Matins/Liturgy Incomplete (Annunciation: Sunday and Tuesday eves, ANCA 2019/2026; Mon/Wed/Thu/Fri eves have no ANCA text).

## Hymn identities
`hymns.py` turns a resolved slot into the hymns it needs, by id (`data/hymns.yaml`: `oct/t{N}/sun/apolytikion`, `men/{MM-DD}/kontakion`, `mov/{P}/prokeimenon` with P = days from Pascha, `lit/...`, `hor/...`, `named/{slug}/...`). Derived from the fill attrs (`res_tone`, `saint`, `feast`, `kind`, `owner`, ...) and the calendar (`menaion_key` = the commemoration's Menaion date, feast periods, named Sundays); a Rule whose fill has free-text `parts` must list `hymns: [...]` (`{fact}` / `{named}` placeholders), else the slot has no hymns (gap). Text and music are stored per id (yocal_service), so Rules alone decide what is sung on any date to 2099. `dcs_keys(id)` / `id_from_dcs(key)` map ids to AGES keys both ways (harvest; DCS answer key: `dcs.hymn_ids`, compared in `compare.py` as `hymns: ours [...] / DCS [...]`).
Coverage sweep: `tests/yocal_rules/test_hymns.py::test_sundays_to_2099_resolve_without_error` (every in-slice ordinary Sunday to 2099 has hymn ids).
**Vespers stichera, tones and model melodies (issue #86).** `vespers.lihc.stichera` and `vespers.aposticha` resolve to one hymn per sticheron (`<base>/lihc{k}`, `<base>/aposticha{k}`, `<base>/doxastikon_<slot>`, `oct/t{N}/sun/lihc{k}`, `oct/t{N}/sun/theotokionvespers`, ...; grammar in `data/hymns.yaml`), in singing order, each with `meta.verse` (Lord I have cried: counted down to 1; aposticha: 0 for the first) and `meta.verse_id`, and `meta.at` = sticheron | glory | now | glory_now. Rules give counts and owners: fill `res`, `other`, `of` (feast | forefeast | saint | sunday | an id base), `glory`, `now` (an owner or `theotokion` = the Octoechos theotokion of the week's tone); aposticha `owner`, `count`, `glory`. In a fore/after-feast period the stichera are the day's Menaion's (Typikon p.114), the Glory the feast's own. When a count exceeds the stichera a base has (book data, `melody.table`), `hymns.spread` repeats from the first (Typikon p.75, p.167). A Rule still written as free-text `parts` only gives no hymns (gap). `vespers.apolytikia` resolves like the Liturgy's; the weekday feast eve lists the feast's (`hymns:`).
Tone and melody are properties of the hymn id, never of a date: `melody.py` (`info(id)`, `phrase(...)`) reads `data/hymn_meta.yaml` (generated from the sources store: what DCS and each ANCA file print; `python -m yocal_service.hymn_meta build`) and `data/hymn_meta_parish.yaml` (hand-entered parish booklet score headings). Precedence parish > DCS > ANCA for tone and English melody name; canonical melody key = Greek incipit; tone printed without a melody (DCS, parish) = idiomelon; ANCA "(**The original melody**)" = automelon; an English name no source maps to Greek (of that tone) is shown as printed. Octoechos ids carry their tone. Disagreeing sources are listed per hymn (`meta.music_conflicts`, supplement Attention, `hymn_meta check`). `hymns.for_slot` attaches tone/melody to every hymn of every slot (`with_music`); `render` prints e.g. "Verses 6–4: stichera 1–3 of the feast — Tone 1, to Ὢ τοῦ παραδόξου θαύματος (What a paradoxal) — Menaion 11-21". `compare.py` checks tones/melodies against ANCA headings (per group) and DCS (per id): non-blocking notes (`Cmp.music`).
Festal Liturgy hymns (`liturgy.antiphons/eisodikon/trisagion/megalynarion`) are resolved on every Sunday: `data/rules/festal_hymns.yaml` (defaults = the booklet's ordinary texts, `hymns.for_slot` -> `[]`; Pascha season, Lent 1/3, Palm Sunday, Pentecost, Sundays in a feast period, Lord's feast on a Sunday). Fill attrs: `of` (hymn base, default the day's feast), `refrain2` (resurrection | saints | feast), `refrain3` (hymn id), `ending`. Tests: `tests/yocal_rules/test_festal.py`.

## Vespers: Lity and Artoklasia (#88)
`vespers.litia` (`litia: true`) -> `hymns.litia`: the feast's Lity idiomela (`<base>/lity1..N` when `hymns.yaml` `lity:` gives the count, else `<base>/lity` = all of them), its Lity Glory (`<base>/doxastikonlity`; `doxastikonlitynow` when `lity:` says Glory and Now are two hymns), then the fixed Artoklasia hymns `lit/vespers/theotoke_parthene` and `lit/vespers/artoklasia_ps33` ("Rich men", meta `{priest: 1, choir: 2}`: Typikon Ch I p.14, DCS skeleton, ANCA). `litia: false` -> no hymns. Tests: `tests/yocal_rules/test_litia.py`. Tones/model melodies: #86. The fixed text (litany, prayers, blessing) is rendered with the Vespers template (#85).

## Divergence log
`data/divergence.yaml` (all `data/divergence*.yaml` are read): accepted, class-scoped differences between our output and an answer key. A diff matching no entry is *unexplained*, and for ANCA on an explicit/inferred Rule it blocks the gate. Entry:
```yaml
- slot: liturgy.dismissal        # or a list of slots
  source: anca                   # anca | dcs
  scope: {mmdd: ["07-14"]}       # context facts (any fact in the supplement's facts list, plus `service`); list = any of
  ours: {saint_named: true}      # optional: our attrs (subset match)
  theirs: {saint_named: false}   # optional: key attrs; a list = alternatives
  class: anca_generic_sunday_not_named
  reason: "why, with evidence"
```
Never log UK-origin differences (UK is excluded by construction). Never justify a Glory override by ANCA alone (`data/glory_overrides.yaml` needs an independent citation).

## Adding a Rule
Add to a new or existing `data/rules/*.yaml` (all files globbed except `slots.yaml`/`sources.yaml`, which are catalogues):
```yaml
- {id: mat.kathismata.res, slot: matins.kathismata, tier: 4, when: [{pred: sunday}],
   fill: {tone: "$tone"}, source: typikon, locator: "Ch I s5 p.21-22", status: explicit}
```
- `slot`: must exist in `slots.yaml` (append new slots there). `when`: predicates from the closed vocabulary `PREDS` in `rules.py` (AND-ed; `args` optional). `fill`: values for the slot attrs; `$name` takes a calendar fact.
- DB-sourced slots (`db:` in `slots.yaml`: `liturgy.epistle`/`gospel`, `matins.eothinon_gospel`, `liturgy.author`, `agape.gospel`): the YOCal DB fills those attributes for every day (`apply_db`, rule id `db.<slot>` when no Rule exists); a Rule may not set them (`number: null` = "no eothinon, the feast's Matins Gospel" is allowed). Rules there add only structure (`parts`, feast owner).
- `tier`: specificity; lowest wins; a tie among matching Rules is a build error. Losing Rules are listed as *shadowed*.
- `source`: key in `sources.yaml` (typikon, anca, dcs, violakis, bpbasil). Authority: Typikon > ANCA > DCS > other. `locator`: printed page/section only, no long quotes.
- `status`: `explicit` (a Source states it; no `evidence`), `inferred` (needs `evidence`), `missing` (needs `ticket`; renders `[to be determined]`).
- `conflict` (optional): `{with: [rule ids or Typikon locators], status: open|accepted|misreading, note: "..."}`. Used where ANCA shows a well-evidenced pattern the default Rule follows and the Typikon reading is kept as a shadowed Rule; shown in the supplement as a Source conflict (user decision pending).
- New predicates/facts: add to `rules.py` / `calfacts.py`.

## Data files (`data/`)
- `menaion_commems.csv`: from `prototypes/alwb-menaion` (ALWB Menaion names/glory flags).
- `bpbasil_flags.csv`: built from the local Bp Basil ranking text: `python -I -m yocal_rules.tools.build_bpbasil_flags BpBasil/Ranking_of_Feasts_according_to_the_Typikon.txt` (flags only; Bp Basil is positive-only evidence for Glory).
- `anca_pages.json`: ANCA file index, from `prototypes/anca-index/pages.json`.
- `dcs_map.yaml`: keys-only DCS hymn key to hymn identity map. `glory_overrides.yaml`: cited glory overrides. `divergence.yaml`: see above.
- Typikon page numbers: printed page = PDF page - 3.

## Tests and sweep
```
PYTHONPATH=. python3 -m pytest tests/yocal_rules -q     # DB-dependent tests skip if the DB is absent
```
CLI weekend tests: `tests/yocal_rules/test_cli_weekend.py` (no network). Regression sweep over many dates against cached ANCA files: loop `python -m yocal_rules DATE SERVICE --offline --fail-on-diff --out /tmp/x` over Saturdays/Sundays and count exit-code 2 (unexplained diffs). Prototype harness: `prototypes/rule-spike/`.

## Matins katavasia and Vespers readings
- `matins.katavasia` (fact `katavasia_slot`: feast days and ordinary-season Sundays): `data/rules/matins_katavasia.yaml` encodes the Typikon's "Schedule for the Katavasia of the Year" (Gloss. p.576-577) as date ranges -> hymn ids `kat/<set>`. Triodion/Pentecostarion katavasiae are not written (no slot there yet). Texts: parish store (`kat/nativity1` saved from the 2026-11-22 booklet); other sets are visible gaps.
- `vespers.readings` on a Major feast's eve lists the three Old Testament references per feast (`mf.ves.readings.<feast>` in `major_feasts.yaml`, from ANCA festal Vespers; the Typikon gives no verses). Parish booklet verse lists differ for the Entrance (kept as evidence note).
