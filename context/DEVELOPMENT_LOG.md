# Development Log

Chronological record of all development activity, decisions, and findings.

---

## 2026-10-10 — Project Kickoff & Architecture Evaluation

### What happened
- Evaluated the enterprise RAG technical guide (kept private, not in this repository) for applicability to the Student-Path Modulkatalog project
- **Finding:** ~70% of the enterprise architecture transfers directly. Core pipeline (Docling → BGE-M3 → Qdrant → LangGraph → LLM) is identical. Dropped: MySQL, employee knowledge, permissions, GDPR
- Reviewed existing [test.py](../src/student_path/legacy/regex_parser.py) — custom regex parser for pipe-delimited markdown tables
- **Decision:** Replace test.py approach with Docling-based parsing (ADR-001). test.py is too fragile for 600 pages and assumes pre-extracted markdown

### Artifacts created
- `context/PROJECT.md` — Project overview, scope, goals
- `context/ARCHITECTURE.md` — Adapted architecture, tech stack, ADRs
- `context/DEVELOPMENT_LOG.md` — This file
- `context/ROADMAP.md` — 4-phase implementation plan with checkboxes

### Key decisions
- Docling for PDF parsing (not custom regex)
- BGE-M3 for embeddings (bilingual DE/EN support)
- Qdrant for vector storage with hybrid search
- One module = one chunk strategy
- Cloud LLM API for simplicity (swap to local later)

### Open questions
- ~~Which cloud LLM to use?~~ → **Decided: Google Gemini**
- Streamlit vs React for frontend? (Streamlit recommended for MVP speed)

---

## 2026-10-10 — Phase 1 Implementation: Project Scaffolding & Pipeline Code

### What happened
- Created full project directory structure (`src/`, `data/`, `context/`)
- Built [parser.py](../src/student_path/legacy/parser.py) — Docling-based PDF parser with OCR and table extraction
- Built [normalizer.py](../src/student_path/legacy/normalizer.py) — transforms Docling output into structured per-module JSON with typed metadata
- Created [test_questions.json](../data/test_questions.json) — 15 test questions across all 4 intent types
- Set up `requirements.txt` (replaced by pyproject.toml in P0.2) and [.env.example](../.env.example)
- **LLM decision:** Google Gemini (user preference)

### Artifacts created
- `src/ingestion/parser.py` — Docling PDF parser (Task 1.1-1.2)
- `src/ingestion/normalizer.py` — Module normalizer with field mapping, type parsing, embedding text builder (Task 1.3)
- `data/test_questions.json` — 15 evaluation questions (Task 1.6)
- `requirements.txt` — All project dependencies
- `.env.example` — Environment variable template

### Key decisions
- Google Gemini as LLM API
- Normalizer supports both Markdown and Docling JSON input formats (flexibility)
- Embedding text is a concatenation of all meaningful fields (name, content, outcomes, etc.)
- Unmapped fields are preserved with `_raw_` prefix for debugging

### Blockers
- ⚠️ Terminal command execution blocked by Windows ACL permission issue — user must run commands manually

### Next steps (manual)
1. Create and activate Python venv
2. Install dependencies: `pip install -r requirements.txt`
3. Run parser: `python src/ingestion/parser.py --inspect`
4. Run normalizer: `python src/ingestion/normalizer.py --inspect`
5. Inspect output quality before proceeding to Phase 2

---

## 2026-11-25 — Data audit, approach evaluation & v2 plan

### What happened
- Profiled the PDF, the Docling output and `data/modules.json` before planning further.
- PDF: 603 pages, all with a text layer, so OCR is unnecessary. There are 204 bookmarks. All 188 numbered modules start exactly on their bookmarked page, so modules can be segmented by bookmark page ranges.
- True module count: 201, each with a unique PN.
- `module_id` is not unique: `5851` and `5853` each name two different modules, and 13 modules have no 4-digit ID. The primary key must be the PN.
- Current `modules.json`: 271 records. Real modules have about 48% of each field filled, and ECTS is present and correct for 32.8%. Some records merge several modules.
- Root causes: TOC rows match the new-module regex, headers that merge ID and title are missed, tables split at page breaks, and Docling repeats spanned columns.
- Spike (bookmark segmentation + 17 label anchors on the existing Docling JSON): fields found rose from 47% to 99% on average (98–100% per field).
- Remaining dirt: 50 `content` values with page-break fragments, 2,124 hyphenation artifacts, DE/EN interleaved in values.
- Compared 6 architectures in a weighted matrix (design judgments) and chose structured-first agentic hybrid RAG (score 90 vs. 51–63 for the others).

### Artifacts created/modified
- `context/IMPLEMENTATION_PLAN.md`: v2 plan with evidence, question taxonomy, approach evaluation, architecture, data model, phases P0–P8 with gates, eval strategy, AI workflow and risks.
- `context/blueprint.html`: visual companion (architecture, evidence chart, scores, roadmap, mindmap), published at https://claude.ai/artifact/8uqJCGV3eCWAnEfdXHssPk (private until shared).

### Key decisions (proposed, pending acceptance)
- ADR-005 bookmark segmentation · ADR-006 PN as primary key · ADR-007 OCR off and DoclingDocument JSON · ADR-008 deterministic first, LLM second, validate always · ADR-009 DuckDB as system of record · ADR-010 multi-view indexing (revises ADR-002) · ADR-011 router with typed read-only tools · ADR-012 CP-SAT planner with hand-encoded rules · ADR-013 evaluation-driven development with baselines B0 (naive RAG) and B1 (long context).
- Gemini stays the LLM.

### Open questions
- Chainlit or Streamlit for the UI?
- Langfuse Cloud free tier or self-hosted?
- Once accepted, fold ADR-005 to ADR-013 into ARCHITECTURE.md and the phases into ROADMAP.md.

### Next steps
- Week-1 kickoff checklist in IMPLEMENTATION_PLAN.md §7: git init, uv, CLAUDE.md, re-run Docling with OCR off, segment.py + tests, fields.py, clean.py.

---

## 2026-11-25 — P0.2: uv environment

### What happened
- Replaced `requirements.txt` with `pyproject.toml` + `uv.lock` (uv 0.11.21, Python 3.11).
- Dependency groups as in the plan: `ingest`, `ml`, `serve`, `eval`, `dev`. All five are default groups, so plain `uv sync` installs everything. The UI group is added in P6, once Chainlit vs. Streamlit is decided.
- Torch comes from the PyTorch CPU index (2.15.0+cpu).
- Added a `src/student_path/` package stub (uv_build backend). The existing `src/ingestion/` moves into it in P0.3.
- Synced the existing `.venv`. Mostly minor upgrades (e.g. docling 2.137 → 2.153, transformers 5.19 → 5.24). New: duckdb, rapidfuzz, ortools, langfuse, langgraph-checkpoint-sqlite, ruff, pyright, pytest, hypothesis, pre-commit.
- Smoke test passed: all key imports work, PDF bookmarks read (204), Qdrant hybrid collection created, Gemini structured-output API present, CP-SAT solves.

### Key decisions
- `google-genai` capped `<3`: the lock would have jumped 2.29 → 3.6 (a major version). Upgrade deliberately and re-check the P1.8 normalization code.

### Next steps
- P0.3: move `src/ingestion/` into `src/student_path/`, add the Typer CLI (`sp`) and config/settings.

---

## 2026-11-25 — P0.3: package layout, CLI, settings and legacy cleanup

### What happened
- Created the `student_path` package and removed `src/__init__.py`. Removed the `sys.path` hacks and argparse blocks from the v1 parser and normalizer; their parsing logic is unchanged.
- **Isolated everything from the v1 approach so nobody builds on it by mistake:** v1 parser, v1 normalizer and the old regex parser (`test.py`) now live in `src/student_path/legacy/` (git history kept), reachable only via `sp legacy parse|normalize`. Their outputs (`modules.json`, the OCR Docling JSON and Markdown) moved to `data/legacy/` (gitignored, nothing deleted). `data/modules.json` is **not** a usable dataset (about 47% of fields, merged/duplicate records); it is only the E1 baseline. `student_path.ingestion` is reserved for the v2 pipeline (P1).
- Rewrote `ROADMAP.md` (v2 phases with checkboxes) and `ARCHITECTURE.md` (v2 diagram, ADR-005 to ADR-014; ADR-002/003/004 marked superseded), so `context/` describes one approach only.
- Moved the PDF to `data/source/Modulkatalog-Master-Informatik.pdf`.
- New `src/student_path/settings.py`: pydantic-settings reading `.env`. Relative paths resolve against the project root; the API key is a `SecretStr`. `.env.example` now matches (Gemini model ids, `QDRANT_PATH` / `QDRANT_URL`, Langfuse placeholders).
- New `sp` CLI (Typer): `sp --version`, `sp config` (never prints secrets), `sp legacy parse|normalize`. Docling is imported lazily, so `--help` stays fast.
- Fixed finding F6(f): `--pages` is now passed to Docling (1-based, inclusive). Verified with pages 49–51, about 32 s.
- Regression check only (not an endorsement of the output): after the move, `sp legacy normalize` reproduces the previous `modules.json` byte for byte, so the E1 baseline is stable.
- `tests/test_cli.py`: 11 tests (version, secret masking, path resolution, page-range parsing), all passing. Ruff line length set to 110.

### Key decisions
- Settings live in the package (`src/student_path/settings.py`), not in `config/`, because code must be importable. `config/` will hold data files (degree rules, prompts).
- No empty stub modules for future phases; each subpackage is added when its phase starts.
- Legacy code stays out of `student_path.ingestion` and is excluded from linting/type checks; it is deleted once P1 has replaced it and E1 is recorded.

### Next steps
- P0.5: pre-commit (ruff), pyright. P0.6: docker-compose for Qdrant. P0.7: CLAUDE.md.

---

## 2026-11-25 — P0.5: pre-commit, ruff rules, pyright

### What happened
- `.pre-commit-config.yaml`: file hygiene hooks (pre-commit-hooks v6.0.0: whitespace, end of file, YAML/TOML, merge conflicts, private keys, files >1 MB) plus local hooks that run `ruff check --fix`, `ruff format` and `pyright` through uv, so they use the versions pinned in `uv.lock`. Installed as a git hook.
- Ruff lint rules: E, F, I, UP, B, SIM. Pyright in `standard` mode over `src` and `tests`.
- First full run: 0 ruff findings, 0 pyright errors in the new code, 11 tests passing. The hooks only stripped trailing spaces from the log's entry template.

### Key decisions
- Legacy code is excluded everywhere (ruff `force-exclude`, pre-commit global `exclude`, pyright `exclude`). Pre-commit passes file names explicitly, which bypasses ruff's `extend-exclude`, so the first run rewrote the legacy files. They were reverted and `force-exclude` was added, so the E1 baseline stays byte-for-byte unchanged.

### Next steps
- P0.6: `docker-compose.yml` for Qdrant. P0.7: `CLAUDE.md`. Then Phase 1.

---

## 2026-11-25 — P0.6 and P0.7: Qdrant server option, CLAUDE.md (Phase 0 done)

### What happened
- `docker-compose.yml`: Qdrant `v1.20.2` (pinned; matches qdrant-client 1.20), ports 6333/6334, named volume `qdrant_storage`, healthcheck, telemetry off. Verified: container healthy, server reports 1.20.2, `sp check` passes against it. Container stopped again afterwards (volume kept); embedded mode stays the default.
- `student_path/store/qdrant.py`: `get_qdrant_client()` is the single place that picks server mode (`QDRANT_URL` set) or embedded mode (`QDRANT_PATH`).
- `sp check`: environment readiness report. Source PDF and Qdrant are required (exit code 1 on failure); the Gemini key and model ids are warnings until P1.8.
- `CLAUDE.md`: what to read first, commands, layout, conventions (PN as key, structured LLM output, prompts as files), a "never" list (legacy code, `modules.json` as ground truth, private material, golden test split), and the per-step workflow.
- Tests: 14 passing (3 new for the Qdrant factory and `sp check`); ruff and pyright clean.
- A real API key was briefly typed into `.env.example` (tracked, public repo). It was never staged or committed: it was moved to `.env` (gitignored), and a `no-secrets-in-env-example` pre-commit hook now blocks values for `*KEY`, `*SECRET`, `*TOKEN` and `*PASSWORD` variables in `.env.example`.
- qdrant-client's "Failed to obtain server version" warning (from the deliberate unreachable-server test) leaked outside the test in full-suite runs, so it is filtered in the pytest config for that exact message only.

### Key decisions
- Server data lives in a Docker volume, separate from `data/qdrant/` (embedded files use a different on-disk format).

### Open questions
- Gemini model ids to pin in `.env` before P1.8 (check the current model list).

### Next steps
- Phase 1: P1.1 probe/manifest, P1.2 Docling re-run with OCR off, P1.3 bookmark segmentation with tests.

---

## 2026-11-26 to 2026-11-28 — Phase 1 start: P1.1 probe, P1.2 extraction, text-coverage check, P1.3 scaffold

### What happened
- Branch `p1-data-foundation` (from `p0-uv-setup`; Phase 0 not yet merged into `main`).
- Settings: a key and two model ids had been typed into `.env.example`; moved to `.env`, template restored. The key is **rejected by Google** for both the Gemini Developer API and Vertex AI (`401`, it starts with `AQ.`, likely a service-account key). A Gemini key from AI Studio is needed before P1.8. Model ids `gemini-3.8-flash` / `gemini-4-hydrogen` are unverified until then.
- **P1.1** `sp ingest probe` writes `data/processed/manifest.json`: sha256 `1ddab276...`, 603 pages, no page without text layer, version 2025-10-13 (parsed from "Stand:"), 204 bookmarks, 201 with an exam number. `tests/test_probe.py` pins these as a source contract.
- **P1.2** `sp ingest extract` (OCR off, TableFormer ACCURATE, cell matching, 8 threads) caches `data/interim/docling.json` plus a stats file. Trial pages 49–51: 48 s including model loading. The first full run was killed when a session ended; restarted on 2026-11-28 00:14 as a detached process.
- **Text-coverage check** (`ingestion/coverage.py`, `sp ingest coverage`): share of the PDF text-layer words found again in Docling's output, per page. Two metric bugs were found and fixed on real cases: the text layer interleaves both table columns line by line, and Docling joins or splits hyphenated words inconsistently. Unit tests cover the real cases and a synthetic dropped cell.
- Results (finding F13): the legacy OCR run covers 99.73% of words, but 25 pages are below 99% (worst p. 272: 83.8%, whole sentences of a long cell). Docling's cell matching drops PDF cells that fit no row/column band. Same sample pages, other settings: cell matching off is worse (overview tables ~50%, p. 315 17%); OCR on/off is identical. An untuned pdfplumber ruled-table spike gets the table shapes right (6-column overview tables, 2-column module tables) and is about 60x faster, but covers only 96.7%.
- Correction (F11): the Baukasten page (p. 18) does have a text layer.
- **P1.2 full run done (2026-11-28):** 603 pages in 920 s (15 min, OCR off, 8 threads), 580 tables, 2,178 text items. Coverage gate passed: 99.74% of 117,998 text-layer words, 24 pages below 99%, worst p. 272 at 83.8% (gate: >= 99.5% overall, no page < 80%). Per-page results in `data/processed/coverage_docling.json`.
- **P1.3 done (2026-11-28):** implemented by the assistant at the owner's request. `segment_modules` reads the PDF outline, keeps the 201 bookmarks with an exam number, and derives each page range from the next module's start. Result: 201 modules, pages 32-603 without gaps, 9 without a module ID, `xxxxxx` keyed as `new-6133`; `data/interim/segments.jsonl`. 8/8 P1.3 tests pass; full suite 39 passing.
- The Gemini key in `.env` now works (it had lost its `=`); both model ids are available.
- **P1.3 scaffold** (owner implements, "Mixed" split agreed): `ingestion/segment.py` (Segment model, FRONT_MATTER page ranges checked against the PDF text, `write_segments`, `sp ingest segment`) and `tests/test_segment.py` (8 tests). The tests were validated against a private reference implementation kept outside the repo.
- Tests: 30 passing, 1 skipped (full-run coverage gate, until `docling.json` exists), 1 slow deselected; 8 P1.3 tests red until implemented. Ruff and pyright clean.

### Key decisions
- Keep Docling with cell matching (ADR-007 holds); the coverage gate is part of P1.2 (≥99.5% overall, no page <80%). Weak pages go into the QA report; repair (Docling structure + text-layer cell text) only if P1.12's gold modules show field damage.
- Work split for Phase 1 ("Mixed"): owner writes P1.3, P1.4, P1.5 and the P1.8 prompt; the assistant writes their tests and scaffolding and implements the mechanical steps.
- Long-running jobs are started detached, so a closing session cannot kill them.

### Open questions
- A valid Gemini API key and confirmed model ids (before P1.8).

### Next steps
- Owner: implement P1.3 (`uv run pytest tests/test_segment.py`). Assistant: check the full Docling run against the gate, then write the P1.4 tests from the new `docling.json`.

---

## 2026-11-28 — P1.4: field assembly from the text layer (ADR-015)

### What happened
- Profiled the label column of the Docling tables first: labels split over two rows, two labels merged into one cell, label leftovers in the next row, header cells stretched over several rows, and 1- to 4-column variants of the same visual table. Docling's grid is unreliable for this layout.
- Measured the page geometry instead: label text starts at x = 77-81 pt, value text at x >= 223 pt, nothing in between; running header at y = 810-820, page number at y = 53-61.
- `ingestion/fields.py` assembles each module from the PDF text layer: text runs are grouped into lines per column; a label-column line matching one of the 17 labels starts a field; all value-column text up to the next label (across page breaks) is its value. `sp ingest fields` writes `data/interim/fields.jsonl`.
- Bugs found and fixed on real data: 222 header lines were dropped (module number and title start in the label column); superscripts (L^1) split from their base line, fixed by vertical-overlap grouping plus a word-gap threshold of 2.5 pt (measured: in-word gaps <= 1.7 pt, word gaps >= 3.6 pt).
- pdfium returns line-break hyphens as U+0002 in bounded text (U+FFFE in get_text_range, 3,676 each); stored as soft hyphens (U+00AD).
- Results on all 201 modules: all 17 labels found exactly once in every module; values empty only for two rows the catalogue leaves blank (PN 568320); no page-break bleed (the System Security outcomes end with "...mic principles to practical requirements.", content starts "Der Inhalt des Moduls"); >= 99.9% of each module's words reassembled; 1.3 s for the catalogue.
- Tooling: invisible characters had slipped into source files as literals (an editing tool turned escape sequences into raw characters). Replaced with escapes; a new `no-invisible-characters` pre-commit hook (UTF-8 byte pattern, because pygrep matches bytes) blocks them, tested both ways.
- Tests: `tests/test_fields.py` (21 tests). Full suite: 60 passing, 1 slow deselected.

### Key decisions
- ADR-015: module fields come from the text layer by geometry; ADR-007 amended (Docling for the front matter). F8 (bleed) resolved; P1.6 shrinks to a regression check; P1.5 can join exactly at soft hyphens.

### Next steps
- P1.5: clean (NFKC, whitespace, de-hyphenation at soft hyphens and the remaining real line-end hyphens).

---

## 2026-12-01 — P1.5: cleaning and de-hyphenation; corrections to P1.2 and P1.4

### What happened
- **P1.5** `ingestion/clean.py`, `sp ingest clean` -> `data/interim/clean.jsonl` and `hyphen_decisions.jsonl`. 3,676 line-end hyphens decided: 3,010 joined and 75 hyphenated by the catalogue's own spelling elsewhere, 536 joined by default, 28 uppercase, 12 suspended (`Kurven- und`), 8 overrides, 3 acronyms, 2 `nicht-`, 2 URLs. 15 stray spaces after hyphens inside lines removed.
- Result: no soft hyphen left, every remaining `x- y` is a suspended hyphen, no field changed in anything but hyphens and whitespace. Line breaks are kept (they separate German from English).
- Review: the assistant read all 527 distinct breaks the corpus cannot decide, the corpus-hyphenated ones, the 46 riskiest of 1,781 distinct corpus-joined ones and a random 80 of the rest. Not reviewed by a native speaker; `hyphen_decisions.jsonl` lists every decision.
- Tests: 98 passing, 1 slow deselected.

### Corrections to earlier entries (found while profiling for P1.5)
- **Wrong:** "line-break hyphens are known exactly, joining at soft hyphens is exact" (data audit, P1.4, ADR-015, commit 3d9de26). pdfium marks real hyphens the same way (`High|Performance`, `Kurven|und`, `KI|gestützten`).
- **Wrong:** the `KI-` + newline case in `test_coverage.py` was labelled real. The PDF has a soft hyphen there; relabelled.
- **Invalid:** "pdfplumber covers only 96.7%". Its plain text without tables scores 88-99% on the same pages. The comparison says nothing about its table extraction and is withdrawn; the cause was not investigated further because ADR-015 uses neither tool for module fields.
- **Imprecise:** F13's word metric. By exact character counts Docling keeps 99.79%, with 18 (not 24) pages below 99%. The finding stands.
- **Wrong in detail:** "nothing starts between the columns". 212 runs do: the centred titles in the header rows. Each label has exactly one wording in all 201 modules, so no value text is in the label column.
- **Too lenient:** the P1.4 "no text lost" test accepted word fragments. Replaced by an exact character count: 0 of 749,709 lost, 1 extra (a stray circumflex in PN 455388).

### Next steps
- P1.6: regression check for page-break bleed. P1.7: rule-based typing.

---

## 2026-12-01 — P1.6: page-break bleed check

### What happened
- The planned check ("no value starts with a lowercase fragment") is weak: many genuine values start lowercase, and a bleed at a sentence end would pass. The PDF draws a full-width ruled line between two table rows, which is evidence independent of the label matching in P1.4.
- `ingestion/rows.py`, `sp ingest rows`: every table row must hold lines of exactly one field, and a field has one row per page.
- Result: 201 modules, 3,963 rows, 4,561 ruled lines, 0 mismatches.
- The check is tested against two broken inputs (a missed label, a label one line too low); it reports both.
- `fields.py`: line-to-field assignment moved to `assign_fields` so the check and the assembly share it; `fields.jsonl` is byte-identical before and after.
- `CLAUDE.md` now points to ADR-005 to ADR-015.

### Next steps
- P1.7: rule-based typing.

---

## 2026-12-01 — P1.7: rule-based typing

### What happened
- Listed the distinct wordings of every short field (ECTS 10, duration 2, language 7, curriculum 18, frequency 24, contact hours 33, workload 102) and wrote tables and small grammars: `domain/models.py`, `ingestion/typed.py`, `sp ingest type` -> `data/interim/typed.jsonl`.
- Result: 201 of 201 modules typed, no wording left for the LLM. A wording no rule knows raises `UntypedValue` (10 tests), so a new catalogue version fails visibly.
- Titles come from the bookmarks, which separate German and English in all 201 modules; together with ID and PN they hold exactly the characters of the printed header.
- Checks: German and English statements agree in every module that states both (offering, groups, workload). All 102 distinct workloads were read next to their computed totals.
- Independent check: the overview tables (pp. 5-16) agree on ECTS for 194 of 195 modules found by PN and on contact hours for all but two (455370 `4V`/`4Ü`, 455345 `6SWS`/`6Ü`). The exception, 479610, is a contradiction in the catalogue (8 vs 7 ECTS). The other 6 modules have `xxxxxx` in the overview.
- Two errors in my own rules were found by reading the flagged modules and fixed: "45 Std. Präsenz Vorlesung + 30 Std. Präsenz Übung" counted only the first part (one false flag, one missed: 479810); "Overall: 150 hrs" was not read as a total.
- New findings F14 (111 of 201 modules irregular, 56 predictable) and F15 (contradictions in the catalogue) in the plan.

### Key decisions
- Flags report contradictions; values stay as printed. Two readings are interpretation, not wording: PN 455380 ("replaced by Introduction to Deep Learning", no frequency given) counts as discontinued, probable; "Alle Modulgruppen" (PN 407680) counts as all six groups.
- "Deutsch oder Englisch" is kept as a choice (`either`), not as "English": the catalogue (p. 2) promises English only as a rule, when a non-German speaker attends.

### Open questions
- `Lewinski` and `von Lewinski` are probably the same person (the overview has "Schröder, von Lewinski" for 222431). Left to P1.10.
- "Keine Doppelanrechnung" notes (455380/471616, 405125) are exclusion pairs for the planner; to be linked in P1.9.

### Next steps
- P1.8: Gemini normalization (first step that costs API calls).

---

<!--
Template for new entries:

## YYYY-MM-DD — Title

### What happened
-

### Artifacts created/modified
-

### Key decisions
-

### Open questions
-

### Blockers
-

-->
