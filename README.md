# led-display

Turns a 32×32 Bluetooth LED pixel panel into a desk dashboard: stock tickers, the
date and time, and the outside temperature by day, and an animated Christmas night
scene with a clock from 11 PM to 7 AM.

It targets the cheap RGB panels controlled by the **iPixel Color** phone app. These
are sold under many brand names (this one is a Vaettlo) and advertise over Bluetooth
as `LED_BLE_XXXXXXXX`. The USB cable only powers the panel; all data goes over
Bluetooth LE through the [pypixelcolor](https://github.com/lucagoc/pypixelcolor) library.

## What it shows

**Daytime rotation** (about 37 s per cycle)

| Screen | Content |
|---|---|
| Stocks | GOOG, META, MSFT and VOO on one strip that pauses on each ticker, then slides to the next. Whole-dollar price and day change in green ▲ or red ▼. |
| Clock | Day, 12-hour time with AM/PM, month and date. |
| Weather | Current outside temperature in °C with the sky condition, then a slide to the forecast 8 hours ahead. |

**Night scene** (11 PM to 7 AM, panel dimmed)

- The moon in its real phase for the night, arcing across the sky from 11 PM to 7 AM
- Twinkling stars, see-through moonlit clouds, a shooting star and light snowfall
- A Christmas tree with a glowing star, chasing colored lights and presents underneath
- A snowy house with a lit window and "Zzz" drifting up
- The current time in small digits, updated every minute

## Requirements

- Python 3.10 or newer
- A Bluetooth LE adapter
- A 32×32 iPixel Color panel (other sizes need layout changes)
- Windows for the `.cmd` helper scripts; the Python code itself is cross-platform

Tested with pypixelcolor 0.5.0.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install "pypixelcolor[cli]" pillow
```

Find your panel's Bluetooth address:

```powershell
.venv\Scripts\pypixelcolor.exe --scan
```

Then set `ADDRESS` near the top of both `rotation.py` and `led.py`.

## Configuration

Everything is in the settings block at the top of `rotation.py`:

| Setting | What it controls |
|---|---|
| `ADDRESS` | The panel's Bluetooth address |
| `TICKERS` | Stock symbols to show |
| `LATITUDE`, `LONGITUDE` | Location for the weather |
| `CLOCK_24H` | 24-hour instead of 12-hour time |
| `FORECAST_HOURS` | How far ahead the forecast panel looks |
| `SECONDS_PER_STOCK`, `SLIDE_SECONDS`, `STRIP_GAP` | Stock strip pause, slide speed and spacing |
| `SECONDS_CLOCK`, `SECONDS_PER_WEATHER` | How long the clock and each weather panel stay up |
| `QUOTE_REFRESH`, `WEATHER_REFRESH` | How often data is fetched, in seconds |
| `NIGHT_START`, `NIGHT_END` | Hours when the night scene starts and ends |
| `DAY_BRIGHTNESS`, `NIGHT_BRIGHTNESS` | Panel brightness, 0–100 |

The night scene's look and timing are set at the top of `night.py`.

## Running

| Command | What it does |
|---|---|
| `start-display.cmd` | Starts the rotation hidden in the background (restarts it if already running) |
| `stop-display.cmd` | Stops it |
| `.venv\Scripts\python.exe rotation.py` | Runs in the foreground; Ctrl+C to stop |
| `.venv\Scripts\python.exe rotation.py --preview` | Renders the screens to `preview*.png` and `preview*.gif` without the panel |
| `.venv\Scripts\pythonw.exe rotation.py --night 10` | Shows the night scene now for 10 minutes, then follows the normal schedule |
| `rotation.py --debug` | Also logs each night-scene upload and how close it landed to the minute |

Activity and errors go to `rotation.log`. The panel allows only one Bluetooth
connection at a time, so stop the rotation before using the phone app or `led.py`.

### One-off commands

`led.py` sends a single thing to the panel:

```powershell
.venv\Scripts\python.exe led.py text "Hello" --color ffaa00 --anim blink
.venv\Scripts\python.exe led.py text "[#ff0000]Red[/] [#00ff00]Green[/]" --anim static
.venv\Scripts\python.exe led.py image photo.png        # PNG/JPG/GIF, resized to 32x32
.venv\Scripts\python.exe led.py clock --style 2 --12h  # the panel's built-in clock
.venv\Scripts\python.exe led.py brightness 40
.venv\Scripts\python.exe led.py off
.venv\Scripts\python.exe led.py info
```

## How it works

- **Rendering.** Every screen is drawn with Pillow using two hand-made bitmap fonts
  (`pixelfont.py`), so the layout is exact and can be previewed without the panel.
- **Animation.** The stock strip, the weather slide and the night scene are each sent
  as one GIF, so the panel plays them smoothly on its own instead of receiving frames
  over Bluetooth. The clock screen is a still image refreshed each minute.
- **Timing.** Uploads take 1–6 seconds, so each screen ends early by the next
  screen's upload time to keep the rotation steady. At night the scene is re-sent
  every minute, timed to land as the minute changes, and rendered from the point the
  previous loop had reached so the motion continues without a jump.
- **Colors.** The panel shows mid-level colors much brighter than a monitor does, but
  leaves channels below about 40 completely dark at night brightness. `to_panel()` in
  `night.py` maps the night scene's colors onto the panel's visible range, and
  `--preview` includes a row simulating how the panel will show it.
- **Data.** Quotes come from Yahoo Finance's chart endpoint, which is unofficial and
  could change. Weather comes from [Open-Meteo](https://open-meteo.com/), which needs
  no API key. Both refresh in a background thread, so a slow request never stalls
  the display.

## Files

| File | Purpose |
|---|---|
| `rotation.py` | Main program: data, screens, schedule and the Bluetooth loop |
| `night.py` | The animated night scene and the panel color conversion |
| `pixelfont.py` | 3×5 and 5×7 bitmap fonts and text layout helpers |
| `led.py` | Command-line tool for one-off text, images, clock and brightness |
| `start-display.cmd`, `stop-display.cmd` | Start and stop the rotation in the background on Windows |

## Troubleshooting

- **Can't connect:** make sure the phone app isn't connected to the panel and that
  nothing else (another copy of the rotation, or `led.py`) holds the connection.
  Power-cycling the panel usually clears a stuck connection.
- **The panel isn't listed as a USB device:** that's expected, because the panel only
  draws power over USB.
- **A dim color doesn't show up at night:** raise it in `night.py`, or raise
  `PANEL_FLOOR`, and check the simulated row in `--preview`.

## Acknowledgments

Bluetooth protocol support comes from [pypixelcolor](https://github.com/lucagoc/pypixelcolor)
by lucagoc, an independent open-source project that is not affiliated with the
iPixel Color app.
