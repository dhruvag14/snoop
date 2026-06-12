import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "events.db"

def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute('''
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL,
                track_id INTEGER,
                score INTEGER,
                level TEXT,
                activity TEXT,
                bbox TEXT,
                snapshot_path TEXT
            )
        ''')
        conn.commit()
        # Ensure clip_path column exists for older DBs
        c.execute("PRAGMA table_info(events)")
        cols = [row[1] for row in c.fetchall()]
        if 'clip_path' not in cols:
            try:
                c.execute('ALTER TABLE events ADD COLUMN clip_path TEXT')
                conn.commit()
            except Exception:
                # best-effort schema migration; ignore if it fails
                pass


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


def save_event(ts, track_id, score, level, activity, bbox, snapshot_path=None):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(
            'INSERT INTO events (ts, track_id, score, level, activity, bbox, snapshot_path) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (ts, track_id, score, level, activity, str(bbox), snapshot_path)
        )
        conn.commit()
        return c.lastrowid


def list_events(limit=100):
    with get_conn() as conn:
        c = conn.cursor()
        try:
            c.execute('SELECT id, ts, track_id, score, level, activity, bbox, snapshot_path, clip_path FROM events ORDER BY ts DESC LIMIT ?', (limit,))
            rows = c.fetchall()
            keys = ['id', 'ts', 'track_id', 'score', 'level', 'activity', 'bbox', 'snapshot_path', 'clip_path']
            return [dict(zip(keys, r)) for r in rows]
        except sqlite3.OperationalError:
            # Fallback for older DBs without clip_path column
            c.execute('SELECT id, ts, track_id, score, level, activity, bbox, snapshot_path FROM events ORDER BY ts DESC LIMIT ?', (limit,))
            rows = c.fetchall()
            keys = ['id', 'ts', 'track_id', 'score', 'level', 'activity', 'bbox', 'snapshot_path']
            result = [dict(zip(keys, r)) for r in rows]
            for r in result:
                r['clip_path'] = None
            return result


def update_event_clip(event_id, clip_path):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute('UPDATE events SET clip_path = ? WHERE id = ?', (clip_path, int(event_id)))
        conn.commit()


def clear_snapshot_reference(filename):
    """Clear snapshot_path references matching filename (used when file deleted)."""
    with get_conn() as conn:
        c = conn.cursor()
        pattern = f"%{filename}"
        c.execute('UPDATE events SET snapshot_path = NULL WHERE snapshot_path LIKE ?', (pattern,))
        conn.commit()


def delete_event(event_id):
    """Delete an event row by id."""
    with get_conn() as conn:
        c = conn.cursor()
        c.execute('DELETE FROM events WHERE id = ?', (event_id,))
        conn.commit()


def clear_events():
    """Delete all event rows from the incidents database."""
    with get_conn() as conn:
        c = conn.cursor()
        c.execute('DELETE FROM events')
        conn.commit()
