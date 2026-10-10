# Study Bot: Project Structure

```
study-bot/
├── CLAUDE.md                    # Instructions for Claude Code (copy of instructions.md)
├── README.md                    # Setup and usage for humans
├── pyproject.toml               # Dependencies and tool config (uv)
├── .env.example                 # Template for environment variables
├── .gitignore                   # Ignores .env, data/, __pycache__, etc.
├── .streamlit/
│   └── config.toml              # Server settings (address/port for phone access, theme)
│
├── docs/
│   ├── overview.md              # Project goals, architecture, phases
│   ├── structure.md             # This file
│   └── phone-access.md          # Step-by-step Wi-Fi + Tailscale setup (written in Phase 2)
│
├── src/
│   └── study_bot/
│       ├── __init__.py
│       ├── config.py            # pydantic-settings: API key, model names, paths, chunk sizes, top_k
│       ├── models.py            # Pydantic models: Document, Chunk, SourceRef, QuizQuestion, Flashcard, PaperResult
│       │
│       ├── ingestion/
│       │   ├── __init__.py
│       │   ├── pipeline.py      # Orchestrates: detect → load → clean → chunk → embed → store
│       │   ├── router.py        # Maps file extension → loader
│       │   ├── loaders/
│       │   │   ├── __init__.py
│       │   │   ├── base.py      # Loader interface: load(path) -> list[RawSegment]
│       │   │   ├── pdf.py       # pymupdf, keeps page numbers
│       │   │   ├── pptx.py      # python-pptx, keeps slide numbers + speaker notes
│       │   │   ├── docx.py      # python-docx
│       │   │   ├── text.py      # .md / .txt
│       │   │   └── media.py     # audio/video → transcript with timestamps
│       │   ├── transcribe.py    # faster-whisper wrapper; caches transcripts to data/transcripts/
│       │   ├── cleaner.py       # Remove repeated headers/footers, normalise whitespace
│       │   └── chunker.py       # Sentence-aware chunking with overlap, preserves location metadata
│       │
│       ├── store/
│       │   ├── __init__.py
│       │   ├── embeddings.py    # sentence-transformers wrapper (bge-small-en-v1.5), local
│       │   ├── vector_store.py  # ChromaDB: add, delete by file, query with metadata filters
│       │   └── registry.py      # SQLite: documents, quizzes, flashcards, notes cache, usage, reading list
│       │
│       ├── retrieval/
│       │   ├── __init__.py
│       │   ├── retriever.py     # top-k search + filters + score threshold
│       │   └── formatter.py     # Turns chunks into numbered, labelled context blocks
│       │
│       ├── llm/
│       │   ├── __init__.py
│       │   ├── base.py          # LLMProvider protocol: generate(system, messages, json_schema=None) -> LLMResponse
│       │   ├── gemini.py        # Gemini implementation (google-genai SDK): backoff on 429, usage logging
│       │   ├── factory.py       # Returns provider from config (only "gemini" for now)
│       │   └── prompts/
│       │       ├── system_base.md      # Shared rules: grounding, citations, academic integrity
│       │       ├── qa.md
│       │       ├── summarise.md
│       │       ├── short_notes.md      # Exam revision notes
│       │       ├── quiz_generate.md
│       │       ├── quiz_grade.md
│       │       ├── flashcards.md
│       │       ├── critique.md
│       │       ├── tutor.md            # Socratic mode
│       │       └── explore.md          # Combine materials + general knowledge + papers, labelled
│       │
│       ├── explore/
│       │   ├── __init__.py
│       │   ├── arxiv_client.py    # arXiv API search → PaperResult
│       │   ├── semantic_scholar.py# Semantic Scholar search (citations, open-access PDF links)
│       │   ├── papers.py          # Merge/dedupe results across sources (DOI / arXiv ID / title)
│       │   └── downloader.py      # Download open-access PDFs → hand to ingestion pipeline
│       │
│       ├── services/
│       │   ├── __init__.py
│       │   ├── qa.py            # Question answering with citations
│       │   ├── summarise.py     # Lecture / week / module summaries + exam short notes (cached)
│       │   ├── quiz.py          # Generate + grade quizzes, store history
│       │   ├── flashcards.py    # Generate + export CSV (Anki)
│       │   ├── critique.py      # Draft feedback against materials
│       │   ├── research.py      # Cross-paper topic search and comparison
│       │   └── explore.py       # Explore mode + paper finder + add-to-library
│       │
│       ├── cli.py               # Typer CLI: ingest, list, delete, reindex, ask, papers, eval
│       │
│       └── ui/
│           ├── app.py           # Streamlit entry point, sidebar filters, usage counter, optional password
│           ├── layout.py        # Mobile-friendly helpers (single column, compact components)
│           └── pages/
│               ├── 1_Chat.py
│               ├── 2_Notes.py        # Summaries + exam short notes
│               ├── 3_Quiz.py
│               ├── 4_Flashcards.py
│               ├── 5_Critique.py
│               ├── 6_Explore.py      # Explore chat + paper finder + reading list
│               └── 7_Files.py        # Upload, list, re-ingest, delete documents
│
├── eval/
│   ├── questions.jsonl          # {question, module, expected_sources, key_facts}
│   ├── run_eval.py              # Retrieval hit rate (local) + answer faithfulness (rate-limited batches)
│   └── results/                 # Timestamped eval outputs (gitignored)
│
├── tests/
│   ├── conftest.py              # Fixtures: tmp data dir, fake LLM provider, mocked HTTP
│   ├── fixtures/                # Tiny sample.pdf, sample.pptx, sample.txt, short audio clip
│   ├── test_loaders.py
│   ├── test_chunker.py
│   ├── test_vector_store.py
│   ├── test_retriever.py
│   ├── test_llm_gemini.py       # Backoff/429 handling with mocked SDK responses
│   ├── test_services.py         # Uses the fake LLM provider, no real API calls
│   └── test_explore.py          # Mocked arXiv / Semantic Scholar responses
│
└── data/                        # All gitignored
    ├── raw/                     # Original files, organised by module
    │   └── <module_slug>/
    │       └── week_<nn>/
    ├── transcripts/             # Cached transcripts (JSON with segments + timestamps)
    ├── papers/                  # Downloaded external papers (PDF), by module
    ├── chroma/                  # ChromaDB persistent store
    └── study_bot.db             # SQLite registry
```

## Key conventions

**Module and week from folder path.** Files placed in `data/raw/<module_slug>/week_<nn>/` get `module` and `week` metadata automatically. Files uploaded via UI or CLI can specify them explicitly; explicit values override the path.

**Doc type.** Inferred from extension and folder name where possible (`slides`, `reading`, `paper`, `transcript`, `notes`, `external_paper`), overridable via CLI flag or UI dropdown.

**Chunk metadata schema** (stored in Chroma):

| Field | Type | Notes |
|---|---|---|
| `doc_id` | str | Registry ID |
| `source_file` | str | Relative path |
| `module` | str | Slug, e.g. `deep-learning` |
| `week` | int \| null | |
| `doc_type` | str | slides / reading / paper / transcript / notes / external_paper |
| `page` | int \| null | PDFs, DOCX approx |
| `slide` | int \| null | PPTX |
| `start_time` / `end_time` | float \| null | Seconds, for transcripts |
| `chunk_index` | int | Order within doc |
| `file_hash` | str | SHA-256 of the source file |
| `source_url` | str \| null | For external papers (arXiv / DOI / publisher link) |
| `authors`, `year` | str, int \| null | For external papers |

**SQLite tables:**
`documents`, `quiz_attempts`, `quiz_questions`, `flashcards`, `notes_cache` (summaries and short notes keyed by scope + source hashes), `api_usage` (timestamp, model, task, input/output tokens, status incl. 429s), `reading_list` (paper ID, title, authors, year, url, module, status: to_read / read / cited), `search_log`.

## CLI commands

```
study-bot ingest PATH [--module SLUG] [--week N] [--type TYPE]   # file or folder, recursive
study-bot list [--module SLUG]
study-bot delete DOC_ID
study-bot reindex [--module SLUG]                                # re-chunk + re-embed (local, no API use)
study-bot ask "question" [--module SLUG] [--explore]             # quick CLI Q&A
study-bot notes MODULE [--week N] [--refresh]                    # generate/show cached short notes
study-bot papers search "topic" [--limit 10]                    # arXiv + Semantic Scholar
study-bot papers add PAPER_ID --module SLUG                     # download + ingest an open-access paper
study-bot papers list [--module SLUG] [--status to_read]        # reading list
study-bot usage [--today]                                       # API requests used
study-bot eval [--retrieval-only]
```

## Environment variables (`.env.example`)

```
# LLM: Gemini API free tier. Get a key at Google AI Studio (aistudio.google.com).
LLM_PROVIDER=gemini
GEMINI_API_KEY=
# Free-tier model names change over time. Check AI Studio for current free models.
MODEL_MAIN=gemini-3.8-flash          # Q&A, grading, critique, final summaries
MODEL_FAST=gemini-3.5-flash-lite     # flashcards, quiz generation, bulk tasks
LLM_MAX_RETRIES=5
LLM_DAILY_REQUEST_WARNING=1000       # show a warning in the UI past this many requests/day

# Local models (free, no API)
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
WHISPER_MODEL=small                  # tiny / base / small / medium

# Retrieval
DATA_DIR=./data
CHUNK_SIZE_TOKENS=400                # bge-small truncates input at 512 tokens
CHUNK_OVERLAP_TOKENS=60
TOP_K=8
MIN_RELEVANCE_SCORE=0.6               # bge cosine: off-topic ~0.35-0.55, relevant ~0.65+; tune with eval

# Exploration (Phase 4)
PAPER_SEARCH_LIMIT=10
SEMANTIC_SCHOLAR_API_KEY=            # optional, free; without it Semantic Scholar is often busy (429)
CONTACT_EMAIL=                       # needed for Wikipedia (it rejects requests without contact info)
WEB_SEARCH_ENABLED=false             # optional later: Gemini Google Search grounding, if free on your tier

# Phone access (Phase 2)
APP_PASSWORD=                        # optional; if set, the UI asks for it
```

## `.streamlit/config.toml` (Phase 2)

```toml
[server]
address = "0.0.0.0"   # reachable from phone on Wi-Fi / Tailscale
port = 8501
maxUploadSize = 1024  # MB, for lecture recordings
```
