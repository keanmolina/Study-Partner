import io
import json
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pypdf import PdfReader

from app.db import get_connection, init_db
from app.llm_provider import LLMProvider
from app.prompts import (
    build_coaching_prompt,
    build_flashcard_prompt,
    build_quiz_prompt,
)
from app.schemas import CoachingEvaluation, FlashcardDeck, QuizSet

init_db()
app = FastAPI(title="Study Partner")
llm = LLMProvider()

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

ALLOWED_ACTIVITY_TYPES = {"reading", "case_digest", "quiz", "paper", "recitation", "other"}


def _ensure_tasks_table() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS study_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                activity_type TEXT NOT NULL DEFAULT 'reading',
                due_at TEXT NOT NULL,
                est_minutes INTEGER DEFAULT 30,
                is_done INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (subject_id) REFERENCES subjects(id)
            )
            """
        )


_ensure_tasks_table()


class SubjectCreate(BaseModel):
    code: str
    title: str
    semester: str = "2nd Sem AY 2026-2027"
    subject_type: str = "law"
    focus_notes: str = ""


class SubjectUpdate(BaseModel):
    code: str | None = None
    title: str | None = None
    semester: str | None = None
    subject_type: str | None = None
    focus_notes: str | None = None


class MaterialCreate(BaseModel):
    subject_id: int
    title: str
    content: str


class TaskCreate(BaseModel):
    subject_id: int
    title: str
    activity_type: str = "reading"
    due_at: str
    est_minutes: int | None = 30


class QuizGenerateRequest(BaseModel):
    subject_id: int
    topic: str
    num_questions: int = 5
    material_context: str = ""
    material_id: int | None = None


class FlashcardGenerateRequest(BaseModel):
    subject_id: int
    topic: str
    num_cards: int = 6
    material_context: str = ""
    material_id: int | None = None
    save_to_deck: bool = True


class FlashcardReviewRequest(BaseModel):
    needs_review: bool


class CoachRequest(BaseModel):
    subject_id: int
    question: str
    user_answer: str
    material_context: str = ""
    material_id: int | None = None


def _get_subject(subject_id: int) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Subject not found")
    return dict(row)


def _resolve_material_context(subject_id: int, material_context: str, material_id: int | None) -> str:
    if material_context.strip():
        return material_context.strip()
    if material_id is None:
        return ""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT title, content FROM study_materials WHERE id = ? AND subject_id = ?",
            (material_id, subject_id),
        ).fetchone()
    if not row:
        return ""
    return f"[{row['title']}]\n{row['content']}"


def _normalize_due_at(raw_due: str) -> str:
    cleaned = raw_due.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="Due date/time cannot be empty.")
    try:
        parsed = datetime.fromisoformat(cleaned)
        return parsed.isoformat(timespec="minutes")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid due date format.") from exc


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/subjects")
def list_subjects(include_archived: bool = False) -> list[dict]:
    query = "SELECT * FROM subjects"
    if not include_archived:
        query += " WHERE is_active = 1"
    query += " ORDER BY id ASC"
    with get_connection() as conn:
        rows = conn.execute(query).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/subjects")
def create_subject(payload: SubjectCreate) -> dict:
    code = payload.code.strip().upper()
    title = payload.title.strip()
    if not code or not title:
        raise HTTPException(status_code=400, detail="Subject code and title cannot be empty.")
    subject_type = payload.subject_type if payload.subject_type in {"law", "policy", "management"} else "law"
    focus = payload.focus_notes.strip() or f"Focus on core concepts, key distinctions, and exam practice for {title}."
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO subjects (code, title, semester, subject_type, focus_notes, is_active)
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            (code, title, payload.semester.strip(), subject_type, focus),
        )
        new_id = cur.lastrowid
    return _get_subject(new_id)


@app.patch("/api/subjects/{subject_id}")
def update_subject(subject_id: int, payload: SubjectUpdate) -> dict:
    subj = _get_subject(subject_id)

    code = payload.code.strip().upper() if payload.code is not None else subj["code"]
    title = payload.title.strip() if payload.title is not None else subj["title"]
    semester = payload.semester.strip() if payload.semester is not None else subj["semester"]
    focus_notes = payload.focus_notes.strip() if payload.focus_notes is not None else subj["focus_notes"]

    if not code or not title:
        raise HTTPException(status_code=400, detail="Subject code and title cannot be empty.")

    if payload.subject_type is not None:
        subject_type = payload.subject_type if payload.subject_type in {"law", "policy", "management"} else "law"
    else:
        subject_type = subj["subject_type"]

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE subjects
            SET code = ?, title = ?, semester = ?, subject_type = ?, focus_notes = ?
            WHERE id = ?
            """,
            (code, title, semester, subject_type, focus_notes, subject_id),
        )
    return _get_subject(subject_id)


@app.patch("/api/subjects/{subject_id}/toggle-active")
def toggle_subject_active(subject_id: int) -> dict:
    subj = _get_subject(subject_id)
    new_val = 0 if subj["is_active"] else 1
    with get_connection() as conn:
        conn.execute("UPDATE subjects SET is_active = ? WHERE id = ?", (new_val, subject_id))
    return _get_subject(subject_id)


@app.get("/api/tasks/{subject_id}")
def list_tasks(subject_id: int) -> list[dict]:
    _get_subject(subject_id)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM study_tasks
            WHERE subject_id = ?
            ORDER BY is_done ASC, due_at ASC, id ASC
            """,
            (subject_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/tasks")
def create_task(payload: TaskCreate) -> dict:
    _get_subject(payload.subject_id)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Activity title cannot be empty.")
    act_type = payload.activity_type if payload.activity_type in ALLOWED_ACTIVITY_TYPES else "reading"
    due_at = _normalize_due_at(payload.due_at)
    est = max(5, min(payload.est_minutes or 30, 600))

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO study_tasks (subject_id, title, activity_type, due_at, est_minutes, is_done)
            VALUES (?, ?, ?, ?, ?, 0)
            """,
            (payload.subject_id, title, act_type, due_at, est),
        )
        new_id = cur.lastrowid
        row = conn.execute("SELECT * FROM study_tasks WHERE id = ?", (new_id,)).fetchone()
    return dict(row)


@app.patch("/api/tasks/{task_id}/toggle")
def toggle_task_done(task_id: int) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM study_tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Activity not found")
        new_done = 0 if row["is_done"] else 1
        conn.execute("UPDATE study_tasks SET is_done = ? WHERE id = ?", (new_done, task_id))
        updated = conn.execute("SELECT * FROM study_tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(updated)


@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: int) -> dict:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM study_tasks WHERE id = ?", (task_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Activity not found")
    return {"deleted": True, "id": task_id}


@app.get("/api/materials/{subject_id}")
def list_materials(subject_id: int) -> list[dict]:
    _get_subject(subject_id)
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM study_materials WHERE subject_id = ? ORDER BY id DESC",
            (subject_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/materials")
def create_material(payload: MaterialCreate) -> dict:
    _get_subject(payload.subject_id)
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO study_materials (subject_id, title, content)
            VALUES (?, ?, ?)
            """,
            (payload.subject_id, payload.title.strip(), payload.content.strip()),
        )
        new_id = cur.lastrowid
        row = conn.execute("SELECT * FROM study_materials WHERE id = ?", (new_id,)).fetchone()
    return dict(row)


@app.post("/api/materials/upload")
async def upload_material_file(
    subject_id: int = Form(...),
    title: str = Form(""),
    file: UploadFile = File(...),
) -> dict:
    _get_subject(subject_id)
    filename = file.filename or "uploaded_note"
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    lower_name = filename.lower()
    if lower_name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(raw))
            extracted = "\n\n".join(
                (page.extract_text() or "").strip() for page in reader.pages
            ).strip()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not read PDF: {exc}") from exc
    else:
        try:
            extracted = raw.decode("utf-8")
        except UnicodeDecodeError:
            extracted = raw.decode("latin-1", errors="replace").strip()

    if not extracted.strip():
        raise HTTPException(
            status_code=400,
            detail="No readable text found in that file (scanned image PDFs may need OCR or pasted text).",
        )

    clean_title = title.strip() or filename
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO study_materials (subject_id, title, content)
            VALUES (?, ?, ?)
            """,
            (subject_id, clean_title, extracted.strip()),
        )
        new_id = cur.lastrowid
        row = conn.execute("SELECT * FROM study_materials WHERE id = ?", (new_id,)).fetchone()
    return dict(row)


@app.delete("/api/materials/{material_id}")
def delete_material(material_id: int) -> dict:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM study_materials WHERE id = ?", (material_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Material not found")
    return {"deleted": True, "id": material_id}


@app.post("/api/quiz/generate")
def generate_quiz(req: QuizGenerateRequest) -> dict:
    subj = _get_subject(req.subject_id)
    context_text = _resolve_material_context(req.subject_id, req.material_context, req.material_id)
    sys_p, usr_p = build_quiz_prompt(
        code=subj["code"],
        title=subj["title"],
        subject_type=subj["subject_type"],
        focus_notes=subj["focus_notes"],
        topic=req.topic.strip(),
        num_questions=max(1, min(req.num_questions, 10)),
        material_context=context_text,
    )
    quiz_set: QuizSet = llm.generate_structured(sys_p, usr_p, QuizSet)
    questions_payload = [q.model_dump() for q in quiz_set.questions]

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO saved_quizzes (subject_id, topic, questions_json)
            VALUES (?, ?, ?)
            """,
            (req.subject_id, req.topic.strip(), json.dumps(questions_payload)),
        )
        quiz_id = cur.lastrowid

    return {
        "id": quiz_id,
        "subject_id": req.subject_id,
        "topic": req.topic.strip(),
        "questions": questions_payload,
    }


@app.get("/api/quizzes/{subject_id}")
def list_saved_quizzes(subject_id: int) -> list[dict]:
    _get_subject(subject_id)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, subject_id, topic, questions_json, created_at
            FROM saved_quizzes
            WHERE subject_id = ?
            ORDER BY id DESC
            LIMIT 20
            """,
            (subject_id,),
        ).fetchall()

    results = []
    for r in rows:
        item = dict(r)
        try:
            item["questions"] = json.loads(item.pop("questions_json"))
        except Exception:
            item.pop("questions_json", None)
            item["questions"] = []
        results.append(item)
    return results


@app.delete("/api/quizzes/{quiz_id}")
def delete_saved_quiz(quiz_id: int) -> dict:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM saved_quizzes WHERE id = ?", (quiz_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Saved quiz not found")
    return {"deleted": True, "id": quiz_id}


@app.post("/api/flashcards/generate")
def generate_flashcards(req: FlashcardGenerateRequest) -> dict:
    subj = _get_subject(req.subject_id)
    context_text = _resolve_material_context(req.subject_id, req.material_context, req.material_id)
    sys_p, usr_p = build_flashcard_prompt(
        code=subj["code"],
        title=subj["title"],
        subject_type=subj["subject_type"],
        focus_notes=subj["focus_notes"],
        topic=req.topic.strip(),
        num_cards=max(1, min(req.num_cards, 12)),
        material_context=context_text,
    )
    deck = llm.generate_structured(sys_p, usr_p, FlashcardDeck)

    saved_cards = []
    if req.save_to_deck:
        with get_connection() as conn:
            for card in deck.cards:
                tag = card.topic_tag.strip() or req.topic.strip()
                cur = conn.execute(
                    """
                    INSERT INTO flashcards (subject_id, front, back, topic_tag, times_reviewed, needs_review)
                    VALUES (?, ?, ?, ?, 0, 1)
                    """,
                    (req.subject_id, card.front, card.back, tag),
                )
                saved_cards.append(
                    {
                        "id": cur.lastrowid,
                        "front": card.front,
                        "back": card.back,
                        "topic_tag": tag,
                        "times_reviewed": 0,
                        "needs_review": 1,
                    }
                )
    return {"cards": saved_cards if req.save_to_deck else [c.model_dump() for c in deck.cards]}


@app.get("/api/flashcards/{subject_id}")
def get_flashcards(subject_id: int) -> list[dict]:
    _get_subject(subject_id)
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM flashcards WHERE subject_id = ? ORDER BY needs_review DESC, id DESC",
            (subject_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.patch("/api/flashcards/{card_id}/review")
def mark_flashcard_review(card_id: int, req: FlashcardReviewRequest) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Flashcard not found")
        conn.execute(
            """
            UPDATE flashcards
            SET times_reviewed = times_reviewed + 1, needs_review = ?
            WHERE id = ?
            """,
            (1 if req.needs_review else 0, card_id),
        )
        updated = conn.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()
    return dict(updated)


@app.delete("/api/flashcards/{card_id}")
def delete_flashcard(card_id: int) -> dict:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM flashcards WHERE id = ?", (card_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Flashcard not found")
    return {"deleted": True, "id": card_id}


@app.post("/api/coach")
def coach_answer(req: CoachRequest) -> dict:
    subj = _get_subject(req.subject_id)
    context_text = _resolve_material_context(req.subject_id, req.material_context, req.material_id)
    sys_p, usr_p = build_coaching_prompt(
        code=subj["code"],
        title=subj["title"],
        subject_type=subj["subject_type"],
        focus_notes=subj["focus_notes"],
        question=req.question.strip(),
        user_answer=req.user_answer.strip(),
        material_context=context_text,
    )
    evaluation = llm.generate_structured(sys_p, usr_p, CoachingEvaluation)

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO mistake_logs (subject_id, question, user_answer, missing_concept, coaching_feedback)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                req.subject_id,
                req.question.strip(),
                req.user_answer.strip(),
                evaluation.missing_or_wrong_element,
                json.dumps(evaluation.model_dump()),
            ),
        )
        log_id = cur.lastrowid

    return {"id": log_id, "evaluation": evaluation.model_dump()}


@app.get("/api/mistakes/{subject_id}")
def get_mistakes(subject_id: int) -> list[dict]:
    _get_subject(subject_id)
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM mistake_logs WHERE subject_id = ? ORDER BY id DESC LIMIT 20",
            (subject_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.delete("/api/mistakes/{mistake_id}")
def delete_mistake(mistake_id: int) -> dict:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM mistake_logs WHERE id = ?", (mistake_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Mistake log not found")
    return {"deleted": True, "id": mistake_id}