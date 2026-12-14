# Paper a Day

![Status: alpha](https://img.shields.io/badge/status-alpha-205782)

Turn an arXiv ID, DOI or local PDF into a source-aware reading note and a blog-post draft.

![A real run showing a synthetic paper, its reading day, and downloadable notes](docs/demo.png)

## The problem

A summary can sound just as certain about a missing comparison as a measured result. This notebook labels abstract-only inputs, keeps page references for PDF text, and leaves absent evidence visibly unresolved.

## Features

CLI and browser UI; problem, method, results, figures, limits, a critical reading prompt and three discussion questions; optional related-work search via OpenAlex. Exports Markdown, BibTeX, and an editable draft following the puzzle, method, result, judgment and sources structure of [100Days100Papers](https://blog.bhaveshjain.com/100days100papers). A persistent reading log counts each source ID once.

## Quickstart

With Git and [uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/bhav1212/paper-a-day.git
cd paper-a-day
uv run --locked paper-a-day sample
uv run --locked paper-a-day log
uv run --locked paper-a-day log --csv > reading-log.csv
uv run --locked streamlit run app.py
```

The sample is invented, not a scientific finding. Open `.work/day-001/note.md`, `citation.bib` or `blog-draft.md`. The UI is at <http://127.0.0.1:8501>. To start your own log, pass `--home my-reading-log` to the CLI. Replace `sample` with a modern or legacy arXiv ID (for example, synthetic cs/0301001v2), DOI or a PDF file path. Scanned PDFs require local OCR first.

## Configuration

No key, model or network is needed for the sample or local PDF. The default extractor selects short evidence passages; its critical take and questions are reading prompts, not peer review. Review claims, page references, rights and citations before publication. Regeneration replaces the three exports for that input; edit a copy.

Copy `.env.example` to `.env` for optional settings. `WORK_HOME` controls the private reading directory. `--related` sends the title to [OpenAlex](https://help.openalex.org/api/authentication/); add `OPENALEX_API_KEY` only if desired. arXiv requests use its [official API and rate limits](https://info.arxiv.org/help/api/tou.html), serialized across processes sharing the same log. DOIs use [Crossref REST](https://www.crossref.org/documentation/retrieve-metadata/rest-api/). Identifiers retrieve metadata, never a publisher's full text. Supply a lawfully obtained PDF for page-level evidence.

For model-assisted paraphrasing, start Ollama, pull `llama3.2`, then run `uv run --extra model paper-a-day sample --model`. LiteLLM reads `PAPER_MODEL` (default `ollama_chat/llama3.2`). A hosted model also needs `PAPER_ALLOW_HOSTED=true` and its provider key. This sends source excerpts to the provider and can incur costs. Raw PDFs are never uploaded by the app.

## Architecture

```mermaid
flowchart LR
  Input[PDF / arXiv / DOI] --> Text[Pages or metadata]
  Text --> Notes[Evidence notes]
  Notes --> Export[Markdown / blog draft / BibTeX]
  Notes --> Log[(Local reading log)]
  Text -->|optional title search| OpenAlex
```

## Roadmap

OCR integration for scans, editable discussion prompts and cross-format deduplication (a DOI and uploaded PDF currently have separate identities). Extracted figure references are text, not image analysis.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Use synthetic or expressly redistributable fixtures.

## License

[MIT](LICENSE). Upstream papers retain their own licenses.
