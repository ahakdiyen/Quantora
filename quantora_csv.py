"""TradingView grafik dosyasından sinyal anında kullanılabilecek sayısal verileri hazırlar."""

import csv
from datetime import datetime
import io
import json
import math
from pathlib import Path
import re

from bist_lens_db import ISTANBUL


def bar_time(value):
    if value.isdigit():
        stamp = int(value)
        return stamp // 1000 if stamp >= 10**12 else stamp
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ISTANBUL)
    return int(moment.timestamp())


def read_chart(file, signal):
    file = Path(file)
    symbol = signal["symbol"].split(":")[-1]
    minutes = signal["timeframe_min"]
    name = re.match(r"^BIST(?:_DLY)?[_:](\w+),\s*(\d+)(?=$|[ _(.-])", file.stem, re.I)
    if not name or name[1].upper() != symbol or int(name[2]) != minutes:
        raise ValueError(f"{symbol} için {minutes} dakikalık grafik CSV’sini TradingView dosya adıyla seçin (BIST_{symbol}, {minutes}.csv).")
    raw = file.read_bytes()
    stream = io.StringIO(raw.decode("utf-8-sig"), newline="")
    delimiter = ";" if stream.readline().count(";") > 3 else ","
    stream.seek(0)
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    headers = [cell.strip() for cell in next(reader, [])]
    keys = [key.lower() for key in headers]
    required = ("time", "open", "high", "low", "close")
    if any(keys.count(key) != 1 for key in required):
        raise ValueError("CSV’de time, open, high, low ve close başlıkları birer kez bulunmalı.")
    positions = {key: keys.index(key) for key in required}
    confirmed = keys.index("qs2_bar_confirmed") if "qs2_bar_confirmed" in keys else None
    cutoff = signal["closed_at"] - minutes * 60
    # Webhook provides the actual open, including shortened session-end bars.
    alarm = json.loads(signal["payload"])
    if alarm.get("bar_open"):
        cutoff = bar_time(alarm["bar_open"])
    rows = {}
    for line_no, cells in enumerate(reader, 2):
        if not cells:
            continue
        if len(cells) != len(headers):
            raise ValueError(f"CSV satır {line_no}: sütun sayısı başlıkla uyuşmuyor.")
        stamp = bar_time(cells[positions["time"]].strip())
        if stamp > cutoff:
            continue
        values = []
        for i, cell in enumerate(cells):
            try:
                value = float(cell.replace(",", ".") if delimiter == ";" else cell)
            except ValueError:
                value = None
            values.append(value if value is not None and math.isfinite(value) else None)
        if confirmed is not None and values[confirmed] != 1:
            continue
        if any(values[positions[key]] is None for key in required[1:]):
            raise ValueError(f"CSV satır {line_no}: mum fiyatları okunamadı.")
        if stamp in rows:
            raise ValueError(f"CSV satır {line_no}: aynı mum zamanı tekrarlanmış.")
        rows[stamp] = values
    if cutoff not in rows:
        raise ValueError("Dosyada seçili sinyalin kapanmış mumu bulunamadı. Grafik tarihini ve zaman dilimini kontrol edin.")
    stamps = sorted(rows)
    candles = []
    volume = keys.index("volume") if "volume" in keys else None
    for stamp in stamps[-30:]:
        candle = {key: rows[stamp][positions[key]] for key in required[1:]}
        candle["time"] = datetime.fromtimestamp(stamp, ISTANBUL).isoformat()
        if volume is not None:
            candle["volume"] = rows[stamp][volume]
        candles.append(candle)
    previous = stamps[-2] if len(stamps) > 1 else None
    # Keep the original heading and position, including duplicate titles from different indicators.
    indicators = [[title, rows[previous][i] if previous is not None else None, rows[cutoff][i]]
                  for i, title in enumerate(headers) if keys[i] not in (*required, "volume")
                  and (rows[cutoff][i] is not None or (previous is not None and rows[previous][i] is not None))
                  and not any(term in keys[i] for term in ("lagging span", "chikou", "gecikmeli çizgi"))]
    return raw, {"sembol": symbol, "periyot_dk": minutes, "uygun_mum_sayisi": len(rows),
                 "son_mumlar": candles, "gosterge_sutunlari": ["ad", "onceki_mum", "sinyal_mumu"],
                 "gostergeler": indicators}
