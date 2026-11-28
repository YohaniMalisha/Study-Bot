"""Progress dashboard — score trend, study streak, weak topics, review history, exam countdown."""

from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from study_bot.services.chats import module_title
from study_bot.ui.layout import ALL_MODULES, get_user_container, inject_style, no_materials_banner, page_header, sidebar_usage

st.set_page_config(page_title="Progress — Study Hunter", page_icon="📊", layout="wide")
inject_style()

container = get_user_container()
reg = container.registry

modules = reg.list_modules()
if not modules:
    no_materials_banner("Progress tracking")

# ── Sidebar ───────────────────────────────────────────────────────────────────
module_sel = st.sidebar.selectbox(
    "Module",
    [ALL_MODULES, *modules],
    format_func=lambda m: "📚 All modules" if m == ALL_MODULES else f"📘 {module_title(m)}",
    key="prog_module",
)
module_filter = None if module_sel == ALL_MODULES else module_sel
sidebar_usage()

page_header("📊", "Progress", "Track your quiz scores, flashcard retention, and exam countdown.")

# ── Data ──────────────────────────────────────────────────────────────────────
streak      = reg.study_streak(module_filter)
score_data  = reg.quiz_score_chart(module_filter, limit=40)
due_count   = reg.due_count(module_filter)
review_hist = reg.review_history(module_filter, days=30)

avg_pct   = round(sum(r["pct"] for r in score_data) / len(score_data)) if score_data else 0
total_rev = sum(r["reviewed"] for r in review_hist)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
.prog-card {
  background: rgba(22,23,34,.9);
  border: 1px solid rgba(167,139,250,.12);
  border-radius: 16px;
  padding: 1.25rem 1.5rem 1.1rem;
  position: relative;
  overflow: hidden;
}
.prog-card::before {
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 3px;
  border-radius: 16px 16px 0 0;
}
.prog-card.fire::before   { background: linear-gradient(90deg,#f59e0b,#ef4444); }
.prog-card.target::before { background: linear-gradient(90deg,#a78bfa,#38bdf8); }
.prog-card.cards::before  { background: linear-gradient(90deg,#06b6d4,#3b82f6); }
.prog-card.due::before    { background: linear-gradient(90deg,#a78bfa,#ec4899); }
.prog-icon  { font-size: 1.5rem; margin-bottom: .5rem; line-height: 1; }
.prog-value { font-size: 2rem; font-weight: 800; letter-spacing: -.03em; line-height: 1.1; }
.prog-label { font-size: .75rem; color: #8b90a8; margin-top: .3rem; }

.section-title {
  font-size: 1rem; font-weight: 700; color: #e2e2ef;
  margin: 0 0 .9rem; display: flex; align-items: center; gap: .5rem;
}
.weak-card {
  background: rgba(15,10,30,.7);
  border: 1px solid rgba(239,68,68,.18);
  border-left: 3px solid #ef4444;
  border-radius: 10px;
  padding: .75rem 1rem .85rem;
  margin-bottom: .5rem;
}
.exam-card {
  background: rgba(22,23,34,.9);
  border-radius: 14px;
  padding: 1rem 1.25rem;
  text-align: center;
}
</style>
""", unsafe_allow_html=True)

# ── Stat tiles ────────────────────────────────────────────────────────────────
streak_colour = "#f59e0b" if streak >= 3 else ("#22c55e" if streak >= 1 else "#6b7080")
score_colour  = "#22c55e" if avg_pct >= 80 else ("#f59e0b" if avg_pct >= 50 else "#ef4444")
due_colour    = "#ef4444" if due_count > 10 else ("#f59e0b" if due_count > 0 else "#22c55e")

c1, c2, c3, c4 = st.columns(4, gap="medium")

with c1:
    st.markdown(
        f'<div class="prog-card fire">'
        f'<div class="prog-icon">🔥</div>'
        f'<div class="prog-value" style="color:{streak_colour}">{streak}d</div>'
        f'<div class="prog-label">Study streak'
        f'{" · keep it going!" if streak >= 3 else ""}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

with c2:
    quiz_sub = f"{len(score_data)} quiz{'zes' if len(score_data) != 1 else ''}" if score_data else "no quizzes yet"
    st.markdown(
        f'<div class="prog-card target">'
        f'<div class="prog-icon">🎯</div>'
        f'<div class="prog-value" style="color:{score_colour}">{avg_pct}%</div>'
        f'<div class="prog-label">Avg quiz score · {quiz_sub}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

with c3:
    st.markdown(
        f'<div class="prog-card cards">'
        f'<div class="prog-icon">🃏</div>'
        f'<div class="prog-value" style="color:#06b6d4">{total_rev}</div>'
        f'<div class="prog-label">Cards reviewed · last 30 days</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

with c4:
    due_label = "All clear!" if due_count == 0 else f"card{'s' if due_count != 1 else ''} due now"
    st.markdown(
        f'<div class="prog-card due">'
        f'<div class="prog-icon">📆</div>'
        f'<div class="prog-value" style="color:{due_colour}">{due_count}</div>'
        f'<div class="prog-label">{due_label}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

st.markdown("<br>", unsafe_allow_html=True)

# ── Charts row ────────────────────────────────────────────────────────────────
chart_left, chart_right = st.columns([3, 2], gap="large")

# ── Score trend chart ─────────────────────────────────────────────────────────
with chart_left:
    st.markdown('<div class="section-title">📈 Quiz score trend</div>', unsafe_allow_html=True)

    if not score_data:
        st.markdown(
            '<div style="background:rgba(22,23,34,.6);border:1px solid rgba(167,139,250,.1);'
            'border-radius:12px;padding:2.5rem;text-align:center;color:#6b7080">'
            '📝 Complete a quiz to see your score trend</div>',
            unsafe_allow_html=True,
        )
    else:
        df = pd.DataFrame(score_data)
        df["date"] = pd.to_datetime(df["day"])
        df = df.sort_values("date")

        # Colour encode each point by score
        def _colour(pct: int) -> str:
            return "#22c55e" if pct >= 80 else ("#f59e0b" if pct >= 50 else "#ef4444")

        df["colour"] = df["pct"].apply(_colour)

        base = alt.Chart(df).encode(
            x=alt.X("date:T", title="", axis=alt.Axis(
                labelColor="#8b90a8", gridColor="rgba(255,255,255,.05)", tickColor="transparent",
                format="%b %d", labelAngle=-30,
            )),
            y=alt.Y("pct:Q", title="Score %",
                    scale=alt.Scale(domain=[0, 100]),
                    axis=alt.Axis(labelColor="#8b90a8", gridColor="rgba(255,255,255,.06)", tickCount=5)),
        )

        line = base.mark_line(color="#a78bfa", strokeWidth=2.5, interpolate="monotone")

        area = base.mark_area(
            line={"color": "#a78bfa", "strokeWidth": 2},
            color=alt.Gradient(
                gradient="linear",
                stops=[
                    alt.GradientStop(color="rgba(167,139,250,.3)", offset=0),
                    alt.GradientStop(color="rgba(167,139,250,.0)", offset=1),
                ],
                x1=1, x2=1, y1=1, y2=0,
            ),
            interpolate="monotone",
        )

        points = base.mark_point(filled=True, size=60).encode(
            color=alt.Color("colour:N", scale=None),
            tooltip=[
                alt.Tooltip("date:T", title="Date", format="%d %b %Y"),
                alt.Tooltip("pct:Q", title="Score %"),
                alt.Tooltip("total:Q", title="Questions"),
            ],
        )

        # 80% reference line
        rule = alt.Chart(pd.DataFrame({"y": [80]})).mark_rule(
            color="#22c55e", strokeDash=[4, 4], strokeWidth=1, opacity=0.5,
        ).encode(y="y:Q")

        chart = (area + line + points + rule).properties(height=220).configure_view(
            strokeWidth=0, fill="transparent"
        ).configure(background="transparent")

        st.altair_chart(chart, use_container_width=True)
        st.caption("— Dashed green line = 80% target")

        if len(df) > 1:
            delta = int(df["pct"].iloc[-1]) - int(df["pct"].iloc[-2])
            arrow = "↑" if delta > 0 else ("↓" if delta < 0 else "→")
            colour = "#22c55e" if delta > 0 else ("#ef4444" if delta < 0 else "#8b90a8")
            st.markdown(
                f'<span style="font-size:.82rem;color:{colour};font-weight:600">'
                f'{arrow} {abs(delta)}% vs previous quiz</span>',
                unsafe_allow_html=True,
            )

# ── Weak topics ───────────────────────────────────────────────────────────────
with chart_right:
    st.markdown('<div class="section-title">⚠️ Weak topics</div>', unsafe_allow_html=True)

    weak_list: list[dict] = []
    for mod in (modules if module_filter is None else [module_filter]):
        for w in reg.weak_topics(mod, limit=5):
            w["module"] = mod
            weak_list.append(w)
    weak_list.sort(key=lambda x: x["wrong_count"], reverse=True)

    if not weak_list:
        st.markdown(
            '<div style="background:rgba(34,197,94,.07);border:1px solid rgba(34,197,94,.2);'
            'border-radius:12px;padding:1.5rem;text-align:center;color:#22c55e">'
            '✅ No weak topics yet<br>'
            '<span style="font-size:.78rem;color:#8b90a8">Keep quizzing to build your map</span></div>',
            unsafe_allow_html=True,
        )
    else:
        for w in weak_list[:7]:
            total_att = w["wrong_count"] + w["correct_count"]
            pct_wrong = round(w["wrong_count"] / total_att * 100) if total_att else 0
            pct_ok    = 100 - pct_wrong
            mod_badge = (
                f'<span style="font-size:.68rem;color:#8b90a8;font-weight:400"> · {module_title(w["module"])}</span>'
                if module_filter is None else ""
            )
            st.markdown(
                f'<div class="weak-card">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:.35rem">'
                f'<span style="font-weight:700;font-size:.88rem;color:#f0eeff">'
                f'{w["topic"].title()}{mod_badge}</span>'
                f'<span style="font-size:.73rem;font-weight:700;color:#ef4444;'
                f'background:rgba(239,68,68,.12);border-radius:5px;padding:.1rem .45rem">'
                f'{pct_wrong}% miss</span></div>'
                f'<div style="height:4px;border-radius:2px;overflow:hidden;background:rgba(255,255,255,.07)">'
                f'<div style="display:flex;height:100%">'
                f'<div style="width:{pct_wrong}%;background:#ef4444;border-radius:2px 0 0 2px"></div>'
                f'<div style="width:{pct_ok}%;background:#22c55e;border-radius:0 2px 2px 0"></div>'
                f'</div></div>'
                f'<div style="font-size:.71rem;color:#9d90c8;margin-top:.35rem">'
                f'❌ {w["wrong_count"]} wrong &nbsp;·&nbsp; ✅ {w["correct_count"]} correct</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

st.markdown("<br>", unsafe_allow_html=True)

# ── Review history bar chart ──────────────────────────────────────────────────
st.markdown('<div class="section-title">🃏 Daily flashcard reviews — last 30 days</div>', unsafe_allow_html=True)

# Fill all 30 days
all_days = pd.date_range(date.today() - timedelta(days=29), date.today())
if review_hist:
    rdf = pd.DataFrame(review_hist)
    rdf["date"] = pd.to_datetime(rdf["day"])
    rdf = rdf.set_index("date").reindex(all_days, fill_value=0).reset_index()
    rdf.columns = ["date", "reviewed"]
else:
    rdf = pd.DataFrame({"date": all_days, "reviewed": [0] * 30})

rdf["date_str"] = rdf["date"].dt.strftime("%b %d")
max_rev = max(rdf["reviewed"].max(), 1)

bar_chart = alt.Chart(rdf).mark_bar(
    cornerRadiusTopLeft=3, cornerRadiusTopRight=3,
    color=alt.Gradient(
        gradient="linear",
        stops=[
            alt.GradientStop(color="#06b6d4", offset=0),
            alt.GradientStop(color="#3b82f6", offset=1),
        ],
        x1=1, x2=1, y1=1, y2=0,
    ),
).encode(
    x=alt.X("date:T", title="", axis=alt.Axis(
        format="%b %d", labelAngle=-30,
        labelColor="#8b90a8", gridColor="transparent", tickColor="transparent",
        tickCount=8,
    )),
    y=alt.Y("reviewed:Q", title="Cards",
            scale=alt.Scale(domain=[0, max_rev + 1]),
            axis=alt.Axis(labelColor="#8b90a8", gridColor="rgba(255,255,255,.05)", tickMinStep=1)),
    tooltip=[
        alt.Tooltip("date:T", title="Date", format="%d %b %Y"),
        alt.Tooltip("reviewed:Q", title="Cards reviewed"),
    ],
).properties(height=160).configure_view(
    strokeWidth=0, fill="transparent",
).configure(background="transparent")

st.altair_chart(bar_chart, use_container_width=True)

st.divider()

# ── Exam countdown ─────────────────────────────────────────────────────────────
st.markdown('<div class="section-title">📅 Exam countdown</div>', unsafe_allow_html=True)

user_id    = st.session_state.get("user_id", "")
exams      = reg.list_exams(user_id)
today_date = date.today()
upcoming   = [e for e in exams if date.fromisoformat(e["exam_date"]) >= today_date]
past       = [e for e in exams if date.fromisoformat(e["exam_date"]) < today_date]

if upcoming:
    # Show up to 4 countdown cards; each has its own delete button below it
    card_cols = st.columns(min(len(upcoming), 4), gap="medium")
    for col, exam in zip(card_cols, upcoming[:4]):
        exam_dt   = date.fromisoformat(exam["exam_date"])
        days_left = (exam_dt - today_date).days
        colour    = "#ef4444" if days_left <= 7 else ("#f59e0b" if days_left <= 21 else "#22c55e")
        urgency   = "🚨" if days_left <= 7 else ("⚠️" if days_left <= 21 else "📅")
        mod_lbl   = module_title(exam["module"]) if exam["module"] in modules else exam["module"]
        col.markdown(
            f'<div class="exam-card" style="border:1px solid {colour}28;border-top:3px solid {colour}">'
            f'<div style="font-size:.7rem;color:#8b90a8;margin-bottom:.25rem">{urgency} {mod_lbl}</div>'
            f'<div style="font-weight:700;font-size:.95rem;color:#e2e2ef;margin-bottom:.5rem;'
            f'white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{exam["label"]}</div>'
            f'<div style="font-size:2rem;font-weight:800;color:{colour};line-height:1">{days_left}</div>'
            f'<div style="font-size:.7rem;color:#8b90a8;margin-top:.2rem">days left</div>'
            f'<div style="font-size:.68rem;color:#6b7080;margin-top:.3rem">{exam_dt.strftime("%d %b %Y")}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if col.button("🗑 Delete", key=f"del_card_{exam['id']}", use_container_width=True,
                      help=f"Delete '{exam['label']}'"):
            reg.delete_exam(exam["id"])
            st.rerun()
else:
    st.markdown(
        '<div style="background:rgba(22,23,34,.6);border:1px dashed rgba(167,139,250,.2);'
        'border-radius:12px;padding:1.5rem;text-align:center;color:#6b7080;font-size:.9rem">'
        '📅 No exams added yet — add your first exam below to start the countdown</div>',
        unsafe_allow_html=True,
    )

# Overflow list + past exams
all_exams = upcoming[4:] + past
if all_exams:
    with st.expander(f"🗂 All exams ({len(upcoming + past)} total)", expanded=False):
        for exam in upcoming + past:
            exam_dt   = date.fromisoformat(exam["exam_date"])
            days_diff = (exam_dt - today_date).days
            status    = f"in {days_diff}d" if days_diff >= 0 else f"{-days_diff}d ago"
            ca, cb = st.columns([5, 1])
            ca.caption(f"**{exam['label']}** · {exam['exam_date']} ({status})")
            if cb.button("🗑", key=f"del_list_{exam['id']}", help="Delete"):
                reg.delete_exam(exam["id"])
                st.rerun()

st.markdown("<br>", unsafe_allow_html=True)

with st.expander("➕ Add exam", expanded=not upcoming):
    with st.form("add_exam"):
        e_col1, e_col2 = st.columns(2)
        e_label  = e_col1.text_input("Exam name", placeholder="e.g. Biology Finals")
        e_module = e_col2.selectbox("Module", modules, format_func=module_title)
        e_date   = st.date_input("Exam date", min_value=today_date,
                                 value=today_date + timedelta(days=30))
        if st.form_submit_button("➕ Add exam", type="primary", use_container_width=True):
            label_clean = e_label.strip()
            if not label_clean:
                st.warning("Please enter an exam name.")
            else:
                # Duplicate check — same name + date already exists
                duplicate = any(
                    ex["label"].lower() == label_clean.lower()
                    and ex["exam_date"] == e_date.isoformat()
                    for ex in (upcoming + past)
                )
                if duplicate:
                    st.warning(f"'{label_clean}' on {e_date.strftime('%d %b %Y')} already exists.")
                else:
                    reg.save_exam(user_id, e_module, label_clean, e_date.isoformat())
                    days_away = (e_date - today_date).days
                    st.success(f"✅ '{label_clean}' added — **{days_away} days** to go!")
                    st.rerun()
