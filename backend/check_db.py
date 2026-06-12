import sqlite3
from pathlib import Path
p = Path(__file__).resolve().parent / 'events.db'
print('events.db:', p)
con = sqlite3.connect(p)
cols = [r[1] for r in con.execute("PRAGMA table_info(events)")]
print(cols)
