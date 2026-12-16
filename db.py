import sqlite3
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("HOMARA_DATA_DIR") or (BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.environ.get("HOMARA_DB_FILE") or (DATA_DIR / "homara.sqlite3"))

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS daily_log (
          day TEXT PRIMARY KEY,
          projekt INTEGER NOT NULL DEFAULT 0,
          kreativ INTEGER NOT NULL DEFAULT 0,
          koerper INTEGER NOT NULL DEFAULT 0,
          operativ INTEGER NOT NULL DEFAULT 0,
          reaktiv INTEGER NOT NULL DEFAULT 0,
          engpass TEXT
        );
        """)
