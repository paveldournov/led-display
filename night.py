"""Animated Christmas night scene for the 32x32 panel.

Tonight's real moon phase arcs across the sky through the night, with twinkling
stars, moonlit clouds, a shooting star, gentle snow, a Christmas tree with a
glowing star and chasing lights, presents, a snowy house puffing out Zzz, and
the time in small digits on the ground.

Frames are drawn in screen colors; to_panel() converts them for the LED panel,
which shows mid values much brighter than a monitor does but leaves channels
below ~40 completely dark at night brightness (seen in photos of the panel).
Everything repeats every LOOP_MS, so a loop can be rendered from any phase and
replaced each minute without the motion jumping.
"""
import math
import random
import time

from PIL import Image

from pixelfont import FONT_3X5, draw_centered

SIZE = 32
LOOP_MS = 20_000          # every motion below repeats an exact number of times per loop
FRAME_MS = 500            # calm motion; keeps the GIF small enough to resend every minute
STREAK_FRAME_MS = 40      # fast frames while the shooting star flies
STREAK_STEPS = 12
GAMMA = 2.0               # screen colors -> LED drive levels
PANEL_FLOOR = 50          # dimmest level we send for anything meant to be seen
PANEL_CUTOFF = 12         # screen values below this are treated as off (lets fades finish)
PANEL_VISIBLE = 40        # roughly the dimmest channel the panel lights at night (for previews)

NEW_MOON_EPOCH = 947_182_440   # 2000-01-06 18:14 UTC, a known new moon
SYNODIC_DAYS = 29.530588853

MOON_LIT = (200, 172, 55)
MOON_DARK = (40, 40, 60)       # the unlit part stays faintly visible
MOON_CRATER = (150, 125, 30)
STAR_COLORS = [(255, 255, 255), (170, 200, 255), (255, 240, 180)]
STREAK = (255, 255, 230)
CLOUD_NEAR = (95, 100, 140)
CLOUD_FAR = (70, 72, 105)
CLOUD_ALPHA = 0.65             # see-through, so clouds look moonlit over the moon
SNOW = (200, 210, 235)
TREE = (0, 110, 30)
TREE_DARK = (0, 75, 20)
TREE_STAR = (255, 215, 80)
TRUNK = (120, 70, 10)
LIGHT_COLORS = [(255, 50, 50), (255, 200, 50), (70, 120, 255), (255, 80, 220), (255, 240, 200)]
RIBBON = (255, 210, 70)
PRESENTS = [(1, (60, 100, 230)), (9, (220, 40, 40))]   # left x, box color
WALL = (150, 80, 20)
ROOF = (170, 30, 30)
WINDOW = (240, 180, 80)
DOOR = (70, 35, 10)
ZZZ = (150, 180, 255)
CLOCK = (225, 190, 130)

GROUND = 25                    # ground surface row (a gentle hill rises in the middle)
TREE_X, TREE_TOP = 6, 10
TREE_HALF_WIDTHS = [0, 1, 2, 1, 2, 3, 4, 2, 3, 4, 5, 5]   # three tiers, top to bottom
TREE_LIGHTS = [(4, 12), (8, 12), (6, 14), (3, 16), (7, 16), (5, 18), (9, 18), (2, 20), (6, 20), (10, 20)]
LIGHT_STEP_MS = 1000           # lights shift color this often (LOOP_MS / step must divide by 5 colors)
ROOF_SNOW = [(20, 18), (21, 18), (22, 17), (23, 16), (24, 15), (25, 16), (27, 18), (28, 18), (26, 13)]

Z_SMALL = ["###", ".#.", "###"]
Z_BIG = ["####", "..#.", ".#..", "####"]
CLOUDS = [  # shape, top row, loop offset, color
    (["..###......", ".#######.#.", "###########", ".#########."], 6, 0.0, CLOUD_NEAR),
    ([".##..", "#####"], 1, 0.5, CLOUD_FAR),
]


def moon_phase(t: float | None = None) -> float:
    """Fraction of the lunar cycle: 0 new, 0.25 first quarter, 0.5 full, 0.75 last quarter."""
    t = time.time() if t is None else t
    return ((t - NEW_MOON_EPOCH) / 86400 / SYNODIC_DAYS) % 1.0


def moon_center(progress: float) -> tuple[int, int]:
    """Moon position on an arc: rising behind the tree, high mid-night, setting behind the house."""
    p = min(max(progress, 0.0), 1.0)
    return round(12 + 14 * p), round(10 - 5 * math.sin(math.pi * p))


def to_panel(img: Image.Image) -> Image.Image:
    """Convert screen colors to LED drive levels.

    Each pixel's brightest channel is mapped onto [PANEL_FLOOR, 255] along a gamma
    curve, and the other channels are scaled with it to keep the hue. That keeps dim
    things dim without dropping them below what the panel can show.
    """
    out = img.copy()
    px = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b = px[x, y]
            m = max(r, g, b)
            if m < PANEL_CUTOFF:
                px[x, y] = (0, 0, 0)
                continue
            k = (PANEL_FLOOR + (255 - PANEL_FLOOR) * (m / 255) ** GAMMA) / m
            px[x, y] = (round(r * k), round(g * k), round(b * k))
    return out


def panel_sim(img: Image.Image) -> Image.Image:
    """Rough screen picture of how the panel shows a frame (for previews only)."""
    lut = [0 if v < PANEL_VISIBLE else round(255 * (v / 255) ** (1 / 2.2)) for v in range(256)]
    return to_panel(img).point(lut * 3)


# ------------------------------------------------------------------ helpers ---
def put(img, x, y, color):
    if 0 <= x < SIZE and 0 <= y < SIZE:
        img.putpixel((int(x), int(y)), color)


def blend(img, x, y, color, alpha):
    if 0 <= x < SIZE and 0 <= y < SIZE:
        under = img.getpixel((int(x), int(y)))
        img.putpixel((int(x), int(y)), tuple(round(c * alpha + u * (1 - alpha)) for c, u in zip(color, under)))


def dim(color, k: float):
    k = min(max(k, 0.0), 1.0)
    return tuple(round(v * k) for v in color)


def sprite(img, x, y, rows, color):
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch == "#":
                put(img, x + c, y + r, color)


def ground_top(x: int) -> int:
    """Flat ground with one gentle hill between the tree and the house."""
    if 9 <= x <= 21:
        return GROUND - round(2 * math.sin(math.pi * (x - 9) / 12))
    return GROUND


# -------------------------------------------------------------------- sky ---
def make_stars(rng: random.Random, count: int = 18) -> list:
    stars = []
    while len(stars) < count:
        x, y = rng.randrange(SIZE), rng.randrange(0, 21)
        if any(abs(x - s[0]) + abs(y - s[1]) < 4 for s in stars):
            continue
        stars.append((x, y, rng.choice(STAR_COLORS), rng.uniform(0.3, 0.6),
                      rng.randint(2, 6), rng.random(), rng.random() < 0.25))
    return stars


def draw_stars(img, stars, t):
    for x, y, color, base, cycles, phase, big in stars:
        s = math.sin(2 * math.pi * (cycles * t / LOOP_MS + phase))
        b = base + (1 - base) * max(0.0, s) ** 4   # mostly calm, brief bright twinkles
        put(img, x, y, dim(color, b))
        if big and b > 0.6:
            arm = dim(color, (b - 0.6) * 1.5)
            for ax, ay in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                put(img, x + ax, y + ay, arm)


def draw_moon(img, cx, cy, phase, r=5):
    k = math.cos(2 * math.pi * phase)   # terminator position: 1 new, -1 full
    craters = {(-2, -1), (1, 2), (2, -2), (-1, 3)}
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy > r * r + r * 0.6:
                continue
            u, v = dx / (r + 0.5), dy / (r + 0.5)
            w = math.sqrt(max(0.0, 1 - v * v))
            lit = u > k * w if phase < 0.5 else u < -k * w
            color = (MOON_CRATER if (dx, dy) in craters else MOON_LIT) if lit else MOON_DARK
            put(img, cx + dx, cy + dy, color)


def draw_streak(img, t, start, x0, y0):
    if not 0 <= t - start < STREAK_STEPS * STREAK_FRAME_MS:
        return
    i = (t - start) // STREAK_FRAME_MS
    fade = min(1.0, (STREAK_STEPS - i) / 4)
    hx, hy = x0 - 2 * i, y0 + i          # head moves down-left, slope 1/2
    for d in range(7):                   # tail trails back up-right
        put(img, hx + d, hy - round(d / 2), dim(STREAK, (1 - d / 7) * fade))


def draw_clouds(img, t):
    for shape, y, offset, color in CLOUDS:
        w = len(shape[0])
        x0 = round(-w + (SIZE + w) * ((t / LOOP_MS + offset) % 1.0))
        for r, row in enumerate(shape):
            for c, ch in enumerate(row):
                if ch == "#":
                    blend(img, x0 + c, y + r, color, CLOUD_ALPHA)


def make_flakes(rng: random.Random, count: int = 6) -> list:
    return [(rng.randrange(SIZE), rng.choice([LOOP_MS // 2, LOOP_MS]), rng.random(), rng.random())
            for _ in range(count)]


def draw_snow(img, flakes, t):
    for x0, period, phase, sway in flakes:
        y = round(-1 + 27 * ((t / period + phase) % 1.0))
        x = (x0 + round(math.sin(2 * math.pi * (t / (LOOP_MS / 4) + sway)))) % SIZE
        if 0 <= y < ground_top(x):
            put(img, x, y, dim(SNOW, 0.8))


# ----------------------------------------------------------------- ground ---
def draw_tree(img, t):
    for i, half in enumerate(TREE_HALF_WIDTHS):
        y = TREE_TOP + i
        for x in range(TREE_X - half, TREE_X + half + 1):
            put(img, x, y, TREE_DARK if (x + y) % 3 == 0 else TREE)
    for y in range(TREE_TOP + len(TREE_HALF_WIDTHS), GROUND):
        for x in (TREE_X - 1, TREE_X, TREE_X + 1):
            put(img, x, y, TRUNK)

    step = int(t // LIGHT_STEP_MS)       # chasing lights
    for i, (x, y) in enumerate(TREE_LIGHTS):
        put(img, x, y, LIGHT_COLORS[(i + step) % len(LIGHT_COLORS)])

    b = 0.75 + 0.25 * math.sin(2 * math.pi * t / (LOOP_MS / 8))   # glowing star on top
    sy = TREE_TOP - 2
    put(img, TREE_X, sy, dim(TREE_STAR, b))
    for ax, ay in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        put(img, TREE_X + ax, sy + ay, dim(TREE_STAR, b * 0.6))


def draw_presents(img):
    for x0, color in PRESENTS:
        top = GROUND - 3
        for dy in range(3):
            for dx in range(3):
                put(img, x0 + dx, top + dy, RIBBON if dx == 1 or dy == 1 else color)


def draw_house(img):
    for y in range(19, GROUND):
        for x in range(21, 28):
            put(img, x, y, WALL)
    for y in (14, 15, 16):                  # chimney
        put(img, 26, y, WALL)
    for i, y in enumerate(range(15, 19)):   # roof, with eaves on the last row
        half = i if i < 3 else 4
        for x in range(24 - half, 25 + half):
            put(img, x, y, ROOF)
    for x, y in ROOF_SNOW:
        put(img, x, y, dim(SNOW, 0.8))
    for x, y in ((22, 20), (23, 20), (22, 21), (23, 21)):
        put(img, x, y, WINDOW)
    for y in range(21, GROUND):
        put(img, 25, y, DOOR)


def draw_ground(img):
    # Just the snowy surface: a lit ground fill is so bright on the panel that it drowns the clock.
    for x in range(SIZE):
        put(img, x, ground_top(x), dim(SNOW, 0.55))


def draw_zzz(img, t):
    period = LOOP_MS // 2
    for offset in (0.0, 0.5):
        f = (t / period + offset) % 1.0
        b = math.sin(math.pi * f) ** 0.7
        z = Z_SMALL if f < 0.45 else Z_BIG
        sprite(img, 25 + round(3 * f), 11 - round(9 * f), z, dim(ZZZ, b))


# -------------------------------------------------------------------- scene ---
def timeline(streak_start: int) -> list[tuple[int, int]]:
    """(time, duration) for every frame: calm frames, plus fast ones during the shooting star."""
    streak_end = streak_start + STREAK_STEPS * STREAK_FRAME_MS
    times = [t for t in range(0, LOOP_MS, FRAME_MS) if not streak_start <= t < streak_end]
    times += [streak_start + i * STREAK_FRAME_MS for i in range(STREAK_STEPS)]
    times.sort()
    return [(a, b - a) for a, b in zip(times, times[1:] + [LOOP_MS])]


def night_frames(progress: float, seed: int, clock: str = "", phase_ms: int = 0) -> list[tuple[Image.Image, int]]:
    """One seamless loop of the night scene as (frame, ms) pairs, in screen colors.

    progress: 0 at the start of the night, 1 at the end (positions the moon).
    seed: keep it fixed for a night so the stars and snow don't jump between uploads.
    clock: time text drawn on the ground.
    phase_ms: where in the loop the animation starts, so a new upload continues the motion.
    """
    stars = make_stars(random.Random(seed))
    flakes = make_flakes(random.Random(seed + 1))
    rng = random.Random(f"{seed}/{clock}/{progress:.4f}")   # a new shooting star each upload
    streak_start = rng.randrange(8, LOOP_MS // FRAME_MS - 8) * FRAME_MS
    x0, y0 = rng.randrange(18, 32), rng.randrange(0, 5)
    mx, my = moon_center(progress)
    phase = moon_phase()

    frames = []
    for t_rel, ms in timeline(streak_start):
        t = (phase_ms + t_rel) % LOOP_MS
        img = Image.new("RGB", (SIZE, SIZE))
        draw_stars(img, stars, t)
        draw_streak(img, t_rel, streak_start, x0, y0)
        draw_moon(img, mx, my, phase)
        draw_clouds(img, t)
        draw_tree(img, t)
        draw_house(img)
        draw_ground(img)
        draw_presents(img)
        draw_snow(img, flakes, t)
        draw_zzz(img, t)
        if clock:
            draw_centered(img, 26, clock, FONT_3X5, CLOCK)
        frames.append((img, ms))
    return frames
