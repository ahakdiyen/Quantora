"""Local TradingView AI Agent Lens webhook relay (Python standard library)."""

import argparse
import hmac
import json
import math
import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

from bist_lens_db import DB_PATH, ISTANBUL, initialize


EVENTS = {"BAR_CLOSE", "LONG_SETUP", "SHORT_SETUP", "TRADE_UPDATE"}
STATUS = {
    "ACTIVE": "Aktif",
    "TARGET_1_HIT": "Hedef 1 görüldü",
    "TARGET_2_HIT": "Hedef 2 görüldü",
    "STOPPED": "Stop görüldü",
    "STOPPED_AFTER_T1": "Hedef 1 sonrası stop görüldü",
}


def format_alert(packet):
    event = packet["event"]
    if event == "BAR_CLOSE":
        return None

    trade = packet.get("trade")
    if not isinstance(trade, dict) or trade.get("side") not in ("LONG", "SHORT"):
        raise ValueError("Invalid trade")
    status = trade.get("status")
    if not isinstance(status, str) or status not in STATUS:
        raise ValueError("Invalid trade status")

    title = {
        "LONG_SETUP": "Long kurulum",
        "SHORT_SETUP": "Short kurulum",
        "TRADE_UPDATE": "Kurulum güncellemesi",
    }[event]
    fields = (
        ("entry", "Giriş"), ("stop", "Stop"),
        ("target_1", "Hedef 1"), ("target_2", "Hedef 2"),
    )
    lines = [
        f"Lens · {title}",
        f"{packet['symbol']} · Periyot {packet['timeframe']}",
        f"Mum kapanışı: {packet['time']}",
        f"Yön: {trade['side']} · {STATUS[status]}",
    ]
    for field, label in fields:
        value = trade.get(field)
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid {field}")
        lines.append(f"{label}: {value}")
    return "\n".join(lines)


def parse_packet(raw):
    packet = json.loads(raw)
    if not isinstance(packet, dict) or packet.get("schema") != "ai-agent-lens/v1":
        raise ValueError("Unexpected packet schema")
    if not isinstance(packet.get("event"), str) or packet["event"] not in EVENTS:
        raise ValueError("Unexpected event")
    for key, pattern in {
        "symbol": r"BIST:[A-Z0-9._-]{1,24}",
        "timeframe": r"[A-Z0-9]{1,12}",
        "time": r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
    }.items():
        value = packet.get(key)
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise ValueError(f"Invalid {key}")
    datetime.fromisoformat(packet["time"].replace("Z", "+00:00"))
    return packet


QUANTORA_FIELDS = (
    "open", "high", "low", "close", "volume", "buy_score", "sell_score",
    "rsi", "macd", "macd_signal", "macd_hist", "adx", "atr", "relative_volume",
    "ema_fast", "supertrend", "xu100_close", "xu100_ema50",
    "signal_stop", "signal_t1", "signal_t2", "t1_est_net_pct",
)


def parse_quantora(raw):
    packet = json.loads(raw)
    if not isinstance(packet, dict) or packet.get("schema") != "quantora/watchlist/v1":
        raise ValueError("Unexpected packet schema")
    symbol = packet["symbol"]
    interval = packet["timeframe"]
    if not re.fullmatch(r"BIST(?:_DLY)?:[A-Z0-9._-]{1,24}", symbol) or not re.fullmatch(r"[1-9][0-9]{0,3}", interval):
        raise ValueError("Expected a BIST symbol and a minute interval")
    symbol = symbol.replace("BIST_DLY:", "BIST:")
    if symbol == "BIST:XU100":
        raise ValueError("Expected a stock signal")
    bar_open = datetime.strptime(packet["bar_open"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    closed_at = int(packet["closed_at_ms"]) // 1000
    if not 0 < closed_at - int(bar_open.timestamp()) <= int(interval) * 60:
        raise ValueError("Invalid candle close time")
    values = {}
    for field in QUANTORA_FIELDS:
        value = packet[field]
        if value is None or value in ("", "na", "NaN", "nan", "null"):
            values[field] = None
            continue
        if type(value) not in (str, int, float):
            raise ValueError(f"Invalid {field}")
        values[field] = float(value)
        if not math.isfinite(values[field]):
            raise ValueError(f"Invalid {field}")
    for field in ("open", "high", "low", "close", "buy_score", "signal_stop", "signal_t1", "signal_t2"):
        if values[field] is None:
            raise ValueError(f"Missing {field}")
    if not 0 < values["low"] <= min(values["open"], values["close"]) <= max(values["open"], values["close"]) <= values["high"]:
        raise ValueError("Invalid candle prices")
    if not 0 <= values["signal_stop"] < values["close"] < values["signal_t1"] <= values["signal_t2"]:
        raise ValueError("Invalid signal levels")
    return {
        **values, "schema": packet["schema"], "source": "tradingview",
        "symbol": symbol, "timeframe_min": int(interval), "bar_open": packet["bar_open"],
        "closed_at": closed_at, "kind": "stock_buy", "state": "AL", "currency": "TRY",
        "entry": values["close"], "stop": values["signal_stop"],
        "target_1": values["signal_t1"], "target_2": values["signal_t2"],
        "net_target_1_pct": values["t1_est_net_pct"],
        "xu100_reference": "Son tamamlanmış XU100 referans mumu, gün içi grafikte önceki işlem günü",
    }


def format_quantora(event):
    stamp = datetime.fromtimestamp(event["closed_at"], ISTANBUL).strftime("%d.%m.%Y %H:%M")
    return (
        f"Quantora Signal · AL · {event['symbol']} · {event['timeframe_min']} dk\n"
        f"Mum kapanışı {stamp} (TSİ)\n"
        f"Giriş {event['entry']:g} · Stop {event['stop']:g}\n"
        f"Hedef 1 {event['target_1']:g} · Hedef 2 {event['target_2']:g}\n"
        f"AL puanı {event['buy_score']:g}/100"
    )


def deliver(db_path, bot_token, chat_id, dry_run):
    with closing(sqlite3.connect(db_path)) as db:
        while True:
            row = db.execute(
                "SELECT id, message FROM packets WHERE state = 'pending' ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                time.sleep(0.5)
                continue
            row_id, message = row
            if dry_run:
                print(message, flush=True)
            else:
                request = Request(
                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                    data=json.dumps({"chat_id": chat_id, "text": message}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                try:
                    with urlopen(request, timeout=8) as response:
                        if json.load(response).get("ok") is not True:
                            raise ValueError("Telegram rejected the message")
                except (OSError, ValueError) as exc:
                    print(f"Telegram delivery failed ({type(exc).__name__}); retry in 30s.", flush=True)
                    time.sleep(30)
                    continue
            with db:
                db.execute("UPDATE packets SET state = ? WHERE id = ?",
                           ("previewed" if dry_run else "sent", row_id))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--quantora", action="store_true", help="Accept Quantora watchlist JSON and use the desktop database.")
    args = parser.parse_args()
    if args.quantora:
        db_path = args.db or (DB_PATH.with_name("quantora-preview.db") if args.dry_run else DB_PATH)
    else:
        db_path = args.db or Path("lens-preview.sqlite3" if args.dry_run else "lens-packets.sqlite3")

    secret = os.environ.get("LENS_WEBHOOK_SECRET", "")
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", secret):
        parser.error("Set LENS_WEBHOOK_SECRET to a random URL-safe value of at least 32 characters.")
    if not args.dry_run and (
        not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", bot_token)
        or not re.fullmatch(r"-?\d+", chat_id)
    ):
        parser.error("Set TELEGRAM_BOT_TOKEN and numeric TELEGRAM_CHAT_ID.")

    if args.quantora:
        initialize(db_path)
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS packets (
                id INTEGER PRIMARY KEY, symbol TEXT, timeframe TEXT, candle_time TEXT,
                payload TEXT, message TEXT, state TEXT,
                UNIQUE (symbol, timeframe, candle_time)
            )
        """)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, message):
            body = json.dumps({"message": message}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path == "/health":
                self.reply(200, "running")
            else:
                self.reply(404, "not found")

        def do_POST(self):
            url = urlsplit(self.path)
            if url.path != ("/quantora" if args.quantora else "/webhook"):
                return self.reply(404, "not found")
            provided = parse_qs(url.query).get("token", [""])[0]
            if not hmac.compare_digest(provided.encode(), secret.encode()):
                return self.reply(401, "bad token")
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise ValueError("Invalid body length")
                self.connection.settimeout(2)
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError("Incomplete packet")
                if args.quantora:
                    event = parse_quantora(raw)
                    message = format_quantora(event)
                    key = (event["symbol"], str(event["timeframe_min"]), str(event["closed_at"]))
                else:
                    packet = parse_packet(raw)
                    message = format_alert(packet)
                    key = (packet["symbol"], packet["timeframe"], packet["time"])
            except (KeyError, TypeError, ValueError, OSError, OverflowError, RecursionError):
                return self.reply(400, "invalid signal packet")

            try:
                with closing(sqlite3.connect(db_path, timeout=0.5)) as db, db:
                    if args.quantora:
                        db.execute("""
                            INSERT INTO events (source, symbol, timeframe_min, closed_at, kind, state, payload)
                            VALUES ('tradingview', ?, ?, ?, 'stock_buy', 'AL', ?)
                            ON CONFLICT (source, symbol, timeframe_min, closed_at, kind) DO NOTHING
                        """, (event["symbol"], event["timeframe_min"], event["closed_at"],
                              json.dumps(event, ensure_ascii=False)))
                    db.execute("""
                        INSERT INTO packets (symbol, timeframe, candle_time, payload, message, state)
                        VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT (symbol, timeframe, candle_time) DO NOTHING
                    """, (*key, raw.decode("utf-8"), message, "pending" if message else "stored"))
            except (sqlite3.Error, UnicodeError):
                return self.reply(503, "could not store packet")
            self.reply(200, "received")

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        Thread(target=deliver, args=(db_path, bot_token, chat_id, args.dry_run), daemon=True).start()
        name = "Quantora" if args.quantora else "Lens"
        print(f"{name} relay on http://127.0.0.1:{server.server_port} · {db_path}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
