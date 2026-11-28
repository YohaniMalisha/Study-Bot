"""User guide: how to get a Groq key, upload materials, and use each feature."""

import streamlit as st

from study_bot.ui.layout import page_header

page_header("📖", "User Guide", "Everything you need to get started with Study Hunter")

st.markdown("""
## 1 · Get your free Groq API key

Study Hunter uses **Groq** as its AI engine — it's completely free and requires no credit card.

1. Open **[console.groq.com](https://console.groq.com)** in a new tab
2. Sign up with Google or email (takes < 1 minute)
3. Click **API Keys** in the left sidebar
4. Click **Create API Key**, give it a name, and copy it
5. Paste it in **Settings → API Key** (sidebar → ⚙ Settings)

> **Free tier limits:** 30 requests / minute · 200 K tokens / day
> That's plenty for a full study session. The counter resets at midnight UTC.
""")

st.divider()

st.markdown("""
## 2 · Upload your study materials

Go to **Files** (sidebar → 📁 Files).

Supported formats:
| Format | What gets extracted |
|--------|---------------------|
| PDF | Text and page numbers |
| PowerPoint (.pptx) | Slide text and titles |
| Word (.docx) | Paragraphs |
| MP4 / MP3 | Audio transcript (runs locally, no API) |
| Images (.png, .jpg) | Text via OCR |

**Tips:**
- Organise by module — give each file a module label when uploading so you can filter later
- Uploading the same file twice is safe (it detects duplicates by hash)
- Transcription is slow for long videos — leave it running in the background
""")

st.divider()

st.markdown("""
## 3 · Features at a glance

### 💬 Chat
Ask any question about your uploaded materials. Answers include numbered citations like **[1]**, **[2]**
that link back to the exact slide or page. Toggle **Web sources** to also pull in Wikipedia articles
and academic papers (clearly labelled **[W1]**, **[W2]**).

**Socratic mode** (toggle in the sidebar): instead of giving you the answer, the bot guides you
with questions — great for active recall before an exam.

---

### 🧠 Quiz
Generates multiple-choice or short-answer questions from any module. After you answer, it
explains why each option is right or wrong.

---

### 🃏 Flashcards
Produces term → definition pairs. Step through them one at a time, or shuffle the deck.
Mark cards you've learned to skip them next time.

---

### 📝 Summarise
Condenses a whole module's lectures into a structured outline. Good for the night before an exam.

---

### ✍️ Essay Critique
Paste your draft essay. The bot gives structured feedback on:
- Argument clarity and structure
- Use of evidence and citations
- Academic writing style
- Gaps and missing points

> **Academic integrity:** Study Hunter will critique and guide but will never rewrite your essay
> for you or produce text you could submit as your own work.

---

### 📄 Paper Finder
Search **arXiv** and **Semantic Scholar** by keyword or topic. Click **Add to library** on any
result to download the PDF and ingest it into your materials.

---

### 📌 Reading List
Papers you've saved but not yet added to your library appear here. Annotate them with notes
and move them to the library when you're ready.
""")

st.divider()

st.markdown("""
## 4 · Change your Groq key or password

Open **⚙ Settings** from the sidebar. You can:
- Update your Groq API key
- Change your account password
""")

st.divider()

st.markdown("""
## 5 · Privacy note

- Your uploaded files and chat history are stored **only on this server** — they are never
  shared with other users.
- Groq processes your questions and retrieved text snippets to generate answers. On the free
  tier, Groq may use prompts to improve its models — avoid uploading confidential material.
- Passwords are hashed with **scrypt** and never stored in plain text.
""")
