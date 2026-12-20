"""Rotate stock quotes, date/time and outside temperature on the 32x32 LED panel.

    .venv\\Scripts\\python.exe rotation.py               # run (Ctrl+C to stop)
    .venv\\Scripts\\pythonw.exe rotation.py              # run hidden, logs to rotation.log
    .venv\\Scripts\\python.exe rotation.py --preview     # preview*.png + preview_*.gif, no device
    .venv\\Scripts\\pythonw.exe rotation.py --night 10   # night scene now for 10 min, then normal schedule

Stocks and weather are strips of panels, each sent as one GIF, so the panel
plays the pause-and-slide animation itself; the clock is a still image.
From NIGHT_START to NIGHT_END the panel dims and shows an animated night
scene (night.py) instead.
The panel allows one Bluetooth connection at a time, so while this runs the
phone app and led.py can't connect to it.
"""
import argparse
import json
import logging
import logging.handlers
import math
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image

from night import LOOP_MS, STREAK_FRAME_MS, moon_phase, night_frames, panel_sim, to_panel
from pixelfont import FONT_3X5, FONT_5X7, draw_centered, draw_text, fit, text_width

# ---------------------------------------------------------------- settings ---
ADDRESS = "F9:74:8E:0C:49:CD"            # LED_BLE_8E0C49CD
TICKERS = ["GOOG", "META", "MSFT", "VOO"]
LATITUDE, LONGITUDE = 47.68, -122.21     # Kirkland, WA
CLOCK_24H = False
FORECAST_HOURS = 8

SECONDS_PER_STOCK = 4      # pause on each ticker
SECONDS_CLOCK = 8
SECONDS_PER_WEATHER = 5    # pause on the current temperature, then on the forecast
SLIDE_SECONDS = 0.8        # slide from one panel to the next
STRIP_GAP = 4              # dark pixels between panels on a strip
QUOTE_REFRESH = 5 * 60
WEATHER_REFRESH = 10 * 60

NIGHT_START = 23           # hour the night scene starts (23 = 11 PM)
NIGHT_END = 7              # hour the rotation comes back (7 = 7 AM)
DAY_BRIGHTNESS = 60        # 0-100
NIGHT_BRIGHTNESS = 30

# ------------------------------------------------------------------ colors ---
WHITE = (255, 255, 255)
GREY = (120, 120, 120)
TICKER = (90, 170, 255)
UP = (0, 220, 60)
DOWN = (255, 40, 40)
CLOCK = (255, 255, 255)
DAY = (255, 170, 0)

SIZE = 32
FRAME_MS = 40           # slide frame time (25 fps); GIF delays are in 10 ms units
LAST_FRAME_MS = 60_000  # last panel holds until the next screen, so a strip never loops back early
HERE = Path(__file__).resolve().parent
log = logging.getLogger("rotation")


# -------------------------------------------------------------------- data ---
def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def fetch_quote(symbol: str) -> tuple[float, float]:
    """Return (last price, previous session close) from Yahoo Finance."""
    d = fetch_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d")
    res = d["chart"]["result"][0]
    price = res["meta"]["regularMarketPrice"]
    # The last daily bar is the latest session, so the bar before it is the previous close.
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
    prev = closes[-2] if len(closes) >= 2 else res["meta"]["chartPreviousClose"]
    return float(price), float(prev)


def fetch_weather() -> dict:
    """Current conditions and the next 24 hourly forecasts from Open-Meteo."""
    d = fetch_json("https://api.open-meteo.com/v1/forecast"
                   f"?latitude={LATITUDE}&longitude={LONGITUDE}"
                   "&current=temperature_2m,weather_code"
                   "&hourly=temperature_2m,weather_code&forecast_hours=24"
                   "&timeformat=unixtime&temperature_unit=celsius")
    cur, hourly = d["current"], d["hourly"]
    return {
        "now": (float(cur["temperature_2m"]), int(cur["weather_code"])),
        "hourly": [(ts, float(t), int(c))
                   for ts, t, c in zip(hourly["time"], hourly["temperature_2m"], hourly["weather_code"])
                   if t is not None and c is not None],
    }


def forecast(weather: dict | None, hours: float) -> tuple[float, int] | None:
    """(temp, code) for the hourly slot nearest `hours` from now, if the data covers it."""
    if not weather or not weather["hourly"]:
        return None
    target = time.time() + hours * 3600
    ts, t, code = min(weather["hourly"], key=lambda s: abs(s[0] - target))
    return (t, code) if abs(ts - target) <= 3600 else None


class Data:
    """Latest quotes and weather, refreshed by a background thread."""

    def __init__(self):
        self.quotes: dict[str, tuple[float, float]] = {}
        self.weather: dict | None = None

    def refresh_quotes(self):
        for sym in TICKERS:
            try:
                self.quotes[sym] = fetch_quote(sym)
            except Exception as e:
                log.warning("quote %s failed: %s", sym, e)

    def refresh_weather(self):
        try:
            self.weather = fetch_weather()
        except Exception as e:
            log.warning("weather failed: %s", e)

    def run_forever(self):
        next_q = next_w = 0.0
        while True:
            now = time.time()
            if now >= next_q:
                self.refresh_quotes()
                next_q = now + QUOTE_REFRESH
            if now >= next_w:
                self.refresh_weather()
                next_w = now + WEATHER_REFRESH
            time.sleep(5)


# ------------------------------------------------------------------ panels ---
BIG = [(FONT_5X7, 1), (FONT_3X5, 1)]
HUGE = [(FONT_3X5, 2), (FONT_5X7, 1), (FONT_3X5, 1)]
SMALL = [(FONT_3X5, 1)]


def blank() -> Image.Image:
    return Image.new("RGB", (SIZE, SIZE), (0, 0, 0))


def draw_fitted(img, y, candidates, styles, color):
    text, font, scale = fit(candidates, styles, SIZE)
    draw_centered(img, y, text, font, color, scale)


def stock_panel(symbol: str, quote) -> Image.Image:
    img = blank()
    draw_fitted(img, 2, [symbol], BIG, TICKER)
    if quote is None:
        draw_centered(img, 13, "--", FONT_5X7, GREY)
        return img
    price, prev = quote
    dollars = round(price)
    draw_fitted(img, 13, [f"${dollars}", f"{dollars}"], BIG, WHITE)
    pct = (price - prev) / prev * 100 if prev else 0.0
    arrow = "▲" if pct >= 0 else "▼"
    color = UP if pct > 0 else DOWN if pct < 0 else GREY
    a = abs(pct)
    draw_fitted(img, 24, [f"{arrow}{a:.2f}%", f"{arrow}{a:.1f}%", f"{arrow}{a:.0f}%"], BIG, color)
    return img


def time_text(now: datetime) -> str:
    return now.strftime("%H:%M") if CLOCK_24H else f"{now.hour % 12 or 12}:{now.minute:02d}"


def clock_screen(now: datetime) -> Image.Image:
    img = blank()
    draw_text(img, 1, 1, now.strftime("%a").upper(), FONT_3X5, DAY)
    if not CLOCK_24H:
        ampm = "AM" if now.hour < 12 else "PM"
        draw_text(img, SIZE - 1 - text_width(ampm, FONT_3X5), 1, ampm, FONT_3X5, GREY)
    draw_fitted(img, 10, [time_text(now)], HUGE, CLOCK)
    draw_centered(img, 25, f"{now.strftime('%b').upper()} {now.day}", FONT_3X5, WHITE)
    return img


WEATHER_WORDS = [
    ((0,), "CLEAR", (255, 200, 0)),
    ((1,), "FAIR", (255, 200, 0)),
    ((2,), "CLOUDY", (170, 170, 170)),
    ((3,), "OVERCAST", (140, 140, 140)),
    ((45, 48), "FOG", (140, 140, 140)),
    ((51, 53, 55), "DRIZZLE", (80, 150, 255)),
    ((56, 57, 66, 67), "FREEZING", (150, 220, 255)),
    ((61, 63), "RAIN", (60, 130, 255)),
    ((65,), "HVY RAIN", (60, 130, 255)),
    ((71, 73, 75, 77, 85, 86), "SNOW", (220, 240, 255)),
    ((80, 81, 82), "SHOWERS", (60, 130, 255)),
    ((95, 96, 99), "STORM", (200, 120, 255)),
]


def temp_color(t: float):
    if t <= 0:
        return (90, 160, 255)
    if t < 10:
        return (0, 220, 220)
    if t < 20:
        return (120, 230, 60)
    if t < 28:
        return (255, 190, 0)
    return (255, 70, 0)


def weather_panel(labels: list[str], reading) -> Image.Image:
    img = blank()
    draw_fitted(img, 1, labels, SMALL, GREY)
    if reading is None:
        draw_centered(img, 12, "--", FONT_5X7, GREY)
        return img
    t, code = reading
    r = round(t)
    draw_fitted(img, 10, [f"{t:.1f}°C", f"{r}°C", f"{r}°"], HUGE, temp_color(t))
    for codes, word, color in WEATHER_WORDS:
        if code in codes:
            draw_centered(img, 25, word, FONT_3X5, color)
            break
    return img


def weather_panels(data: Data) -> list[Image.Image]:
    panels = [weather_panel(["OUTSIDE"], data.weather["now"] if data.weather else None)]
    later = forecast(data.weather, FORECAST_HOURS)
    if later:
        h = FORECAST_HOURS
        panels.append(weather_panel([f"IN {h} HRS", f"IN {h}H", f"+{h}H"], later))
    return panels


# ------------------------------------------------------------------ strips ---
def slide_frames(panels: list[Image.Image], pause_seconds: float) -> list[tuple[Image.Image, int]]:
    """(frame, ms) pairs: pause on each panel, then ease along the strip to the next."""
    pitch = SIZE + STRIP_GAP
    strip = Image.new("RGB", (pitch * len(panels), SIZE))
    for i, panel in enumerate(panels):
        strip.paste(panel, (i * pitch, 0))
    steps = max(1, round(SLIDE_SECONDS * 1000 / FRAME_MS))
    view = lambda x: strip.crop((x, 0, x + SIZE, SIZE))
    frames = []
    for i in range(len(panels)):
        x = i * pitch
        if i == len(panels) - 1:
            frames.append((view(x), LAST_FRAME_MS))
            break
        frames.append((view(x), round(pause_seconds * 1000)))
        for k in range(1, steps):
            ease = (1 - math.cos(math.pi * k / steps)) / 2
            frames.append((view(x + round(pitch * ease)), FRAME_MS))
    return frames


def strip_for(screen: str, data: Data) -> tuple[list, float]:
    """Frames for an animated screen and how long to pause on its last panel."""
    if screen == "stocks":
        panels = [stock_panel(s, data.quotes.get(s)) for s in TICKERS]
        return slide_frames(panels, SECONDS_PER_STOCK), SECONDS_PER_STOCK
    return slide_frames(weather_panels(data), SECONDS_PER_WEATHER), SECONDS_PER_WEATHER


def play_seconds(frames, last_pause: float) -> float:
    """Screen time for a strip: every frame but the held last one, plus a normal pause."""
    return sum(ms for _, ms in frames[:-1]) / 1000 + last_pause


def gif_bytes(frames: list[tuple[Image.Image, int]]) -> bytes:
    # disposal=2 stores full frames, which this panel is known to play correctly.
    # Delta frames (disposal=1) would halve the night scene, but are untested on its decoder.
    buf = BytesIO()
    imgs, durations = [f for f, _ in frames], [ms for _, ms in frames]
    imgs[0].save(buf, format="GIF", save_all=True, append_images=imgs[1:],
                 duration=durations if len(durations) > 1 else durations[0], loop=0, disposal=2)
    return buf.getvalue()


SCREENS = ["stocks", "clock", "weather"]


# ------------------------------------------------------------------ device ---
def show(dev, img: Image.Image) -> None:
    buf = BytesIO()
    img.save(buf, format="PNG")
    dev.send_image_hex(buf.getvalue().hex(), ".png")


def send_gif(dev, gif: bytes) -> None:
    dev.send_image_hex(gif.hex(), ".gif")


def run_clock(dev, seconds: float) -> None:
    end = time.time() + seconds
    shown = None
    while time.time() < end:
        now = datetime.now()
        if now.strftime("%H:%M") != shown:
            show(dev, clock_screen(now))
            shown = now.strftime("%H:%M")
        time.sleep(max(0.0, min(0.5, end - time.time())))


def is_night(now: datetime) -> bool:
    if NIGHT_START > NIGHT_END:  # spans midnight
        return now.hour >= NIGHT_START or now.hour < NIGHT_END
    return NIGHT_START <= now.hour < NIGHT_END


def night_progress(now: datetime) -> float:
    """0 at NIGHT_START, 1 at NIGHT_END."""
    length = (NIGHT_END - NIGHT_START) % 24 * 60
    elapsed = (now.hour - NIGHT_START) % 24 * 60 + now.minute
    return min(elapsed / length, 1.0)


def night_seed(now: datetime) -> int:
    """Same value all night (the night belongs to the day it started), so stars stay put."""
    return (now - timedelta(hours=NIGHT_END)).date().toordinal()


def run_display(dev, data: Data, night_until: float = 0.0) -> None:
    """Day rotation or night scene, following the clock (night_until forces night for a demo)."""
    while True:
        if time.time() < night_until or is_night(datetime.now()):
            run_night(dev, night_until)
        else:
            run_day(dev, data)


def run_night(dev, night_until: float) -> None:
    """Show the night scene until morning, re-sending it every minute to update the clock.

    Each upload is timed to land as its minute starts, and its loop is rendered from
    the phase the old one had reached, so the animation carries on without a jump.
    """
    dev.set_brightness(NIGHT_BRIGHTNESS)
    log.info("night scene on (moon phase %.2f)", moon_phase())
    upload = 8.0     # seconds to render + send, refined after every upload
    shown = None     # minute (epoch // 60) on the panel, or queued to land next
    while time.time() < night_until or is_night(datetime.now()):
        now = time.time()
        current = int(now // 60)
        if shown in (current, current + 1):
            wait = (shown + 1) * 60 - upload - now
            if wait > 0:
                time.sleep(min(wait, 20))   # short naps so the night end is noticed promptly
                continue
            lands = (shown + 1) * 60.0
        else:                               # first scene, or fell behind: show it right away
            lands = now + upload
        when = datetime.fromtimestamp(lands)
        t = time.time()
        frames = night_frames(night_progress(when) if is_night(when) else 0.5, night_seed(when),
                              clock=time_text(when), phase_ms=int(lands * 1000) % LOOP_MS)
        gif = gif_bytes([(to_panel(f), ms) for f, ms in frames])
        send_gif(dev, gif)
        took = time.time() - t
        if shown is None:
            log.info("night scene: %.1f KB, render + upload %.1fs", len(gif) / 1024, took)
            upload = took
        else:
            upload = 0.7 * upload + 0.3 * took
            off = time.time() - lands
            (log.info if abs(off) > 2 else log.debug)(
                "clock %s landed %+.1fs from the minute (upload %.1fs)", time_text(when), off, took)
        shown = int(lands // 60)
    log.info("good morning")


def run_day(dev, data: Data) -> None:
    """Rotate stocks, clock and weather until the night starts."""
    dev.set_brightness(DAY_BRIGHTNESS)
    # Uploading a strip takes a moment, during which the previous screen stays up,
    # so each screen ends early by the next screen's last upload time.
    uploads: dict[str, float] = {}
    first = True
    while True:
        start = time.time()
        for i, screen in enumerate(SCREENS):
            if is_night(datetime.now()):
                return
            lead = uploads.get(SCREENS[(i + 1) % len(SCREENS)], 0.0)
            if screen == "clock":
                run_clock(dev, SECONDS_CLOCK - lead)
                continue
            frames, last_pause = strip_for(screen, data)
            gif = gif_bytes(frames)
            t = time.time()
            send_gif(dev, gif)
            uploads[screen] = time.time() - t
            time.sleep(max(0.0, play_seconds(frames, last_pause) - lead))
        if first:
            log.info("rotation running, full cycle %.1fs, uploads %s", time.time() - start,
                     ", ".join(f"{k} {v:.1f}s" for k, v in uploads.items()))
            first = False


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--preview", nargs="?", const=str(HERE / "preview.png"),
                   help="render screens to PNG/GIF files instead of using the device")
    p.add_argument("--night", nargs="?", type=float, const=10.0, metavar="MINUTES",
                   help="show the night scene now for MINUTES (default 10), then follow the normal schedule")
    p.add_argument("--debug", action="store_true", help="also log every night-scene upload")
    args = p.parse_args()
    night_until = time.time() + args.night * 60 if args.night else 0.0

    handlers = [logging.handlers.RotatingFileHandler(HERE / "rotation.log", maxBytes=1_000_000,
                                                     backupCount=1, encoding="utf-8")]
    if sys.stdout is not None:  # None under pythonw
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("pypixelcolor").setLevel(logging.WARNING)
    if args.debug:
        log.setLevel(logging.DEBUG)

    data = Data()
    if args.preview:
        data.refresh_quotes()
        data.refresh_weather()
        save_preview(data, Path(args.preview))
        return

    threading.Thread(target=data.run_forever, daemon=True).start()

    from pypixelcolor import Client
    while True:
        try:
            log.info("connecting to %s", ADDRESS)
            with Client(ADDRESS) as dev:
                log.info("connected")
                run_display(dev, data, night_until)
        except KeyboardInterrupt:
            log.info("stopped")
            return
        except Exception as e:
            log.warning("display connection lost (%s); retrying in 15s", e)
            time.sleep(15)


# ----------------------------------------------------------------- preview ---
def led_look(img: Image.Image, scale: int) -> Image.Image:
    """Enlarge a frame with dark gaps between pixels, like the real panel."""
    big = Image.new("RGB", (img.width * scale, img.height * scale), (10, 10, 10))
    for y in range(img.height):
        for x in range(img.width):
            c = img.getpixel((x, y))
            if c != (0, 0, 0):
                big.paste(c, (x * scale + 1, y * scale + 1, (x + 1) * scale - 1, (y + 1) * scale - 1))
    return big


def save_preview(data: Data, path: Path, scale: int = 10) -> None:
    """Save each strip as an enlarged GIF, plus a PNG sheet of key frames."""
    steps = max(1, round(SLIDE_SECONDS * 1000 / FRAME_MS))
    shots = []
    for screen in SCREENS:
        if screen == "clock":
            shots.append(clock_screen(datetime.now()))
            continue
        frames, pause = strip_for(screen, data)
        gif = path.with_name(f"{path.stem}_{screen}.gif")
        big = [led_look(f, scale) for f, _ in frames]
        big[0].save(gif, save_all=True, append_images=big[1:], loop=0,
                    duration=[min(ms, int(pause * 1000)) for _, ms in frames])
        print(f"{gif}  ({len(frames)} frames, {len(gif_bytes(frames)) / 1024:.1f} KB on the device)")
        shots.append(frames[0][0])
        if len(frames) > steps:
            shots += [frames[steps // 2][0], frames[steps][0]]

    gap = 12
    sheet = Image.new("RGB", (len(shots) * (SIZE * scale + gap) + gap, SIZE * scale + 2 * gap), (40, 40, 40))
    for i, img in enumerate(shots):
        sheet.paste(led_look(img, scale), (gap + i * (SIZE * scale + gap), gap))
    sheet.save(path.with_suffix(".png"))
    print(path.with_suffix(".png"))

    # Night: animation at 3 AM-ish, and a sheet of moon positions plus key moments.
    now = datetime.now()
    seed, clock = night_seed(now), time_text(now)
    night = night_frames(0.5, seed, clock)
    gif = path.with_name(f"{path.stem}_night.gif")
    big = [led_look(f, scale) for f, _ in night]
    big[0].save(gif, save_all=True, append_images=big[1:], loop=0, duration=[ms for _, ms in night])
    panel_kb = len(gif_bytes([(to_panel(f), ms) for f, ms in night])) / 1024
    print(f"{gif}  ({len(night)} frames, {panel_kb:.1f} KB on the device, moon phase {moon_phase():.2f})")
    streak = [f for f, ms in night if ms == STREAK_FRAME_MS]
    shots = [night_frames(0.0, seed, clock)[0][0], night[0][0], streak[len(streak) // 2],
             night[len(night) // 2][0], night_frames(1.0, seed, clock)[0][0]]
    # Top row: as designed. Bottom row: roughly how the panel shows it.
    tile = SIZE * scale + gap
    sheet = Image.new("RGB", (len(shots) * tile + gap, 2 * tile + gap), (40, 40, 40))
    for i, img in enumerate(shots):
        sheet.paste(led_look(img, scale), (gap + i * tile, gap))
        sheet.paste(led_look(panel_sim(img), scale), (gap + i * tile, gap + tile))
    sheet.save(path.with_name(f"{path.stem}_night.png"))
    print(path.with_name(f"{path.stem}_night.png"))


if __name__ == "__main__":
    main()
