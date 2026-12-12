# booktrans

Translate entire books and long documents — **EPUB**, **DOCX**, and
**SRT** — through OpenAI / Gemini / Mistral / Ollama, with formatting
preserved and crash-resumable jobs.

- **Format-preserving.** Translates only the text leaves of the document
  and writes a new file with every other byte (chapter structure, OPF
  spine, CSS, fonts, images, DOCX styles / runs / tables / headers /
  footers, SRT timecodes / cue numbers) preserved.
- **Resumable.** Every translated segment is persisted to SQLite as it
  arrives. If the process crashes or you cancel, restarting picks up
  exactly where it left off — and partial output files are valid:
  un-translated leaves keep their source text.
- **Multi-provider.** OpenAI (and any OpenAI-compatible endpoint —
  LM Studio, vLLM, OpenRouter, …), Google Gemini, Mistral La Plateforme,
  and local Ollama. Pick per job.
- **Long-document friendly.** Sentence-aware segmentation with a
  configurable character cap and abbreviation guards. No "context
  exceeded" failures on a 600-page book.
- **Web UI + CLI.** Drop a file, pick a target language and a model,
  watch the progress bar. Or run `booktrans translate book.epub --to fr`
  from the shell.

## Install

```bash
git clone <this-repo>
cd booktrans
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v                          # 51/51 should pass
```

## Use

### Web UI

```bash
export OPENAI_API_KEY=sk-...        # or GEMINI_API_KEY / MISTRAL_API_KEY
booktrans serve                     # http://127.0.0.1:8765
```

Open the page, drop an EPUB / DOCX / SRT, type a target language
(`fr`, `French`, `中文`, whatever the model understands), pick a
provider + model, hit **start translation**. Progress updates live;
download the translated file when it's done.

### CLI

```bash
booktrans translate mybook.epub \
    --to fr \
    --provider openai --model gpt-4o-mini

# Resume an interrupted job:
booktrans list
booktrans resume 12

# Local model via Ollama (no API key needed):
booktrans translate subtitles.srt \
    --to es \
    --provider ollama --model llama3.1:8b
```

Output files land in `~/.booktrans/outputs/<name>.<lang>.<ext>` by
default, or wherever you pass `--out`.

## Configuration

Settings come from environment variables (or pass them explicitly to
the `Settings` constructor in code):

| Variable             | Purpose                                   |
| -------------------- | ----------------------------------------- |
| `BOOKTRANS_DATA`     | Data dir (default `~/.booktrans`)         |
| `OPENAI_API_KEY`     | OpenAI API key                            |
| `OPENAI_BASE_URL`    | Override OpenAI base URL (LM Studio, vLLM, OpenRouter, …) |
| `GEMINI_API_KEY`     | Google Generative AI API key              |
| `MISTRAL_API_KEY`    | Mistral La Plateforme API key             |
| `OLLAMA_BASE_URL`    | Override Ollama base URL (default `http://localhost:11434`) |

The data dir holds:
- `booktrans.sqlite3` — job + segment state
- `uploads/`          — uploaded source files
- `outputs/`          — translated outputs

## Architecture

```
booktrans/
  segment.py          sentence-aware segmenter + length cap + stable IDs
  formats/
    base.py           TextLeaf protocol
    srt.py            SRT cue parser + serialiser (timecodes preserved)
    docx.py           OOXML <w:t> editor; re-zips the original archive
    epub.py           OPF spine walker → XHTML text-node editor
  translators/
    base.py           Translator Protocol + prompt + segment delimiter
    openai.py         OpenAI (and OpenAI-compatible endpoints)
    gemini.py         Google Generative AI
    mistral.py        Mistral La Plateforme
    ollama.py         Local Ollama
    stub.py           StubTranslator + EchoTranslator (test-only)
  jobs.py             SQLite job + segment store; crash-safe state machine
  pipeline.py         Orchestrator: segment → claim → translate → persist
  api.py              FastAPI app
  web/                Jinja templates + vanilla JS frontend
  cli.py              `booktrans translate / list / resume / cancel / serve`
tests/                51 tests, no API keys / network needed
```

### How resume works

Each job has N segments stored in SQLite. Each segment has a status:
`pending → in_flight → done | failed`.

- The pipeline **claims** up to `batch_size` pending segments, atomically
  flipping them to `in_flight`.
- On success, segments go `→ done` with their translated text persisted
  in the same transaction.
- On batch failure, segments increment a retry counter and either
  go back to `pending` (under budget) or to `failed` (budget exhausted).
- After a crash, `JobStore.reset_in_flight()` flips any orphaned
  `in_flight` segments back to `pending`.
- On any subsequent run, the pipeline re-claims pending segments in
  `(leaf_id, seg_index)` order — so the order is deterministic and
  partial output files are stable.

This is the property you actually want for huge books: you can kill the
process at any time, re-start with the same job ID, and it'll continue
without duplicating work.

### Format-preservation contract

For each format, the handler:
1. Lists the **text leaves** of the document with stable IDs.
2. On `write()`, reads the original file again and substitutes the
   leaf text in-place, leaving every other byte untouched (DOCX/EPUB
   re-zip with the same entry ordering; SRT preserves cue numbers and
   timecodes verbatim).

The pipeline never asks the translator to produce any structural
markup. The translator only ever sees plain-text segments and returns
plain-text translations. That's why the formatting can't be broken by
a misbehaving model.

## Tests

```bash
pytest -v
```

What's covered without API keys / network:

- **segment** (9): sentence splitting incl. abbreviation guards
  (`Dr.`, `Mr.`, `p.m.`), unicode ellipsis, length cap, stable IDs,
  whitespace collapse.
- **srt** (4): cue extraction, timing preservation, BOM handling, partial
  replacement.
- **docx** (3): paragraph extraction, full round-trip (zip layout
  preserved), partial replacement.
- **epub** (4): text-node extraction, full round-trip including
  container/OPF/mimetype, script/style skipped, partial replacement.
- **translators** (10): OpenAI / Gemini / Mistral / Ollama request
  shapes against `httpx.MockTransport`, auth headers, OpenAI-compatible
  base URL, segment-count mismatch detection, factory dispatch.
- **jobs** (8): create / fetch, atomic claim, mark-done progress,
  reset-in-flight crash recovery, status transitions, persistence
  across re-opens.
- **pipeline** (5): SRT end-to-end, EPUB end-to-end, resume after
  partial run, partial output on persistent failure, cancel stops loop.
- **api** (8): health, providers, upload / list / get / cancel /
  download (404 vs 200 paths), unsupported file types rejected, EPUB
  and DOCX upload paths.

**Total: 51 tests passing.** None require API keys, network access, or
real model calls.

What's deliberately **not** tested: live translation against real
provider accounts (it would burn your spend and is not deterministic).
The `StubTranslator` exercises the same code paths.

## What this is NOT

- **Not OCR.** Scanned PDFs and image-only documents are out of scope —
  translation only works on documents that already contain machine-
  readable text.
- **Not a post-editor.** Provider output is passed through unchanged.
  The format-preservation guarantee is "byte-for-byte structure,
  replaced text" — quality of the translation is on the model you pick.
- **Not multi-tenant.** Single user, localhost binding by default.
  Exposing it to the internet is your responsibility (auth, rate limits,
  storage quotas — none of those are built in).

## License

MIT — see <code>LICENSE</code>.

## Using Grok (xAI)

booktrans already speaks to any OpenAI-compatible endpoint, and Grok now has its own
provider name so the CLI and the web UI can pick it.

```bash
export XAI_API_KEY="..."           # create a key at console.x.ai
python run.py translate book.epub --to ar --provider xai --model grok-4.7
```

Environment:

- `XAI_API_KEY` — required.
- `XAI_BASE_URL` — optional, defaults to `https://api.x.ai/v1`.

Without the alias, the openai provider does the same job:

```bash
export OPENAI_API_KEY="$XAI_API_KEY"
export OPENAI_BASE_URL="https://api.x.ai/v1"
python run.py translate book.epub --to ar --provider openai --model grok-4.7
```

The xAI API is billed per token and has no free tier, so the key needs credits on
console.x.ai before a job will run.

> Status: the `xai` provider is wired in the code, but no translation in this
> repository has been run against the live xAI API. No request has been made with a
> real key here.
