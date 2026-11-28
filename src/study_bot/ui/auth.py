"""Multi-user authentication: register, login, and Groq API key setup.

Flow:
    Not logged in  →  login_page()   (login + register tabs)
    Logged in, no Groq key  →  groq_setup_page()
    Logged in, key set  →  app runs normally

Session state keys set here:
    user_id        str   UUID of the authenticated user
    username       str   display name
    groq_api_key   str   user's Groq key (also in DB)
"""

import time

import streamlit as st

from study_bot.users import get_user_store

# ── Full-width override ──────────────────────────────────────────────────────
_CONTAINER_FULLWIDTH = """
<style>
.main .block-container,
[data-testid="stMainBlockContainer"] {
    max-width: 100% !important;
    padding-top: 0 !important;
    padding-left: 0 !important;
    padding-right: 0 !important;
}
header[data-testid="stHeader"] { display: none; }
</style>
"""

# ── Auth page CSS only (no HTML structure — that comes from st.html / st.columns) ──
_AUTH_CSS = """
<link rel="stylesheet"
  href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800;900&display=swap">
<style>
/* ── Full-viewport background ── */
[data-testid="stAppViewContainer"] > [data-testid="stBottom"],
[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(ellipse 65% 55% at 12% 50%, rgba(124,58,237,.28) 0%, transparent 65%),
    radial-gradient(ellipse 50% 42% at 90% 14%, rgba(6,182,212,.18)  0%, transparent 60%),
    radial-gradient(ellipse 40% 35% at 62% 95%, rgba(236,72,153,.12) 0%, transparent 58%),
    #0B0B18 !important;
}

/* ── Header hidden ── */
header[data-testid="stHeader"] { display: none !important; }

/* ── Zero out the main block padding ── */
.main .block-container,
[data-testid="stMainBlockContainer"] {
  max-width: 100% !important;
  padding: 0 !important;
}

/* ── Two-column split layout ── */
/* Remove default Streamlit column gap */
[data-testid="stHorizontalBlock"] {
  gap: 0 !important;
  align-items: stretch !important;
  min-height: 100vh;
}

/* Left column — branding panel */
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {
  border-right: 1px solid rgba(167,139,250,.1) !important;
  background: rgba(11,9,24,.55) !important;
}
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child > div:first-child {
  padding: 3.5rem 3rem !important;
  display: flex !important;
  flex-direction: column !important;
  justify-content: center !important;
  min-height: 100vh !important;
}

/* Right column — form panel */
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child {
  background: rgba(14,12,28,.65) !important;
  backdrop-filter: blur(24px) !important;
}
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child > div:first-child {
  padding: 3rem 2.8rem 2rem !important;
  display: flex !important;
  flex-direction: column !important;
  justify-content: center !important;
  min-height: 100vh !important;
}

/* ── Back button (first tertiary button on the page) ── */
[data-testid="stMainBlockContainer"] > div > [data-testid="element-container"]:first-child button {
  font-size: .82rem !important;
  color: rgba(180,170,220,.5) !important;
  padding: .3rem .65rem !important;
  margin-bottom: .5rem !important;
}
[data-testid="stMainBlockContainer"] > div > [data-testid="element-container"]:first-child button:hover {
  color: #c4b5fd !important;
  background: rgba(124,58,237,.12) !important;
}

/* ── Form input labels ── */
[data-testid="stTextInput"] label p {
  font-size: .8rem !important;
  font-weight: 600 !important;
  color: rgba(200,195,230,.6) !important;
  letter-spacing: .025em !important;
  text-transform: uppercase !important;
  font-family: 'Plus Jakarta Sans', system-ui, sans-serif !important;
}

/* ── Form inputs ── */
[data-testid="stTextInput"] input {
  background: rgba(255,255,255,.04) !important;
  border: 1.5px solid rgba(167,139,250,.16) !important;
  border-radius: 11px !important;
  color: #f0eeff !important;
  font-size: .97rem !important;
  padding: .7rem 1.1rem !important;
  min-height: 48px !important;
  transition: border-color .2s, box-shadow .2s !important;
  font-family: 'Plus Jakarta Sans', system-ui, sans-serif !important;
}
[data-testid="stTextInput"] input:focus {
  border-color: rgba(124,58,237,.7) !important;
  box-shadow: 0 0 0 3px rgba(124,58,237,.15) !important;
}
[data-testid="stTextInput"] input::placeholder {
  color: rgba(200,195,230,.22) !important;
}

/* ── Primary submit button ── */
button[kind="primary"],
[data-testid="stButton"] button[kind="primary"],
[data-testid="stFormSubmitButton"] button[kind="primary"] {
  background: linear-gradient(135deg, #7C3AED 0%, #4F46E5 45%, #0891B2 100%) !important;
  background-size: 200% 200% !important;
  border: none !important;
  border-radius: 12px !important;
  color: #fff !important;
  font-size: 1rem !important;
  font-weight: 700 !important;
  font-family: 'Plus Jakarta Sans', system-ui, sans-serif !important;
  letter-spacing: .015em !important;
  min-height: 50px !important;
  box-shadow: 0 4px 24px rgba(124,58,237,.45) !important;
  animation: auth-btn-grad 4s ease infinite !important;
  transition: transform .18s ease, box-shadow .18s ease !important;
}
button[kind="primary"]:hover,
[data-testid="stButton"] button[kind="primary"]:hover,
[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
  transform: translateY(-2px) !important;
  box-shadow: 0 8px 32px rgba(124,58,237,.65) !important;
}
@keyframes auth-btn-grad {
  0%,100% { background-position: 0% 50%; }
  50%      { background-position: 100% 50%; }
}

/* ── Tabs pill switcher ── */
[data-baseweb="tab-list"] {
  background: rgba(255,255,255,.035) !important;
  border: 1px solid rgba(167,139,250,.14) !important;
  border-radius: 12px !important;
  padding: 4px !important;
  gap: 3px !important;
  border-bottom: 1px solid rgba(167,139,250,.14) !important;
  margin-bottom: 1.4rem !important;
}
[data-baseweb="tab"] {
  background: transparent !important;
  border: none !important; border-bottom: none !important;
  border-radius: 8px !important;
  font-size: .9rem !important; font-weight: 600 !important;
  color: rgba(200,195,230,.45) !important;
  padding: .55rem 1.3rem !important;
  flex: 1 !important;
  transition: background .15s, color .15s !important;
}
[aria-selected="true"][data-baseweb="tab"] {
  background: rgba(124,58,237,.22) !important;
  color: #c4b5fd !important;
  box-shadow: none !important;
}
[data-baseweb="tab-highlight"] { display: none !important; }
[data-baseweb="tab-panel"] {
  background: transparent !important; border: none !important;
  padding: 0 !important; border-radius: 0 !important; animation: none !important;
}

/* ── Caption trust note ── */
[data-testid="stCaptionContainer"] p {
  font-size: .74rem !important;
  color: rgba(160,150,200,.38) !important;
  text-align: center !important;
  margin-top: .9rem !important;
}

/* ── Alerts ── */
[data-testid="stAlert"] {
  border-radius: 11px !important;
  font-size: .86rem !important;
  margin-top: .4rem !important;
}

/* ── Mobile: hide left panel, center card ── */
@media (max-width: 768px) {
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {
    display: none !important;
  }
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child > div:first-child {
    padding: 2.5rem 1.5rem 1.5rem !important;
    min-height: 100vh !important;
    justify-content: flex-start !important;
  }
}
</style>
"""

# ── Landing-page sticky navbar (rendered via st.markdown so href is preserved) ─
_LANDING_NAV = """
<link rel="stylesheet"
  href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@600;700&display=swap">
<style>
.sb-nav { position:sticky; top:0; z-index:1000;
  background:rgba(13,10,30,.88); backdrop-filter:blur(14px);
  border-bottom:1px solid rgba(167,139,250,.12);
  font-family:'Plus Jakarta Sans',system-ui,sans-serif; }
.sb-nav-inner { max-width:960px; margin:0 auto; padding:.4rem 2rem;
  display:flex; align-items:center; justify-content:space-between; }
.sb-nav-logo { height:70px; width:auto; }
.sb-nav-btn {
  display:inline-flex; align-items:center; gap:.4rem;
  background:rgba(124,58,237,.18); border:1px solid rgba(124,58,237,.45);
  color:#A78BFA; border-radius:8px; padding:.42rem 1rem;
  font-size:.82rem; font-weight:600; cursor:pointer; letter-spacing:-.01em;
  text-decoration:none;
  transition:background .15s,border-color .15s,color .15s; }
.sb-nav-btn:hover { background:rgba(124,58,237,.32);
  border-color:rgba(167,139,250,.65); color:#c4b5fd; text-decoration:none; }
</style>
<nav class="sb-nav">
  <div class="sb-nav-inner">
    <img src="./app/static/logo.webp"
         alt="Study Hunter" class="sb-nav-logo">
    <form action="" method="get" style="margin:0;padding:0;display:inline;">
      <input type="hidden" name="auth" value="1">
      <button type="submit" class="sb-nav-btn">&#128272; Login / Register</button>
    </form>
  </div>
</nav>
"""

# ── Landing page HTML ────────────────────────────────────────────────────────
_LANDING_HTML = """
<link rel="stylesheet"
  href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800;900&display=swap">
<style>
* { box-sizing: border-box; }
body, div, p, h1, h2, h3, h4, span, button, a {
  font-family: 'Plus Jakarta Sans', system-ui, sans-serif;
}
:root {
  --bg:      #0D0A1E;
  --bg-card: #13102A;
  --bg-sub:  #181436;
  --fg:      #F0EEFF;
  --fg-2:    #9D90C8;
  --fg-3:    #5E568A;
  --violet:  #7C3AED;
  --v-light: #A78BFA;
  --cyan:    #06B6D4;
  --border:  rgba(167,139,250,.13);
  --bdr-h:   rgba(167,139,250,.32);
  --shadow:  0 4px 28px rgba(0,0,0,.45);
}
.sb-wrap { background:var(--bg); color:var(--fg); padding-bottom:2rem; -webkit-font-smoothing:antialiased; }

/* HERO */
.sb-hero { position:relative; overflow:hidden; padding:4.5rem 2rem 3.5rem; }
.sb-blobs { position:absolute; inset:0; pointer-events:none;
  background:
    radial-gradient(ellipse 60% 65% at 12% 55%, rgba(124,58,237,.35) 0%, transparent 62%),
    radial-gradient(ellipse 50% 40% at 88% 22%, rgba(6,182,212,.22)   0%, transparent 58%),
    radial-gradient(ellipse 38% 32% at 58% 88%, rgba(245,158,11,.13)  0%, transparent 58%); }
.sb-hero-inner { max-width:740px; margin:0 auto; position:relative; z-index:1; text-align:center; }
.sb-eyebrow {
  display:inline-flex; align-items:center; gap:.45rem;
  background:rgba(124,58,237,.17); border:1px solid rgba(124,58,237,.38);
  color:var(--v-light); border-radius:30px; padding:.28rem .9rem; margin-bottom:1.3rem;
  font-size:.7rem; font-weight:700; letter-spacing:.09em; text-transform:uppercase; }
.sb-pulse { width:6px; height:6px; border-radius:50%; background:var(--v-light);
  animation:sb-pulse 2s ease-in-out infinite; }
@keyframes sb-pulse { 0%,100%{opacity:1;transform:scale(1)} 50%{opacity:.4;transform:scale(.7)} }
.sb-hero-inner img { filter:drop-shadow(0 0 28px rgba(124,58,237,.55));
  animation:sb-float 3s ease-in-out infinite; }
@keyframes sb-float { 0%,100%{transform:translateY(0)} 50%{transform:translateY(-10px)} }
.sb-h1 { font-size:clamp(2.2rem,6vw,3.8rem); font-weight:900; line-height:1.04;
  letter-spacing:-.035em; margin:0 0 1rem; color:var(--fg); }
.sb-gt { background:linear-gradient(140deg,#A78BFA 0%,#38BDF8 55%,#F0ABFC 100%);
  -webkit-background-clip:text; -webkit-text-fill-color:transparent; background-clip:text; }
.sb-tagline { font-size:1rem; color:var(--fg-2); max-width:520px; margin:0 auto 2rem; line-height:1.78; }
.sb-badges { display:flex; gap:.55rem; flex-wrap:wrap; justify-content:center; margin-bottom:1rem; }
.sb-bdg { display:inline-flex; align-items:center; gap:.4rem;
  background:rgba(255,255,255,.055); border:1px solid rgba(255,255,255,.1);
  border-radius:30px; padding:.28rem .85rem; font-size:.77rem; font-weight:600; color:var(--fg-2); }
.sb-dot { width:6px; height:6px; border-radius:50%; flex-shrink:0; }

/* SECTIONS */
.sb-sec { padding:3.5rem 2rem; max-width:900px; margin:0 auto; }
.sb-sec-lbl { font-size:.68rem; font-weight:700; letter-spacing:.13em;
  text-transform:uppercase; color:var(--cyan); margin-bottom:.5rem; }
.sb-sec-lbl::before { content:'✦ '; }
.sb-h2 { font-size:clamp(1.7rem,3.5vw,2.4rem); font-weight:800; letter-spacing:-.028em;
  margin:0 0 .6rem; color:var(--fg); }
.sb-sec-sub { font-size:.95rem; color:var(--fg-2); max-width:500px; margin:0 0 2.5rem; line-height:1.75; }

/* FEATURE CARDS */
.sb-cards { display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:1rem; }
.sb-card { background:var(--bg-card); border:1px solid var(--border); border-radius:18px;
  padding:1.4rem; box-shadow:var(--shadow); position:relative; overflow:hidden;
  transition:transform .2s,border-color .2s; }
.sb-card::before { content:''; position:absolute; top:0; left:0; right:0; height:2.5px;
  background:var(--ct,linear-gradient(90deg,#7C3AED,#06B6D4)); border-radius:18px 18px 0 0; }
.sb-card:hover { transform:translateY(-3px); border-color:var(--bdr-h); }
.sb-card-ico { width:46px; height:46px; border-radius:12px;
  display:flex; align-items:center; justify-content:center;
  font-size:1.4rem; margin-bottom:.9rem; }
.sb-card h3 { font-size:1rem; font-weight:700; letter-spacing:-.01em; margin:0 0 .35rem; color:var(--fg); }
.sb-card p  { font-size:.85rem; color:var(--fg-2); margin:0; line-height:1.6; }
.sb-chip { display:inline-block; font-size:.6rem; font-weight:700;
  letter-spacing:.08em; text-transform:uppercase; padding:.18rem .55rem; border-radius:20px; margin-top:.75rem; }

/* HOW IT WORKS */
.sb-steps-band { background:var(--bg-sub); border-top:1px solid var(--border);
  border-bottom:1px solid var(--border); padding:3.5rem 2rem; }
.sb-steps { max-width:900px; margin:0 auto; }
.sb-steps-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:2rem; }
.sb-step-n { width:44px; height:44px; border-radius:14px;
  background:linear-gradient(135deg,var(--violet),#4F46E5); color:#fff;
  font-size:1.1rem; font-weight:800; display:flex; align-items:center; justify-content:center;
  margin-bottom:1rem; box-shadow:0 4px 18px rgba(124,58,237,.42); }
.sb-step h3 { font-size:1rem; font-weight:700; letter-spacing:-.01em; margin:0 0 .35rem; color:var(--fg); }
.sb-step p  { font-size:.85rem; color:var(--fg-2); margin:0; line-height:1.7; }

/* HIGHLIGHTS */
.sb-hls { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:1rem; margin-top:2.5rem; }
.sb-hl { background:var(--bg-card); border:1px solid var(--border); border-radius:14px;
  padding:1.1rem; display:flex; align-items:flex-start; gap:.85rem; }
.sb-hl-ico { width:38px; height:38px; border-radius:10px;
  display:flex; align-items:center; justify-content:center; font-size:1.2rem; flex-shrink:0; }
.sb-hl h4 { font-size:.9rem; font-weight:700; margin:0 0 .2rem; color:var(--fg); }
.sb-hl p  { font-size:.78rem; color:var(--fg-2); margin:0; line-height:1.55; }

/* TECH CHIPS */
.sb-tech { background:var(--bg-sub); border-top:1px solid var(--border); padding:1.25rem 2rem; }
.sb-chips { max-width:900px; margin:0 auto; display:flex; flex-wrap:wrap;
  gap:.6rem; align-items:center; justify-content:center; }
.sb-powered { font-size:.68rem; font-weight:700; letter-spacing:.1em;
  text-transform:uppercase; color:var(--fg-3); flex-basis:100%; text-align:center; margin-bottom:.3rem; }
.sb-tch { display:flex; align-items:center; gap:.42rem;
  background:var(--bg-card); border:1px solid var(--border);
  border-radius:30px; padding:.38rem .9rem; font-size:.85rem; font-weight:600; color:var(--fg-2); }
.sb-tch-d { width:8px; height:8px; border-radius:50%; flex-shrink:0; }
.sb-tch-link { text-decoration:none; transition:border-color .15s,color .15s; }
.sb-tch-link:hover { border-color:rgba(124,58,237,.6); color:#A78BFA; text-decoration:none; }

/* CTA BUTTON */
.sb-cta-btn {
  display:inline-flex; align-items:center; gap:.55rem;
  background:linear-gradient(135deg,#7C3AED,#06B6D4); color:#fff;
  border:none; border-radius:14px; padding:.85rem 2rem;
  font-size:1rem; font-weight:700; font-family:'Plus Jakarta Sans',system-ui,sans-serif;
  cursor:pointer; margin-top:1.5rem;
  box-shadow:0 6px 28px rgba(124,58,237,.45);
  transition:transform .18s,box-shadow .18s; letter-spacing:-.01em; }
.sb-cta-btn:hover { transform:translateY(-2px); box-shadow:0 10px 36px rgba(124,58,237,.6); }
.sb-cta-btn:active { transform:translateY(0); }

/* AUTH HEADING */
.sb-pw-band { text-align:center; padding:3rem 2rem 1.5rem; position:relative; }
.sb-pw-band::before { content:''; position:absolute; inset:0; pointer-events:none;
  background:radial-gradient(ellipse 70% 50% at 50% 50%,rgba(124,58,237,.2) 0%,transparent 70%); }
.sb-pw-title { font-size:1.5rem; font-weight:800; letter-spacing:-.025em;
  margin:0 0 .5rem; position:relative; color:var(--fg); }
.sb-pw-sub { font-size:.9rem; color:var(--fg-2); margin:0; position:relative; }

@media (prefers-reduced-motion:reduce) {
  .sb-pulse,.sb-hero-inner img { animation:none; }
  .sb-card { transition:none; }
}
</style>

<div class="sb-wrap">

<!-- HERO -->
<div class="sb-hero">
  <div class="sb-blobs" aria-hidden="true"></div>
  <div class="sb-hero-inner">
    <div class="sb-eyebrow">
      <span class="sb-pulse" aria-hidden="true"></span>
      Your AI-powered study companion
    </div>
    <img src="./app/static/logo.webp"
         alt="Study Hunter" style="height:90px;width:auto;margin-bottom:.5rem;object-fit:contain;">
    <h1 class="sb-h1">Study smarter,<br><span class="sb-gt">not harder</span></h1>
    <p class="sb-tagline">
      An AI-powered companion that reads your lecture slides, answers questions with citations,
      quizzes you, summarises notes, and critiques your essays — all running locally.
    </p>
    <div class="sb-badges">
      <span class="sb-bdg"><span class="sb-dot" style="background:#22C55E"></span>Free (Groq)</span>
      <span class="sb-bdg"><span class="sb-dot" style="background:#7C3AED"></span>Your own data</span>
      <span class="sb-bdg"><span class="sb-dot" style="background:#06B6D4"></span>RAG-powered</span>
      <span class="sb-bdg"><span class="sb-dot" style="background:#F59E0B"></span>Cited answers</span>
    </div>
  </div>
</div>

<!-- FEATURES -->
<div class="sb-sec">
  <div class="sb-sec-lbl">Features</div>
  <h2 class="sb-h2">Eight tools, one study app</h2>
  <p class="sb-sec-sub">Upload your materials once and use them across every study mode.</p>
  <div class="sb-cards">
    <div class="sb-card" style="--ct:linear-gradient(90deg,#7C3AED,#4F46E5)">
      <div class="sb-card-ico" style="background:rgba(124,58,237,.18)">💬</div>
      <h3>Smart Chat</h3>
      <p>Ask anything from your lecture slides. Every answer is cited by source.</p>
      <span class="sb-chip" style="background:rgba(124,58,237,.2);color:#a78bfa">RAG-powered</span>
    </div>
    <div class="sb-card" style="--ct:linear-gradient(90deg,#F59E0B,#FB923C)">
      <div class="sb-card-ico" style="background:rgba(245,158,11,.18)">❓</div>
      <h3>Auto Quiz</h3>
      <p>Generate multiple-choice and free-response questions on any topic in your notes.</p>
      <span class="sb-chip" style="background:rgba(245,158,11,.2);color:#fbbf24">Exam prep</span>
    </div>
    <div class="sb-card" style="--ct:linear-gradient(90deg,#EC4899,#A78BFA)">
      <div class="sb-card-ico" style="background:rgba(236,72,153,.18)">🃏</div>
      <h3>Flashcards</h3>
      <p>AI-generated term/definition pairs built straight from your uploaded slides.</p>
      <span class="sb-chip" style="background:rgba(236,72,153,.2);color:#f9a8d4">Active recall</span>
    </div>
    <div class="sb-card" style="--ct:linear-gradient(90deg,#06B6D4,#0EA5E9)">
      <div class="sb-card-ico" style="background:rgba(6,182,212,.18)">📝</div>
      <h3>Summarise</h3>
      <p>Turn any module's lectures and PDFs into a concise, structured summary.</p>
      <span class="sb-chip" style="background:rgba(6,182,212,.2);color:#67e8f9">Concise notes</span>
    </div>
    <div class="sb-card" style="--ct:linear-gradient(90deg,#22C55E,#10B981)">
      <div class="sb-card-ico" style="background:rgba(34,197,94,.18)">✍️</div>
      <h3>Essay Critique</h3>
      <p>Structured feedback on argument quality, evidence use, and academic clarity.</p>
      <span class="sb-chip" style="background:rgba(34,197,94,.2);color:#86efac">Writing feedback</span>
    </div>
    <div class="sb-card" style="--ct:linear-gradient(90deg,#F59E0B,#EC4899)">
      <div class="sb-card-ico" style="background:rgba(236,72,153,.15)">📄</div>
      <h3>Paper Finder</h3>
      <p>Search arXiv and Semantic Scholar. Import PDFs directly into your notes library.</p>
      <span class="sb-chip" style="background:rgba(245,158,11,.2);color:#fde68a">arXiv · Semantic Scholar</span>
    </div>
  </div>
  <div class="sb-hls">
    <div class="sb-hl">
      <div class="sb-hl-ico" style="background:rgba(34,197,94,.15)">🔒</div>
      <div><h4>Your data, private</h4><p>Your materials are never shared with other users.</p></div>
    </div>
    <div class="sb-hl">
      <div class="sb-hl-ico" style="background:rgba(245,158,11,.15)">🆓</div>
      <div><h4>Free to use</h4><p>Bring your own Groq key — no credit card, no cost.</p></div>
    </div>
    <div class="sb-hl">
      <div class="sb-hl-ico" style="background:rgba(124,58,237,.15)">🌐</div>
      <div><h4>Web-augmented</h4><p>Toggle Wikipedia + papers alongside your notes.</p></div>
    </div>
  </div>
</div>

<!-- HOW IT WORKS -->
<div class="sb-steps-band">
  <div class="sb-steps">
    <div class="sb-sec-lbl">How it works</div>
    <h2 class="sb-h2">From files to mastery in three steps</h2>
    <p class="sb-sec-sub">Create a free account, add your API key, and start studying.</p>
    <div class="sb-steps-grid">
      <div class="sb-step">
        <div class="sb-step-n">1</div>
        <h3>Create your account</h3>
        <p>Register with a username and password. Takes 10 seconds — no email required.</p>
      </div>
      <div class="sb-step">
        <div class="sb-step-n">2</div>
        <h3>Add your Groq key</h3>
        <p>Grab a free key from console.groq.com and paste it in. Your key, your quota.</p>
      </div>
      <div class="sb-step">
        <div class="sb-step-n">3</div>
        <h3>Upload &amp; study</h3>
        <p>Drop in your lecture slides and PDFs, then chat, quiz, flashcard, and critique.</p>
      </div>
    </div>
  </div>
</div>

<!-- ATTRIBUTION -->
<div class="sb-tech">
  <div class="sb-chips">
    <span class="sb-powered">Developed by</span>
    <a href="https://astraleon-tech.netlify.app/" target="_blank" class="sb-tch sb-tch-link">
      <span class="sb-tch-d" style="background:linear-gradient(135deg,#7C3AED,#06B6D4)"></span>
      Astraleon Tech
    </a>
  </div>
</div>

</div>
"""

# ── Constants ─────────────────────────────────────────────────────────────────
_MAX_ATTEMPTS = 5
_LOCKOUT_SECONDS = 60
_FAIL_DELAY = 1.0


def _lockout_remaining() -> float:
    return max(0.0, st.session_state.get("_pw_lockout_until", 0.0) - time.time())


# ── Auth form (separate card page) ───────────────────────────────────────────

def _auth_form() -> None:
    """Polished sign-in / register page with split branding panel."""
    st.html(_AUTH_CSS)

    locked = _lockout_remaining()
    if locked > 0:
        st.error(f"Too many failed attempts. Try again in **{int(locked) + 1}s**.", icon="🔒")
        time.sleep(1)
        st.rerun()

    # Back button — top-left, small tertiary
    if st.button("← Back to home", type="tertiary", key="auth_back"):
        st.session_state.pop("_show_auth", None)
        st.rerun()

    left_col, right_col = st.columns([1.1, 0.9])

    # ── Left: branding (HTML only, no Streamlit widgets) ─────────────────────
    with left_col:
        st.html("""
<div style="font-family:'Plus Jakarta Sans',system-ui,sans-serif">
  <img src="./app/static/logo.webp"
    style="height:68px;width:68px;object-fit:contain;border-radius:18px;
           margin-bottom:1.4rem;filter:drop-shadow(0 0 24px rgba(124,58,237,.6));display:block">

  <div style="font-size:1.9rem;font-weight:900;letter-spacing:-.035em;margin:0 0 .45rem;
    background:linear-gradient(140deg,#A78BFA 0%,#38BDF8 60%,#F0ABFC 100%);
    -webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text">
    Study Hunter
  </div>
  <p style="font-size:.95rem;color:rgba(220,215,255,.5);margin:0 0 2.2rem;line-height:1.75;max-width:340px">
    Your AI-powered study companion — chat, quiz, flashcard and summarise directly from your lecture materials.
  </p>

  <div style="display:flex;flex-direction:column;gap:.9rem">
    <div style="display:flex;align-items:flex-start;gap:.85rem">
      <div style="width:38px;height:38px;border-radius:11px;flex-shrink:0;
        background:rgba(124,58,237,.18);display:flex;align-items:center;justify-content:center;font-size:1.1rem">💬</div>
      <div>
        <div style="font-size:.9rem;font-weight:700;color:#e2deff;margin:0 0 .12rem">Smart Chat with citations</div>
        <div style="font-size:.79rem;color:rgba(200,195,230,.42);line-height:1.5">Ask anything from your slides — every answer cites the source.</div>
      </div>
    </div>
    <div style="display:flex;align-items:flex-start;gap:.85rem">
      <div style="width:38px;height:38px;border-radius:11px;flex-shrink:0;
        background:rgba(245,158,11,.18);display:flex;align-items:center;justify-content:center;font-size:1.1rem">🧠</div>
      <div>
        <div style="font-size:.9rem;font-weight:700;color:#e2deff;margin:0 0 .12rem">AI-generated quizzes</div>
        <div style="font-size:.79rem;color:rgba(200,195,230,.42);line-height:1.5">MCQ and free-response questions drawn from your notes.</div>
      </div>
    </div>
    <div style="display:flex;align-items:flex-start;gap:.85rem">
      <div style="width:38px;height:38px;border-radius:11px;flex-shrink:0;
        background:rgba(236,72,153,.18);display:flex;align-items:center;justify-content:center;font-size:1.1rem">🃏</div>
      <div>
        <div style="font-size:.9rem;font-weight:700;color:#e2deff;margin:0 0 .12rem">Spaced-repetition flashcards</div>
        <div style="font-size:.79rem;color:rgba(200,195,230,.42);line-height:1.5">SM-2 algorithm adapts to what you need most.</div>
      </div>
    </div>
    <div style="display:flex;align-items:flex-start;gap:.85rem">
      <div style="width:38px;height:38px;border-radius:11px;flex-shrink:0;
        background:rgba(6,182,212,.18);display:flex;align-items:center;justify-content:center;font-size:1.1rem">📊</div>
      <div>
        <div style="font-size:.9rem;font-weight:700;color:#e2deff;margin:0 0 .12rem">Progress tracking &amp; streaks</div>
        <div style="font-size:.79rem;color:rgba(200,195,230,.42);line-height:1.5">Weak topics, score trends and daily study streaks.</div>
      </div>
    </div>
  </div>

  <div style="height:1px;background:rgba(167,139,250,.1);margin:2rem 0"></div>
  <div style="display:flex;gap:.5rem;flex-wrap:wrap">
    <span style="display:inline-flex;align-items:center;gap:.3rem;
      background:rgba(124,58,237,.12);border:1px solid rgba(124,58,237,.22);
      border-radius:20px;padding:.22rem .65rem;font-size:.7rem;font-weight:600;color:#A78BFA">🆓 Free with Groq</span>
    <span style="display:inline-flex;align-items:center;gap:.3rem;
      background:rgba(124,58,237,.12);border:1px solid rgba(124,58,237,.22);
      border-radius:20px;padding:.22rem .65rem;font-size:.7rem;font-weight:600;color:#A78BFA">🔒 Local data</span>
    <span style="display:inline-flex;align-items:center;gap:.3rem;
      background:rgba(124,58,237,.12);border:1px solid rgba(124,58,237,.22);
      border-radius:20px;padding:.22rem .65rem;font-size:.7rem;font-weight:600;color:#A78BFA">📚 Any subject</span>
    <span style="display:inline-flex;align-items:center;gap:.3rem;
      background:rgba(124,58,237,.12);border:1px solid rgba(124,58,237,.22);
      border-radius:20px;padding:.22rem .65rem;font-size:.7rem;font-weight:600;color:#A78BFA">⚡ Fast LLM</span>
  </div>
</div>
""")

    # ── Right: auth form ──────────────────────────────────────────────────────
    with right_col:
        # Form header
        st.html("""
<div style="font-family:'Plus Jakarta Sans',system-ui,sans-serif;margin-bottom:1.5rem">
  <div style="width:50px;height:50px;border-radius:14px;margin-bottom:1rem;
    background:linear-gradient(135deg,rgba(124,58,237,.22),rgba(6,182,212,.12));
    border:1px solid rgba(124,58,237,.28);display:flex;align-items:center;justify-content:center;font-size:1.4rem">
    🔑
  </div>
  <div style="font-size:1.5rem;font-weight:800;letter-spacing:-.025em;color:#f0eeff;margin:0 0 .3rem">
    Welcome back
  </div>
  <div style="font-size:.88rem;color:rgba(200,195,230,.45);margin:0">
    Sign in or create a new account to continue.
  </div>
</div>
""")

        tab_login, tab_register = st.tabs(["Sign in", "Create account"])

        # ── Login tab ─────────────────────────────────────────────────────────
        with tab_login:
            with st.form("login_form"):
                uname = st.text_input("Username", placeholder="your username",
                                      label_visibility="visible")
                pwd   = st.text_input("Password", type="password",
                                      placeholder="your password",
                                      label_visibility="visible")
                submitted = st.form_submit_button("Sign in →", type="primary",
                                                   use_container_width=True)
            if submitted:
                time.sleep(_FAIL_DELAY)
                store = get_user_store()
                user = store.authenticate(uname, pwd)
                if user:
                    st.session_state.user_id      = user.id
                    st.session_state.username     = user.username
                    st.session_state.groq_api_key = user.groq_api_key
                    st.session_state.pop("_pw_attempts", None)
                    st.session_state.pop("_pw_lockout_until", None)
                    st.session_state.pop("_show_auth", None)
                    st.rerun()
                else:
                    count = st.session_state.get("_pw_attempts", 0) + 1
                    st.session_state["_pw_attempts"] = count
                    if count >= _MAX_ATTEMPTS:
                        st.session_state["_pw_lockout_until"] = time.time() + _LOCKOUT_SECONDS
                        st.session_state["_pw_attempts"] = 0
                        st.rerun()
                    st.error("Incorrect username or password.", icon="🔑")

        # ── Register tab ──────────────────────────────────────────────────────
        with tab_register:
            with st.form("register_form"):
                new_uname = st.text_input("Choose a username",
                                          placeholder="e.g. alice123")
                new_pwd   = st.text_input("Choose a password", type="password",
                                          placeholder="at least 8 characters")
                new_pwd2  = st.text_input("Confirm password", type="password",
                                          placeholder="same password again")
                reg_btn = st.form_submit_button("Create account →", type="primary",
                                                 use_container_width=True)
            if reg_btn:
                if len(new_uname.strip()) < 3:
                    st.error("Username must be at least 3 characters.")
                elif len(new_pwd) < 8:
                    st.error("Password must be at least 8 characters.")
                elif new_pwd != new_pwd2:
                    st.error("Passwords don't match.")
                else:
                    store = get_user_store()
                    user = store.register(new_uname.strip(), new_pwd)
                    if user:
                        st.session_state.user_id      = user.id
                        st.session_state.username     = user.username
                        st.session_state.groq_api_key = ""
                        st.session_state.pop("_show_auth", None)
                        st.success(f"Account created! Welcome, **{user.username}** 🎉")
                        time.sleep(0.8)
                        st.rerun()
                    else:
                        st.error(f"The username **{new_uname.strip()!r}** is already taken.")

        st.caption("🔒 Passwords are hashed with scrypt and never stored in plain text.")


# ── Landing page (public) ─────────────────────────────────────────────────────

def login_page() -> None:
    """Landing page with a Login / Register button that switches to the auth form."""
    # HTML navbar button sets ?auth=1; session state handles back-button flow
    if st.query_params.get("auth") or st.session_state.get("_show_auth"):
        st.query_params.clear()
        st.session_state["_show_auth"] = True
        _auth_form()
        return

    st.markdown(_CONTAINER_FULLWIDTH, unsafe_allow_html=True)
    st.markdown(_LANDING_NAV, unsafe_allow_html=True)
    st.html(_LANDING_HTML)


# ── Groq key setup page ───────────────────────────────────────────────────────

def groq_setup_page() -> None:
    """Shown after first login when the user has no Groq API key yet."""
    st.markdown(_CONTAINER_FULLWIDTH, unsafe_allow_html=True)

    username = st.session_state.get("username", "")
    st.markdown(f"""
<style>
.gq-wrap {{
  max-width: 560px;
  margin: 3rem auto 2rem;
  padding: 0 1.5rem;
  font-family: 'Plus Jakarta Sans', system-ui, sans-serif;
}}
.gq-greeting {{
  font-size: 1.75rem;
  font-weight: 700;
  color: #A78BFA;
  margin: 0 0 .35rem;
}}
.gq-sub {{
  font-size: .97rem;
  color: #9ca3b8;
  margin: 0 0 2rem;
}}
.gq-card {{
  background: rgba(22,23,34,.85);
  border: 1px solid rgba(167,139,250,.15);
  border-radius: 16px;
  padding: 1.75rem 2rem;
  margin-bottom: 1.25rem;
}}
.gq-card-title {{
  font-size: 1.05rem;
  font-weight: 700;
  color: #e2e2ef;
  margin: 0 0 1.1rem;
  display: flex;
  align-items: center;
  gap: .55rem;
}}
.gq-steps {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: .75rem;
}}
.gq-step {{
  display: flex;
  align-items: flex-start;
  gap: .85rem;
  font-size: .9rem;
  color: #c4c4d9;
  line-height: 1.5;
}}
.gq-num {{
  flex-shrink: 0;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: rgba(124,58,237,.25);
  border: 1px solid rgba(124,58,237,.4);
  color: #A78BFA;
  font-size: .78rem;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.gq-steps a {{
  color: #A78BFA;
  text-decoration: none;
  font-weight: 600;
}}
.gq-steps a:hover {{ text-decoration: underline; }}
.gq-badge-row {{
  display: flex;
  align-items: center;
  gap: .6rem;
  margin-top: 1.1rem;
  padding-top: 1.1rem;
  border-top: 1px solid rgba(167,139,250,.1);
  flex-wrap: wrap;
}}
.gq-badge {{
  display: inline-flex;
  align-items: center;
  gap: .35rem;
  background: rgba(124,58,237,.12);
  border: 1px solid rgba(124,58,237,.25);
  border-radius: 20px;
  padding: .28rem .75rem;
  font-size: .76rem;
  font-weight: 600;
  color: #A78BFA;
}}
.gq-label {{
  font-size: .82rem;
  font-weight: 600;
  color: #c4c4d9;
  letter-spacing: .02em;
  margin-bottom: .5rem;
}}
</style>
<div class="gq-wrap">
  <p class="gq-greeting">👋 Welcome, {username}!</p>
  <p class="gq-sub">One quick step before you dive in — add your free Groq API key.</p>

  <div class="gq-card">
    <div class="gq-card-title">🔑 How to get your free Groq key</div>
    <ol class="gq-steps">
      <li class="gq-step">
        <span class="gq-num">1</span>
        <span>Go to <a href="https://console.groq.com" target="_blank">console.groq.com</a> and sign up — no credit card needed</span>
      </li>
      <li class="gq-step">
        <span class="gq-num">2</span>
        <span>Click <strong style="color:#e2e2ef">API Keys → Create API Key</strong></span>
      </li>
      <li class="gq-step">
        <span class="gq-num">3</span>
        <span>Copy the key and paste it in the box below</span>
      </li>
    </ol>
    <div class="gq-badge-row">
      <span style="font-size:.78rem;color:#6b7280;font-weight:600;">Why Groq?</span>
      <span class="gq-badge">⚡ 30 req/min</span>
      <span class="gq-badge">📦 200K tokens/day</span>
      <span class="gq-badge">💸 Always free</span>
    </div>
  </div>
</div>
""", unsafe_allow_html=True)

    with st.form("groq_key_form"):
        key_input = st.text_input(
            "Your Groq API key",
            placeholder="gsk_...",
            type="password",
            help="Starts with gsk_ — get it from console.groq.com",
        )
        save_btn = st.form_submit_button("✅ Save key and continue", type="primary",
                                          use_container_width=True)

    if save_btn:
        key = key_input.strip()
        if not key.startswith("gsk_") or len(key) < 20:
            st.error("That doesn't look like a valid Groq key (should start with `gsk_`).")
        else:
            store = get_user_store()
            store.save_groq_key(st.session_state.user_id, key)
            st.session_state.groq_api_key = key
            st.success("Key saved! Loading your study space…")
            time.sleep(0.6)
            st.rerun()

    st.divider()
    username = st.session_state.get("username", "")
    col_user, col_signout = st.columns([3, 1])
    col_user.caption(f"Signed in as **{username}**")
    if col_signout.button("Sign out", type="secondary", use_container_width=True):
        _logout()


# ── Session helpers ───────────────────────────────────────────────────────────

def needs_login() -> bool:
    return not st.session_state.get("user_id")


def needs_groq_key() -> bool:
    return not st.session_state.get("groq_api_key", "").strip()


def _logout() -> None:
    for key in ("user_id", "username", "groq_api_key", "authenticated"):
        st.session_state.pop(key, None)
    st.rerun()


def logout_button() -> None:
    """Render user profile card + sign-out at the bottom of the sidebar."""
    from study_bot.ui.layout import get_user_container  # local import avoids circular at module level

    username = st.session_state.get("username", "")
    initials = username[:2].upper() if len(username) >= 2 else (username[:1].upper() or "?")

    container = get_user_container()
    usage = container.registry.usage_today()
    limit = container.settings.llm_daily_request_warning
    usage_pct = min(usage.requests / limit * 100, 100) if limit else 0
    bar_color = "#ef4444" if usage_pct >= 90 else "#f59e0b" if usage_pct >= 70 else "#4ade80"
    status_text = "⚠️ Near limit" if usage_pct >= 90 else "🟡 Moderate use" if usage_pct >= 70 else "✅ Good standing"
    rl_note = f"  · {usage.rate_limited} rate-limited" if usage.rate_limited else ""

    st.sidebar.divider()
    st.sidebar.markdown(f"""
<style>
.sb-prof-card{{padding:.35rem 0 .5rem}}
.sb-prof-row{{display:flex;align-items:center;gap:.65rem;margin-bottom:.7rem}}
.sb-avi{{width:36px;height:36px;border-radius:50%;
  background:linear-gradient(135deg,#7C3AED,#06B6D4);
  display:flex;align-items:center;justify-content:center;
  font-size:.82rem;font-weight:700;color:#fff;flex-shrink:0;
  border:2px solid rgba(167,139,250,.3)}}
.sb-uname{{font-weight:700;font-size:.9rem;color:var(--text-color,#e2e2ef);line-height:1.2}}
.sb-ustatus{{font-size:.73rem;color:#8b90a8;margin-top:.1rem}}
.sb-tok-head{{display:flex;justify-content:space-between;align-items:center;margin-bottom:.28rem}}
.sb-tok-lbl{{font-size:.73rem;color:#8b90a8}}
.sb-tok-val{{font-size:.73rem;font-weight:600;color:{bar_color}}}
.sb-bar{{height:4px;border-radius:2px;background:rgba(255,255,255,.08);overflow:hidden;margin-bottom:.3rem}}
.sb-bar-fill{{height:4px;background:{bar_color};width:{usage_pct:.0f}%;border-radius:2px}}
.sb-tok-sub{{font-size:.68rem;color:#6b7080}}
</style>
<div class="sb-prof-card">
  <div class="sb-prof-row">
    <div class="sb-avi">{initials}</div>
    <div>
      <div class="sb-uname">{username}</div>
      <div class="sb-ustatus">{status_text}</div>
    </div>
  </div>
  <div class="sb-tok-head">
    <span class="sb-tok-lbl">⚡ Groq requests today</span>
    <span class="sb-tok-val">{usage.requests} / {limit}</span>
  </div>
  <div class="sb-bar"><div class="sb-bar-fill"></div></div>
  <div class="sb-tok-sub">{usage_pct:.0f}% of daily limit used{rl_note}</div>
</div>
""", unsafe_allow_html=True)

    st.sidebar.page_link("pages/9_Settings.py", label="Settings · password & API key", icon="⚙️")
    if st.sidebar.button("Sign out", icon=":material/logout:", type="tertiary", use_container_width=True):
        _logout()


# ── Legacy compat ─────────────────────────────────────────────────────────────

def needs_auth() -> bool:
    return needs_login()


def require_password() -> None:
    if needs_login():
        login_page()
        st.stop()
