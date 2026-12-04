# Free Cloud Deployment Guide

Deploy Study Bot on **Streamlit Community Cloud** (free, no credit card) using
**Supabase** (PostgreSQL) and **Qdrant Cloud** (vectors) for persistent storage.

---

## 1 · Sign up for Supabase (PostgreSQL)

1. Go to **supabase.com** → **Start your project** → sign in with GitHub.
2. Click **New project**, choose your organisation, pick a name (e.g. `study-bot`),
   set a strong database password, choose the region closest to you → **Create new project**.
3. Wait ~2 minutes for provisioning.
4. Go to **Project Settings → Database**.
5. Under **Connection string**, select the **Session pooler** tab, copy the URI
   (looks like `postgresql://postgres.[ref]:[YOUR-PASSWORD]@aws-0-[region].pooler.supabase.com:5432/postgres`).
   Replace `[YOUR-PASSWORD]` with the password you set in step 2.
6. Keep this string — it's your `DATABASE_URL`.

> Tables are created automatically on first run; you don't need to run any SQL.

---

## 2 · Sign up for Qdrant Cloud (vectors)

1. Go to **cloud.qdrant.io** → **Sign up** (GitHub or email, no card).
2. Click **Create cluster** → choose the **Free tier** (1 GB) → pick a region → **Create**.
3. Wait ~1 minute for provisioning.
4. Click your cluster → **API Keys** tab → **Create API Key** → copy the key.
5. The cluster URL is shown on the cluster overview page
   (e.g. `https://abc123.us-east4-0.gcp.cloud.qdrant.io:6333`).
6. Keep both values — they are `QDRANT_URL` and `QDRANT_API_KEY`.

> Collections are created automatically on first ingestion; nothing to configure manually.

---

## 3 · Push your code to GitHub

```
cd "E:\MSc in AI\Study Bot"
git init
git add .
git commit -m "feat: initial Study Bot with cloud storage support"
git remote add origin https://github.com/YOUR-USERNAME/study-bot.git
git push -u origin main
```

Make sure `.env` and `.streamlit/secrets.toml` are **not** committed
(they are already in `.gitignore`).

---

## 4 · Deploy on Streamlit Community Cloud

1. Go to **share.streamlit.io** → sign in with GitHub.
2. Click **New app**.
3. Select your repo, branch (`main`), and set the **Main file path** to
   `src/study_bot/ui/app.py` (or wherever your Streamlit entrypoint is).
4. Click **Advanced settings** → **Secrets** and paste the contents of
   `.streamlit/secrets.toml.example` with your real values filled in:

```toml
GEMINI_API_KEY = "AIza..."
DATABASE_URL = "postgresql://postgres.[ref]:PASSWORD@aws-0-region.pooler.supabase.com:5432/postgres"
QDRANT_URL = "https://abc123.region.gcp.cloud.qdrant.io:6333"
QDRANT_API_KEY = "your-qdrant-key"
EMBEDDING_DIM = "384"
# ... rest of the settings from secrets.toml.example
```

5. Click **Deploy!** — Streamlit installs dependencies from `pyproject.toml`
   and starts the app. First boot takes ~3 minutes (embedding model download).

---

## 5 · Share the app

Once deployed you get a public URL like:
```
https://your-username-study-bot-app-xxxxx.streamlit.app
```

Share it with your Kingston University classmates. Each person registers
their own account; all data is isolated by `user_id` in the shared database.

---

## How the cloud storage works

| Component | Local (default) | Cloud (when env vars set) |
|-----------|----------------|--------------------------|
| Users     | SQLite `data/users.db` | Supabase PostgreSQL (`users` table) |
| Registry  | SQLite `data/study_bot.db` | Supabase PostgreSQL (`pg_*` tables) |
| Chats     | SQLite `data/study_bot.db` | Supabase PostgreSQL (`pg_chats` tables) |
| Vectors   | ChromaDB `data/chroma/` | Qdrant Cloud (per-user collection) |

The app auto-detects which backend to use at startup:
- `DATABASE_URL` set → PostgreSQL for all relational data
- `QDRANT_URL` set → Qdrant for all vector data
- Neither set → local SQLite + ChromaDB (original local-dev behaviour)

---

## Troubleshooting

**App crashes on first boot with a psycopg2 error**
: Check that `DATABASE_URL` is the Session pooler string (port 5432), not the
  Direct connection string (port 5432 on a different host). Make sure the
  password is URL-encoded if it contains special characters.

**Vectors not found after ingesting**
: Confirm `QDRANT_URL` ends with `:6333` and `QDRANT_API_KEY` is correct.
  Each user gets their own collection; check the Qdrant dashboard for a
  collection named `study_bot_<user-id>`.

**Streamlit says "Module not found: psycopg2"**
: `psycopg2-binary` is in `pyproject.toml`. If using an older `requirements.txt`,
  add `psycopg2-binary>=2.9` and `qdrant-client>=1.9` there too.

**Embedding model download is slow on first boot**
: Streamlit Community Cloud caches installed packages but not Hugging Face
  model weights between cold starts. The first ingestion after a cold start
  downloads ~130 MB; subsequent starts reuse the cache.
