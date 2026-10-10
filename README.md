# Study Bot

A personal, local-first study assistant for an MSc in AI. It ingests lecture slides, readings,
papers, notes and recordings, and answers questions **grounded in and cited back to those
materials** using retrieval-augmented generation (RAG).

Everything runs for free: local embeddings (`BAAI/bge-small-en-v1.5`), a local vector DB
(ChromaDB), local SQLite, and the Google Gemini API free tier for generation.

See [docs/overview.md](docs/overview.md) for goals and architecture and
[docs/structure.md](docs/structure.md) for the layout, schemas and CLI.

> **Privacy:** on the Gemini API free tier, Google may use prompts and responses to improve its
> products. Don't ingest or ask about confidential material (unpublished research data, personal
> information). Embeddings and storage stay on your PC; only the top-k retrieved chunks for a
> question are sent to the API.

## Quick start (Windows)

Double-click **`run.bat`**. On first run it installs dependencies, creates `.env` and opens it in
Notepad so you can paste your Gemini API key, then starts the app and opens
`http://localhost:8501` in your browser. Close the window to stop it.

## On your phone

Set `APP_PASSWORD` in `.env`, then double-click **`run-phone.bat`** and open the address it
prints on your phone (same Wi-Fi, or anywhere with Tailscale). Step-by-step guide:
[docs/phone-access.md](docs/phone-access.md).

## Setup

1. Install Python 3.11+ and [uv](https://docs.astral.sh/uv/) (`pip install uv` works).
2. Install dependencies:

   ```bash
   uv sync
   ```

3. Get a free Gemini API key:
   1. Go to [Google AI Studio](https://aistudio.google.com/) and sign in with a Google account.
   2. Click **Get API key** → **Create API key**.
   3. Copy the key.
4. Create your `.env`:

   ```bash
   cp .env.example .env
   ```

   Paste the key into `GEMINI_API_KEY=`. Free-tier model names change over time; check AI Studio
   and update `MODEL_MAIN` / `MODEL_FAST` if needed.

The first ingestion downloads the embedding model (~130 MB) from Hugging Face; after that it runs
offline.

## Usage

```bash
# Ingest PDFs (file or folder, recursive). Files in data/raw/<module>/week_<nn>/
# get module and week metadata automatically.
uv run study-bot ingest data/raw/deep-learning
uv run study-bot ingest notes.pdf --module deep-learning --week 3 --type slides

# Ask a question from the command line (--web adds Wikipedia and papers)
uv run study-bot ask "What is backpropagation?" --module deep-learning --web

# See today's Gemini API usage
uv run study-bot usage --today

# Web UI (PC: http://localhost:8501)
uv run streamlit run src/study_bot/ui/app.py
```

### In the web app

- **Chats are saved** and listed in the sidebar (Today / Yesterday / …). Use **New chat** to start
  over, and the **⋯** menu above a chat to rename or delete it.
- **Sources:** answers cite your slides as **[1]**, **[2]**. Turn on **🌐 Include web sources** to
  add Wikipedia articles and academic papers (arXiv, Semantic Scholar), cited as **[W1]**,
  **[W2]**, in a separate *From the web* section. Web search is free and adds no Gemini requests.
  Wikipedia needs `CONTACT_EMAIL` in `.env`; a free Semantic Scholar API key makes paper search
  more reliable.
- **Files page:** upload PDFs, PowerPoint (.pptx), Word (.docx), Markdown/TXT and lecture
  recordings (mp3, m4a, wav, mp4, …) into a module; recordings are transcribed on your PC with
  Whisper (once, cached in `data/transcripts/`). Re-ingest or delete files from the list.
- **Follow-ups:** under each answer, tap *Explain simpler*, *Give an example*, *Go deeper* or
  *Quiz me on this*, or one of the suggested questions.

## Evaluation

Fill in `eval/questions.jsonl` with questions about your own materials, then:

```bash
uv run python eval/run_eval.py --retrieval-only
```

This measures retrieval hit rate@5 and MRR fully locally (no API calls), and shows top-1 scores
to help tune `MIN_RELEVANCE_SCORE`. `expected_sources` entries are file names, optionally with a
page: `"lecture03.pdf"` or `"lecture03.pdf#page=4"`. Lines whose question starts with `TODO` are
skipped.

## Development

```bash
uv run pytest -m "not slow"   # fast tests, no network, no real models
uv run pytest                 # includes the slow test that loads the real embedding model
uv run ruff format . && uv run ruff check .
```

Tests never call the real Gemini API: a fake LLM provider and a stub embedder are used instead.
