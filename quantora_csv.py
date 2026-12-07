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


def read_chart(file, signal=None, *, raw=None):
    file = Path(file)
    name = re.match(r"^BIST(?:_DLY)?[_:]([\w.-]+),\s*(\d+[HDWM]?|[HDWM])(?=$|[ _(.-])", file.stem, re.I)
    if signal and not name:
        raise ValueError("Sinyalle hisseyi eşleştirmek için TradingView dosya adını koruyun.")
    symbol, period = (value.upper() for value in name.groups()) if name else ("Belirtilmemiş", "")
    minutes = int(period) if period.isdigit() else None
    if period.endswith("H"):
        minutes = 60 * int(period[:-1] or 1)
    units = {"H": "saat", "D": "gün", "W": "hafta", "M": "ay"}
    description = f"{minutes} dakika" if minutes else "dosya adında belirtilmemiş"
    if period and period[-1] in units:
        description = f"{period[:-1] or 1} {units[period[-1]]}"
    if signal and signal["symbol"].split(":")[-1] != symbol:
        raise ValueError("Seçilen grafiğin hissesi sinyalle eşleşmiyor.")
    raw = file.read_bytes() if raw is None else raw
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
    cutoff = None
    alarm = json.loads(signal["payload"]) if signal else {}
    if signal and minutes == signal["timeframe_min"]:
        cutoff = signal["closed_at"] - minutes * 60
        if alarm.get("bar_open"):
            cutoff = bar_time(alarm["bar_open"])
    rows = {}
    for line_no, cells in enumerate(reader, 2):
        if not cells:
            continue
        if len(cells) != len(headers):
            raise ValueError(f"CSV satır {line_no}: sütun sayısı başlıkla uyuşmuyor.")
        stamp = bar_time(cells[positions["time"]].strip())
        values = []
        for i, cell in enumerate(cells):
            try:
                value = float(cell.replace(",", ".") if delimiter == ";" else cell)
            except ValueError:
                value = None
            values.append(value if value is not None and math.isfinite(value) else None)
        if any(values[positions[key]] is None for key in required[1:]):
            raise ValueError(f"CSV satır {line_no}: mum fiyatları okunamadı.")
        if stamp in rows:
            raise ValueError(f"CSV satır {line_no}: aynı mum zamanı tekrarlanmış.")
        rows[stamp] = values
    if not rows:
        raise ValueError("CSV dosyasında mum bulunamadı.")
    all_stamps = sorted(rows)
    stamps = all_stamps
    matched_open = cutoff is not None and cutoff in rows
    if signal:
        if matched_open:
            stamps = [t for t in stamps if t <= cutoff]
        else:
            # A subsequent bar opening proves the preceding bar was complete by the alarm.
            end = signal["closed_at"]
            stamps = [t for i, t in enumerate(all_stamps)
                      if (i+1 < len(all_stamps) and all_stamps[i+1] <= end)
                      or (minutes and t + minutes * 60 <= end)]
        if not stamps:
            raise ValueError("Grafikte sinyal anında tamamlandığı doğrulanabilen bir mum yok.")
    cutoff = stamps[-1]
    status = "belirsiz"
    evidence = "CSV'de doğrulanmış kapanış veya seans bilgisi yok."
    if confirmed is not None and rows[cutoff][confirmed] in (0, 1):
        status = "kapalı" if rows[cutoff][confirmed] == 1 else "CSV alındığında onaysız"
        evidence = "TradingView QS2_bar_confirmed"
    if signal and status == "CSV alındığında onaysız":
        raise ValueError("CSV'deki sinyal mumu henüz onaylanmamış.")
    if matched_open and status == "belirsiz" and alarm.get("bar_open"):
        status, evidence = "kapalı", "Kapanış alarmıyla eşleşen mum açılış zamanı"
    def iso(t):
        return datetime.fromtimestamp(t, ISTANBUL).isoformat()
    volume = next((keys.index(k) for k in ("volume", "qs2_volume", "hacim") if k in keys), None)
    candles = [[t, *(rows[t][positions[k]] for k in required[1:]),
                rows[t][volume] if volume is not None else None] for t in stamps]
    indicators = []
    seen = {}
    for i, title in enumerate(headers):
        key = keys[i]
        if key in required or i == volume or key in ("anchor glow", "telegram sohbet id"):
            continue
        if signal and any(term in key for term in ("lagging span", "chikou", "gecikmeli çizgi")):
            continue  # Back-plotted values can expose prices after the signal.
        series = tuple(rows[t][i] for t in stamps)
        if not any(v is not None for v in series):
            continue
        identity = (key, series)
        if identity in seen or (key == "qs2_volume" and volume is not None and all(rows[t][volume] == v for t,v in zip(stamps,series))):
            continue
        seen[identity] = i
        latest = next(j for j in range(len(series)-1, -1, -1) if series[j] is not None)
        indicators.append([title, series[-2] if len(series)>1 else None, series[-1], stamps[latest], series[latest]])
    focus = {}
    for title, previous, current, _, _ in indicators:
        if current is not None and title.lower() in {
            "qs2_rsi", "qs2_macd_hist", "qs2_adx", "qs2_supertrend", "qs2_relative_volume",
            "rsi", "adx", "macd", "supertrend"
        }:
            focus.setdefault(title, []).append({"önceki_satır": previous, "son_satır": current})
    return raw, {"grafik_mum_periyodu": description,
                 "analiz_satiri": {"mum_acilisi": iso(cutoff), "kapanis": candles[-1][4],
                                   "onceki_grafik_mumu_kapanisi": candles[-2][4] if len(candles) > 1 else None,
                                   "ayni_satirdaki_gostergeler": focus},
                 "sembol": symbol, "periyot": period, "periyot_dk": minutes,
                 "saat_dilimi": "Europe/Istanbul", "csv_baslangic": iso(all_stamps[0]), "csv_bitis": iso(all_stamps[-1]),
                 "toplam_mum_sayisi": len(rows), "uygun_mum_sayisi": len(stamps),
                 "analiz_mumu_acilisi": iso(cutoff), "analiz_mumu_durumu": status, "durum_kaynagi": evidence,
                 "mum_sutunlari": ["unix_saniye", "open", "high", "low", "close", "volume"],
                 "son_mumlar": candles, "gosterge_sutunlari": ["ad", "onceki", "analiz_mumu", "son_dolu_unix", "son_dolu_deger"],
                 "gostergeler": indicators}
