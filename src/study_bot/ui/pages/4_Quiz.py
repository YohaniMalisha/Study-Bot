"""Quiz generation, answering and grading with weak-topic tracking."""

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import QuizQuestion
from study_bot.services.chats import module_title
from study_bot.ui.layout import get_container, inject_style, sidebar_usage

st.set_page_config(page_title="Quiz — Study Bot", page_icon="❓", layout="wide")
inject_style()

container = get_container()

# --- Sidebar ---
modules = container.registry.list_modules()
if not modules:
    st.info("No materials yet. Ingest some files first.")
    st.stop()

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

# --- Weak topics ---
weak = container.study.weak_topics(module)
if weak:
    with st.sidebar.expander("⚠ Weak topics"):
        for t in weak:
            st.caption(
                f"**{t['topic']}** — {t['wrong_count']} wrong / "
                f"{t['wrong_count'] + t['correct_count']} attempted"
            )

st.title("❓ Quiz")

# ── State keys ───────────────────────────────────────────────────────────────
QUIZ_ID_KEY = "quiz_id"
QUESTIONS_KEY = "quiz_questions"
ANSWERS_KEY = "quiz_answers"
GRADES_KEY = "quiz_grades"


def _reset_quiz() -> None:
    for k in (QUIZ_ID_KEY, QUESTIONS_KEY, ANSWERS_KEY, GRADES_KEY):
        st.session_state.pop(k, None)


# ── Generate phase ────────────────────────────────────────────────────────────
if QUESTIONS_KEY not in st.session_state:
    scope = f"Week {week}" if week else "all weeks"
    st.caption(f"**{module_title(module)}** · {scope} · {n_questions} questions")
    if st.button("✨ Generate quiz", type="primary"):
        try:
            with st.spinner("Generating quiz questions…"):
                quiz_id, questions = container.study.generate_quiz(module, week, n_questions)
        except RateLimitError as e:
            st.warning(f"⏳ {e}")
            st.stop()
        except LLMError as e:
            st.error(str(e))
            st.stop()
        if not questions:
            st.warning("No materials found for the selected module/week.")
        else:
            st.session_state[QUIZ_ID_KEY] = quiz_id
            st.session_state[QUESTIONS_KEY] = [q.model_dump() for q in questions]
            st.session_state[ANSWERS_KEY] = {}
            st.session_state.pop(GRADES_KEY, None)
            st.rerun()
    st.stop()

questions: list[QuizQuestion] = [
    QuizQuestion.model_validate(q) for q in st.session_state[QUESTIONS_KEY]
]
quiz_id: str = st.session_state[QUIZ_ID_KEY]
answers: dict = st.session_state[ANSWERS_KEY]
grades: dict = st.session_state.get(GRADES_KEY, {})

col_title, col_new = st.columns([0.8, 0.2])
col_title.subheader(f"Quiz · {module_title(module)}")
col_new.button("New quiz", on_click=_reset_quiz, use_container_width=True)

# ── Answer / results phase ────────────────────────────────────────────────────
submitted = bool(grades)

for i, q in enumerate(questions):
    difficulty_colour = {"easy": "🟢", "medium": "🟡", "hard": "🔴"}.get(q.difficulty, "⚪")
    with st.container(border=True):
        st.markdown(f"**Q{i+1}. {q.question}** {difficulty_colour} *{q.difficulty}*")

        if q.question_type == "mcq" and q.options:
            option_texts = [o.text for o in q.options]
            if submitted:
                chosen = answers.get(str(i))
                for o in q.options:
                    icon = "✅" if o.correct else ("❌" if o.text == chosen and not o.correct else "⬜")
                    st.markdown(f"{icon} {o.text}")
            else:
                answers[str(i)] = st.radio(
                    f"q{i}", option_texts, index=None, label_visibility="collapsed",
                    key=f"radio_{i}",
                )
        else:
            if submitted:
                st.markdown(f"**Your answer:** {answers.get(str(i), '*(no answer)*')}")
            else:
                answers[str(i)] = st.text_area(
                    "Your answer", key=f"text_{i}", label_visibility="collapsed", height=80
                )

        if submitted and str(i) in grades:
            grade = grades[str(i)]
            verdict = grade["verdict"]
            colour = {"correct": "success", "partial": "warning", "incorrect": "error"}[verdict]
            icon = {"correct": "✅", "partial": "🟡", "incorrect": "❌"}[verdict]
            getattr(st, colour)(f"{icon} **{verdict.capitalize()}**")
            st.caption(grade["feedback"])
            if not submitted or verdict != "correct":
                with st.expander("Show hint / answer"):
                    if q.hint:
                        st.caption(f"**Hint:** {q.hint}")
                    st.markdown(f"**Correct answer:** {q.answer}")

# ── Submit / grade ────────────────────────────────────────────────────────────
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
            st.stop()
        except LLMError as e:
            st.error(str(e))
            st.stop()
        st.session_state[GRADES_KEY] = results
        st.rerun()
else:
    # Score summary
    verdicts = [g["verdict"] for g in grades.values()]
    correct = verdicts.count("correct")
    partial = verdicts.count("partial")
    total = len(verdicts)
    score = correct + 0.5 * partial
    pct = round(score / total * 100)
    st.divider()
    st.markdown(
        f"### Score: {score:.0f} / {total} ({pct}%)\n"
        f"✅ {correct} correct · 🟡 {partial} partial · ❌ {total - correct - partial} incorrect"
    )
    if pct >= 80:
        st.success("Great work! 🎉")
    elif pct >= 50:
        st.info("Good effort — review the incorrect answers above.")
    else:
        st.warning("Keep revising — go over the weak topics in the sidebar.")
