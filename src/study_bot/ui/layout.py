"""Shared UI helpers: cached app components, styling, sidebar, and source rendering."""

from pathlib import Path

import streamlit as st

from study_bot.container import Container
from study_bot.models import SourceRef, WebSourceRef
from study_bot.retrieval.retriever import SearchFilters
from study_bot.services.chats import module_title

ALL_MODULES = "All modules"
STYLE_FILE = Path(__file__).parent / "style.css"


@st.cache_resource
def get_container(user_id: str = "", groq_api_key: str = "") -> Container:
    """One Container per (user_id) — heavy objects load only once per user."""
    return Container(user_id=user_id, groq_api_key=groq_api_key)


@st.cache_data(show_spinner=False)
def _read_style() -> str:
    """Cache CSS on disk so repeated page loads don't re-read the file."""
    return STYLE_FILE.read_text(encoding="utf-8")


_SECURITY_META = """
<meta http-equiv="X-Frame-Options" content="DENY">
<meta http-equiv="X-Content-Type-Options" content="nosniff">
<meta name="referrer" content="strict-origin-when-cross-origin">
"""


_MOBILE_NAV_HTML = """
<div class="sh-mobile-nav" id="sh-mob-nav">
  <a href="/Chat"        class="sh-nav-link"><span class="sh-nav-icon">💬</span>Chat</a>
  <a href="/Files"       class="sh-nav-link"><span class="sh-nav-icon">📁</span>Files</a>
  <a href="/Quiz"        class="sh-nav-link"><span class="sh-nav-icon">🧠</span>Quiz</a>
  <a href="/Flashcards"  class="sh-nav-link"><span class="sh-nav-icon">🃏</span>Cards</a>
  <a href="/Progress"    class="sh-nav-link"><span class="sh-nav-icon">📊</span>Progress</a>
</div>
<script>
(function(){
  var path = window.location.pathname.replace(/\\/$/, '').split('/').pop() || 'Chat';
  document.querySelectorAll('.sh-nav-link').forEach(function(a){
    var dest = a.getAttribute('href').replace('/','');
    if(dest.toLowerCase() === path.toLowerCase()) a.classList.add('active');
  });
})();
</script>
"""


def inject_style() -> None:
    """CSS layer on top of the theme, plus basic security meta tags."""
    st.html(f"<style>{_read_style()}</style>{_SECURITY_META}{_MOBILE_NAV_HTML}")


_PAGE_HEADER_CSS = """
<style>
.sb-ph{text-align:center;padding:2.2rem 1rem 1.6rem;margin-bottom:.6rem}
.sb-ph-icon{
  font-size:1.9rem;line-height:1;display:inline-flex;align-items:center;
  justify-content:center;width:52px;height:52px;
  background:linear-gradient(135deg,rgba(124,58,237,.15),rgba(6,182,212,.12));
  border:1px solid rgba(124,58,237,.28);border-radius:14px;
  margin-bottom:.85rem;
  animation:sb-ph-pop .35s cubic-bezier(.34,1.56,.64,1) both;
}
@keyframes sb-ph-pop{
  from{opacity:0;transform:scale(.7) translateY(6px)}
  to  {opacity:1;transform:scale(1) translateY(0)}
}
.sb-ph-title{
  font-size:1.5rem;font-weight:700;letter-spacing:-.02em;
  background:linear-gradient(135deg,#a78bfa 0%,#38bdf8 100%);
  -webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;
  margin:0 0 .35rem;
  animation:sb-ph-fadein .3s .1s ease both;
}
.sb-ph-sub{
  font-size:.85rem;color:#8b90a8;margin:0;line-height:1.55;
  max-width:520px;margin-inline:auto;
  animation:sb-ph-fadein .3s .18s ease both;
}
@keyframes sb-ph-fadein{
  from{opacity:0;transform:translateY(5px)}
  to  {opacity:1;transform:translateY(0)}
}
.sb-ph-divider{
  border:none;border-top:1px solid rgba(255,255,255,.07);
  margin:.2rem auto 0;max-width:480px;
  animation:sb-ph-fadein .3s .25s ease both;
}
</style>
"""


def no_materials_banner(feature: str = "this feature") -> None:
    """Full-page prompt shown when the user has no uploaded materials."""
    st.html(f"""
<style>
.nm-wrap{{max-width:480px;margin:3rem auto;text-align:center;padding:0 1rem}}
.nm-icon{{font-size:2.5rem;margin-bottom:.75rem}}
.nm-title{{font-size:1.3rem;font-weight:700;color:#e2e2ef;margin:0 0 .5rem}}
.nm-desc{{font-size:.86rem;color:#8b90a8;line-height:1.6;margin:0 0 1.5rem}}
.nm-steps{{text-align:left;background:rgba(22,23,34,.8);border:1px solid rgba(167,139,250,.12);
  border-radius:14px;padding:1.1rem 1.3rem;margin-bottom:1.2rem}}
.nm-step{{display:flex;align-items:center;gap:.75rem;padding:.4rem 0;
  font-size:.83rem;color:#c4b5fd}}
.nm-step-icon{{flex-shrink:0;font-size:1rem}}
</style>
<div class="nm-wrap">
  <div class="nm-icon">📁</div>
  <p class="nm-title">Upload your materials first</p>
  <p class="nm-desc">
    {feature} needs your course files. Upload PDFs, slides,
    Word docs or lecture recordings — Study Hunter reads them and keeps them private on your device.
  </p>
  <div class="nm-steps">
    <div class="nm-step"><span class="nm-step-icon">1️⃣</span> Click <b>Files</b> in the sidebar</div>
    <div class="nm-step"><span class="nm-step-icon">2️⃣</span> Upload any course file (PDF, PPTX, DOCX, images…)</div>
    <div class="nm-step"><span class="nm-step-icon">3️⃣</span> Come back here — everything updates instantly</div>
  </div>
</div>
""")
    _, c, _ = st.columns([1, 2, 1])
    c.page_link("pages/2_Files.py", label="📁 Go to Files →", use_container_width=True)
    st.stop()


def page_header(icon: str, title: str, subtitle: str) -> None:
    """Render a centred page hero matching the Chat page's Learning Assistant heading."""
    st.html(
        _PAGE_HEADER_CSS
        + f"""
<div class="sb-ph">
  <div class="sb-ph-icon">{icon}</div>
  <p class="sb-ph-title">{title}</p>
  <p class="sb-ph-sub">{subtitle}</p>
  <hr class="sb-ph-divider">
</div>
"""
    )


# --- Chat selection (kept in session state and mirrored in the URL so refresh keeps it) ---


def current_chat_id() -> str | None:
    """The open chat, or None for a new, unsaved chat."""
    if "chat_id" not in st.session_state:
        st.session_state.chat_id = st.query_params.get("chat")
    return st.session_state.chat_id


def open_chat(chat_id: str | None) -> None:
    """Switch to a chat (None = new chat)."""
    st.session_state.chat_id = chat_id
    st.session_state.pop("pending", None)
    st.session_state.pop("failed", None)
    if chat_id:
        st.query_params["chat"] = chat_id
    else:
        st.query_params.pop("chat", None)


# --- Sidebar ---


def get_user_container() -> Container:
    """Container keyed to the currently logged-in user (reads session state)."""
    return get_container(
        user_id=st.session_state.get("user_id", ""),
        groq_api_key=st.session_state.get("groq_api_key", ""),
    )

# keep old private name as alias so any existing call still works
_user_container = get_user_container


def sidebar_settings() -> tuple[SearchFilters, bool, bool, bool]:
    """Module filter and toggles. Returns (filters, include_web, socratic, search_notes)."""
    container = _user_container()
    modules = container.registry.list_modules()
    module = st.sidebar.selectbox(
        "Search in",
        [ALL_MODULES, *modules],
        key="filter_module",
        format_func=lambda m: f"📚 {m}" if m == ALL_MODULES else f"📘 {module_title(m)}",
    )
    st.sidebar.caption("Search options")
    search_notes = st.sidebar.toggle(
        "📚 Search my notes",
        value=True,
        key="search_notes",
        help="Look through your uploaded slides and papers for relevant passages. "
        "Turn off to ask general questions without searching your materials.",
    )
    include_web = st.sidebar.toggle(
        "🌐 Include web sources",
        value=True,
        key="include_web",
        help="Adds Wikipedia articles and academic papers (arXiv, Semantic Scholar), "
        "clearly labelled [W1], [W2]. Free; uses no extra API requests.",
    )
    socratic = st.sidebar.toggle(
        "🏛️ Socratic mode",
        value=False,
        key="socratic_mode",
        help="The bot asks guiding questions instead of giving the answer directly — "
        "great for active recall and exam prep.",
    )
    if socratic:
        st.sidebar.caption("🏛️ Socratic mode on — the bot will guide you with questions.")
    return SearchFilters(module=None if module == ALL_MODULES else module), include_web, socratic, search_notes


def sidebar_history(active_id: str | None) -> None:
    """Saved chats grouped by recency; click to reopen."""
    groups = _user_container().chats.recent()
    if not groups:
        st.sidebar.caption("Your chats will appear here.")
        return
    for label, chats in groups:
        st.sidebar.caption(label)
        for chat in chats:
            active = chat.id == active_id
            st.sidebar.button(
                chat.title,
                key=f"chat-{chat.id}",
                icon=":material/chat_bubble:" if active else ":material/chat_bubble_outline:",
                type="secondary" if active else "tertiary",
                width="stretch",
                on_click=open_chat,
                args=(chat.id,),
            )


def sidebar_usage() -> None:
    """Today's Groq request count, streak status, and at-risk warning."""
    container = _user_container()
    usage  = container.registry.usage_today()
    limit  = container.settings.llm_daily_request_warning
    streak = container.registry.study_streak()
    active_today = container.registry.has_activity_today()

    # ── Streak toast (fires once per session when streak grows) ───────────────
    prev = st.session_state.get("_streak_notified", -1)
    if streak > prev and prev >= 0:
        if streak == 1:
            st.toast("🔥 Streak started! Come back tomorrow to keep it going.", icon="🔥")
        else:
            st.toast(f"🔥 {streak}-day streak! You're on fire — keep it up!", icon="🔥")
    if streak != prev:
        st.session_state["_streak_notified"] = streak

    st.sidebar.divider()

    # ── Streak at-risk banner ─────────────────────────────────────────────────
    if streak > 0 and not active_today:
        st.sidebar.markdown(
            f"""<div style="background:linear-gradient(135deg,rgba(239,68,68,.18),rgba(245,158,11,.1));
            border:1px solid rgba(239,68,68,.35);border-radius:10px;
            padding:.65rem 1rem .7rem;margin-bottom:.5rem">
            <div style="font-size:.82rem;font-weight:700;color:#fbbf24;letter-spacing:.01em">
              ⚠️ Streak at risk!
            </div>
            <div style="font-size:.72rem;color:#c4a882;margin-top:.2rem;line-height:1.4">
              Your <b style="color:#f59e0b">{streak}-day streak</b> ends at midnight.<br>
              Do a quiz or review a card to keep it alive.
            </div></div>""",
            unsafe_allow_html=True,
        )
    elif streak >= 3 and active_today:
        st.sidebar.markdown(
            f"""<div style="background:linear-gradient(135deg,rgba(245,158,11,.12),rgba(239,68,68,.08));
            border:1px solid rgba(245,158,11,.25);border-radius:10px;
            padding:.5rem 1rem;margin-bottom:.5rem">
            <div style="font-size:.77rem;font-weight:600;color:#f59e0b">
              🔥 {streak}-day streak · safe today ✓
            </div></div>""",
            unsafe_allow_html=True,
        )

    st.sidebar.caption(
        f"⚡ Groq today: **{usage.requests}** requests"
        + (f" ({usage.rate_limited} rate-limited)" if usage.rate_limited else "")
    )
    if usage.requests >= limit:
        st.sidebar.warning(f"Past the daily warning level ({limit} requests).")


# --- Sources ---


def render_sources(sources: list[SourceRef]) -> None:
    """Expandable list of numbered sources from the student's materials."""
    if not sources:
        return
    cited = sum(s.cited for s in sources)
    with st.expander(f"📚 Your materials · {cited} cited of {len(sources)}"):
        for s in sorted(sources, key=lambda s: (not s.cited, s.number)):
            location = f" · {s.location_label}" if s.location_label else ""
            name = s.source_file.rsplit("/", 1)[-1]
            mark = "✅ " if s.cited else ""
            st.markdown(f"{mark}**[{s.number}]** {name}{location}")
            st.caption(f"{s.snippet}  \n_relevance {s.score:.2f}_")


def render_web_sources(refs: list[WebSourceRef]) -> None:
    """Expandable list of web sources with links."""
    if not refs:
        return
    cited = sum(r.cited for r in refs)
    with st.expander(f"🌐 Web · {cited} cited of {len(refs)}"):
        for ref in sorted(refs, key=lambda r: (not r.cited, r.number)):
            s = ref.source
            icon = "📖" if s.kind == "wikipedia" else "📄"
            mark = "✅ " if ref.cited else ""
            st.markdown(f"{mark}**[W{ref.number}]** {icon} [{s.title}]({s.url})")
            meta = [s.provider]
            if s.authors:
                meta.append(s.authors)
            if s.year:
                meta.append(str(s.year))
            if s.citation_count is not None:
                meta.append(f"{s.citation_count:,} citations")
            pdf = f" · [PDF]({s.pdf_url})" if s.pdf_url else ""
            snippet = s.text if len(s.text) <= 300 else s.text[:300].rsplit(" ", 1)[0] + "…"
            st.caption(" · ".join(meta) + pdf + f"  \n{snippet}")
