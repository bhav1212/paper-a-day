import hashlib
import io
import os
import re
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

import httpx
from defusedxml import ElementTree as ET
from filelock import FileLock
from pypdf import PdfReader
from pypdf.errors import PdfReadError


class ReadingError(ValueError):
    pass


@dataclass(frozen=True)
class Paper:
    key: str
    title: str
    authors: list[str]
    year: str
    url: str
    pages: list[str]
    scope: str


SAMPLE = Paper(
    "demo-queue",
    "When batching slows a small queue",
    ["Example Research Group"],
    "2030",
    "",
    [
        "Problem: A small queue waits for a full batch even when the worker is idle.\n"
        "Method: The synthetic experiment compares fixed batches with a timeout on the same arrival trace.",
        "Results: In the illustrative trace, the timeout reduced waiting from 12 to 7 ticks.\n"
        "Figure 1. Waiting time for the fixed batch and timeout policies.\n"
        "Limitation: Only one synthetic arrival trace was tested.",
    ],
    "Synthetic example; not a published finding",
)
AGENT = "paper-a-day/0.1 (+https://github.com/bhav1212/paper-a-day)"


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.chunks = []

    def handle_data(self, data):
        self.chunks.append(data)


def plain(text):
    parser = PlainText()
    parser.feed(text)
    return " ".join(" ".join(parser.chunks).split())


def get(url, params=None):
    try:
        result = httpx.get(
            url, params=params, headers={"User-Agent": AGENT}, timeout=20
        )
        result.raise_for_status()
        return result
    except httpx.HTTPStatusError as exc:
        raise ReadingError(
            f"Source returned HTTP {exc.response.status_code}. Check the ID or retry later."
        ) from exc
    except httpx.RequestError as exc:
        raise ReadingError(
            "Could not reach the source. Try a local PDF instead."
        ) from exc


def from_pdf(data: bytes, name: str) -> Paper:
    if not data or len(data) > 20_000_000:
        raise ReadingError("Use a nonempty PDF under 20 MB.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 150:
            raise ReadingError("Use an unencrypted PDF with at most 150 pages.")
        pages = [(p.extract_text() or "").strip() for p in reader.pages]
        meta = reader.metadata
    except (PdfReadError, OSError) as exc:
        raise ReadingError("PDF could not be read.") from exc
    if not any(pages):
        raise ReadingError("No selectable text. OCR the PDF locally first.")
    return Paper(
        hashlib.sha256(data).hexdigest(),
        (meta.title if meta else None) or Path(name).stem,
        [meta.author] if meta and meta.author else [],
        "",
        "",
        pages,
        "Local PDF",
    )


ARXIV_ID = r"(?:\d{4}\.\d{4,5}|[a-z]+(?:-[a-z]+)*(?:\.[a-z]+)?/\d{2}(?:0[1-9]|1[0-2])\d{3})(?:v[1-9]\d*)?"


def from_id(value: str, home: Path) -> Paper:
    value = value.strip()
    doi = re.fullmatch(
        r"(?:https://doi\.org/|doi:)?(10\.\d{4,9}/[^\s?#]+)", value, re.I
    )
    if doi:
        key = doi[1].lower()
        item = get("https://api.crossref.org/works/" + quote(key, safe="")).json()[
            "message"
        ]
        when = item.get("published", {}).get("date-parts", [[]])[0]
        return Paper(
            key,
            item["title"][0],
            [
                " ".join(filter(None, (a.get("given"), a.get("family"))))
                or a.get("name", "")
                for a in item.get("author", [])
            ],
            str(when[0]) if when else "",
            "https://doi.org/" + key,
            [plain(item.get("abstract", ""))],
            "Crossref metadata; full text not inspected",
        )
    arxiv = re.fullmatch(
        rf"(?:https://arxiv\.org/abs/|arxiv:)?({ARXIV_ID})",
        value,
        re.I,
    )
    if not arxiv:
        raise ReadingError("Enter a DOI or arXiv identifier, or choose PDF upload.")
    home.mkdir(parents=True, exist_ok=True)
    stamp = home / "arxiv.last"
    with FileLock(str(home / "arxiv.lock"), timeout=60):
        if stamp.exists():
            time.sleep(max(0, min(3.1, 3.1 + float(stamp.read_text()) - time.time())))
        try:
            xml = get(
                "https://export.arxiv.org/api/query", {"id_list": arxiv[1]}
            ).content
        finally:
            stamp.write_text(str(time.time()))
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entry = ET.fromstring(xml).find("a:entry", ns)
    if entry is None:
        raise ReadingError("arXiv returned no matching paper.")
    key = entry.findtext("a:id", "", ns).partition("/abs/")[2]
    if not re.fullmatch(ARXIV_ID, key, re.I):
        raise ReadingError("arXiv returned an error rather than a paper.")
    if re.search(r"v[0-9]+$", arxiv[1], re.I) and key.lower() != arxiv[1].lower():
        raise ReadingError("arXiv did not return the requested version.")
    return Paper(
        key,
        " ".join(entry.findtext("a:title", "", ns).split()),
        [n.text for n in entry.findall("a:author/a:name", ns) if n.text],
        entry.findtext("a:published", "", ns)[:4],
        "https://arxiv.org/abs/" + key,
        [" ".join(entry.findtext("a:summary", "", ns).split())],
        "arXiv abstract; full text not inspected",
    )


def related(paper: Paper):
    params = {"search": paper.title, "per_page": 6, "select": "id,display_name,doi"}
    if key := os.getenv("OPENALEX_API_KEY"):
        params["api_key"] = key
    rows = get("https://api.openalex.org/works", params).json()["results"]
    return [
        (r["display_name"], r.get("doi") or r["id"])
        for r in rows
        if r.get("display_name")
        and r["display_name"].casefold() != paper.title.casefold()
    ][:5]
