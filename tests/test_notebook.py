import io
import sqlite3
from unittest.mock import Mock

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from paperaday import sources
from paperaday.notebook import ABSENT, bibtex, make_notes, record
from paperaday.sources import SAMPLE, Paper, ReadingError, from_id, from_pdf, related


def test_offline_exports_cite_pages_and_log_once(tmp_path):
    n = make_notes(SAMPLE)
    assert "[p. 2]" in n["Key results"] and "12 to 7" in n["Key results"]
    assert "Figure 1" in n["Figures worth looking at"]
    day, dest = record(tmp_path, SAMPLE, n)
    assert day == record(tmp_path, SAMPLE, n)[0] == 1
    assert "The puzzle" in (dest / "blog-draft.md").read_text()
    assert "Example Research Group" in (dest / "citation.bib").read_text()
    assert (dest / "note.md").read_text(encoding="utf-8").count("Day 1/100") == 1
    with sqlite3.connect(tmp_path / "reading.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM papers").fetchone()[0] == 1


def test_crossref_without_abstract_does_not_invent_results(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sources,
        "get",
        lambda *a: Mock(
            json=lambda: {
                "message": {
                    "title": ["A {sample}"],
                    "published": {"date-parts": [[2025]]},
                }
            }
        ),
    )
    p = from_id("https://doi.org/10.1234/EXAMPLE", tmp_path)
    assert p.key == "10.1234/example" and p.year == "2025"
    assert make_notes(p)["Key results"] == ABSENT
    assert r"\{sample\}" in bibtex(p)


def test_arxiv_uses_version_and_abstract_scope(monkeypatch, tmp_path):
    xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2401.99999v2</id>
    <title>Synthetic paper</title><published>2024-01-01</published><summary>We propose a queue.</summary>
    </entry></feed>"""
    monkeypatch.setattr(sources, "get", lambda *a: Mock(content=xml))
    p = from_id("2401.99999", tmp_path)
    assert p.url.endswith("v2") and "[abstract]" in make_notes(p)["Method"]
    assert (tmp_path / "arxiv.last").exists()


def test_related_excludes_the_source(monkeypatch):
    monkeypatch.setattr(
        sources,
        "get",
        lambda *a: Mock(
            json=lambda: {
                "results": [
                    {"display_name": SAMPLE.title, "id": "https://openalex.org/W1"},
                    {
                        "display_name": "Another example",
                        "id": "https://openalex.org/W2",
                    },
                ]
            }
        ),
    )
    assert related(SAMPLE) == [("Another example", "https://openalex.org/W2")]


def test_hosted_opt_in_and_bad_inputs(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_MODEL", "anthropic/example")
    monkeypatch.delenv("PAPER_ALLOW_HOSTED", raising=False)
    with pytest.raises(ReadingError, match="PAPER_ALLOW_HOSTED"):
        make_notes(SAMPLE, True)
    with pytest.raises(ReadingError):
        from_pdf(b"", "empty.pdf")
    with pytest.raises(ReadingError):
        from_id("https://example.test/anything", tmp_path)
    assert (
        ABSENT
        == make_notes(Paper("a", "Empty", [], "", "", [], "Local PDF"))["Problem"]
    )


def test_real_pdf_text_retains_page_location():
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    page = writer.add_blank_page(200, 200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 12 Tf 10 100 Td (Results: delay fell to seven ticks.) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    paper = from_pdf(out.getvalue(), "fixture.pdf")
    assert make_notes(paper)["Key results"].endswith("[p. 2]")


def test_log_csv_preserves_titles_and_day_order(tmp_path, monkeypatch, capsys):
    import csv
    from dataclasses import replace

    from paperaday.cli import main

    args = ["paper-a-day", "log", "--home", str(tmp_path)]
    monkeypatch.setattr("sys.argv", args + ["--csv"])
    main()
    assert capsys.readouterr().out == "day,source_id,title\n"
    assert not (tmp_path / "reading.sqlite3").exists()
    paper = replace(SAMPLE, title='Queues, "batches" and delays')
    for item in (paper, paper, replace(SAMPLE, key="another")):
        record(tmp_path, item, make_notes(item))
    main()
    assert list(csv.reader(io.StringIO(capsys.readouterr().out))) == [
        ["day", "source_id", "title"],
        ["1", paper.key, paper.title],
        ["2", "another", SAMPLE.title],
    ]
    monkeypatch.setattr("sys.argv", args)
    main()
    assert capsys.readouterr().out.splitlines() == [
        f"Day 1/100: {paper.title}",
        f"Day 2/100: {SAMPLE.title}",
    ]


@pytest.mark.parametrize("prefix", ["", "arXiv:", "https://arxiv.org/abs/"])
def test_legacy_arxiv_keeps_archive_version_and_rate_limit(
    monkeypatch, tmp_path, prefix
):
    xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <id>http://arxiv.org/abs/cs/0301001v2</id>
        <title>Synthetic</title><summary>Example</summary></entry></feed>"""
    fetch = Mock(return_value=Mock(content=xml))
    monkeypatch.setattr(sources, "get", fetch)
    monkeypatch.setattr(sources.time, "sleep", Mock())
    (tmp_path / "arxiv.last").write_text(str(sources.time.time()))
    paper = from_id(prefix + "cs/0301001v2", tmp_path)
    assert paper.key == "cs/0301001v2"
    assert paper.url == "https://arxiv.org/abs/cs/0301001v2"
    assert fetch.call_args.args[1] == {"id_list": paper.key}
    sources.time.sleep.assert_called_once()
    with pytest.raises(ReadingError, match="requested version"):
        from_id("cs/0301001v1", tmp_path)


@pytest.mark.parametrize(
    "identifier", ["cs/0313001", "cs/0301001v0", "cs/0301001/extra"]
)
def test_invalid_legacy_id_stays_offline(monkeypatch, tmp_path, identifier):
    fetch = Mock()
    monkeypatch.setattr(sources, "get", fetch)
    with pytest.raises(ReadingError):
        from_id(identifier, tmp_path)
    fetch.assert_not_called()
