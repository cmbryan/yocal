from yocal_service import template


def test_pdf_build_runs_end_to_end(tmp_path, monkeypatch):
    """build() on a synthetic booklet: the PDF path is otherwise only run where a parish PDF exists."""
    cfg = tmp_path / "sections.yaml"
    cfg.write_text("begin: '^Opening$'\nsections:\n  - {id: opening, title: Opening, start: '^Opening$', "
                   "block_when: [{match: 'Placeholder', when_slot: vespers.litia}]}\n")
    monkeypatch.setattr(template, "pdf_text", lambda path: "Opening\nPlaceholder line with enough plain words to be kept here.\n")
    out = template.build("x.pdf", str(cfg), "vespers")
    blocks = out["sections"][0]["blocks"]
    assert any(b.get("when_slot") == "vespers.litia" for b in blocks)
