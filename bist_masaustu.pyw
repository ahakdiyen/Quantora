"""Windows masaüstü prototipi. Ekrandaki bütün kayıtlar örnektir."""

from datetime import datetime
import csv
import json
from pathlib import Path
from queue import Empty, Queue
import sqlite3
from threading import Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import bist_ai
from bist_lens_db import ISTANBUL, attach_chart, csv_settings, custom_prompt, dashboard_data, initialize, save_csv_settings, save_prompt
from quantora_csv import read_chart


BG = "#0b131b"
SURFACE = "#131f2a"
EDGE = "#263747"
FG = "#edf4fa"
MUTED = "#a9bbc9"
ACCENT = "#74e2b3"
DECISION = {"AL": ACCENT, "BEKLE": "#f5c57b", "SAT": "#ff9c9c"}


def close_time(stamp, fmt="%H:%M"):
    return datetime.fromtimestamp(stamp, ISTANBUL).strftime(fmt)


def decimal(value):
    return "—" if value is None else f"{value:.2f}".replace(".", ",")


def label(parent, text, *, size=11, color=FG, background=SURFACE, bold=False, **options):
    font = ("Segoe UI", size, "bold" if bold else "normal")
    return tk.Label(parent, text=text, font=font, fg=color, bg=background, **options)


def probe_ollama(window, on_result):
    results = Queue()

    def run():
        try:
            bist_ai.check_connection()
        except ValueError as error:
            results.put(str(error))
        else:
            results.put("")

    def poll():
        if not window.winfo_exists():
            return
        try:
            error_message = results.get_nowait()
        except Empty:
            window._root().after(100, poll)
        else:
            on_result(error_message)

    Thread(target=run, daemon=True).start()
    window._root().after(100, poll)


def usage_summary(result):
    text = (f"{result['provider']} · {result['model']} · Giriş {result.get('input_tokens') or '—'} token"
            f" · Çıkış {result.get('output_tokens') or '—'} token · {result['elapsed_s']} sn")
    chart = json.loads(result["request_json"]).get("grafik_csv")
    if chart:
        text += f"\nCSV {chart['toplam_mum_sayisi']} mum · Gönderilen {chart['gonderilen_mum_sayisi']} mum"
    return text


def show_debug(parent, result):
    window = tk.Toplevel(parent)
    window.title("Debug · " + result["model"])
    box = tk.Text(window, wrap="word", width=100, height=32)
    box.pack(expand=True, fill="both")
    box.insert("1.0", usage_summary(result) + "\n\nSistem komutu\n" + result["prompt"] +
               "\n\nGönderilen kullanıcı JSON’u\n" + result["request_json"])
    box.configure(state="disabled")


class AISettings(tk.Toplevel):
    def __init__(self, parent, on_status):
        super().__init__(parent)
        self.title("AI Ayarları · Quantora")
        self.transient(parent)
        self.configure(bg=SURFACE, padx=24, pady=20)
        self.resizable(False, False)
        self.on_status = on_status
        label(self, "Yerel Ollama", size=17, bold=True).pack(anchor="w")
        label(self, f"{bist_ai.MODEL}  ·  {bist_ai.HOST}:{bist_ai.PORT}", color=MUTED).pack(anchor="w", pady=(8, 2))
        self.status = label(self, "", color=MUTED, wraplength=440, justify="left")
        self.status.pack(anchor="w", pady=(8, 10))
        self.test = tk.Button(self, text="Bağlantıyı sına", command=self.start_test)
        self.test.pack(anchor="w")
        local_limit = csv_settings()
        options = tk.Frame(self, bg=SURFACE)
        options.pack(fill="x", pady=8)
        label(options, "Ollama CSV mum limiti").pack(side="left")
        self.csv_limit = tk.Entry(options, width=9)
        self.csv_limit.insert(0, str(local_limit))
        self.csv_limit.pack(side="left", padx=5)
        tk.Button(options, text="Limiti kaydet", command=self.save_csv).pack(side="left")
        label(self, "Analiz komutu", size=13, bold=True).pack(anchor="w", pady=(20, 5))
        self.prompt = tk.Text(self, width=61, height=10, wrap="word", font=("Segoe UI", 10), undo=True)
        self.prompt.insert("1.0", custom_prompt() or bist_ai.DEFAULT_PROMPT)
        self.prompt.pack(fill="x")
        prompt_row = tk.Frame(self, bg=SURFACE)
        prompt_row.pack(fill="x", pady=(7, 0))
        tk.Button(prompt_row, text="Komutu kaydet", command=self.save_analysis_prompt).pack(side="left")
        tk.Button(prompt_row, text="Varsayılanı yükle", command=self.reset_analysis_prompt).pack(side="right")
        self.prompt_status = label(self, "Kaydedilen komut sonraki analizlerde kullanılır.", color=MUTED)
        self.prompt_status.pack(anchor="w", pady=(6, 0))
        self.grab_set()
        self.start_test()

    def save_csv(self):
        try:
            save_csv_settings(int(self.csv_limit.get()))
        except (ValueError, sqlite3.Error):
            self.status.configure(text="Ayar kaydedilemedi. Mum limitlerini 1–100000 arasında girin.")
        else:
            self.status.configure(text="CSV mum limiti kaydedildi.")

    def reset_analysis_prompt(self):
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", bist_ai.DEFAULT_PROMPT)
        self.prompt_status.configure(text="Uygulamak için Komutu kaydet’e bas.")

    def save_analysis_prompt(self):
        prompt = self.prompt.get("1.0", "end-1c").strip()
        if not prompt:
            self.prompt_status.configure(text="Analiz komutunu yaz veya varsayılanı yükle.")
            return
        try:
            save_prompt("" if prompt == bist_ai.DEFAULT_PROMPT else prompt)
        except sqlite3.Error:
            self.prompt_status.configure(text="Analiz komutu kaydedilemedi.")
            return
        self.prompt_status.configure(text="Analiz komutu kaydedildi.")

    def start_test(self):
        self.test.configure(state="disabled")
        self.status.configure(text="Ollama ve yerel model kontrol ediliyor…")

        def finish(error_message):
            self.test.configure(state="normal")
            self.status.configure(text=error_message or f"{bist_ai.MODEL} yerel analiz için hazır.")
            self.on_status("Bağlantı hatası" if error_message else "Hazır",
                           DECISION["SAT"] if error_message else ACCENT)

        probe_ollama(self, finish)


class Dashboard:
    def __init__(self, root):
        self.root = root
        self.snapshot = None
        self.signals = []
        self.source = "demo"
        self.analyzing = False
        self.chart_jobs = set()
        self.next_auto_attempt = 0
        self.ai_status_version = 0
        root.title("Quantora v2")
        root.configure(bg=BG)
        root.geometry("1040x660")
        root.minsize(830, 580)

        header = tk.Frame(root, bg=BG)
        header.pack(fill="x", padx=28, pady=(23, 16))
        label(header, "Quantora", size=25, background=BG, bold=True).pack(side="left")
        tk.Button(header, text="Manuel CSV analizi", command=self.manual_analysis).pack(side="left", padx=12)
        tk.Button(header, text="AI Ayarları", command=lambda: AISettings(root, self.set_ai_status),
                  bg=SURFACE, fg=FG, padx=12, pady=4, relief="flat").pack(side="right", padx=(16, 0))
        self.ai_status = label(header, "", color=MUTED, background=BG, bold=True)
        self.ai_status.pack(side="right", padx=(16, 0))
        self.connection_status = label(header, "Örnek veriler", color=ACCENT, background=BG, bold=True)
        self.connection_status.pack(side="right")

        index_card = tk.Frame(root, bg=SURFACE, highlightbackground=EDGE, highlightthickness=1)
        index_card.pack(fill="x", padx=28)
        label(index_card, "XU100", size=13, bold=True).pack(side="left", padx=(16, 12), pady=12)
        self.index_state = label(index_card, "—", color=MUTED, bold=True)
        self.index_state.pack(side="left")
        self.index_time = label(index_card, "", color=MUTED)
        self.index_time.pack(side="right", padx=16)

        body = tk.Frame(root, bg=BG)
        body.pack(expand=True, fill="both", padx=28, pady=(16, 24))
        sidebar = tk.Frame(body, bg=SURFACE, width=260, highlightbackground=EDGE, highlightthickness=1)
        sidebar.pack(side="left", fill="y", padx=(0, 14))
        sidebar.pack_propagate(False)
        label(sidebar, "Hisse sinyalleri", size=13, bold=True).pack(anchor="w", padx=16, pady=(15, 10))
        self.analyze_button = tk.Button(sidebar, text="Örnekleri analiz et", command=self.start_analysis)
        self.analyze_button.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        self.analysis_status = label(sidebar, "", color=MUTED, wraplength=225, justify="left")
        self.analysis_status.pack(side="bottom", anchor="w", padx=12, pady=(0, 5))

        self.signal_list = tk.Listbox(
            sidebar, bg=SURFACE, fg=FG, selectbackground=EDGE, selectforeground=ACCENT,
            exportselection=False, activestyle="none", relief="flat", borderwidth=0,
            highlightthickness=0, font=("Segoe UI", 13),
        )
        self.signal_list.pack(expand=True, fill="both", padx=12, pady=(0, 12))

        self.detail = tk.Frame(body, bg=SURFACE, highlightbackground=EDGE, highlightthickness=1)
        self.detail.pack(side="left", expand=True, fill="both")
        self.signal_list.bind("<<ListboxSelect>>", self.show_signal)
        self.refresh()
        self.check_local_ai()

    def set_ai_status(self, status, color):
        self.ai_status_version += 1
        self.ai_status.configure(text=f"●  Ollama · {status}", fg=color)

    def check_local_ai(self):
        self.set_ai_status("Kontrol ediliyor", DECISION["BEKLE"])
        version = self.ai_status_version

        def finish(error_message):
            if version != self.ai_status_version:
                return
            if error_message:
                self.set_ai_status("Bağlantı hatası", DECISION["SAT"])
            else:
                self.set_ai_status("Hazır", ACCENT)

        probe_ollama(self.root, finish)

    def refresh(self):
        try:
            index, signals = dashboard_data(source="tradingview")
            if signals:
                self.source = "tradingview"
                self.connection_status.configure(text="TradingView sinyalleri", fg=ACCENT)
                if not self.analyzing:
                    self.analyze_button.configure(text="Sinyalleri analiz et")
            else:
                self.source = "demo"
                index, signals = dashboard_data()
                self.connection_status.configure(text="Örnek veriler", fg=ACCENT)
            if (index, signals) != self.snapshot:
                self.snapshot = index, signals
                previous = self.signal_list.curselection()
                selected_id = self.signals[previous[0]]["id"] if previous else None
                self.signals = signals
                state = index["state"] if index else "—"
                self.index_state.configure(text=state, fg=DECISION.get(state, MUTED))
                self.index_time.configure(text=(
                    f"{index['timeframe_min']} dk  ·  Son kapanış {close_time(index['closed_at'])}"
                    if index else "Endeks kaydı bekleniyor"
                ))
                self.signal_list.delete(0, "end")
                active = 0
                for position, signal in enumerate(signals):
                    symbol = signal["symbol"].split(":")[-1]
                    self.signal_list.insert("end", f"  {symbol}   ·   {close_time(signal['closed_at'])}")
                    if signal["id"] == selected_id:
                        active = position
                if signals:
                    self.signal_list.selection_set(active)
                    self.signal_list.see(active)
                self.show_signal()
            if self.source == "tradingview" and not self.analyzing and monotonic() >= self.next_auto_attempt:
                if any(signal["status"] in (None, "pending") for signal in signals):
                    self.start_analysis(automatic=True)
        except sqlite3.Error:
            self.connection_status.configure(text="Veritabanı okunamadı", fg=DECISION["SAT"])
        finally:
            self.root.after(2000, self.refresh)

    def start_analysis(self, *, automatic=False):
        if self.analyzing:
            return
        source = self.source
        repeat = not automatic and all(signal["status"] == "complete" for signal in self.signals)
        if repeat and not messagebox.askyesno(
            "Analiz", "Listedeki sinyaller yerel Qwen modelinde yeniden analiz edilsin mi?", parent=self.root
        ):
            return
        self.analyzing = True
        self.next_auto_attempt = monotonic() + 30
        self.analyze_button.configure(state="disabled")
        self.analysis_status.configure(text="Qwen sinyalleri yerel olarak analiz ediyor…")
        results = Queue()

        def run():
            try:
                completed, errors = bist_ai.analyze_signals(source=source, repeat=repeat, pending_only=automatic)
            except (OSError, sqlite3.Error, ValueError) as error:
                results.put(str(error))
            else:
                message = f"{completed} analiz kaydedildi."
                if errors:
                    message += f" {len(errors)} hata. {errors[0]}"
                results.put(message)

        def poll():
            try:
                message = results.get_nowait()
            except Empty:
                self.root.after(100, poll)
                return
            self.analysis_status.configure(text=message)
            self.analyzing = False
            self.analyze_button.configure(state="normal")
            self.check_local_ai()

        Thread(target=run, daemon=True).start()
        self.root.after(100, poll)

    def manual_analysis(self):
        file = filedialog.askopenfilename(parent=self.root, title="Manuel analiz için grafik seç",
                                          filetypes=[("TradingView CSV", "*.csv")])
        if not file:
            return
        window = tk.Toplevel(self.root)
        window.title("Manuel CSV analizi · Quantora")
        window.configure(bg=SURFACE, padx=18, pady=16)
        header = tk.Frame(window, bg=SURFACE)
        header.pack(fill="x")
        decision_badge = label(header, "", size=15, bold=True, padx=12, pady=4)
        label(header, Path(file).name, size=14, bold=True, wraplength=420,
              justify="left").pack(side="left")
        status = label(window, "Grafik okunuyor ve analiz ediliyor…", color=MUTED)
        status.pack(anchor="w", pady=8)
        output = tk.Text(window, width=70, height=13, wrap="word", bg=BG, fg=FG, padx=10, pady=8)
        output.configure(state="disabled")
        output.pack(fill="both", expand=True)
        results = Queue()

        def run():
            try:
                start = monotonic()
                _, chart = read_chart(file)
                result = bist_ai.analyze_manual(chart)
                result["elapsed_s"] = round(monotonic() - start, 2)
                stamp = chart["analiz_mumu_acilisi"]
                heading = f"{chart['sembol']} · Mum açılışı {stamp}"
                body = result["price_summary"] + "\n\n" + result["reason"] + "\n\nVeri sınırı — " + result["limitation"]
                results.put((heading, body, result))
            except (OSError, ValueError, csv.Error, OverflowError, sqlite3.Error) as error:
                results.put(("Analiz tamamlanamadı", str(error), None))

        def poll():
            try:
                heading, body, result = results.get_nowait()
            except Empty:
                window.after(150, poll)
                return
            status.configure(text=heading)
            if result:
                decision = result["decision"]
                decision_badge.configure(text=decision, bg=DECISION[decision], fg=BG)
                decision_badge.pack(side="right", padx=(12, 0))
                body += "\n\n" + usage_summary(result)
                tk.Button(window, text="Debug", command=lambda: show_debug(window, result)).pack()
            output.configure(state="normal")
            output.insert("1.0", body)
            output.configure(state="disabled")

        Thread(target=run, daemon=True).start()
        window.after(150, poll)

    def start_chart(self, signal, upload):
        event_id = signal["id"]
        if event_id in self.chart_jobs:
            return
        file = None
        if upload:
            file = filedialog.askopenfilename(parent=self.root, title=f"{signal['symbol']} grafik CSV’si",
                                              filetypes=[("TradingView CSV", "*.csv")])
            if not file:
                return
        self.chart_jobs.add(event_id)
        self.show_signal()
        results = Queue()

        def run():
            try:
                revision = signal["revision"]
                if file:
                    raw, context = read_chart(file, signal)
                    revision = attach_chart(event_id, Path(file).name, raw, context)
                bist_ai.analyze_chart(signal, revision)
            except (OSError, ValueError, csv.Error, sqlite3.Error, OverflowError) as error:
                results.put(str(error))
            else:
                results.put("")

        def poll():
            try:
                error = results.get_nowait()
            except Empty:
                self.root.after(100, poll)
                return
            self.chart_jobs.discard(event_id)
            self.snapshot = None
            self.show_signal()
            if error:
                messagebox.showerror(f"{signal['symbol']} · Grafik CSV", error, parent=self.root)

        Thread(target=run, daemon=True).start()
        self.root.after(100, poll)

    def show_signal(self, _event=None):
        selection = self.signal_list.curselection()
        for child in self.detail.winfo_children():
            child.destroy()
        if not selection:
            label(self.detail, "Henüz hisse sinyali yok", color=MUTED).pack(pady=24)
            return
        signal = self.signals[selection[0]]
        payload = json.loads(signal["payload"])
        index_status = signal["index_state"]
        if not index_status and payload.get("xu100_close") is not None and payload.get("xu100_ema50") is not None:
            index_status = "EMA 50 üstünde" if payload["xu100_close"] > payload["xu100_ema50"] else "EMA 50 altında/eşit"
        result = json.loads(signal["result_json"] or "{}")
        analysis_state = result.get("decision") or {"complete": "Tamamlandı", "error": "Hata"}.get(signal["status"], "Bekliyor")

        inset = tk.Frame(self.detail, bg=SURFACE)
        inset.pack(expand=True, fill="both", padx=21, pady=16)
        label(inset, signal["symbol"].split(":")[-1], size=25, bold=True).pack(anchor="w")
        stamp = close_time(signal["closed_at"], "%d.%m.%Y %H:%M")
        label(inset, f"Sinyal mumu  {stamp}  ·  {signal['timeframe_min']} dk", color=MUTED).pack(anchor="w", pady=(0, 14))
        chart_bar = tk.Frame(inset, bg=SURFACE)
        chart_bar.pack(fill="x", pady=(0, 8))
        busy = signal["id"] in self.chart_jobs
        ready = not busy and signal["status"] == "complete"
        tk.Button(chart_bar, text="Grafik CSV yükle", state="normal" if ready else "disabled",
                  command=lambda: self.start_chart(signal, True)).pack(side="left")
        tk.Button(chart_bar, text="CSV ile yeniden analiz et", state="normal" if ready and signal["revision"] else "disabled",
                  command=lambda: self.start_chart(signal, False)).pack(side="left", padx=5)
        status = signal["filename"] or ("İlk analiz bekleniyor" if not ready else "")
        label(chart_bar, "CSV işleniyor…" if busy else status, size=9, color=MUTED, wraplength=220).pack(side="left")

        decisions = tk.Frame(inset, bg=SURFACE)
        decisions.pack(fill="x")
        for column, (name, value) in enumerate((
            ("Quantora Signal", signal["state"]), ("XU100 referansı", index_status or "Veri yok"),
            ("AI analizi", analysis_state),
        )):
            decisions.columnconfigure(column, weight=1, uniform="decisions")
            cell = tk.Frame(decisions, bg=BG)
            cell.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0))
            label(cell, name, size=10, color=MUTED, background=BG).pack(pady=(8, 2))
            label(cell, value, size=15, color=DECISION.get(value, MUTED), background=BG, bold=True).pack(pady=(0, 8))

        label(inset, "Quantora Signal işlem seviyeleri (TL)", size=12, bold=True).pack(anchor="w", pady=(16, 4))
        levels = tk.Frame(inset, bg=SURFACE)
        levels.pack(fill="x")
        for column, (name, key) in enumerate((("Giriş", "entry"), ("Stop", "stop"), ("Hedef 1", "target_1"), ("Hedef 2", "target_2"))):
            levels.columnconfigure(column, weight=1, uniform="levels")
            label(levels, name, color=MUTED).grid(row=0, column=column, sticky="w")
            label(levels, decimal(payload.get(key)), size=14, bold=True).grid(row=1, column=column, sticky="w")

        label(inset, "Sinyal ölçümleri", size=12, bold=True).pack(anchor="w", pady=(17, 5))
        score = payload.get("buy_score")
        score_text = f"{score}/100" if score is not None else "—"
        net = payload.get("net_target_1_pct")
        net_text = f"%{decimal(net)}" if net is not None else "—"
        label(inset, f"AL puanı  {score_text}     ·     İlk hedef tahmini net  {net_text}", color=MUTED).pack(anchor="w")
        if result.get("reason") or result.get("error"):
            tabs = ttk.Notebook(inset)
            tabs.pack(fill="both", expand=True, pady=(8, 0))
            for heading, item in (("Sinyal yorumu", result), ("CSV ile yorum", json.loads(signal["csv_result"] or "{}"))):
                if not item:
                    continue
                analysis = tk.Text(tabs, height=5, wrap="word", bg=BG, fg=FG, relief="flat",
                                   padx=9, pady=7, font=("Segoe UI", 10))
                text = item.get("reason") or item.get("error", "")
                if item.get("price_summary"):
                    text = item["price_summary"] + "\n\n" + text
                if item.get("limitation"):
                    text += "\n\nVeri sınırı — " + item["limitation"]
                if "request_json" in item:
                    text += "\n\n" + usage_summary(item)
                    tk.Button(tabs.master, text=heading + " · Debug",
                              command=lambda r=item: show_debug(self.root, r)).pack(side="bottom")
                analysis.insert("1.0", text)
                analysis.configure(state="disabled")
                tabs.add(analysis, text=heading + " · " + item.get("decision", "Hata"))
                tabs.select(analysis)


def main():
    root = tk.Tk()
    try:
        initialize()
    except sqlite3.Error as error:
        root.withdraw()
        messagebox.showerror("Quantora", f"Veritabanı açılamadı.\n{error}", parent=root)
        root.destroy()
        return
    Dashboard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
