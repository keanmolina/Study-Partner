from app.db import init_db, get_connection

if __name__ == "__main__":
    init_db()
    with get_connection() as conn:
        rows = conn.execute("SELECT id, code, title, subject_type FROM subjects").fetchall()
        for r in rows:
            print(f"[{r['id']}] {r['code']} - {r['title']} ({r['subject_type']})")