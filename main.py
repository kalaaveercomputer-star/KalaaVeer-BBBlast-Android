# -*- coding: utf-8 -*-
"""KalaaVeer CoinDCX BB Blast Android scanner.
Algorithm adapted from the user's supplied Windows scanner.
Public CoinDCX futures market data only; no trading/API key.
"""
import os, time, math, threading, json
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.scrollview import ScrollView
from kivy.uix.popup import Popup

APP_TITLE = "KalaaVeer BB Blast"
ACTIVE_URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/data/active_instruments?margin_currency_short_name[]=USDT"
CANDLE_URL = "https://public.coindcx.com/market_data/candlesticks"
HEADERS = {"User-Agent": "KalaaVeer-BB-Blast-Android/1.0"}
BB_LENGTH, BB_MULT, VOL_LENGTH = 20, 2.0, 20
YELLOW_MULT, GREEN_MULT, RED_MULT = 2.0, 4.0, 6.5
TF_CONFIG = {
    "1H": {"resolution": "60", "seconds": 3600, "history_hours": 48},
    "4H": {"resolution": "60", "seconds": 14400, "history_hours": 120},
    "1D": {"resolution": "1D", "seconds": 86400, "history_hours": 24 * 45},
}
COLOR_ORDER = ("YELLOW", "GREEN", "RED")

def get_json(url, params=None, timeout=22):
    r = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r.json()

def normalize_candles(raw):
    if isinstance(raw, dict):
        raw = raw.get("data", [])
    rows = []
    for c in raw if isinstance(raw, list) else []:
        try:
            t = float(c.get("time", c.get("open_time", c.get("t", 0))))
            if t > 10_000_000_000: t /= 1000.0
            rows.append({"time": t, "open": float(c["open"]), "high": float(c["high"]),
                         "low": float(c["low"]), "close": float(c["close"]),
                         "volume": float(c["volume"])})
        except (KeyError, TypeError, ValueError):
            continue
    rows.sort(key=lambda x: x["time"])
    dedup = {c["time"]: c for c in rows}
    return list(dedup.values())

def aggregate_1h_to_4h(candles):
    buckets = {}
    for c in candles:
        start = int(c["time"]); bucket = (start // 14400) * 14400
        buckets.setdefault(bucket, []).append(c)
    result = []
    for bucket, group in sorted(buckets.items()):
        group.sort(key=lambda x: x["time"])
        if len(group) != 4 or any(int(group[i]["time"]) != bucket + i * 3600 for i in range(4)):
            continue
        result.append({"time": bucket, "open": group[0]["open"], "high": max(x["high"] for x in group),
                      "low": min(x["low"] for x in group), "close": group[-1]["close"],
                      "volume": sum(x["volume"] for x in group)})
    return result

def sma(values, length):
    return sum(values[-length:]) / length if len(values) >= length else None

def stdev_population(values, length):
    if len(values) < length: return None
    chunk = values[-length:]; mean = sum(chunk) / length
    return math.sqrt(sum((v - mean) ** 2 for v in chunk) / length)

def analyze_pair(pair, timeframe):
    now = int(time.time()); cfg = TF_CONFIG[timeframe]
    raw_resolution = "60" if timeframe == "4H" else cfg["resolution"]
    params = {"pair": pair, "from": now - cfg["history_hours"] * 3600,
              "to": now, "resolution": raw_resolution, "pcode": "f"}
    try:
        candles = normalize_candles(get_json(CANDLE_URL, params=params))
        if timeframe == "4H": candles = aggregate_1h_to_4h(candles)
        duration = cfg["seconds"]
        closed = [c for c in candles if c["time"] + duration <= now]
        if len(closed) < 22: return None, "Insufficient closed candles"
        closes = [c["close"] for c in closed]; volumes = [c["volume"] for c in closed]
        current, previous = closed[-1], closed[-2]
        basis_now, dev_now = sma(closes, BB_LENGTH), stdev_population(closes, BB_LENGTH)
        basis_prev, dev_prev = sma(closes[:-1], BB_LENGTH), stdev_population(closes[:-1], BB_LENGTH)
        if None in (basis_now, dev_now, basis_prev, dev_prev): return None, "BB calculation unavailable"
        upper_now, lower_now = basis_now + BB_MULT * dev_now, basis_now - BB_MULT * dev_now
        upper_prev, lower_prev = basis_prev + BB_MULT * dev_prev, basis_prev - BB_MULT * dev_prev
        bullish = current["close"] > upper_now and previous["close"] <= upper_prev
        bearish = current["close"] < lower_now and previous["close"] >= lower_prev
        if not (bullish or bearish): return None, None
        avg_volume = sum(volumes[-21:-1]) / VOL_LENGTH
        if avg_volume <= 0: return None, None
        ratio = current["volume"] / avg_volume
        if ratio >= RED_MULT: color_group = "RED"
        elif ratio >= GREEN_MULT: color_group = "GREEN"
        elif ratio >= YELLOW_MULT: color_group = "YELLOW"
        else: return None, None
        return {"Timeframe": timeframe, "Coin": pair.replace("B-", "").replace("_USDT", ""),
                "Instrument": pair, "Direction": "BULLISH" if bullish else "BEARISH",
                "Volume Color": color_group, "Volume x Avg": round(ratio, 2),
                "Candle Close": current["close"], "Candle Volume": current["volume"],
                "Avg Previous 20 Volume": avg_volume,
                "Candle UTC": datetime.fromtimestamp(current["time"], timezone.utc).strftime("%Y-%m-%d %H:%M")}, None
    except Exception as exc:
        return None, str(exc)

def report_for_tf(tf, rows):
    counts = {c: sum(1 for x in rows if x["Volume Color"] == c) for c in COLOR_ORDER}
    titles = {"YELLOW": "🔸 YELLOW", "GREEN": "🔹 GREEN", "RED": "🔴 RED"}
    lines = ["KalaaVeer CoinDCX BB Blast Scanner",
             f"Timeframe: {tf} ───── Matches: {len(rows)} (Yellow: {counts['YELLOW']}, Green: {counts['GREEN']}, Red: {counts['RED']})", ""]
    if not rows: lines.append("No matching coins for this timeframe.")
    for color in COLOR_ORDER:
        group = [r for r in rows if r["Volume Color"] == color]
        if group:
            lines.append(f"{titles[color]} ({len(group)})")
            for i, row in enumerate(group, 1):
                lines.append(f"{i}) {row['Coin']} ─── {row['Direction']} ─── {row['Volume x Avg']}x")
            lines.append("")
    return "\n".join(lines).strip()

class ScannerRoot(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(10), spacing=dp(8), **kwargs)
        self.selected = {"1H", "4H", "1D"}
        self.running = False; self.results = {tf: [] for tf in TF_CONFIG}
        self.app = App.get_running_app()
        header = Label(text="[b]KalaaVeer CoinDCX BB Blast[/b]\nUSDT Futures • BB(20,2) • Volume 2x / 4x / 6.5x",
                       markup=True, size_hint_y=None, height=dp(58), halign="center")
        self.add_widget(header)
        controls = GridLayout(cols=3, size_hint_y=None, height=dp(48), spacing=dp(5))
        self.tf_buttons = {}
        for tf in ("1H", "4H", "1D"):
            b = Button(text=tf, background_color=(0.2,0.55,0.8,1))
            b.bind(on_release=lambda btn, timeframe=tf: self.toggle_tf(timeframe))
            self.tf_buttons[tf] = b; controls.add_widget(b)
        self.add_widget(controls)
        self.scan_btn = Button(text="SCAN NOW", size_hint_y=None, height=dp(54), background_color=(0.15,0.65,0.35,1))
        self.scan_btn.bind(on_release=self.start_scan); self.add_widget(self.scan_btn)
        self.status = Label(text="Select timeframe(s), then tap SCAN NOW.", size_hint_y=None, height=dp(48), halign="left", valign="middle")
        self.status.bind(size=lambda inst, val: setattr(inst, "text_size", val)); self.add_widget(self.status)
        self.scroll = ScrollView()
        self.result_label = Label(text="No scan results yet.", size_hint_y=None, halign="left", valign="top")
        self.result_label.bind(texture_size=lambda inst, val: setattr(inst, "height", val[1] + dp(20)))
        self.result_label.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0]-dp(12), None)))
        self.scroll.add_widget(self.result_label); self.add_widget(self.scroll)
        self.refresh_buttons()

    def toggle_tf(self, tf):
        if self.running: return
        if tf in self.selected:
            if len(self.selected) == 1:
                self.status.text = "At least one timeframe must remain selected."; return
            self.selected.remove(tf)
        else: self.selected.add(tf)
        self.refresh_buttons()

    def refresh_buttons(self):
        for tf, b in self.tf_buttons.items():
            b.text = tf + (" ✓" if tf in self.selected else "")
            b.background_color = (0.15,0.6,0.35,1) if tf in self.selected else (0.35,0.35,0.4,1)

    def start_scan(self, *_):
        if self.running: return
        tfs = [tf for tf in ("1H","4H","1D") if tf in self.selected]
        self.running = True; self.scan_btn.disabled = True
        self.status.text = "Loading active CoinDCX Futures instruments…"
        self.result_label.text = "Scan in progress…"
        threading.Thread(target=self.worker, args=(tfs,), daemon=True).start()

    def worker(self, tfs):
        try:
            instruments = get_json(ACTIVE_URL, timeout=30)
            pairs = [p for p in instruments if isinstance(p, str) and p.endswith("_USDT")]
            all_results = {tf: [] for tf in TF_CONFIG}; errors = 0; checked = 0
            for tf in tfs:
                self.post_status(f"Scanning {len(pairs)} instruments on {tf}…")
                with ThreadPoolExecutor(max_workers=7) as pool:
                    futures = [pool.submit(analyze_pair, pair, tf) for pair in pairs]
                    for future in as_completed(futures):
                        try: result, err = future.result()
                        except Exception as ex: result, err = None, str(ex)
                        checked += 1
                        if err: errors += 1
                        if result: all_results[tf].append(result)
                order = {"YELLOW":0,"GREEN":1,"RED":2}
                all_results[tf].sort(key=lambda r:(order[r["Volume Color"]],r["Coin"],r["Direction"]))
            self.results = all_results
            text = self.format_results(tfs, all_results)
            self.post_results(text, f"Complete: checked {checked} instruments/timeframe(s), {sum(len(all_results[t]) for t in tfs)} matches, API errors {errors}")
        except Exception as ex:
            self.post_results("Scanner failed: " + str(ex), "Error")
        finally:
            Clock.schedule_once(lambda dt: self.finish(), 0)

    def format_results(self, tfs, results):
        lines = []
        for tf in tfs:
            rows = results[tf]
            counts = {c: sum(1 for r in rows if r["Volume Color"] == c) for c in COLOR_ORDER}
            lines += [f"========== {tf} | {len(rows)} COINS ==========",
                      f"Yellow {counts['YELLOW']} • Green {counts['GREEN']} • Red {counts['RED']}"]
            if not rows: lines.append("No matching coins.")
            for color in COLOR_ORDER:
                group = [r for r in rows if r["Volume Color"] == color]
                if group:
                    lines.append(f"\n--- {color} ---")
                    for r in group:
                        lines.append(f"{r['Coin']} | {r['Direction']} | {r['Volume x Avg']}x | Close {r['Candle Close']}")
        return "\n".join(lines)

    def post_status(self, message):
        Clock.schedule_once(lambda dt: setattr(self.status, "text", message), 0)
    def post_results(self, text, status):
        Clock.schedule_once(lambda dt: setattr(self.result_label, "text", text), 0)
        Clock.schedule_once(lambda dt: setattr(self.status, "text", status), 0)
    def finish(self):
        self.running = False; self.scan_btn.disabled = False


class KalaaVeerApp(App):
    def build(self):
        self.title = APP_TITLE
        return ScannerRoot()


if __name__ == "__main__":
    KalaaVeerApp().run()
