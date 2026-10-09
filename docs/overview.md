# Study Bot: Project Overview

## 1. What this is

A personal, local-first study assistant for a Master's in AI. It stores every module's lecture slides, readings, papers, notes and lecture recordings in one place, and lets me ask questions, get summaries, generate quizzes and flashcards, and get help planning assignments and research, with every answer grounded in and cited back to my own materials. When my materials aren't enough, it can explore beyond them: explaining topics with general knowledge and finding real academic papers (arXiv, Semantic Scholar) that I can add to my library.

Technically it is a retrieval-augmented generation (RAG) system: documents are ingested, chunked, embedded and stored in a vector database; at query time the most relevant chunks are retrieved and passed to an LLM (Google Gemini via the free tier of the Gemini API) to generate a cited answer.

**The whole system is designed to run for free:** local embeddings, local transcription, free paper-search APIs, the Gemini API free tier, and free Tailscale for phone access.

This is both a study tool and a portfolio project, so code quality, clear architecture and an evaluation setup matter.

## 2. Goals

- **One place for everything:** all modules, weeks and file types searchable together or filtered by module.
- **Grounded answers:** answers come from my materials and cite the source file plus page, slide or timestamp. If the materials don't cover something, the bot says so instead of guessing.
- **Study features:** summaries, exam short notes, key-concept lists, quizzes, flashcards, exam-style practice questions with feedback.
- **Assignment and research support as a tutor:** explaining, critiquing drafts, planning structure, Socratic questioning. It should not write submittable assignment text for me.
- **Explore beyond my materials:** explain topics using general knowledge and find real academic papers, always clearly labelled by source type.
- **Free to run:** no paid APIs or subscriptions required.
- **Use on PC and phone:** runs on my PC, accessible from my phone's browser.
- **Measurable quality:** a small evaluation set to test retrieval and answer quality as the system changes.

## 3. Non-goals (for now)

- Multi-user accounts, cloud deployment.
- Native mobile app (the phone uses the browser).
- Fine-tuning any models.
- Real-time recording or live lecture capture.

## 4. Users and core use cases

Single user (me). Core use cases:

1. "Add this week's slides and recording to Module X." The system ingests, transcribes and indexes them.
2. "Explain backpropagation as covered in Week 3." Returns a cited answer.
3. "Summarise Week 5 of Deep Learning" / "Make exam short notes for Module X." Returns structured notes with key concepts.
4. "Quiz me on Module X, Weeks 1 to 4." Returns MCQs and short-answer questions, then grades my answers with explanations.
5. "Make flashcards for this lecture." Exportable (CSV for Anki).
6. "Here's my essay draft; critique it against the lecture material." Returns feedback, gaps and suggested sources, not a rewrite.
7. "Which of my papers discuss attention mechanisms?" Returns a cross-document search.
8. "My slides barely cover diffusion models. Explain them properly." Combines my materials and general knowledge, each labelled.
9. "Find key papers on retrieval-augmented generation for my literature review." Searches arXiv/Semantic Scholar, shows titles, authors, year, abstracts and citation counts; I pick which ones to add to my library.
10. Revising on my phone on the bus: chat, quizzes and flashcards work in the phone browser.

## 5. Tech stack (all free)

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.11+ | ML ecosystem |
| Package management | `uv` (fallback: pip + venv) | Fast, reproducible |
| LLM | Google Gemini API, free tier, via the official `google-genai` Python SDK | Free generation for summaries, Q&A, quizzes |
| Embeddings | `sentence-transformers` with `BAAI/bge-small-en-v1.5` (local) | Free, good quality, runs on CPU, no API quota used |
| Vector DB | ChromaDB (persistent, local) | Simple, no server needed |
| Metadata store | SQLite | Document registry, quiz history, flashcards, usage log |
| Transcription | `faster-whisper` (local) | Free transcription of recordings with timestamps |
| Parsing | `pymupdf` (PDF), `python-pptx` (slides), `python-docx` (Word), plain text / markdown | Covers common lecture formats |
| Paper search | arXiv API + Semantic Scholar API (via `httpx`) | Free, real academic papers with metadata and PDFs |
| UI | Streamlit | Fast to build, works in desktop and phone browsers |
| CLI | Typer | Batch ingestion and admin tasks |
| Config | `pydantic-settings` + `.env` | Typed config, API key kept out of code |
| Remote/phone access | Tailscale (free Personal plan) | Private access from my phone anywhere |
| Testing | pytest | Unit and integration tests |

Model names live in config, not code. Free-tier Gemini models and limits change over time, so check Google AI Studio for the current free models and update `.env`. The LLM layer sits behind a small provider interface so another provider (e.g. a local Ollama model or a paid API) could be added later without touching the rest of the code.

## 6. Architecture

```
            ┌──────────────────────────────────────────────────────┐
            │           Streamlit UI (PC + phone browser)          │
            │ Chat │ Summaries │ Quiz │ Flashcards │ Explore │ Files│
            └───────────────────────────┬──────────────────────────┘
                                        │
                              ┌─────────▼─────────┐
                              │   Service layer   │
                              │ qa, summarise,    │
                              │ quiz, flashcards, │
                              │ critique, explore │
                              └──┬───────┬─────┬──┘
                                 │       │     │
                   ┌─────────────▼┐ ┌────▼─────▼───┐ ┌──────────────────┐
                   │  Retriever   │ │  LLM client  │ │  Paper search    │
                   │ (Chroma +    │ │ (Gemini free │ │ (arXiv, Semantic │
                   │  filters)    │ │  tier)       │ │  Scholar)        │
                   └──────▲───────┘ └──────────────┘ └──────────────────┘
                          │
   ┌──────────────────────┴────────────────────────────────┐
   │                  Ingestion pipeline                    │
   │ file → loader → (transcribe if audio/video) → clean →  │
   │ chunk → embed → store in Chroma + register in SQLite   │
   └────────────────────────────────────────────────────────┘
```

### Ingestion pipeline

1. **Detect file type** and route to the right loader.
2. **Extract text with location info:** page number (PDF), slide number (PPTX), timestamp range (audio/video transcript).
3. **Transcribe** audio/video with faster-whisper; save the transcript in `data/transcripts/` so it's never re-transcribed.
4. **Clean:** strip repeated headers/footers, normalise whitespace.
5. **Chunk:** ~500 to 800 tokens with ~100 overlap; never split mid-sentence; keep slide boundaries where possible.
6. **Embed** chunks locally (no API calls, so ingestion never uses Gemini quota).
7. **Store** in ChromaDB with metadata: `module`, `week`, `source_file`, `doc_type`, `page`, `slide`, `start_time`, `end_time`, `chunk_index`, `file_hash`.
8. **Register** the document in SQLite. Use `file_hash` so re-ingesting an unchanged file is skipped and a changed file replaces its old chunks.

### Query flow

1. User asks a question, optionally filtering by module, week or doc type.
2. Retriever gets top-k chunks (start with k=8) using metadata filters.
3. Prompt builder formats chunks with numbered source labels.
4. Gemini answers using only those sources and cites them as [1], [2] and so on.
5. UI shows the answer plus expandable source snippets (file name, page/slide/timestamp).
6. If retrieval scores are all below a threshold, the bot says the materials don't cover it and offers a general explanation clearly labelled as *not from your materials*.

### Exploration flow (Phase 4)

1. A question is answered from my materials first (normal query flow).
2. If retrieval is weak, or I explicitly choose **Explore** mode, the service may also:
   - use the model's general knowledge (labelled *Not from your materials*),
   - query arXiv / Semantic Scholar (labelled *Academic papers*, with title, authors, year, link).
3. The answer keeps clearly separated source groups: **Your materials**, **General knowledge**, **Papers**.
4. Paper results are shown as a list I can review. Nothing is added to my library until I click **Add to library**, which downloads the PDF (when openly available), ingests it with `doc_type=external_paper` and stores its URL and metadata.
5. *Optional later:* general web search via Gemini's Google Search grounding, only if it's available on my free tier. Off by default.

### Working within free-tier limits

The Gemini free tier has per-minute and per-day request limits, which can change. The system must:

- Retry with exponential backoff on HTTP 429 / `RESOURCE_EXHAUSTED` and show a friendly "limit reached, try again in a moment" message instead of crashing.
- Log every API request in SQLite and show today's usage in the UI sidebar.
- Cache generated summaries, short notes and flashcards in SQLite so they're never regenerated unless I ask.
- Use Gemini's large context window to summarise a whole lecture in one call where it fits, instead of many small calls.
- Batch flashcard and quiz generation (many items per request).

### Privacy note

On the Gemini free tier, prompts and responses may be used by Google to improve its products. Lecture materials are generally fine, but I shouldn't send anything confidential (e.g. unpublished research data, personal information). Embeddings, transcription and storage all stay on my PC.

## 7. Phone and PC access

- **PC:** run `streamlit run src/study_bot/ui/app.py` and open `http://localhost:8501`.
- **Phone on the same Wi-Fi:** run Streamlit with `--server.address 0.0.0.0` and open `http://<PC-local-IP>:8501` on the phone.
- **Phone from anywhere (recommended):** install Tailscale (free Personal plan) on the PC and phone, sign in with the same account, and open `http://<PC-tailscale-name>:8501`. The connection is private and encrypted; nothing is exposed to the public internet. The PC must be on.
- **Simple access protection:** an optional app password (from `.env`) on the Streamlit app, in case someone else uses my network.
- **Mobile-friendly UI:** single-column layouts, large buttons, no wide tables on chat/quiz/flashcard pages; heavy tasks (big uploads, re-indexing) are expected on the PC.
- A short `docs/phone-access.md` guide explains setup step by step.

## 8. Features by phase

### Phase 1: MVP (target: one weekend)
- Ingest PDFs for one module via CLI.
- Chroma + local embeddings.
- Gemini client with retry/backoff and usage logging.
- Q&A with citations in a basic Streamlit chat.
- Config via `.env`.

**Done when:** I can ingest a module's PDFs and get correct, cited answers to 10 test questions.

### Phase 2: All formats, organisation and phone access
- PPTX, DOCX, Markdown/TXT loaders.
- Audio/video transcription with timestamps.
- Module/week/doc-type metadata and UI filters.
- File manager page: list, re-ingest, delete documents; upload through the UI as well as the CLI.
- Phone access: network config, optional app password, mobile-friendly layouts, `docs/phone-access.md`.

### Phase 3: Study features
- Summaries per lecture, week or module (structured: overview, key concepts, definitions, likely exam topics).
- **Exam short notes:** condensed revision notes per module, cached and exportable as Markdown.
- Quiz generation (MCQ + short answer), answer grading with explanations, quiz history in SQLite.
- Flashcards with CSV export for Anki.
- Weak-topic tracking: topics I get wrong get resurfaced.

### Phase 4: Assignment, research and exploration
- Draft critique mode: paste/upload a draft and get feedback against course materials (gaps, unsupported claims, structure, missing concepts). No rewritten paragraphs.
- Research helper: find relevant chunks across all papers, compare how sources treat a topic, suggest structure for a literature review.
- Socratic tutor mode: asks guiding questions instead of giving the answer.
- **Explore mode:** answers that combine my materials and general knowledge, each labelled.
- **Paper finder:** search arXiv and Semantic Scholar, view abstracts, citation counts and links, and add chosen papers to my library.
- **Reading list:** saved papers per module/topic, with status (to read / read / cited).

### Phase 5: Quality and polish
- Evaluation set (`eval/questions.jsonl`): questions with expected source files and key facts.
- Eval script measuring retrieval hit rate and answer faithfulness. Retrieval eval runs fully locally; answer eval runs in small batches to respect free-tier limits.
- Experiments: chunk size, k, hybrid search (BM25 + vector), reranking (local cross-encoder).

## 9. Academic integrity rules (built into prompts)

- The bot explains, quizzes, critiques and plans. It does not produce text intended to be submitted as my own work.
- In critique mode it gives feedback and questions, not rewrites.
- Answers distinguish clearly between "from your materials", "general knowledge" and "academic papers".
- Every external claim links to a real, retrieved source. The bot never invents papers, authors or citations; it only lists papers actually returned by the search APIs.
- External sources are for understanding and finding reading material; I read and cite the original papers myself.

## 10. Costs

Everything is free:

- Embeddings, transcription, vector DB, SQLite, Streamlit: free and local.
- Gemini API: free tier (rate-limited; limits may change, check Google AI Studio).
- arXiv and Semantic Scholar: free (respect rate limits; an optional free Semantic Scholar API key raises limits).
- Tailscale: free Personal plan.
- Building the bot: done with Claude Code via my existing Claude Pro plan.

## 11. Success criteria

- All my modules' materials are ingested and searchable in one place.
- ≥ 90% of eval questions retrieve the correct source in the top 5.
- Answers cite sources correctly and admit when material doesn't cover a question.
- Every listed paper is real and retrievable.
- Works from my phone via Tailscale.
- Runs at zero cost within free-tier limits during normal study use.
- I actually use it weekly for revision.
