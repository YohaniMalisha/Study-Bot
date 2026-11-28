"""Quiz generation, answering and grading with weak-topic tracking."""

from __future__ import annotations

import json

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import QuizQuestion
from study_bot.services.chats import module_title
from study_bot.ui.layout import get_user_container, inject_style, no_materials_banner, page_header, sidebar_usage

st.set_page_config(page_title="Quiz — Study Hunter", page_icon="🧠", layout="wide")
inject_style()

container = get_user_container()

# --- Sidebar ---
modules = container.registry.list_modules()
if not modules:
    no_materials_banner("the Quiz")

module = st.sidebar.selectbox(
    "Module",
    modules,
    format_func=lambda m: f"📘 {module_title(m)}",
    key="quiz_module",
)
docs = container.registry.list_documents(module=module)
weeks = sorted({d.week for d in docs if d.week is not None})
week = st.sidebar.selectbox(
    "Week",
    [None, *weeks],
    format_func=lambda w: "All weeks" if w is None else f"Week {w}",
    key="quiz_week",
)
n_questions = st.sidebar.slider("Number of questions", 3, 20, 10, key="quiz_n")

sidebar_usage()

page_header(
    "🧠",
    "Knowledge Quiz",
    "Test your understanding with AI-generated questions drawn from your course materials.",
)

# ── State keys ───────────────────────────────────────────────────────────────
QUIZ_ID_KEY   = "quiz_id"
QUESTIONS_KEY = "quiz_questions"
ANSWERS_KEY   = "quiz_answers"
GRADES_KEY    = "quiz_grades"

_DIFF_ICON      = {"easy": "🟢", "medium": "🟡", "hard": "🔴"}
_VERDICT_COLOUR = {"correct": "success", "partial": "warning", "incorrect": "error"}
_VERDICT_ICON   = {"correct": "✅", "partial": "🟡", "incorrect": "❌"}


def _reset_quiz() -> None:
    for k in (QUIZ_ID_KEY, QUESTIONS_KEY, ANSWERS_KEY, GRADES_KEY):
        st.session_state.pop(k, None)


# ── Tabs ─────────────────────────────────────────────────────────────────────
tab_quiz, tab_history = st.tabs(["📝 Quiz", "📜 History & Weak Topics"])

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1 — Active quiz
# ═══════════════════════════════════════════════════════════════════════════════
with tab_quiz:
    if QUESTIONS_KEY not in st.session_state:
        # Generate phase — no st.stop() so History tab still renders
        scope = f"Week {week}" if week else "all weeks"
        st.caption(f"**{module_title(module)}** · {scope} · {n_questions} questions")
        if st.button("✨ Generate quiz", type="primary"):
            try:
                with st.spinner("Generating quiz questions…"):
                    quiz_id, questions = container.study.generate_quiz(module, week, n_questions)
            except RateLimitError as e:
                st.warning(f"⏳ {e}")
                questions = []
                quiz_id = ""
            except LLMError as e:
                st.error(str(e))
                questions = []
                quiz_id = ""
            if questions:
                st.session_state[QUIZ_ID_KEY]   = quiz_id
                st.session_state[QUESTIONS_KEY] = [q.model_dump() for q in questions]
                st.session_state[ANSWERS_KEY]   = {}
                st.session_state.pop(GRADES_KEY, None)
                st.rerun()
            else:
                if not st.session_state.get("_quiz_gen_error"):
                    st.warning("No materials found for the selected module/week.")

    else:
        questions: list[QuizQuestion] = [
            QuizQuestion.model_validate(q) for q in st.session_state[QUESTIONS_KEY]
        ]
        quiz_id: str  = st.session_state[QUIZ_ID_KEY]
        answers: dict = st.session_state[ANSWERS_KEY]
        grades: dict  = st.session_state.get(GRADES_KEY, {})
        submitted     = bool(grades)

        # Header row
        col_title, col_new = st.columns([0.8, 0.2])
        col_title.markdown(f"**{module_title(module)}** · {len(questions)} questions")
        col_new.button("↩ New quiz", on_click=_reset_quiz, use_container_width=True)

        # Score banner (shown after grading)
        if submitted:
            verdicts = [g["verdict"] for g in grades.values()]
            correct  = verdicts.count("correct")
            partial  = verdicts.count("partial")
            total    = len(verdicts)
            score    = correct + 0.5 * partial
            pct      = round(score / total * 100)
            colour   = "#22c55e" if pct >= 80 else ("#f59e0b" if pct >= 50 else "#ef4444")
            emoji    = "🎉" if pct >= 80 else ("👍" if pct >= 50 else "📚")
            st.markdown(
                f"""<div style="background:rgba(255,255,255,.05);border-radius:12px;
                    padding:1rem 1.4rem;margin:.4rem 0 1rem;
                    border-left:4px solid {colour};">
                  <span style="font-size:1.5rem;font-weight:700;">{emoji} {score:.0f} / {total}</span>
                  &nbsp;
                  <span style="color:{colour};font-size:1.1rem;font-weight:600;">{pct}%</span>
                  &nbsp;&nbsp;
                  <span style="opacity:.65;font-size:.85rem;">
                    ✅ {correct} correct &nbsp;·&nbsp;
                    🟡 {partial} partial &nbsp;·&nbsp;
                    ❌ {total-correct-partial} incorrect
                  </span>
                </div>""",
                unsafe_allow_html=True,
            )

        # Questions
        for i, q in enumerate(questions):
            diff_icon = _DIFF_ICON.get(q.difficulty, "⚪")
            grade     = grades.get(str(i)) if submitted else None

            with st.container(border=True):
                verdict_badge = ""
                if grade:
                    vi = _VERDICT_ICON.get(grade["verdict"], "")
                    verdict_badge = f"&nbsp;&nbsp;{vi} *{grade['verdict']}*"
                st.markdown(
                    f"**Q{i+1}.** {q.question} &nbsp; {diff_icon} *{q.difficulty}*{verdict_badge}",
                    unsafe_allow_html=True,
                )

                if q.question_type == "mcq" and q.options:
                    if submitted:
                        chosen = answers.get(str(i))
                        for o in q.options:
                            if o.correct:
                                icon = "✅"
                            elif o.text == chosen and not o.correct:
                                icon = "❌"
                            else:
                                icon = "⬜"
                            st.markdown(f"{icon} {o.text}")
                    else:
                        answers[str(i)] = st.radio(
                            f"q{i}", [o.text for o in q.options],
                            index=None, label_visibility="collapsed", key=f"radio_{i}",
                        )
                else:
                    if submitted:
                        st.markdown(f"**Your answer:** {answers.get(str(i), '*(no answer)*')}")
                    else:
                        answers[str(i)] = st.text_area(
                            "Your answer", key=f"text_{i}",
                            label_visibility="collapsed", height=80,
                        )

                if grade:
                    getattr(st, _VERDICT_COLOUR[grade["verdict"]])(grade["feedback"])
                    if grade["verdict"] != "correct":
                        with st.expander("💡 Correct answer"):
                            if q.hint:
                                st.caption(f"**Hint:** {q.hint}")
                            st.markdown(f"**Answer:** {q.answer}")

        # Submit button
        if not submitted:
            answered = sum(1 for v in answers.values() if v)
            if st.button(
                f"Submit answers ({answered}/{len(questions)} answered)",
                type="primary",
                disabled=answered == 0,
            ):
                results = {}
                try:
                    with st.spinner("Grading your answers…"):
                        for i, q in enumerate(questions):
                            student_ans = answers.get(str(i)) or ""
                            if not student_ans:
                                results[str(i)] = {"verdict": "incorrect", "feedback": "No answer given."}
                                container.study.save_attempt(quiz_id, i, module, q.topic, "incorrect")
                                continue
                            grade = container.study.grade_answer(q, student_ans)
                            results[str(i)] = grade.model_dump()
                            container.study.save_attempt(quiz_id, i, module, q.topic, grade.verdict)
                except RateLimitError as e:
                    st.warning(f"⏳ {e}")
                except LLMError as e:
                    st.error(str(e))
                if results:
                    st.session_state[GRADES_KEY] = results
                    st.rerun()

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2 — History & Weak Topics
# ═══════════════════════════════════════════════════════════════════════════════
with tab_history:
    # Weak topics section
    weak = container.study.weak_topics(module)
    if weak:
        st.markdown("### ⚠️ Weak Topics")
        st.caption("Topics where you've missed the most — focus your revision here.")
        cols = st.columns(min(len(weak), 3))
        for idx, t in enumerate(weak):
            total_att = t["wrong_count"] + t["correct_count"]
            pct_wrong = round(t["wrong_count"] / total_att * 100) if total_att else 0
            pct_ok    = 100 - pct_wrong
            bar_wrong = f"width:{pct_wrong}%;background:#ef4444"
            bar_ok    = f"width:{pct_ok}%;background:#22c55e"
            with cols[idx % 3]:
                st.markdown(
                    f"""<div style="background:rgba(15,10,30,.6);border:1px solid rgba(239,68,68,.25);
                        border-left:3px solid #ef4444;border-radius:10px;
                        padding:.85rem 1rem 1rem;margin-bottom:.6rem;">
                      <div style="display:flex;align-items:center;justify-content:space-between;
                           margin-bottom:.45rem;">
                        <span style="font-weight:700;font-size:.92rem;color:#f0eeff;">
                          {t['topic'].title()}
                        </span>
                        <span style="font-size:.75rem;font-weight:700;color:#ef4444;
                             background:rgba(239,68,68,.15);border-radius:6px;
                             padding:.1rem .45rem;">{pct_wrong}% miss</span>
                      </div>
                      <div style="height:5px;border-radius:3px;overflow:hidden;
                           background:rgba(255,255,255,.07);margin-bottom:.55rem;">
                        <div style="display:flex;height:100%;">
                          <div style="{bar_wrong};border-radius:3px 0 0 3px;transition:width .3s"></div>
                          <div style="{bar_ok};border-radius:0 3px 3px 0;transition:width .3s"></div>
                        </div>
                      </div>
                      <div style="font-size:.76rem;color:#9d90c8;">
                        ❌ {t['wrong_count']} wrong &nbsp;·&nbsp;
                        ✅ {t['correct_count']} correct &nbsp;·&nbsp;
                        {total_att} total
                      </div>
                    </div>""",
                    unsafe_allow_html=True,
                )
        st.divider()

    # Quiz history
    st.markdown("### 📜 Past Quizzes")
    try:
        history = container.registry.list_quiz_history(module=module)
    except Exception as exc:
        st.error(f"Could not load history: {exc}")
        history = []

    if not history:
        st.info(f"No quiz history for **{module_title(module)}** yet. Complete a quiz to see it here.")
    else:
        st.caption(f"{len(history)} quiz{'zes' if len(history) != 1 else ''} for **{module_title(module)}**")
        for row in history:
            total   = row["total"] or 0
            correct = row["correct"] or 0
            partial = row["partial"] or 0
            wrong   = row["incorrect"] or 0
            score   = correct + 0.5 * partial
            pct     = round(score / total * 100) if total else 0
            scope   = f"Week {row['week']}" if row["week"] else "All weeks"
            ts      = row["created_at"][:16].replace("T", " ")
            colour  = "#22c55e" if pct >= 80 else ("#f59e0b" if pct >= 50 else "#ef4444")
            emoji   = "🎉" if pct >= 80 else ("👍" if pct >= 50 else "📚")

            with st.expander(
                f"{emoji} {ts} &nbsp;·&nbsp; {scope} &nbsp;·&nbsp; **{score:.0f}/{total}** ({pct}%)",
                expanded=False,
            ):
                st.markdown(
                    f"✅ {correct} correct &nbsp;·&nbsp; 🟡 {partial} partial &nbsp;·&nbsp; ❌ {wrong} incorrect"
                )
                try:
                    qs_data  = json.loads(row["questions"])
                    attempts = {
                        a["question_idx"]: a
                        for a in container.registry.get_quiz_attempts(row["id"])
                    }
                    for idx, qd in enumerate(qs_data):
                        attempt = attempts.get(idx)
                        verdict = attempt["verdict"] if attempt else "—"
                        vi      = _VERDICT_ICON.get(verdict, "⬜")
                        diff_ic = _DIFF_ICON.get(qd.get("difficulty", ""), "⚪")
                        st.markdown(f"{vi} **Q{idx+1}.** {qd['question']} &nbsp;{diff_ic}")
                except Exception:
                    st.caption("Question detail unavailable.")
