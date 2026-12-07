"""SQLite storage and synthetic Lens events for the desktop prototype."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


DB_PATH = Path(__file__).with_name("bist_lens.db")
ISTANBUL = timezone(timedelta(hours=3))

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe_min INTEGER NOT NULL CHECK(timeframe_min > 0),
    closed_at INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('stock_buy', 'index_state')),
    state TEXT NOT NULL CHECK(state IN ('AL', 'BEKLE', 'SAT')),
    payload TEXT NOT NULL CHECK(json_valid(payload)),
    UNIQUE(source, symbol, timeframe_min, closed_at, kind)
)
"""


def demo_events():
    for minute, state in ((5, "BEKLE"), (15, "AL"), (25, "SAT")):
        yield "BIST:XU100", minute, "index_state", state, {"state": state}

    for symbol, minute, close, risk, score in (
        ("AKBNK", 5, 68.10, 0.80, 78),
        ("THYAO", 15, 294.00, 4.00, 91),
        ("ASELS", 25, 245.20, 2.40, 86),
    ):
        net = ((close + 1.5 * risk) * 0.999 / (close * 1.001) - 1) * 100
        yield f"BIST:{symbol}", minute, "stock_buy", "AL", {
            "close": close, "entry": close, "stop": round(close - risk, 2),
            "target_1": round(close + 1.5 * risk, 2), "target_2": round(close + 3 * risk, 2),
            "buy_score": score, "net_target_1_pct": round(net, 2), "currency": "TRY",
        }


def initialize(path=DB_PATH):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS csv_settings (
            id INTEGER PRIMARY KEY CHECK(id=1), ollama_limit INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS chart_csv (
            event_id INTEGER PRIMARY KEY REFERENCES events(id), revision TEXT NOT NULL,
            filename TEXT NOT NULL, original BLOB NOT NULL, context TEXT NOT NULL, result TEXT
        )""")
        db.execute("CREATE TABLE IF NOT EXISTS ai_settings (id INTEGER PRIMARY KEY CHECK(id = 1), prompt TEXT NOT NULL)")
        if db.execute("PRAGMA user_version").fetchone()[0]:
            return
        db.execute(SCHEMA)
        db.execute("""
            CREATE TABLE IF NOT EXISTS analyses (
                event_id INTEGER PRIMARY KEY REFERENCES events(id),
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'complete', 'error')),
                result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json))
            )
        """)
        for symbol, minute, kind, state, data in demo_events():
            stamp = int(datetime(2026, 12, 4, 11, minute, tzinfo=ISTANBUL).timestamp())
            payload = json.dumps({
                "source": "demo", "symbol": symbol, "timeframe_min": 5,
                "closed_at": stamp, "kind": kind, "state": state, **data,
            }, ensure_ascii=False)
            cursor = db.execute("""
                INSERT INTO events (source, symbol, timeframe_min, closed_at, kind, state, payload)
                VALUES ('demo', ?, 5, ?, ?, ?, ?)
            """, (symbol, stamp, kind, state, payload))
            if kind == "stock_buy":
                db.execute("INSERT INTO analyses (event_id) VALUES (?)", (cursor.lastrowid,))
        db.execute("PRAGMA user_version = 1")


def dashboard_data(path=DB_PATH, *, source="demo"):
    with closing(sqlite3.connect(path, timeout=0.2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        index = db.execute("""
            SELECT state, closed_at, timeframe_min FROM events
            WHERE source = ? AND symbol = 'BIST:XU100' AND kind = 'index_state'
            ORDER BY closed_at DESC, id DESC LIMIT 1
        """, (source,)).fetchone()
        signals = db.execute("""
            SELECT e.id, e.symbol, e.state, e.closed_at, e.timeframe_min, e.payload,
                   a.status, a.result_json, c.filename, c.revision, c.result AS csv_result,
                   (SELECT x.state FROM events x
                    WHERE x.kind = 'index_state' AND x.symbol = 'BIST:XU100'
                      AND x.source = e.source AND x.timeframe_min = e.timeframe_min
                      AND x.closed_at <= e.closed_at
                    ORDER BY x.closed_at DESC, x.id DESC LIMIT 1) AS index_state
            FROM events e LEFT JOIN analyses a ON a.event_id = e.id
            LEFT JOIN chart_csv c ON c.event_id = e.id
            WHERE e.source = ? AND e.kind = 'stock_buy'
            ORDER BY e.closed_at DESC, e.id DESC
        """, (source,)).fetchall()
        return index, signals


def custom_prompt(path=DB_PATH):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("SELECT prompt FROM ai_settings WHERE id = 1").fetchone()
        return row[0] if row else ""


def attach_chart(event_id, filename, raw, context, path=DB_PATH):
    revision = uuid4().hex
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("""INSERT INTO chart_csv (event_id, revision, filename, original, context)
                      VALUES (?, ?, ?, ?, ?) ON CONFLICT(event_id) DO UPDATE SET
                      revision=excluded.revision, filename=excluded.filename, original=excluded.original,
                      context=excluded.context, result=NULL""",
                   (event_id, revision, filename, raw, json.dumps(context, ensure_ascii=False)))
    return revision


def csv_settings(path=DB_PATH):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("SELECT ollama_limit FROM csv_settings WHERE id=1").fetchone()
        return row[0] if row else 200


def save_csv_settings(ollama_limit, path=DB_PATH):
    if not 1 <= ollama_limit <= 100000:
        raise ValueError("Mum limitleri 1–100000 arasında olmalı.")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO csv_settings(id,ollama_limit) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET ollama_limit=excluded.ollama_limit", (ollama_limit,))


def chart_context(event_id, revision, path=DB_PATH, *, signal=None):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("SELECT context, filename, original FROM chart_csv WHERE event_id=? AND revision=?",
                         (event_id, revision)).fetchone()
        if not row:
            raise ValueError("Grafik dosyası değişti. Güncel dosyayla tekrar deneyin.")
        context = json.loads(row[0])
        if signal is not None and "grafik_mum_periyodu" not in context:
            from quantora_csv import read_chart
            return read_chart(row[1], signal, raw=row[2])[1]
        return context


def record_chart_result(event_id, revision, result, path=DB_PATH):
    with closing(sqlite3.connect(path)) as db, db:
        updated = db.execute("UPDATE chart_csv SET result=? WHERE event_id=? AND revision=?",
                             (json.dumps(result, ensure_ascii=False), event_id, revision))
        if not updated.rowcount:
            raise ValueError("Analiz sırasında grafik dosyası değişti.")


def save_prompt(prompt, path=DB_PATH):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO ai_settings VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET prompt = excluded.prompt", (prompt,))


def record_analysis(event, status, result, path=DB_PATH):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("""
            INSERT INTO analyses (event_id, status, result_json) VALUES (?, ?, ?)
            ON CONFLICT(event_id) DO UPDATE SET status = excluded.status, result_json = excluded.result_json
            WHERE analyses.status IS NOT 'complete' OR excluded.status = 'complete'
        """, (event["id"], status, json.dumps(result, ensure_ascii=False)))


if __name__ == "__main__":
    initialize()
    print(DB_PATH)
