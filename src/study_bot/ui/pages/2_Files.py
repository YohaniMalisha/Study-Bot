"""Files: upload materials into modules, see what's in the library, re-ingest or delete."""

from pathlib import Path

import streamlit as st

from study_bot.ingestion.router import is_image, is_media
from study_bot.models import IngestResult
from study_bot.services.chats import document_title, module_title
from study_bot.store.registry import DocumentRecord
from study_bot.ui.layout import get_user_container, page_header

NEW_MODULE = "＋ New module…"
_STATUS_ICONS = {"added": "✅", "replaced": "🔄", "skipped": "⏭️", "failed": "❌"}

container = get_user_container()
library = container.library

page_header(
    "📁",
    "File Library",
    "Upload lecture slides and papers. Files are processed here and the text is stored securely in the cloud — "
    "only the passages relevant to each question are sent to the AI.",
)


def _show_results(results: list[IngestResult]) -> None:
    """Toasts for successes (non-blocking); inline errors stay visible until dismissed."""
    ok = [r for r in results if r.status != "failed"]
    failures = [r for r in results if r.status == "failed"]
    if ok:
        summary = (
            f"{ok[0].source_file.rsplit('/', 1)[-1]} · {ok[0].status} ({ok[0].chunks} chunks)"
            if len(ok) == 1
            else f"{len(ok)} files processed"
        )
        icon = _STATUS_ICONS[ok[0].status if len(ok) == 1 else 'added']
        st.success(f"{icon} {summary}")
    for r in failures:
        name = r.source_file.rsplit("/", 1)[-1]
        st.error(f"{_STATUS_ICONS['failed']} **{name}**: {r.error}")


def _reingest(doc_id: str) -> None:
    try:
        st.session_state.file_results = [library.reingest(doc_id)]
    except (KeyError, FileNotFoundError) as exc:
        st.session_state.file_error = str(exc)


def _delete(doc_id: str) -> None:
    library.delete(doc_id)
    st.toast("Deleted", icon="🗑️")


# --- Add files ---
modules = library.modules()
with st.container(border=True):
    st.markdown("#### ➕ Add files")
    options = [m.folder for m in modules] + [NEW_MODULE]
    choice = st.selectbox(
        "Module",
        options,
        format_func=lambda f: f if f == NEW_MODULE else f"📘 {f}",
    )
    folder = choice
    if choice == NEW_MODULE:
        folder = st.text_input(
            "New module name",
            placeholder="e.g. Machine Learning",
        ).strip()
        if folder:
            st.caption("💡 Use a short slug — this becomes the folder name, e.g. `machine_learning`.")

    uploader_key = f"uploader-{st.session_state.get('upload_round', 0)}"
    files = st.file_uploader(
        "Files",
        type=library.extensions(),
        accept_multiple_files=True,
        key=uploader_key,
        help="Slides, documents, notes, and handwritten images (JPG, PNG, WebP). "
        "**Images are OCR'd via Gemini Vision — uses one API request per image.** "
        "Uploading a file with the same name to the same module replaces the old version. "
        "Video/audio transcription is coming soon.",
    )

    # Warn when media files are selected — transcription not yet available
    if files:
        media_names = [f.name for f in files if is_media(Path(f.name))]
        if media_names:
            st.info(
                f"🎬 **Video/audio transcription is coming soon.** "
                f"The following file{'s' if len(media_names) != 1 else ''} will be skipped: "
                + ", ".join(f"`{n}`" for n in media_names),
                icon="ℹ️",
            )

    if st.button(
        "Add to library", type="primary", width="stretch", disabled=not (files and folder)
    ):
        results = []
        progress = st.progress(0.0, text="Adding files…")
        for i, f in enumerate(files, start=1):
            if is_media(Path(f.name)):
                # Transcription not yet available in this release
                results.append(IngestResult(
                    source_file=f.name,
                    status="skipped",
                    error="Video/audio transcription is coming soon.",
                ))
                continue
            elif is_image(Path(f.name)):
                action = "OCR-ing via Gemini Vision"
            else:
                action = "Processing"
            progress.progress((i - 1) / len(files), text=f"{action} {f.name} ({i}/{len(files)})…")
            try:
                results.append(library.add_file(folder, f.name, f.getvalue()))
            except ValueError as exc:
                results.append(IngestResult(source_file=f.name, status="failed", error=str(exc)))
        progress.empty()
        st.session_state.file_results = results
        st.session_state.upload_round = (
            st.session_state.get("upload_round", 0) + 1
        )  # clear uploader
        st.rerun()

if results := st.session_state.pop("file_results", None):
    _show_results(results)
if error := st.session_state.pop("file_error", None):
    st.error(error)


# --- Library ---
@st.dialog("Transcript", width="large")
def _show_transcript(doc: DocumentRecord) -> None:
    """Read a recording's transcript, copy it, or download it as .txt."""
    transcript = library.transcript(doc.doc_id)
    if transcript is None:
        st.info("No transcript found for this file. Try Re-ingest.")
        return
    stem = Path(doc.source_file).stem
    st.caption(
        f"{transcript.source_name} · {len(transcript.segments)} segments · "
        f"Whisper '{transcript.model}'"
    )
    st.download_button(
        "Download .txt",
        data=transcript.to_text(),
        file_name=f"{stem} - transcript.txt",
        mime="text/plain",
        icon=":material/download:",
        width="stretch",
    )
    st.code(transcript.to_text(), language=None, wrap_lines=True, height=420)


def _render_document(doc: DocumentRecord) -> None:
    name_col, menu_col = st.columns([0.88, 0.12], vertical_alignment="center")
    title = document_title(doc.source_file) or doc.source_file.rsplit("/", 1)[-1]
    name_col.markdown(f"**{title}**")
    meta = [doc.doc_type, f"{doc.chunk_count} chunks"]
    if doc.week is not None:
        meta.insert(1, f"week {doc.week}")
    name_col.caption(" · ".join(meta) + f"  \n{doc.source_file.rsplit('/', 1)[-1]}")
    with menu_col.popover("", icon=":material/more_vert:", help="File options"):
        if is_media(Path(doc.source_file)) and st.button(
            "View transcript",
            key=f"tr-{doc.doc_id}",
            icon=":material/subtitles:",
            width="stretch",
        ):
            _show_transcript(doc)
        st.button(
            "Re-ingest",
            key=f"re-{doc.doc_id}",
            icon=":material/refresh:",
            width="stretch",
            on_click=_reingest,
            args=(doc.doc_id,),
        )
        confirm = st.checkbox(
            "Yes, delete it (also removes the file from data\\raw)", key=f"cf-{doc.doc_id}"
        )
        st.button(
            "Delete",
            key=f"del-{doc.doc_id}",
            icon=":material/delete:",
            width="stretch",
            disabled=not confirm,
            on_click=_delete,
            args=(doc.doc_id,),
        )


st.markdown("#### 📚 Your library")
modules = library.modules()
total = sum(len(m.documents) for m in modules)
if not total:
    st.info("No documents yet. Add files above.")
for info in modules:
    if not info.documents:
        continue
    count = len(info.documents)
    with st.expander(f"📘 {module_title(info.slug)} · {count} file{'s' * (count != 1)}"):
        for doc in info.documents:
            _render_document(doc)
