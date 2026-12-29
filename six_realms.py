# Six Realms: an isometric ASCII-to-pixel strategy prototype
# Beginner-friendly single-file Pygame game.
# Install pygame-ce with: python -m pip install pygame-ce
# Run with: python six_realms.py

import asyncio
import json
import math
import os
import random
import sys
import time
import pygame

pygame.mixer.pre_init(22050, -16, 1, 512)  # small, mono: the 8-bit sounds are made at this rate
pygame.init()
pygame.display.set_caption("Six Realms — Fantasy Strategy Prototype")

# ------------------------- Window and colors -------------------------
SCREEN_W, SCREEN_H = 1280, 820
SIDEBAR_W = 300
VIEW_W = SCREEN_W - SIDEBAR_W
screen = pygame.display.set_mode((SCREEN_W, SCREEN_H), 0 if sys.platform == "emscripten" else pygame.RESIZABLE)
clock = pygame.time.Clock()

try:
    GAME_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    GAME_DIR = os.getcwd()
FONT_FILES = {False: "LiberationMono-Regular.ttf", True: "LiberationMono-Bold.ttf"}

def game_font(size, bold=False):
    """The bundled font (assets/ next to the game) if present, else the computer's monospace font."""
    for base in (GAME_DIR, os.getcwd()):
        path = os.path.join(base, "assets", FONT_FILES[bold])
        if os.path.exists(path):
            return pygame.font.Font(path, size)
    return pygame.font.SysFont("consolas", size, bold=bold)

FONT = game_font(18)
SMALL = game_font(14)
TINY = game_font(11)
NODE_FONTS = [TINY, game_font(10), game_font(9)]  # tree labels
TITLE = game_font(24, bold=True)
BIG = game_font(44, bold=True)

SEA = (22, 93, 157)
SEA_DARK = (13, 62, 117)
INK = (20, 25, 32)
PANEL = (24, 31, 42)
PANEL2 = (34, 43, 56)
WHITE = (235, 238, 230)
MUTED = (170, 182, 192)
GOLD = (236, 190, 82)

# ------------------------- Sound effects -------------------------
# Every sound is synthesised here when the game starts (chiptune-style square and sine waves plus
# noise), so no sound files are needed. F8 (or the button on the SAVE page) turns sound on and off.
import array

sound_on = True
sounds = {}
sound_last = {}

def _note(n):
    """Frequency of a note, counted in semitones from A4 (440 Hz)."""
    return 440.0 * 2 ** (n / 12)

def _build_sounds():
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        rate, size, channels = pygame.mixer.get_init()
    except pygame.error:
        return
    rng = random.Random(7)

    def square(f, t):
        return 1.0 if math.sin(2 * math.pi * f * t) >= 0 else -1.0

    def make(dur, fn, vol=0.5):
        return lambda: render(dur, fn, vol)  # rendered later, one per frame (see sound_build_step)

    def render(dur, fn, vol):
        n = int(rate * dur)
        out = array.array("h")
        low = 0.0
        for i in range(n):
            t = i / rate
            v = max(-1.0, min(1.0, fn(t, i / n)))
            s16 = int(v * 32767 * vol)
            for _ in range(channels):
                out.append(s16)
        try:
            return pygame.mixer.Sound(buffer=out.tobytes())
        except pygame.error:
            return None

    noise = [rng.uniform(-1, 1) for _ in range(rate)]
    def nz(t):
        return noise[int(t * rate) % rate]

    def lowpass_noise(cut):
        state = [0.0]
        def f(t):
            state[0] += cut * (nz(t) - state[0])
            return state[0]
        return f

    # coins: two bright chimes
    sounds["coin"] = make(0.28, lambda t, u: (0.6 * square(_note(10), t) * math.exp(-t * 40) if t < 0.07 else
                                              0.6 * square(_note(15), t) * math.exp(-(t - 0.07) * 14)), 0.5)
    # sword clash: inharmonic metal ring plus a scrape of noise
    sounds["clash"] = make(0.38, lambda t, u: (sum(math.sin(2 * math.pi * f * t + p) for f, p in
                                                   ((1810, 0.3), (2650, 1.1), (3920, 2.0), (5230, 0.7))) / 4
                                               * math.exp(-t * 11) + nz(t) * math.exp(-t * 45) * 0.7), 0.42)
    swoosh = lowpass_noise(0.08)
    sounds["swing"] = make(0.18, lambda t, u: swoosh(t) * 2.6 * math.sin(math.pi * u), 0.32)
    twang = lowpass_noise(0.25)
    sounds["arrow"] = make(0.26, lambda t, u: (math.sin(2 * math.pi * (260 - 120 * u) * t) * math.exp(-t * 26)
                                               + twang(t) * 1.6 * math.sin(math.pi * u) * 0.6), 0.34)
    sounds["spell"] = make(0.38, lambda t, u: (0.5 * square(500 + 900 * u + 40 * math.sin(t * 90), t)
                                               + 0.5 * math.sin(2 * math.pi * (1000 + 1200 * u) * t)) * math.sin(math.pi * u), 0.22)
    rumble = lowpass_noise(0.05)
    sounds["boom"] = make(0.5, lambda t, u: (rumble(t) * 3.2 + math.sin(2 * math.pi * (90 - 50 * u) * t) * 0.8)
                          * math.exp(-t * 6), 0.5)
    sounds["hurt"] = make(0.16, lambda t, u: (math.sin(2 * math.pi * (140 - 80 * u) * t) + nz(t) * 0.4)
                          * math.exp(-t * 20), 0.45)
    sounds["kill"] = make(0.16, lambda t, u: square(420 - 280 * u, t) * (1 - u) * 0.7, 0.3)
    def arpeggio(notes, step, tail=0.0, wave=None):
        wave = wave or square
        dur = step * len(notes) + tail
        def f(t, u):
            k = min(len(notes) - 1, int(t / step))
            local = t - k * step
            decay = math.exp(-local * (4 if k == len(notes) - 1 and tail else 9))
            return 0.55 * wave(_note(notes[k]), t) * decay
        return dur, f
    d, f = arpeggio([3, 7, 10, 15], 0.09, 0.25)
    sounds["levelup"] = make(d, f, 0.5)
    d, f = arpeggio([-2, 3, 7, 10, 15], 0.12, 0.45)
    sounds["victory"] = make(d, f, 0.55)
    d, f = arpeggio([7, 6, 5, 4, -1], 0.2, 0.35)
    sounds["defeat"] = make(d, f, 0.55)
    sounds["click"] = make(0.03, lambda t, u: square(1200, t) * (1 - u), 0.12)
    def drum(t, u):
        k = t % 0.22
        return (math.sin(2 * math.pi * (95 - 160 * k) * k) + nz(t) * 0.3) * math.exp(-k * 18)
    sounds["drum"] = make(0.44, drum, 0.4)
    def hammer(t, u):
        k = t % 0.16
        return (square(330, k) * 0.4 + nz(t) * 0.6) * math.exp(-k * 40)
    sounds["hammer"] = make(0.48, hammer, 0.3)
    page = lowpass_noise(0.35)
    sounds["page"] = make(0.3, lambda t, u: page(t) * 1.8 * math.sin(math.pi * u) * (0.6 + 0.4 * math.sin(t * 60)), 0.26)
    sounds["heal"] = make(0.45, lambda t, u: sum(math.sin(2 * math.pi * _note(n) * t) * (1 if t > i * 0.08 else 0)
                                                 for i, n in enumerate((12, 19, 24))) / 3 * math.exp(-t * 5), 0.6)
    sounds["gate"] = make(0.6, lambda t, u: (math.sin(2 * math.pi * (70 + 40 * u) * t) * 0.8 + rumble(t) * 2)
                          * math.sin(math.pi * u), 0.4)


def sound_build_step():
    """Render one sound that is still waiting. Called once per frame until all are ready."""
    for name, v in sounds.items():
        if callable(v):
            sounds[name] = v()
            return

def play_sound(name, volume=1.0):
    """Play a sound (quietly ignored if sound is off or unavailable). Repeats within 50 ms are skipped."""
    if not sound_on or name not in sounds:
        return
    if callable(sounds[name]):
        sounds[name] = sounds[name]()  # needed right now: render it at once
    if sounds[name] is None:
        return
    t = pygame.time.get_ticks()
    if t - sound_last.get(name, -1000) < 50:
        return
    sound_last[name] = t
    try:
        ch = sounds[name].play()
        if ch:
            ch.set_volume(volume)
    except pygame.error:
        pass

def toggle_sound():
    global sound_on, message
    sound_on = not sound_on
    message = "Sound on." if sound_on else "Sound off."
    if sound_on:
        play_sound("click")

_build_sounds()  # queues the sounds; each is rendered on a later frame by sound_build_step()

FACTIONS = [
    ("Kingdom of Valedorn", (60, 139, 225), ["Westmere", "Brightwatch", "Dunhollow", "Kingsford", "Highvale"]),
    ("Ironhold Dominion", (145, 145, 151), ["Blackforge", "Stonehelm", "Grimbarrow", "Ironpass", "Cinderkeep"]),
    ("Sylvan Court", (68, 171, 82), ["Elderwood", "Thornveil", "Greenhollow", "Mistgrove", "Faelight"]),
    ("Ashen Empire", (204, 69, 58), ["Redmarch", "Emberfall", "Dreadmoor", "Ashenford", "Crownscar"]),
    ("Stormreach League", (229, 183, 54), ["Seabreak", "Galeport", "Windmere", "Stormwatch", "Tidecross"]),
    ("Moonfall Principality", (156, 91, 207), ["Moonspire", "Silverfen", "Nightwell", "Starfall", "Duskhaven"]),
]
FACTION_SHORT = ["Valedorn", "Ironhold", "Sylvan", "Ashen", "Stormreach", "Moonfall", "You"]
# The player is not one of the six factions: a lone adventurer whose conquests fly this banner.
FACTIONS.append(("Your Free Company", (70, 214, 200), []))
PLAYER = len(FACTIONS) - 1
PROVINCE_NAMES = [p for f in FACTIONS for p in f[2]]
FACTION_COLORS = [f[1] for f in FACTIONS]

# Units: gold cost to recruit one, and combat strength of one.
UNIT_COST = {"Infantry": 2, "Cavalry": 7, "Archers": 4, "Knights": 18, "Mages": 35, "Engineers": 22}
UNIT_POWER = {"Infantry": 1.0, "Cavalry": 2.5, "Archers": 1.5, "Knights": 6.0, "Mages": 10.0, "Engineers": 2.0}
UNIT_ROLES = {
    "Infantry": "the cheap, numerous backbone of every army",
    "Cavalry": "fast riders that hit hard",
    "Archers": "steady ranged support",
    "Knights": "heavily armoured elite",
    "Mages": "rare battle-casters, strongest per soldier",
    "Engineers": "siege crews: cancel the defender's terrain bonus",
}
# Defence multiplier by terrain (terrain numbers match make_world below).
DEFENCE_BONUS = {0: 1.0, 1: 1.15, 2: 1.35, 4: 1.0}
# Garrisons are a fifth of their old size, so a hero's company can realistically take a town.
WORLD_TROOP_SCALE = 0.2

# Troop levels: each unit type in a province is a list of 10 counts,
# index 0 = level 1 ... index 9 = level 10.
MAX_LEVEL = 10
LEVEL_BONUS = 0.15        # each level above 1 adds 15% combat strength
VETERAN_GRIT = 0.05       # each level above 1 makes a soldier 5% less likely to die
XP_WIN, XP_LOSS = 40, 25  # battle experience for the winning / losing side (before difficulty)
# Typical spread of levels in a starting army: mostly green troops, a few veterans.
LEVEL_WEIGHTS = [40, 24, 14, 9, 5, 3.5, 2, 1.2, 0.8, 0.5]

def spread_levels(total, rng):
    """Split a starting troop count across levels 1-10."""
    weights = [w * rng.uniform(0.6, 1.4) for w in LEVEL_WEIGHTS]
    s = sum(weights)
    counts = [int(total * w / s) for w in weights]
    counts[0] += total - sum(counts)
    return counts

# 50x50 map; each cell stores a province number (0-29).
# Provinces are arranged in six broad regions, five per faction.
SEEDS = [
    # Valedorn: northwest
    (5, 7), (14, 7), (7, 15), (15, 16), (20, 10),
    # Ironhold: northeast
    (31, 6), (40, 7), (34, 14), (43, 15), (27, 12),
    # Sylvan: west-middle
    (5, 23), (14, 23), (8, 31), (18, 30), (21, 24),
    # Ashen: east-middle
    (30, 22), (40, 22), (33, 30), (43, 31), (27, 27),
    # Stormreach: southwest
    (5, 38), (14, 37), (8, 45), (18, 44), (22, 39),
    # Moonfall: southeast
    (30, 38), (39, 37), (33, 45), (43, 44), (27, 41),
]

def make_world():
    rng = random.Random(17)
    province_grid = []
    terrain_grid = []
    for y in range(50):
        prow, trow = [], []
        for x in range(50):
            # Give the map an irregular island coastline.
            nx = (x - 24.5) / 25
            ny = (y - 24.5) / 25
            edge = nx * nx * 0.82 + ny * ny * 0.92
            coast_noise = 0.10 * math.sin(x * 0.43) + 0.08 * math.cos(y * 0.37) + 0.05 * math.sin((x+y)*0.25)
            is_ocean = edge > 0.98 + coast_noise

            nearest = min(range(len(SEEDS)), key=lambda i: (x-SEEDS[i][0])**2 + (y-SEEDS[i][1])**2)
            prow.append(nearest)

            # Terrain types: 0 plains, 1 forest, 2 mountain, 3 water, 4 farmland
            if is_ocean:
                terrain = 3
            else:
                r = rng.random()
                mountain_belt = (abs(x - (12 + 0.55*y + 5*math.sin(y*0.22))) < 2.3 or
                                 abs(x - (38 - 0.25*y + 3*math.sin(y*0.3))) < 1.8)
                if mountain_belt and r < 0.74:
                    terrain = 2
                elif r < 0.31:
                    terrain = 1
                elif r < 0.40:
                    terrain = 4
                else:
                    terrain = 0
            trow.append(terrain)
        province_grid.append(prow)
        terrain_grid.append(trow)

    # Carve a winding river through the land.
    for y in range(3, 48):
        river_x = int(26 + 5*math.sin(y*0.17) + 2*math.sin(y*0.43))
        for dx in (0, 1):
            x = river_x + dx
            if 0 <= x < 50 and terrain_grid[y][x] != 3:
                terrain_grid[y][x] = 3

    # Starting army values by province.
    troops = {}
    for pid in range(30):
        rng = random.Random(100 + pid)
        totals = {
            "Infantry": rng.randint(700, 2400),
            "Cavalry": rng.randint(80, 500),
            "Archers": rng.randint(150, 850),
            "Knights": rng.randint(20, 140),
            "Mages": rng.randint(3, 25),
            "Engineers": rng.randint(5, 35),
        }
        level_rng = random.Random(200 + pid)
        troops[pid] = {unit: spread_levels(max(1, int(n * WORLD_TROOP_SCALE)), level_rng)
                       for unit, n in totals.items()}
    return province_grid, terrain_grid, troops

province_grid, terrain_grid, troops = make_world()

def compute_neighbours():
    """Provinces that share a land border. Water cells don't connect provinces."""
    adj = {pid: set() for pid in range(30)}
    for y in range(50):
        for x in range(50):
            if terrain_grid[y][x] == 3:
                continue
            pid = province_grid[y][x]
            for nx, ny in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
                if 0 <= nx < 50 and 0 <= ny < 50 and terrain_grid[ny][nx] != 3:
                    other = province_grid[ny][nx]
                    if other != pid:
                        adj[pid].add(other)
                        adj[other].add(pid)
    return adj

NEIGHBOURS = compute_neighbours()
# Land cells of each province, used to outline the selected province.
PROVINCE_CELLS = {pid: [] for pid in range(30)}
for _y in range(50):
    for _x in range(50):
        if terrain_grid[_y][_x] != 3:
            PROVINCE_CELLS[province_grid[_y][_x]].append((_x, _y))

# ------------------------- Game state -------------------------
player_faction = PLAYER  # you: a lone adventurer, not one of the six factions
# Who owns each province. Conquest changes these values.
owner = {pid: pid // 5 for pid in range(30)}
# Bumped whenever ownership changes so the cached map gets redrawn.
owner_version = 0

turn = 1
gold = 950
renown = 0
selected_province = 2
news = [
    "The six realms watch their borders.",
    "Caravans travel the old roads, and rumors spread in the taverns.",
    "Your adventure begins in Valedorn."
]
# Headlines from battles since the last end of turn.
pending_news = []
message = "Click a province to see what you can do there."
camera_x = 0.0
camera_y = 20.0
zoom = 1.0
map_dragging = False
drag_start = None
drag_moved = False

# Interface state
view_mode = "map"        # "map" or "city"
city_pid = None          # province whose city is open
panel = None             # open sidebar panel: None, "recruit" or "garrison"
garrison_dest_index = 0  # which bordering province the garrison panel sends troops to
garrison_unit = None     # unit type opened in the garrison panel (shows the level wheel)
garrison_level = 1       # level highlighted on the wheel

# ------------------------- The hero -------------------------
MOVES_PER_TURN = 2
MAX_HERO_LEVEL = 100
LEVEL_SCALE = 6                # 6 hero levels = one step of the old 1-17 scale (stats grow smoothly)
COMMAND_BASE, COMMAND_PER_LEVEL, COMMAND_PER_LEADERSHIP = 40, 3.5, 20
STRATEGY_BONUS = 0.02          # army strength per Strategy point
SKILL_CAP = 30                 # Leadership and Strategy can each take this many points
UNIT_UNLOCK = {"Infantry": 1, "Archers": 1, "Cavalry": 7, "Engineers": 7, "Knights": 19, "Mages": 31}
ADVENTURER_INCOME = 30         # gold per turn before you own any towns
TAX_PER_PROVINCE = 40          # gold per turn for each town you own
hero_pid = 2                   # province where the hero stands
hero_level = 1
hero_xp = 0                    # experience toward the next level
hero_points = 0                # unspent skill points
hero_leadership = 0
hero_strategy = 0
hero_moves = MOVES_PER_TURN
hero_traveling = False
army = {u: [0] * 10 for u in ("Infantry", "Cavalry", "Archers", "Knights", "Mages", "Engineers")}
had_realm = False              # True once you have owned a town (for the "realm has fallen" news)
dungeon_used_turn = 0          # the turn a dungeon was last delved (once per turn)
hero_class = "Knight"          # Knight, Mage or Archer (chosen on the new-game screen)
hero_abilities = set()         # ability-tree nodes learned with skill points
hero_gear = set()              # armour / shields / spell tomes bought with gold
hero_tab = "general"           # HERO page tab: general, abilities, gear
# Clickable buttons drawn this frame: (rect, action, label). Rebuilt every frame
# by the drawing code, so what you see is exactly what you can click.
ui_buttons = []

TILE_W = 24
TILE_H = 14
MAP_ORIGIN_X = VIEW_W // 2
MAP_ORIGIN_Y = 110

# Cached map: the whole 50x50 world is drawn once into world_surface and
# then blitted with an offset for panning. Rebuilt only on zoom/ownership change.
world_surface = None
world_key = None

def province_color(pid):
    return FACTION_COLORS[owner[pid]]

def total_troops(pid):
    return sum(sum(levels) for levels in troops[pid].values())

def level_mult(level):
    return 1 + LEVEL_BONUS * (level - 1)

def avg_level(levels):
    n = sum(levels)
    return sum((i + 1) * c for i, c in enumerate(levels)) / n if n else 0.0

def army_power(army):
    """Combat strength of {unit: [count per level]}: count x unit power x level bonus."""
    return sum(UNIT_POWER[unit] * sum(c * level_mult(i + 1) for i, c in enumerate(levels))
               for unit, levels in army.items())

def empty_levels():
    return [0] * MAX_LEVEL

def add_levels(dst, src):
    for i in range(MAX_LEVEL):
        dst[i] += src[i]

def round_random(x):
    """Round to an int, randomly up or down so small groups still average out right."""
    base = int(x)
    return base + (1 if random.random() < x - base else 0)

def split_off(levels, amount):
    """Remove `amount` soldiers spread evenly across levels; return them as a level list."""
    total = sum(levels)
    amount = max(0, min(amount, total))
    taken = empty_levels()
    if amount == 0:
        return taken
    exact = [c * amount / total for c in levels]
    taken = [int(e) for e in exact]
    leftover = amount - sum(taken)
    for i in sorted(range(MAX_LEVEL), key=lambda i: exact[i] - taken[i], reverse=True)[:leftover]:
        taken[i] += 1
    for i in range(MAX_LEVEL):
        levels[i] -= taken[i]
    return taken

def apply_losses(levels, loss):
    """Kill roughly `loss` (0-1) of a stack. Veterans are harder to kill.
    Returns the number of soldiers killed."""
    killed = 0
    for i in range(MAX_LEVEL):
        frac = loss * (1 - VETERAN_GRIT * i)
        dead = min(levels[i], round_random(levels[i] * frac))
        levels[i] -= dead
        killed += dead
    return killed

def gain_experience(levels, xp):
    """Promote part of each level based on battle experience. Higher levels need more.
    Returns the number of soldiers promoted."""
    promoted = 0
    # Work top-down so a soldier is promoted at most once per battle.
    for i in range(MAX_LEVEL - 2, -1, -1):
        frac = min(0.9, xp / (100 * (i + 1)))
        p = min(levels[i], round_random(levels[i] * frac))
        levels[i] -= p
        levels[i + 1] += p
        promoted += p
    return promoted

def own_neighbours(pid):
    return sorted(p for p in NEIGHBOURS[pid] if owner[p] == player_faction)

# ------------------------- Coordinates -------------------------
# World space is the cached map surface. Screen = world + view_offset().

def world_origin():
    """World-space position of tile (0, 0)."""
    tw, th = TILE_W*zoom, TILE_H*zoom
    return 25*tw + 10, th/2 + 10

def project(x, y):
    """World-space centre of tile (x, y)."""
    tw, th = TILE_W*zoom, TILE_H*zoom
    wx0, wy0 = world_origin()
    return wx0 + (x-y)*tw/2, wy0 + (x+y)*th/2

def view_offset():
    wx0, wy0 = world_origin()
    return MAP_ORIGIN_X - wx0 + camera_x, MAP_ORIGIN_Y - wy0 + camera_y

def map_to_screen(x, y):
    ox, oy = view_offset()
    wx, wy = project(x, y)
    return wx + ox, wy + oy

def screen_to_map(mx, my):
    tw, th = TILE_W*zoom, TILE_H*zoom
    if tw == 0 or th == 0:
        return None
    ox, oy = view_offset()
    wx0, wy0 = world_origin()
    xx = (mx - ox - wx0) / (tw/2)
    yy = (my - oy - wy0) / (th/2)
    x = (xx + yy) / 2
    y = (yy - xx) / 2
    return int(round(x)), int(round(y))

def land_cell_at(mx, my):
    """Map cell under the screen point, or None if it is off-map or open sea."""
    cell = screen_to_map(mx, my)
    if cell is None:
        return None
    x, y = cell
    if 0 <= x < 50 and 0 <= y < 50 and terrain_grid[y][x] != 3:
        return cell
    return None

def draw_text(surface, text, font, color, pos):
    img = font.render(str(text), True, color)
    surface.blit(img, pos)
    return img.get_rect(topleft=pos)

def blend(a, b, amount):
    return tuple(int(a[i] * (1-amount) + b[i] * amount) for i in range(3))

def shade(color, factor):
    return tuple(max(0, min(255, int(c * factor))) for c in color)

def tile_points(cx, cy, tw, th):
    return [(cx, cy-th/2), (cx+tw/2, cy), (cx, cy+th/2), (cx-tw/2, cy)]

def point_in_poly(px, py, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside

# ------------------------- Drawing: world map (cached) -------------------------
def draw_tile(surface, x, y, terrain, pid):
    cx, cy = project(x, y)
    tw, th = TILE_W*zoom, TILE_H*zoom
    pts = tile_points(cx, cy, tw, th)

    # Base terrain colors
    if terrain == 3:
        color = SEA
    elif terrain == 2:
        color = (112, 116, 116)
    elif terrain == 1:
        color = (42, 116, 55)
    elif terrain == 4:
        color = (127, 166, 73)
    else:
        color = (83, 157, 69)

    # Tint land by its owning faction.
    if terrain != 3:
        color = blend(color, province_color(pid), 0.13)

    pygame.draw.polygon(surface, color, pts)
    outline = blend(color, (10, 35, 30), 0.34)
    pygame.draw.polygon(surface, outline, pts, max(1, int(zoom)))

    # Terrain details
    if terrain == 2 and zoom > 0.52:
        peak_h = 7*zoom
        peak_w = 5*zoom
        pygame.draw.polygon(surface, (70, 75, 78), [
            (cx-peak_w, cy+1*zoom), (cx, cy-peak_h), (cx+peak_w, cy+1*zoom)])
        pygame.draw.polygon(surface, (190, 192, 184), [
            (cx-peak_w*0.25, cy-peak_h*0.5), (cx, cy-peak_h), (cx+peak_w*0.3, cy-peak_h*0.55)])
    elif terrain == 1 and zoom > 0.55:
        trunk_y = cy + 2*zoom
        pygame.draw.rect(surface, (91, 62, 36), (cx-1*zoom, trunk_y, 2*zoom, 4*zoom))
        for layer in range(3):
            yy = cy - (layer*3+2)*zoom
            width = (5-layer)*zoom
            pygame.draw.polygon(surface, (23+layer*8, 85+layer*9, 39+layer*4), [
                (cx-width, yy+4*zoom), (cx, yy-4*zoom), (cx+width, yy+4*zoom)])
    elif terrain == 4 and zoom > 0.55:
        for row in range(2):
            yy = cy + (row-0.2)*3*zoom
            pygame.draw.line(surface, (190, 174, 89), (cx-4*zoom, yy), (cx+4*zoom, yy), max(1, int(zoom)))

def draw_castle(surface, cx, cy, color, scale=1.0):
    s = scale
    pygame.draw.ellipse(surface, (32, 50, 39), (cx-10*s, cy+5*s, 22*s, 7*s))
    pygame.draw.rect(surface, (204, 202, 180), (cx-6*s, cy-10*s, 12*s, 15*s))
    pygame.draw.rect(surface, (130, 131, 127), (cx-6*s, cy-10*s, 12*s, 3*s))
    for dx in (-9, 5):
        pygame.draw.rect(surface, (183, 185, 169), (cx+dx*s, cy-13*s, 5*s, 17*s))
        pygame.draw.polygon(surface, color, [(cx+(dx-1)*s, cy-13*s), (cx+(dx+2.5)*s, cy-19*s), (cx+(dx+6)*s, cy-13*s)])
    pygame.draw.rect(surface, (64, 49, 39), (cx-2*s, cy-4*s, 4*s, 9*s))
    pygame.draw.line(surface, color, (cx, cy-20*s), (cx, cy-29*s), max(1, int(s)))
    pygame.draw.polygon(surface, color, [(cx, cy-29*s), (cx+8*s, cy-26*s), (cx, cy-23*s)])

def draw_village(surface, cx, cy, scale=1.0):
    s = scale
    for dx, dy in [(-6, 0), (4, 2), (0, -5)]:
        pygame.draw.rect(surface, (207, 190, 151), (cx+dx*s, cy+dy*s, 6*s, 5*s))
        pygame.draw.polygon(surface, (123, 64, 45), [
            (cx+(dx-1)*s, cy+dy*s), (cx+(dx+3)*s, cy+(dy-4)*s), (cx+(dx+7)*s, cy+dy*s)])

def draw_army(surface, cx, cy, color, scale=1.0):
    s = scale
    pygame.draw.ellipse(surface, (32, 42, 31), (cx-7*s, cy+3*s, 15*s, 5*s))
    pygame.draw.rect(surface, color, (cx-4*s, cy-6*s, 8*s, 9*s))
    pygame.draw.circle(surface, (220, 202, 165), (int(cx), int(cy-8*s)), max(2, int(3*s)))
    pygame.draw.line(surface, (215, 215, 200), (cx+5*s, cy-7*s), (cx+10*s, cy-15*s), max(1, int(s)))
    pygame.draw.polygon(surface, color, [(cx+10*s, cy-15*s), (cx+17*s, cy-12*s), (cx+10*s, cy-9*s)])

def build_world():
    """Draw the whole map (sea, tiles, borders, castles, armies) into one surface."""
    tw, th = TILE_W*zoom, TILE_H*zoom
    surf = pygame.Surface((int(50*tw) + 30, int(50*th) + 30))
    surf.fill(SEA_DARK)

    rng = random.Random(4)
    for _ in range(1200):
        sx = rng.randrange(surf.get_width())
        sy = rng.randrange(surf.get_height())
        pygame.draw.line(surf, blend(SEA, (70, 160, 205), rng.random()*0.45),
                         (sx, sy), (sx+rng.randrange(2, 8), sy), 1)

    for diagonal in range(99):
        for x in range(50):
            y = diagonal - x
            if 0 <= y < 50:
                draw_tile(surf, x, y, terrain_grid[y][x], province_grid[y][x])

    # Borders: a thin dark line between provinces of one faction; between factions a thick dark
    # line with each side's colour along its own edge, so realms stand out clearly.
    thin = max(1, int(1.5 * zoom))
    thick = max(4, int(5 * zoom))
    band = max(2, int(2.2 * zoom))
    faction_edges = []
    for y in range(50):
        for x in range(50):
            pid = province_grid[y][x]
            if terrain_grid[y][x] == 3:
                continue
            cx, cy = project(x, y)
            pts = tile_points(cx, cy, tw, th)
            for nx, ny, a_, b_ in ((x + 1, y, pts[1], pts[2]), (x, y + 1, pts[2], pts[3])):
                if nx > 49 or ny > 49:
                    continue
                other = province_grid[ny][nx]
                if other == pid or terrain_grid[ny][nx] == 3:
                    continue
                if owner[other] == owner[pid]:
                    pygame.draw.line(surf, shade(province_color(pid), 0.45), a_, b_, thin)
                else:
                    faction_edges.append((a_, b_, (cx, cy), project(nx, ny), pid, other))
    for a_, b_, ca, cb, pa, pb in faction_edges:
        pygame.draw.line(surf, (14, 16, 20), a_, b_, thick + 2)
    for a_, b_, ca, cb, pa, pb in faction_edges:
        mx, my = (a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2
        for centre, p in ((ca, pa), (cb, pb)):
            dx, dy = centre[0] - mx, centre[1] - my
            n = math.hypot(dx, dy) or 1
            off = (dx / n * band * 0.8, dy / n * band * 0.8)
            pygame.draw.line(surf, province_color(p), (a_[0] + off[0], a_[1] + off[1]),
                             (b_[0] + off[0], b_[1] + off[1]), band)

    for pid in range(30):
        sx, sy = SEEDS[pid]
        cx, cy = project(sx, sy)
        draw_castle(surf, cx, cy, province_color(pid), max(0.45, zoom*0.72))
        vx, vy = project(max(0, min(49, sx+2)), max(0, min(49, sy+2)))
        draw_village(surf, vx, vy, max(0.45, zoom*0.65))

    return surf

def ensure_world():
    global world_surface, world_key
    key = (zoom, owner_version)
    if world_surface is None or world_key != key:
        world_surface = build_world()
        world_key = key

# ------------------------- Drawing: map view -------------------------
def draw_selected_outline(surface):
    """White outline around the selected province."""
    tw, th = TILE_W*zoom, TILE_H*zoom
    width = max(2, int(2*zoom))
    pid = selected_province
    for x, y in PROVINCE_CELLS[pid]:
        cx, cy = map_to_screen(x, y)
        pts = tile_points(cx, cy, tw, th)
        # (neighbour offset, edge between which diamond points)
        for (dx, dy), (a, b) in (((1, 0), (1, 2)), ((0, 1), (2, 3)), ((-1, 0), (3, 0)), ((0, -1), (0, 1))):
            nx, ny = x+dx, y+dy
            if not (0 <= nx < 50 and 0 <= ny < 50) or terrain_grid[ny][nx] == 3 or province_grid[ny][nx] != pid:
                pygame.draw.line(surface, (255, 255, 255), pts[a], pts[b], width)

def draw_map(surface):
    ensure_world()
    surface.fill(SEA_DARK, pygame.Rect(0, 0, VIEW_W, SCREEN_H))
    ox, oy = view_offset()
    old_clip = surface.get_clip()
    surface.set_clip(pygame.Rect(0, 0, VIEW_W, SCREEN_H))
    surface.blit(world_surface, (ox, oy))
    draw_selected_outline(surface)
    draw_building_icons(surface)
    draw_rival_heroes(surface)
    draw_hero_and_camps(surface)
    draw_map_animations(surface)

    mx, my = pygame.mouse.get_pos()
    if mx < VIEW_W and not defence_prompt:
        cell = land_cell_at(mx, my)
        if cell:
            x, y = cell
            cx, cy = map_to_screen(x, y)
            pygame.draw.polygon(surface, (255, 245, 160), tile_points(cx, cy, TILE_W*zoom, TILE_H*zoom), max(2, int(2*zoom)))
            draw_tooltip(surface, province_grid[y][x], mx, my)
    surface.set_clip(old_clip)

def draw_tooltip(surface, pid, mx, my):
    faction = FACTIONS[owner[pid]][0]
    troop = troops[pid]
    lines = [
        PROVINCE_NAMES[pid],
        f"Controlled by: {faction}",
    ]
    temper = ai_personality.get(owner[pid])
    lines.append(f"Temperament: {temper}" if temper else "Your town")
    lines.append(f"Garrison: {total_troops(pid):,}")
    lines += [f"{unit}: {sum(troop[unit]):,}  (avg Lv {avg_level(troop[unit]):.1f})" for unit in UNIT_COST]
    if pid in bandit_camps:
        lines.append(f"Bandit camp: {camp_size(pid)} {bandit_camps[pid]['name']}")
    if pid in dungeon_gates:
        lines.append(f"Dungeon gate: {gate_label(pid)} ({dungeon_gates[pid]['turns']} turns)")
    if pid == hero_pid:
        lines.append("Your hero is here")
    w, h = 280, 52 + (len(lines) - 2) * 15 + 8
    x = min(mx+18, VIEW_W-w-8)
    y = min(my+18, SCREEN_H-h-8)
    pygame.draw.rect(surface, (12, 18, 26), (x, y, w, h), border_radius=7)
    pygame.draw.rect(surface, (198, 185, 143), (x, y, w, h), 2, border_radius=7)
    draw_text(surface, lines[0], FONT, GOLD, (x+10, y+8))
    draw_text(surface, lines[1], SMALL, WHITE, (x+10, y+31))
    for i, line in enumerate(lines[2:]):
        if i == 0 and temper:
            color = TEMPERAMENT_COLORS[temper]
        elif line.startswith("Bandit"):
            color = DEFEAT_RED
        elif line.startswith("Your hero"):
            color = FACTION_COLORS[PLAYER]
        elif line.startswith("Dungeon gate") and pid in dungeon_gates:
            color = DUNGEON_RANKS[dungeon_gates[pid]["rank"]]["color"]
        else:
            color = MUTED
        draw_text(surface, line, SMALL, color, (x+10, y+52+i*15))

def draw_hero_and_camps(surface):
    """Bandit camps (tents) and the hero with their army size, drawn live on the map."""
    s = max(0.8, zoom)
    for pid in bandit_camps:
        x0, y0 = SEEDS[pid]
        cx, cy = map_to_screen(x0 - 1.4, y0 + 0.9)
        pygame.draw.polygon(surface, (126, 88, 52), [(cx - 8 * s, cy), (cx, cy - 11 * s), (cx + 8 * s, cy)])
        pygame.draw.polygon(surface, (40, 28, 20), [(cx - 2 * s, cy), (cx, cy - 5 * s), (cx + 2 * s, cy)])
        pygame.draw.line(surface, (70, 50, 34), (cx, cy - 11 * s), (cx, cy - 19 * s), max(1, int(s)))
        pygame.draw.polygon(surface, DEFEAT_RED, [(cx, cy - 19 * s), (cx + 7 * s, cy - 16.5 * s), (cx, cy - 14 * s)])
        flicker = 1 + 0.2 * math.sin(now() * 9 + pid)
        pygame.draw.circle(surface, (240, 130, 40), (int(cx + 11 * s), int(cy - 2 * s)), max(2, int(3 * s * flicker)))
        pygame.draw.circle(surface, (255, 220, 110), (int(cx + 11 * s), int(cy - 2 * s)), max(1, int(1.5 * s)))
        label = short_count(camp_size(pid))
        img = TINY.render(label, True, (255, 170, 150))
        surface.blit(img, (cx - img.get_width() / 2, cy - 31 * s))
    for pid, gate in dungeon_gates.items():
        x0, y0 = SEEDS[pid]
        cx, cy = map_to_screen(x0 + 0.3, y0 + 1.7)
        col = DUNGEON_RANKS[gate["rank"]]["color"]
        pulse = 1 + 0.12 * math.sin(now() * 4 + pid)
        r = pygame.Rect(0, 0, 18 * s * pulse, 11 * s * pulse)
        r.center = (cx, cy)
        pygame.draw.ellipse(surface, (16, 10, 28), r)
        pygame.draw.ellipse(surface, col, r, max(2, int(2 * s)))
        img = SMALL.render(gate["rank"], True, col)
        surface.blit(img, (cx - img.get_width() / 2, cy - 8 * s - img.get_height()))
    if not hero_traveling:
        x0, y0 = SEEDS[hero_pid]
        cx, cy = map_to_screen(x0 + 1.4, y0 + 0.7)
        color = FACTION_COLORS[PLAYER]
        pygame.draw.ellipse(surface, (20, 30, 30), (cx - 10 * s, cy - 2 * s, 20 * s, 7 * s))
        pygame.draw.ellipse(surface, color, (cx - 10 * s, cy - 2 * s, 20 * s, 7 * s), max(1, int(s)))
        draw_soldier(surface, cx, cy, color, 1.25 * s, math.sin(now() * 3) * 0.4, banner=True)
        label = f"{short_hero_name()} Lv{hero_level}  {army_size()}/{command_limit()}"
        img = TINY.render(label, True, WHITE)
        plate = pygame.Rect(0, 0, img.get_width() + 10, img.get_height() + 4)
        plate.midbottom = (int(cx), int(cy - 32 * s))
        pygame.draw.rect(surface, (12, 18, 26), plate, border_radius=4)
        pygame.draw.rect(surface, color, plate, 1, border_radius=4)
        surface.blit(img, (plate.x + 5, plate.y + 2))

# ------------------------- Map animations -------------------------
# Short effects drawn over the map: marching columns, "+N" popups, sword clashes
# and victory/defeat banners. Each is a dict with a start time and a duration;
# on_done runs when it finishes, which chains march -> clash -> result.
animations = []
CLASH_TIME = 1.4    # seconds of sword clashing
RESULT_TIME = 2.4   # victory / defeat banner
POPUP_TIME = 1.6    # "+N" reinforcement popup
MARCH_STOP = 0.82   # attackers halt this far along the road, short of the enemy castle
CONFETTI_COLORS = [GOLD, (255, 255, 255), (90, 200, 110), (230, 90, 80), (90, 150, 235)]

anim_clock = 0.0  # animation time in seconds; runs faster during enemy turns

def now():
    return anim_clock

def advance_animations(dt):
    """Move animation time forward. Enemy turns play faster, and faster still while Space is held."""
    global anim_clock
    speed = 1.0
    if ai_phase and view_mode != "battle" and not defence_prompt:
        speed = AI_ANIM_SPEED * (4.0 if pygame.key.get_pressed()[pygame.K_SPACE] else 1.0)
    speed *= cheat_speed * (15.0 if skip_turns else 1.0)
    anim_clock += min(dt, 0.1) * speed
    update_animations()

def add_anim(kind, duration, blocking=False, on_done=None, **data):
    anim = {"kind": kind, "start": now(), "dur": duration, "blocking": blocking, "on_done": on_done}
    anim.update(data)
    if kind == "clash":
        play_sound("clash")
    elif kind == "march" and blocking:
        play_sound("drum", 0.6)
    elif kind == "result":
        style = data.get("style")
        play_sound("victory" if style == "celebrate" else ("defeat" if style == "smoke" else "clash"),
                   1.0 if style != "plain" else 0.4)
    animations.append(anim)
    return anim

def update_animations():
    t = now()
    for anim in list(animations):
        if t - anim["start"] >= anim["dur"]:
            animations.remove(anim)
            if anim["on_done"]:
                anim["on_done"]()

def busy():
    """True while a battle or an enemy turn is playing out; other actions wait."""
    return ai_phase or any(a["blocking"] for a in animations)

def busy_message():
    if ai_phase:
        return "The rival realms are moving. Hold Space to speed up."
    return "Wait for the current battle to finish."

def column_size(soldiers):
    """How many little figures to draw for a marching army."""
    return max(2, min(6, 2 + soldiers // 250))

def start_march(src, dst, color, n, stop=1.0, blocking=False, on_done=None):
    (x0, y0), (x1, y1) = SEEDS[src], SEEDS[dst]
    full = max(0.9, min(2.2, math.hypot(x1 - x0, y1 - y0) * 0.11))
    return add_anim("march", full * stop, blocking=blocking, on_done=on_done,
                    src=src, dst=dst, color=color, n=n, stop=stop)

def ease_in_out(u):
    return u * u * (3 - 2 * u)

def path_point(src, dst, f):
    (x0, y0), (x1, y1) = SEEDS[src], SEEDS[dst]
    return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f

def draw_soldier(surface, x, y, color, s, phase, banner=False):
    step = math.sin(phase) * 2.2 * s
    hip = (x, y - 5 * s)
    leg_w = max(1, int(1.4 * s))
    pygame.draw.line(surface, (40, 34, 30), hip, (x - step, y), leg_w)
    pygame.draw.line(surface, (40, 34, 30), hip, (x + step, y), leg_w)
    body = pygame.Rect(0, 0, max(3, int(5.2 * s)), max(4, int(6.5 * s)))
    body.midbottom = (int(x), int(y - 4.5 * s))
    pygame.draw.rect(surface, color, body)
    pygame.draw.rect(surface, shade(color, 0.55), body, 1)
    pygame.draw.circle(surface, (226, 204, 168), (int(x), int(y - 13 * s)), max(2, int(2.2 * s)))
    pole_x = x + 3.5 * s
    if banner:
        top = (pole_x, y - 23 * s)
        pygame.draw.line(surface, (90, 66, 44), (pole_x, y - 4 * s), top, max(1, int(s)))
        pygame.draw.polygon(surface, color, [top, (top[0] + 9 * s, top[1] + 2.5 * s), (top[0], top[1] + 5.5 * s)])
        pygame.draw.polygon(surface, shade(color, 0.55), [top, (top[0] + 9 * s, top[1] + 2.5 * s), (top[0], top[1] + 5.5 * s)], 1)
    else:
        tip = (pole_x, y - 19 * s)
        pygame.draw.line(surface, (200, 200, 190), (pole_x, y - 4 * s), tip, max(1, int(s)))
        pygame.draw.polygon(surface, (230, 230, 220), [(tip[0] - 1.5 * s, tip[1] + 2 * s), (tip[0], tip[1] - 2 * s), (tip[0] + 1.5 * s, tip[1] + 2 * s)])

def draw_column(surface, anim, lead, t, moving):
    """A single-file column with the banner carrier at path fraction `lead`."""
    s = max(0.7, zoom * 0.8)
    src, dst = anim["src"], anim["dst"]
    (x0, y0), (x1, y1) = SEEDS[src], SEEDS[dst]
    length = math.hypot(x1 - x0, y1 - y0) or 1.0
    # Dotted route ahead of the column
    route_color = blend(anim["color"], WHITE, 0.45)
    f = lead + 0.5 / length
    while moving and f < anim["stop"]:
        px, py = map_to_screen(*path_point(src, dst, f))
        pygame.draw.circle(surface, route_color, (int(px), int(py)), max(1, int(1.6 * s)))
        f += 0.55 / length
    gap = 0.8 / length
    for i in range(anim["n"] - 1, -1, -1):
        f = lead - i * gap
        if f < 0:
            continue  # still filing out of the castle
        px, py = map_to_screen(*path_point(src, dst, f))
        phase = (t * 13 + i * 1.7) if moving else (math.sin(t * 9 + i) * 0.8)
        bob = abs(math.sin(t * 13 + i * 1.7)) * 1.5 * s if moving else 0
        draw_soldier(surface, px, py - bob, anim["color"], s, phase, banner=(i == 0))

def draw_march(surface, anim, tl):
    u = min(1.0, tl / anim["dur"])
    draw_column(surface, anim, ease_in_out(u) * anim["stop"], tl, moving=True)

SWORD_BLADE = [(-1.6, -7), (1.6, -7), (1.2, -38), (0, -43), (-1.2, -38)]
SWORD_GUARD = [(-7, -5.5), (7, -5.5), (7, -8.5), (-7, -8.5)]
SWORD_GRIP = [(-1.3, 0), (1.3, 0), (1.3, -5.5), (-1.3, -5.5)]

def draw_sword(surface, px, py, angle, s):
    """Sword with its pommel at (px, py), pointing up, rotated clockwise by `angle`."""
    c, sn = math.cos(angle), math.sin(angle)
    def tf(points):
        return [(px + (x * c - y * sn) * s, py + (x * sn + y * c) * s) for x, y in points]
    blade = tf(SWORD_BLADE)
    pygame.draw.polygon(surface, (218, 224, 232), blade)
    pygame.draw.polygon(surface, (88, 94, 108), blade, 1)
    pygame.draw.polygon(surface, (200, 160, 62), tf(SWORD_GUARD))
    pygame.draw.polygon(surface, (96, 64, 40), tf(SWORD_GRIP))
    pommel = tf([(0, 1.2)])[0]
    pygame.draw.circle(surface, (200, 160, 62), (int(pommel[0]), int(pommel[1])), max(2, int(2.2 * s)))

def draw_clash(surface, anim, tl):
    draw_column(surface, anim, anim["stop"], tl, moving=False)
    s = max(0.9, zoom)
    cx, cy = map_to_screen(*SEEDS[anim["dst"]])
    cy -= 50 * s
    badge = pygame.Surface((int(84 * s), int(84 * s)), pygame.SRCALPHA)
    pygame.draw.circle(badge, (10, 14, 20, 160), (badge.get_width() // 2, badge.get_height() // 2), int(40 * s))
    surface.blit(badge, (cx - badge.get_width() // 2, cy - badge.get_height() // 2))
    strikes = 3
    period = anim["dur"] / strikes
    u = (tl % period) / period
    swing = math.radians(55) * (1 - math.sin(math.pi * u))   # pulled back -> crossed -> pulled back
    lean = math.radians(40) - swing
    pivot_y = cy + 20 * s
    draw_sword(surface, cx - 18 * s, pivot_y, lean, s)
    draw_sword(surface, cx + 18 * s, pivot_y, -lean, s)
    impact = 1 - abs(u - 0.5) * 4   # > 0 only around the moment the blades meet
    if impact > 0:
        hx, hy = cx, pivot_y - 21.5 * s
        rng = random.Random(int(tl / period) * 7 + anim["dst"])
        for _ in range(10):
            a = rng.uniform(0, 2 * math.pi)
            r0, r1 = 4 * s, (8 + 16 * impact) * s * rng.uniform(0.7, 1.2)
            pygame.draw.line(surface, (255, 226, 120), (hx + math.cos(a) * r0, hy + math.sin(a) * r0),
                             (hx + math.cos(a) * r1, hy + math.sin(a) * r1), max(1, int(1.5 * s)))
        pygame.draw.circle(surface, (255, 250, 225), (int(hx), int(hy)), max(2, int((3 * impact + 1) * s)))

def draw_popup_text(surface, text, font, color, cx, cy, alpha, scale=1.0, plate=True):
    img = font.render(text, True, color)
    shadow = font.render(text, True, (18, 14, 10))
    if scale != 1.0:
        size = (max(1, int(img.get_width() * scale)), max(1, int(img.get_height() * scale)))
        img = pygame.transform.smoothscale(img, size)
        shadow = pygame.transform.smoothscale(shadow, size)
    w, h = img.get_size()
    if plate:
        back = pygame.Surface((w + 28, h + 12), pygame.SRCALPHA)
        pygame.draw.rect(back, (12, 16, 24, int(170 * alpha / 255)), back.get_rect(), border_radius=10)
        surface.blit(back, (cx - back.get_width() / 2, cy - back.get_height() / 2))
    shadow.set_alpha(alpha)
    img.set_alpha(alpha)
    surface.blit(shadow, (cx - w / 2 + 2, cy - h / 2 + 2))
    surface.blit(img, (cx - w / 2, cy - h / 2))

def draw_reinforcement_popup(surface, anim, tl):
    u = min(1.0, tl / anim["dur"])
    s = max(0.9, zoom)
    cx, cy = map_to_screen(*SEEDS[anim["pid"]])
    draw_popup_text(surface, anim["text"], TITLE, anim.get("color", (130, 236, 130)), cx, cy - 36 * s - 34 * u,
                    int(255 * (1 - u * u)), plate=False)

DEFEAT_RED = (228, 76, 62)

def make_confetti():
    pieces = []
    for _ in range(34):
        a = random.uniform(-math.pi * 0.95, -math.pi * 0.05)  # burst upward
        speed = random.uniform(90, 230)
        pieces.append((math.cos(a) * speed, math.sin(a) * speed,
                       random.choice(CONFETTI_COLORS + [FACTION_COLORS[player_faction]]),
                       random.uniform(3, 6)))
    return pieces

def draw_result(surface, anim, tl):
    """Banner over a city after a battle. Styles: "celebrate" (pop + confetti),
    "smoke" (shake + smoke) and "plain" (battles between two rivals)."""
    u = min(1.0, tl / anim["dur"])
    s = max(0.9, zoom)
    cx, cy = map_to_screen(*SEEDS[anim["pid"]])
    alpha = 255 if u < 0.7 else int(255 * (1 - (u - 0.7) / 0.3))
    top = cy - 62 * s
    style = anim["style"]
    if style == "celebrate":
        for vx, vy, color, size in anim["confetti"]:
            px = cx + vx * tl
            py = top + vy * tl + 160 * tl * tl
            sz = max(1, int(size * (1 - u * 0.8)))
            pygame.draw.rect(surface, color, (px, py, sz, sz * 0.6 + 1))
        p = min(1.0, tl / 0.35) - 1
        pop = 1 + 2.70158 * p ** 3 + 1.70158 * p ** 2   # overshoots a little, then settles
        draw_popup_text(surface, anim["text"], BIG, anim["color"], cx, top - 12 * tl, alpha, scale=max(0.05, pop))
    elif style == "smoke":
        for k in range(6):
            uu = max(0.0, min(1.0, (tl - k * 0.12) / 1.6))
            if uu <= 0:
                continue
            r = int((5 + 16 * uu) * s)
            puff = pygame.Surface((r * 2 + 2, r * 2 + 2), pygame.SRCALPHA)
            pygame.draw.circle(puff, (70, 70, 74, int(150 * (1 - uu))), (r + 1, r + 1), r)
            surface.blit(puff, (cx + (k - 2.5) * 6 * s - r, cy - 10 * s - 44 * uu * s - r))
        shake = 7 * math.sin(tl * 55) * max(0.0, 1 - tl / 0.45)
        draw_popup_text(surface, anim["text"], BIG, anim["color"], cx + shake, top + 10 * tl, alpha)
    else:
        p = min(1.0, tl / 0.25)
        draw_popup_text(surface, anim["text"], TITLE, anim["color"], cx, top - 8 * tl, alpha, scale=max(0.05, p))

ANIM_DRAWERS = {"march": draw_march, "clash": draw_clash,
                "popup": draw_reinforcement_popup, "result": draw_result,
                "wait": lambda surface, anim, tl: None}  # "wait" is an invisible pause

def draw_map_animations(surface):
    t = now()
    for anim in animations:
        ANIM_DRAWERS[anim["kind"]](surface, anim, max(0.0, t - anim["start"]))

# ------------------------- City view -------------------------
CITY_N = 16
TAVERN_NAMES = ["The Prancing Boar", "The Gilded Tankard", "The Crooked Lantern", "The Drunken Griffin",
                "The Rusty Anvil", "The Sleeping Dragon", "The Wayward Goat"]
FAMILY_NAMES = ["Miller", "Thatcher", "Cooper", "Fletcher", "Ashdown", "Brightwater", "Holloway",
                "Marsh", "Fenwick", "Tanner", "Wren", "Blackwood", "Harrow", "Oakes"]
WALL_COLORS = [(222, 204, 165), (210, 190, 150), (198, 182, 160), (226, 214, 186)]
ROOF_COLORS = [(150, 70, 50), (120, 60, 45), (95, 85, 120), (70, 95, 80)]
# Height of each kind's silhouette (in tile heights), used for hover detection.
ITEM_TOP = {"house": 1.55, "tavern": 2.05, "castle": 3.0, "dungeon": 0.6, "plot": 0.35, "arena": 0.9}
cities = {}  # pid -> city layout, generated the first time the city is opened

def make_city(pid):
    """Lay out a city: castle in the middle, roads out of its gates, then the
    dungeon, tavern, empty plots and houses scattered around with gaps between them.
    Each item is a dict so buildings can be upgraded/replaced later."""
    rng = random.Random(5000 + pid)
    roads = set()
    for gx in range(9, CITY_N):
        roads.add((gx, 7))
    for gy in range(9, CITY_N):
        roads.add((7, gy))
    occupied = set(roads)
    items = []

    def add(kind, name, desc, gx, gy, w, h):
        item = {"kind": kind, "name": name, "desc": desc, "gx": gx, "gy": gy, "w": w, "h": h,
                "wall": rng.choice(WALL_COLORS), "roof": rng.choice(ROOF_COLORS)}
        items.append(item)
        for i in range(w):
            for j in range(h):
                occupied.add((gx+i, gy+j))
        return item

    def place(kind, name, desc, w, h):
        for _ in range(300):
            gx = rng.randint(0, CITY_N - w)
            gy = rng.randint(0, CITY_N - h)
            ring = {(gx+i, gy+j) for i in range(-1, w+1) for j in range(-1, h+1)}
            if ring & occupied:
                continue
            return add(kind, name, desc, gx, gy, w, h)
        return None

    add("castle", f"{PROVINCE_NAMES[pid]} Castle", "Seat of the province's lord", 6, 6, 3, 3)
    place("dungeon", "The Dungeon", "Dark cells and catacombs beneath the city", 2, 2)
    place("tavern", rng.choice(TAVERN_NAMES), "A tavern: ale, rumours and swords for hire", 2, 2)
    place("arena", "The Arena", "Train against waves of gladiators: no deaths, only experience", 2, 2)
    for _ in range(6):
        place("plot", "Empty Plot", "Open land, ready for a new building", 2, 2)
    for _ in range(rng.randint(10, 14)):
        family = rng.choice(FAMILY_NAMES)
        place("house", "House", f"Home of the {family} family", 1, 1)

    trees = [(gx, gy) for gx in range(CITY_N) for gy in range(CITY_N)
             if (gx, gy) not in occupied and rng.random() < 0.07]
    tile_shade = {(gx, gy): rng.random() for gx in range(CITY_N) for gy in range(CITY_N)}
    return {"items": items, "roads": roads, "trees": trees, "shade": tile_shade}

def city_geometry():
    tw = min(64.0, (VIEW_W - 60) / CITY_N)
    th = tw / 2
    ox = VIEW_W / 2
    oy = max(150.0, (SCREEN_H - CITY_N * th) / 2 + 40)
    return tw, th, ox, oy

def city_pt(geo, gx, gy, up=0):
    tw, th, ox, oy = geo
    return (ox + (gx - gy) * tw / 2, oy + (gx + gy) * th / 2 - up)

def face_quad(P, Q, t0, t1, z0, z1):
    """Rectangle on a wall face running from ground point P to ground point Q."""
    def at(t, z):
        return (P[0] + (Q[0]-P[0])*t, P[1] + (Q[1]-P[1])*t - z)
    return [at(t0, z0), at(t1, z0), at(t1, z1), at(t0, z1)]

EDGE = (34, 30, 28)

def iso_block(s, geo, gx, gy, w, h, height, top, left, right, base=0):
    T = city_pt(geo, gx, gy, base)
    R = city_pt(geo, gx+w, gy, base)
    B = city_pt(geo, gx+w, gy+h, base)
    L = city_pt(geo, gx, gy+h, base)
    def u(p):
        return (p[0], p[1]-height)
    pygame.draw.polygon(s, left, [L, B, u(B), u(L)])
    pygame.draw.polygon(s, right, [B, R, u(R), u(B)])
    pygame.draw.polygon(s, top, [u(T), u(R), u(B), u(L)])
    pygame.draw.lines(s, EDGE, True, [L, B, R, u(R), u(T), u(L)], 1)
    pygame.draw.line(s, EDGE, B, u(B), 1)
    pygame.draw.line(s, EDGE, u(L), u(B), 1)
    pygame.draw.line(s, EDGE, u(B), u(R), 1)
    return T, R, B, L

def iso_roof(s, geo, gx, gy, w, h, base, rise, color, gable):
    T = city_pt(geo, gx, gy, base)
    R = city_pt(geo, gx+w, gy, base)
    B = city_pt(geo, gx+w, gy+h, base)
    L = city_pt(geo, gx, gy+h, base)
    rs = city_pt(geo, gx, gy+h/2, base+rise)
    re = city_pt(geo, gx+w, gy+h/2, base+rise)
    pygame.draw.polygon(s, shade(color, 0.75), [T, R, re, rs])
    pygame.draw.polygon(s, gable, [B, R, re])
    pygame.draw.polygon(s, color, [L, B, re, rs])
    pygame.draw.lines(s, EDGE, True, [L, B, re, rs], 1)
    pygame.draw.lines(s, EDGE, False, [B, R, re], 1)

def draw_house(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    H = 0.8 * th
    wall = it["wall"]
    T, R, B, L = iso_block(s, geo, gx+0.12, gy+0.12, 0.76, 0.76, H, wall, shade(wall, 0.88), shade(wall, 0.72))
    pygame.draw.polygon(s, (92, 62, 40), face_quad(L, B, 0.38, 0.62, 0, 0.55*H))
    pygame.draw.polygon(s, (250, 222, 130), face_quad(B, R, 0.35, 0.65, 0.35*H, 0.7*H))
    iso_roof(s, geo, gx+0.05, gy+0.05, 0.9, 0.9, H, 0.75*th, it["roof"], shade(wall, 0.72))

def draw_tavern(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    H = 1.1 * th
    wall = (176, 140, 96)
    beam = (90, 62, 40)
    T, R, B, L = iso_block(s, geo, gx+0.15, gy+0.15, 1.7, 1.7, H, wall, shade(wall, 0.92), shade(wall, 0.74))
    for P, Q in ((L, B), (B, R)):
        a = face_quad(P, Q, 0, 1, 0.55*H, 0.55*H)
        pygame.draw.line(s, beam, a[0], a[1], 2)
    pygame.draw.polygon(s, (70, 46, 30), face_quad(L, B, 0.42, 0.58, 0, 0.52*H))
    for t0 in (0.12, 0.72):
        pygame.draw.polygon(s, (252, 214, 120), face_quad(L, B, t0, t0+0.14, 0.64*H, 0.88*H))
    pygame.draw.polygon(s, (252, 214, 120), face_quad(B, R, 0.15, 0.3, 0.64*H, 0.88*H))
    sign = face_quad(B, R, 0.58, 0.86, 0.15*H, 0.45*H)
    pygame.draw.polygon(s, (205, 160, 60), sign)
    pygame.draw.polygon(s, EDGE, sign, 1)
    iso_roof(s, geo, gx+0.08, gy+0.08, 1.84, 1.84, H, 0.95*th, (98, 62, 46), shade(wall, 0.74))
    iso_block(s, geo, gx+1.3, gy+0.45, 0.22, 0.22, 0.8*th, (122, 112, 102), (102, 94, 86), (86, 80, 72), base=H+0.2*th)

def draw_city_castle(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    stone, left, right = (168, 166, 158), (138, 136, 130), (112, 110, 106)
    fc = FACTION_COLORS[owner[city_pid]]
    Hw, Ht = 1.0*th, 1.55*th

    def tower(tx, ty):
        T, R, B, L = iso_block(s, geo, tx, ty, 0.62, 0.62, Ht, stone, left, right)
        apex = city_pt(geo, tx+0.31, ty+0.31, Ht + 0.75*th)
        def u(p):
            return (p[0], p[1]-Ht)
        pygame.draw.polygon(s, shade(fc, 0.7), [u(B), u(R), apex])
        pygame.draw.polygon(s, fc, [u(L), u(B), apex])
        pygame.draw.lines(s, EDGE, False, [u(L), apex, u(R)], 1)

    tower(gx+0.05, gy+0.05)  # back tower, partly hidden by the wall
    T, R, B, L = iso_block(s, geo, gx+0.25, gy+0.25, 2.5, 2.5, Hw, stone, left, right)
    court = [city_pt(geo, gx+0.55, gy+0.55, Hw), city_pt(geo, gx+2.45, gy+0.55, Hw),
             city_pt(geo, gx+2.45, gy+2.45, Hw), city_pt(geo, gx+0.55, gy+2.45, Hw)]
    pygame.draw.polygon(s, (128, 124, 112), court)
    # Crenellations along the front walls
    for P, Q in ((L, B), (B, R)):
        t = 0.04
        while t < 0.96:
            pygame.draw.polygon(s, stone, face_quad(P, Q, t, t+0.04, Hw, Hw+0.18*th))
            t += 0.09
    # Gates toward the two roads
    pygame.draw.polygon(s, (52, 40, 34), face_quad(L, B, 0.42, 0.58, 0, 0.62*Hw))
    pygame.draw.polygon(s, (52, 40, 34), face_quad(B, R, 0.42, 0.58, 0, 0.62*Hw))
    # Keep
    kH = 1.5*th
    kT, kR, kB, kL = iso_block(s, geo, gx+1.05, gy+1.05, 0.9, 0.9, kH, stone, left, right, base=Hw*0.9)
    pygame.draw.polygon(s, (40, 36, 34), face_quad(kL, kB, 0.4, 0.6, 0.4*kH, 0.7*kH))
    pygame.draw.polygon(s, (40, 36, 34), face_quad(kB, kR, 0.4, 0.6, 0.4*kH, 0.7*kH))
    top = city_pt(geo, gx+1.5, gy+1.5, Hw*0.9 + kH)
    pole = (top[0], top[1] - 0.9*th)
    pygame.draw.line(s, (60, 50, 40), top, pole, 2)
    pygame.draw.polygon(s, fc, [pole, (pole[0] + 0.5*th, pole[1] + 0.15*th), (pole[0], pole[1] + 0.3*th)])
    tower(gx+0.05, gy+2.33)  # left
    tower(gx+2.33, gy+0.05)  # right
    tower(gx+2.33, gy+2.33)  # front

def draw_dungeon(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    tw, th = geo[0], geo[1]
    rock = (92, 92, 102)
    H = 0.4*th
    T, R, B, L = iso_block(s, geo, gx+0.15, gy+0.15, 1.7, 1.7, H, rock, shade(rock, 0.82), shade(rock, 0.65))
    # Stone archway on the front face
    pygame.draw.polygon(s, (16, 14, 20), face_quad(L, B, 0.4, 0.6, 0, 0.85*H))
    # Dark pit with an iron grate on top
    hole = [city_pt(geo, gx+0.65, gy+0.6, H), city_pt(geo, gx+1.4, gy+0.6, H),
            city_pt(geo, gx+1.4, gy+1.35, H), city_pt(geo, gx+0.65, gy+1.35, H)]
    pygame.draw.polygon(s, (14, 12, 18), hole)
    for k in range(1, 5):
        bx = gx + 0.65 + k*0.15
        pygame.draw.line(s, (128, 128, 140), city_pt(geo, bx, gy+0.6, H), city_pt(geo, bx, gy+1.35, H), 1)
    pygame.draw.polygon(s, (128, 128, 140), hole, 1)
    # Torches
    for tx, ty in ((gx+0.1, gy+1.95), (gx+1.95, gy+0.1)):
        base = city_pt(geo, tx, ty)
        tip = (base[0], base[1] - 0.7*th)
        pygame.draw.line(s, (80, 58, 38), base, tip, 2)
        pygame.draw.circle(s, (240, 130, 40), (int(tip[0]), int(tip[1])), max(2, int(tw*0.07)))
        pygame.draw.circle(s, (255, 220, 110), (int(tip[0]), int(tip[1])), max(1, int(tw*0.035)))

def draw_arena(s, geo, it):
    """An oval amphitheatre: stone tiers around a sand floor, with banners."""
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    H = 0.55 * th
    cx, cy = gx + 1, gy + 1
    def ring(r, up):
        return [city_pt(geo, cx + r * math.cos(a * math.pi / 12), cy + r * math.sin(a * math.pi / 12), up)
                for a in range(24)]
    pygame.draw.polygon(s, (128, 116, 100), ring(0.95, 0))
    pygame.draw.polygon(s, (176, 162, 138), ring(0.95, H))
    pygame.draw.polygon(s, EDGE, ring(0.95, H), 1)
    pygame.draw.polygon(s, (150, 138, 118), ring(0.75, H * 0.75))
    pygame.draw.polygon(s, (214, 190, 140), ring(0.55, H * 0.4))
    pygame.draw.polygon(s, EDGE, ring(0.55, H * 0.4), 1)
    for k, color in ((3, (196, 64, 58)), (9, (230, 190, 80)), (15, (196, 64, 58)), (21, (80, 120, 200))):
        a = k * math.pi / 12
        base = city_pt(geo, cx + 0.95 * math.cos(a), cy + 0.95 * math.sin(a), H)
        top = (base[0], base[1] - 0.7 * th)
        pygame.draw.line(s, (90, 66, 44), base, top, 2)
        pygame.draw.polygon(s, color, [top, (top[0] + 0.25 * th, top[1] + 0.1 * th), (top[0], top[1] + 0.2 * th)])

def draw_plot(s, geo, it):
    gx, gy, w, h = it["gx"], it["gy"], it["w"], it["h"]
    tw, th = geo[0], geo[1]
    i = 0.12
    P = [city_pt(geo, gx+i, gy+i), city_pt(geo, gx+w-i, gy+i),
         city_pt(geo, gx+w-i, gy+h-i), city_pt(geo, gx+i, gy+h-i)]
    pygame.draw.polygon(s, (146, 118, 80), P)
    for k in range(1, 4):
        fx = gx + i + k*(w - 2*i)/4
        pygame.draw.line(s, (126, 100, 66), city_pt(geo, fx, gy+i), city_pt(geo, fx, gy+h-i), 1)
    pygame.draw.polygon(s, (205, 180, 130), P, 1)
    post_h = 0.3*th
    tops = [(p[0], p[1]-post_h) for p in P]
    pygame.draw.lines(s, (200, 178, 132), True, tops, 1)
    for p, t in zip(P, tops):
        pygame.draw.line(s, (110, 80, 50), p, t, 2)
    # "For building" sign near the front-left corner
    base = city_pt(geo, gx+0.4, gy+h-0.05)
    top = (base[0], base[1] - 0.55*th)
    pygame.draw.line(s, (110, 80, 50), base, top, 2)
    bw, bh = tw*0.3, th*0.3
    board = pygame.Rect(0, 0, bw, bh)
    board.midbottom = (top[0], top[1] + 2)
    pygame.draw.rect(s, (214, 186, 120), board)
    pygame.draw.rect(s, EDGE, board, 1)

def draw_city_tree(s, geo, gx, gy):
    tw, th = geo[0], geo[1]
    base = city_pt(geo, gx+0.5, gy+0.5)
    pygame.draw.line(s, (92, 64, 40), base, (base[0], base[1]-0.5*th), max(2, int(tw*0.05)))
    r = tw*0.2
    pygame.draw.circle(s, (38, 96, 48), (int(base[0]), int(base[1]-0.75*th)), int(r))
    pygame.draw.circle(s, (56, 124, 60), (int(base[0]-r*0.3), int(base[1]-0.85*th)), int(r*0.6))

ITEM_DRAWERS = {"house": draw_house, "tavern": draw_tavern, "castle": draw_city_castle,
                "dungeon": draw_dungeon, "plot": draw_plot, "arena": draw_arena}

def item_depth(it):
    return it["gx"] + it["w"] + it["gy"] + it["h"]

def item_poly(geo, it):
    """Screen silhouette of an item, used for hover and clicks."""
    gx, gy, w, h = it["gx"], it["gy"], it["w"], it["h"]
    top = ITEM_TOP[it["kind"]] * geo[1]
    T, R = city_pt(geo, gx, gy), city_pt(geo, gx+w, gy)
    B, L = city_pt(geo, gx+w, gy+h), city_pt(geo, gx, gy+h)
    return [(T[0], T[1]-top), (R[0], R[1]-top), R, B, L, (L[0], L[1]-top)]

def city_item_at(mx, my):
    """Front-most building or plot under the point, or None."""
    if city_pid is None or mx >= VIEW_W:
        return None
    geo = city_geometry()
    for it in sorted(cities[city_pid]["items"], key=item_depth, reverse=True):
        if point_in_poly(mx, my, item_poly(geo, it)):
            return it
    return None

def draw_city(surface):
    view = pygame.Rect(0, 0, VIEW_W, SCREEN_H)
    old_clip = surface.get_clip()
    surface.set_clip(view)
    surface.fill((20, 32, 27), view)
    geo = city_geometry()
    tw, th = geo[0], geo[1]
    if city_pid not in cities:
        cities[city_pid] = make_city(city_pid)
    city = cities[city_pid]

    # Earth slab under the city
    N = CITY_N
    L, B, R = city_pt(geo, 0, N), city_pt(geo, N, N), city_pt(geo, N, 0)
    d = th * 0.8
    pygame.draw.polygon(surface, (92, 70, 48), [L, B, (B[0], B[1]+d), (L[0], L[1]+d)])
    pygame.draw.polygon(surface, (72, 54, 38), [B, R, (R[0], R[1]+d), (B[0], B[1]+d)])

    # Ground tiles
    for gy in range(N):
        for gx in range(N):
            pts = [city_pt(geo, gx, gy), city_pt(geo, gx+1, gy), city_pt(geo, gx+1, gy+1), city_pt(geo, gx, gy+1)]
            v = city["shade"][(gx, gy)]
            if (gx, gy) in city["roads"]:
                color = blend((168, 142, 100), (184, 160, 116), v)
            else:
                color = blend((76, 132, 64), (96, 150, 74), v)
            pygame.draw.polygon(surface, color, pts)
            pygame.draw.polygon(surface, shade(color, 0.9), pts, 1)

    # Buildings, plots and trees, back to front
    draw_list = [(item_depth(it), 0, it) for it in city["items"]]
    draw_list += [(gx + gy + 2, 1, (gx, gy)) for gx, gy in city["trees"]]
    draw_list.sort(key=lambda e: (e[0], e[1]))
    for _, kind, obj in draw_list:
        if kind == 0:
            ITEM_DRAWERS[obj["kind"]](surface, geo, obj)
        else:
            draw_city_tree(surface, geo, obj[0], obj[1])

    # Hover: outline + name
    mx, my = pygame.mouse.get_pos()
    hovered = city_item_at(mx, my)
    if hovered:
        pygame.draw.polygon(surface, (255, 240, 150), item_poly(geo, hovered), 2)
        draw_city_tooltip(surface, hovered, mx, my)

    draw_text(surface, f"City of {PROVINCE_NAMES[city_pid]}", TITLE, GOLD, (24, 18))
    draw_text(surface, "Hover over buildings and plots.  Esc returns to the map.", SMALL, MUTED, (24, 52))
    surface.set_clip(old_clip)

def draw_city_tooltip(surface, it, mx, my):
    lines = [(it["name"], FONT, GOLD), (it["desc"], SMALL, WHITE)]
    if it["kind"] == "plot":
        lines.append(("Click to build here (in a town you own)", TINY, MUTED))
    elif it["kind"] == "tavern":
        lines.append(("Click to hire companions", TINY, MUTED))
    elif it["kind"] == "arena":
        lines.append(("Click to fight in the arena", TINY, MUTED))
    w = max(font.size(text)[0] for text, font, _ in lines) + 24
    h = sum(font.get_linesize() + 4 for _, font, _ in lines) + 14
    x = min(mx + 18, VIEW_W - w - 8)
    y = min(my + 18, SCREEN_H - h - 8)
    pygame.draw.rect(surface, (12, 18, 26), (x, y, w, h), border_radius=7)
    pygame.draw.rect(surface, (198, 185, 143), (x, y, w, h), 2, border_radius=7)
    yy = y + 8
    for text, font, color in lines:
        draw_text(surface, text, font, color, (x + 12, yy))
        yy += font.get_linesize() + 4

# ------------------------- Sidebar -------------------------
def draw_button(surface, label, rect, color):
    rect = pygame.Rect(rect)
    if rect.collidepoint(pygame.mouse.get_pos()):
        color = blend(color, WHITE, 0.15)
    pygame.draw.rect(surface, color, rect, border_radius=5)
    pygame.draw.rect(surface, blend(color, WHITE, 0.25), rect, 1, border_radius=5)
    img = SMALL.render(label, True, WHITE)
    if img.get_width() > rect.w - 6:  # long labels drop to the small font so they fit
        img = TINY.render(label, True, WHITE)
    surface.blit(img, (rect.x + (rect.w - img.get_width())//2, rect.y + (rect.h - img.get_height())//2))

def ui_button(label, rect, color, action, enabled=True):
    """Draw a sidebar button and register it as clickable for this frame."""
    rect = pygame.Rect(rect)
    if not enabled:
        color = (52, 57, 65)
    draw_button(screen, label, rect, color)
    if enabled:
        ui_buttons.append((rect, action, label))
    return rect

def hit_test(shape, pos):
    """Clickable shapes are either a Rect or a polygon (list of points)."""
    if isinstance(shape, pygame.Rect):
        return shape.collidepoint(pos)
    return point_in_poly(pos[0], pos[1], shape)

def click_ui(pos):
    for shape, action, _ in list(ui_buttons):
        if hit_test(shape, pos):
            play_sound("click")
            action()
            return True
    return False

def draw_centered(text, font, color, cx, cy):
    img = font.render(str(text), True, color)
    screen.blit(img, (cx - img.get_width() // 2, cy - img.get_height() // 2))

def wrap_text(surface, text, font, color, rect):
    words = str(text).split()
    line = ""
    y = rect.y
    for word in words:
        test = line + (" " if line else "") + word
        if font.size(test)[0] > rect.width:
            if line:
                draw_text(surface, line, font, color, (rect.x, y))
                y += font.get_linesize()
            line = word
        else:
            line = test
    if line and y < rect.bottom:
        draw_text(surface, line, font, color, (rect.x, y))

def draw_sidebar_header(x):
    pygame.draw.rect(screen, PANEL, (VIEW_W, 0, SIDEBAR_W, SCREEN_H))
    pygame.draw.line(screen, (65, 77, 91), (VIEW_W, 0), (VIEW_W, SCREEN_H), 2)
    draw_text(screen, "SIX REALMS", TITLE, GOLD, (x, 14))
    draw_text(screen, difficulty, SMALL, DIFFICULTY_COLORS[difficulty],
              (SCREEN_W - 18 - SMALL.size(difficulty)[0], 76))  # right end of the Gold line
    ui_button("GUIDE", (SCREEN_W - 18 - 64, 14, 64, 24), (64, 78, 96), open_guide)
    if view_mode == "map":
        ui_button("SAVE", (SCREEN_W - 18 - 52, 46, 52, 20), (92, 138, 102) if panel == "system" else (64, 78, 96),
                  lambda: toggle_panel("system"))
    draw_text(screen, f"Turn {turn}", FONT, WHITE, (x, 48))
    draw_text(screen, f"Renown {renown}", FONT, WHITE, (x + 96, 48))
    draw_text(screen, f"Gold: {gold:,}", FONT, (239, 205, 104), (x, 72))
    draw_text(screen, "FACTIONS", TINY, MUTED, (x, 102))
    for i, (_, color, _) in enumerate(FACTIONS):
        fx = x + (i % 3) * 90
        fy = 118 + (i // 3) * 17
        pygame.draw.rect(screen, color, (fx, fy + 2, 10, 10), border_radius=2)
        draw_text(screen, FACTION_SHORT[i], TINY, WHITE if i == player_faction else MUTED, (fx + 15, fy + 1))
    pygame.draw.line(screen, (65, 77, 91), (x, 178), (SCREEN_W - 18, 178), 1)

def draw_sidebar_footer(x):
    w = SIDEBAR_W - 36
    msg_y = SCREEN_H - 158
    draw_text(screen, "MESSAGE", TINY, MUTED, (x, msg_y))
    if gazette_archive:
        ui_button("GAZETTE (G)", (x + w - 96, msg_y - 6, 96, 20), (110, 92, 60), open_gazette)
    wrap_text(screen, message, SMALL, WHITE, pygame.Rect(x, msg_y + 16, w, 88))
    ui_button("END TURN  (Tab)", (x, SCREEN_H - 56, w, 38), (111, 82, 45), end_turn_and_show)

def draw_recruit_panel(x, y, pid):
    """LEVY GARRISON: recruit troops straight into the garrison of a town you own."""
    draw_text(screen, f"Levy troops into the garrison of {PROVINCE_NAMES[pid]}", TINY, MUTED, (x, y))
    y += 18
    for unit, cost in UNIT_COST.items():
        draw_text(screen, unit, SMALL, WHITE, (x, y + 4))
        draw_text(screen, f"{cost}g", SMALL, GOLD, (x + 92, y + 4))
        for amount, bx, bw in ((10, x + 150, 50), (100, x + 206, 58)):
            ui_button(f"+{amount}", (bx, y, bw, 24), (60, 90, 130),
                      lambda u=unit, a=amount, p=pid: recruit(p, u, a),
                      enabled=gold >= soldier_price(unit, amount))
        y += 30

def draw_garrison_panel(x, y, pid):
    w = SIDEBAR_W - 36
    dests = own_neighbours(pid)
    dst = None
    if dests:
        dst = dests[garrison_dest_index % len(dests)]
        draw_text(screen, "SEND TO", TINY, MUTED, (x, y + 6))
        ui_button(f"< {PROVINCE_NAMES[dst]} >", (x + 60, y, w - 60, 24), (64, 78, 96), cycle_garrison_dest)
        y += 32
    else:
        draw_text(screen, "No bordering town of yours to send to.", TINY, MUTED, (x, y))
        y += 20
    if garrison_unit is None:
        draw_unit_list(x, y, pid, dst)
    else:
        unit, levels, lvl = garrison_unit, troops[pid][garrison_unit], garrison_level
        buttons = []
        if dst is not None:
            buttons = [(f"Send 100 Lv{lvl}", lambda: move_troops(pid, dst, unit, 100, lvl), levels[lvl - 1] > 0),
                       (f"Send all Lv{lvl}", lambda: move_troops(pid, dst, unit, levels[lvl - 1], lvl), levels[lvl - 1] > 0)]
        draw_unit_detail(x, y, unit, levels, buttons)

def draw_unit_list(x, y, pid, dst):
    for unit in UNIT_COST:
        count = sum(troops[pid][unit])
        ui_button(unit, (x, y, 82, 24), (52, 66, 84), lambda u=unit: open_unit(u))
        draw_text(screen, f"{count:,}", SMALL, MUTED, (x + 90, y + 4))
        if dst is not None:
            ui_button("Send 100", (x + 146, y, 74, 24), (60, 90, 130),
                      lambda u=unit, s=pid, d=dst: move_troops(s, d, u, 100), enabled=count > 0)
            ui_button("All", (x + 226, y, 38, 24), (60, 90, 130),
                      lambda u=unit, s=pid, d=dst: move_troops(s, d, u, sum(troops[s][u])), enabled=count > 0)
        y += 30
    draw_text(screen, "Click a unit to see its levels.", TINY, MUTED, (x, y + 2))

WHEEL_R_OUT, WHEEL_R_IN = 88, 46

def short_count(n):
    if n < 1000:
        return str(n)
    if n < 10000:
        return f"{n / 1000:.1f}k"
    return f"{n // 1000}k"

def wedge_points(cx, cy, r_in, r_out, a0, a1, steps=8):
    outer = [(cx + r_out * math.cos(a0 + (a1 - a0) * k / steps), cy + r_out * math.sin(a0 + (a1 - a0) * k / steps))
             for k in range(steps + 1)]
    inner = [(cx + r_in * math.cos(a1 - (a1 - a0) * k / steps), cy + r_in * math.sin(a1 - (a1 - a0) * k / steps))
             for k in range(steps + 1)]
    return outer + inner

def draw_level_wheel(cx, cy, levels):
    """Ring of 10 segments (levels 1-10, clockwise from the top). Brighter = more soldiers.
    Click a segment, scroll, or use Left/Right to pick the highlighted level."""
    peak = max(levels) or 1
    mouse = pygame.mouse.get_pos()
    seg = 360 / MAX_LEVEL
    for i in range(MAX_LEVEL):
        a0 = math.radians(-90 + i * seg + 1.5)
        a1 = math.radians(-90 + (i + 1) * seg - 1.5)
        pts = wedge_points(cx, cy, WHEEL_R_IN, WHEEL_R_OUT, a0, a1)
        count = levels[i]
        if count == 0:
            color = (38, 44, 54)
        else:
            color = blend((50, 68, 94), (86, 160, 220), (count / peak) ** 0.5)
        if point_in_poly(mouse[0], mouse[1], pts):
            color = blend(color, WHITE, 0.15)
        pygame.draw.polygon(screen, color, pts)
        selected = i + 1 == garrison_level
        if selected:
            pygame.draw.polygon(screen, GOLD, pts, 2)
        ui_buttons.append((pts, lambda L=i + 1: set_garrison_level(L), f"Lv{i + 1}"))
        mid = (a0 + a1) / 2
        rm = (WHEEL_R_IN + WHEEL_R_OUT) / 2
        lx, ly = cx + rm * math.cos(mid), cy + rm * math.sin(mid)
        draw_centered(f"L{i + 1}", TINY, GOLD if selected else MUTED, lx, ly - 7)
        draw_centered(short_count(count), TINY, WHITE if count else (96, 104, 116), lx, ly + 6)
    pygame.draw.circle(screen, PANEL2, (int(cx), int(cy)), WHEEL_R_IN - 4)
    lvl = garrison_level
    draw_centered(f"Level {lvl}", SMALL, GOLD, cx, cy - 16)
    draw_centered(f"{levels[lvl - 1]:,}", FONT, WHITE, cx, cy + 2)
    draw_centered(f"x{level_mult(lvl):.2f} str", TINY, MUTED, cx, cy + 20)

def draw_unit_detail(x, y, unit, levels, buttons):
    """Level wheel for one unit type, with up to two action buttons: (label, action, enabled)."""
    w = SIDEBAR_W - 36
    ui_button("< UNITS", (x, y, 76, 24), (64, 78, 96), close_unit)
    draw_text(screen, unit, FONT, GOLD, (x + 86, y + 2))
    total = f"{sum(levels):,}"
    draw_text(screen, total, SMALL, MUTED, (x + w - SMALL.size(total)[0], y + 5))
    y += 30
    draw_level_wheel(x + w // 2, y + WHEEL_R_OUT, levels)
    y += 2 * WHEEL_R_OUT + 8
    for i, (label, action, enabled) in enumerate(buttons[:2]):
        ui_button(label, (x + i * 136, y, 128, 26), (60, 90, 130), action, enabled=enabled)

def draw_hero_block(x, y):
    """Always-visible hero summary: level and experience, army size, strategy, moves."""
    w = SIDEBAR_W - 36
    color = FACTION_COLORS[PLAYER]
    draw_text(screen, f"{hero_name.upper()[:16]} ({hero_class.upper()})", TINY, ARCHETYPES[hero_class]["color"], (x, y))
    loc = f"at {PROVINCE_NAMES[hero_pid]}"
    draw_text(screen, loc, TINY, color, (x + w - TINY.size(loc)[0], y))
    y += 14
    draw_text(screen, f"Level {hero_level}", SMALL, GOLD, (x, y))
    need = xp_to_next(hero_level)
    bar = pygame.Rect(x + 72, y + 5, w - 72, 8)
    pygame.draw.rect(screen, (38, 44, 54), bar, border_radius=3)
    fill = bar.copy()
    fill.w = int(bar.w * min(1.0, hero_xp / need))
    if fill.w:
        pygame.draw.rect(screen, color, fill, border_radius=3)
    y += 20
    draw_text(screen, f"Army {army_size()}/{command_limit()}", SMALL, WHITE, (x, y))
    strat = f"Strategy +{round((strategy_mult() - 1) * 100)}%"
    draw_text(screen, strat, SMALL, MUTED, (x + w - SMALL.size(strat)[0], y))
    y += 20
    draw_text(screen, f"Moves {hero_moves}/{max_moves()}", SMALL, WHITE if hero_moves else MUTED, (x, y + 4))
    ui_button("ARMY", (x + w - 138, y, 64, 24), (92, 138, 102) if panel == "army" else (52, 66, 84),
              lambda: toggle_panel("army"))
    hero_label = f"HERO +{hero_points}" if hero_points else "HERO"
    hero_color = (150, 118, 40) if hero_points else ((92, 138, 102) if panel == "hero" else (52, 66, 84))
    ui_button(hero_label, (x + w - 70, y, 70, 24), hero_color, lambda: toggle_panel("hero"))
    y += 32
    pygame.draw.line(screen, (65, 77, 91), (x, y), (SCREEN_W - 18, y), 1)
    return y + 8

def draw_province_actions(x, y):
    w = SIDEBAR_W - 36
    pid = selected_province
    mine = owner[pid] == PLAYER
    hero_here = pid == hero_pid
    draw_text(screen, "SELECTED PROVINCE", TINY, MUTED, (x, y))
    if hero_here:
        tag = "YOU ARE HERE"
        draw_text(screen, tag, TINY, FACTION_COLORS[PLAYER], (x + w - TINY.size(tag)[0], y))
    y += 14
    draw_text(screen, PROVINCE_NAMES[pid], FONT, GOLD, (x, y))
    y += 24
    draw_text(screen, FACTIONS[owner[pid]][0], SMALL, WHITE, (x, y))
    temper = ai_personality.get(owner[pid])
    if temper:
        draw_text(screen, temper, SMALL, TEMPERAMENT_COLORS[temper], (x + w - SMALL.size(temper)[0], y))
    y += 20
    draw_text(screen, f"Garrison: {total_troops(pid):,}", SMALL, MUTED, (x, y))
    y += 20
    if pid in bandit_camps:
        draw_text(screen, f"Bandits: {camp_size(pid)} {bandit_camps[pid]['name']}", SMALL, DEFEAT_RED, (x, y))
        y += 20
    if pid in dungeon_gates:
        gate = dungeon_gates[pid]
        text = f"Gate: {gate_label(pid)}, {gate['turns']} turn{'s' if gate['turns'] != 1 else ''} left"
        draw_text(screen, text, SMALL, DUNGEON_RANKS[gate["rank"]]["color"], (x, y))
        y += 20
    y += 6

    def button(label, color, action, enabled=True):
        nonlocal y
        ui_button(label, (x, y, w, 28), color, action, enabled=enabled)
        y += 33

    fighting = army_size() > 0 and hero_moves > 0
    if hero_here:
        button("RECRUIT VOLUNTEERS", (58, 92, 70), lambda: toggle_panel("volunteers"))
        if pid in bandit_camps:
            button("ATTACK THE BANDITS", (140, 62, 52), lambda: open_battle_choice("bandits"), enabled=fighting)
        if not mine:
            button(f"ASSAULT {PROVINCE_NAMES[pid].upper()}", (140, 62, 52), lambda: open_battle_choice("assault"),
                   enabled=fighting)
    elif pid in NEIGHBOURS[hero_pid]:
        button(f"TRAVEL HERE  ({hero_moves} move{'s' if hero_moves != 1 else ''} left)", (60, 90, 130),
               lambda p=pid: hero_travel(p), enabled=hero_moves > 0)
    else:
        draw_text(screen, "Travel one neighbouring province at a time.", TINY, MUTED, (x, y))
        y += 18
    if mine:
        button("LEVY GARRISON", (58, 92, 70), lambda: toggle_panel("levy"))
        button("MANAGE GARRISON", (58, 92, 70), lambda: toggle_panel("garrison"))
    else:
        for src in own_neighbours(pid)[:2]:
            ok, why = attack_ready(src)
            button(f"ATTACK FROM {PROVINCE_NAMES[src].upper()}", (140, 62, 52), lambda s=src, d=pid: attack(s, d),
                   enabled=ok)
            if not ok:
                y -= 4
                draw_text(screen, why, TINY, MUTED, (x, y))
                y += 16
    if hero_here or mine:
        button("VISIT CITY", (92, 80, 136), lambda p=pid: enter_city(p))
    if hero_here and army_size() == 0:
        draw_text(screen, "You have no army yet: recruit volunteers.", TINY, MUTED, (x, y))
    elif hero_here and hero_moves == 0:
        draw_text(screen, "No moves left: battles must wait for next turn.", TINY, MUTED, (x, y))

def draw_volunteer_panel(x, y):
    room = command_limit() - army_size()
    wrap_text(screen, f"Hire volunteers in {PROVINCE_NAMES[hero_pid]}. Room for {room} more soldiers.",
              TINY, MUTED, pygame.Rect(x, y, SIDEBAR_W - 36, 28))
    y += 30
    for unit, cost in UNIT_COST.items():
        locked = hero_level < UNIT_UNLOCK[unit]
        draw_text(screen, unit, SMALL, MUTED if locked else WHITE, (x, y + 4))
        draw_text(screen, f"{cost}g", SMALL, MUTED if locked else GOLD, (x + 92, y + 4))
        if locked:
            draw_text(screen, f"hero level {UNIT_UNLOCK[unit]}", TINY, MUTED, (x + 150, y + 7))
        else:
            for amount, bx, bw in ((10, x + 150, 50), (50, x + 206, 58)):
                ui_button(f"+{amount}", (bx, y, bw, 24), (60, 90, 130),
                          lambda u=unit, a=amount: recruit_volunteers(u, a),
                          enabled=room > 0 and gold >= cost)
        y += 30
    draw_text(screen, "Volunteers join your army at level 1.", TINY, MUTED, (x, y + 2))

def draw_army_panel(x, y):
    here_own = owner[hero_pid] == PLAYER
    draw_text(screen, f"{army_size():,} of {command_limit():,} soldiers follow you.", TINY, MUTED, (x, y))
    note = ("Leave / Take: move 50 soldiers into or out of this garrison." if here_own
            else "Stand in a town you own to garrison it.")
    wrap_text(screen, note, TINY, MUTED, pygame.Rect(x, y + 14, SIDEBAR_W - 36, 28))
    y += 42
    if garrison_unit is None:
        room = command_limit() - army_size()
        for unit in UNIT_COST:
            count = sum(army[unit])
            ui_button(unit, (x, y, 82, 24), (52, 66, 84), lambda u=unit: open_unit(u))
            draw_text(screen, f"{count:,}", SMALL, MUTED, (x + 90, y + 4))
            if here_own:
                in_garrison = sum(troops[hero_pid][unit])
                ui_button("Leave", (x + 146, y, 56, 24), (60, 90, 130), lambda u=unit: leave_troops(u, 50),
                          enabled=count > 0)
                ui_button("Take", (x + 208, y, 56, 24), (60, 90, 130), lambda u=unit: take_troops(u, 50),
                          enabled=in_garrison > 0 and room > 0)
            y += 30
        draw_text(screen, "Click a unit to see its levels.", TINY, MUTED, (x, y + 2))
        draw_engine_section(x, y + 20)
    else:
        unit, lvl = garrison_unit, garrison_level
        levels = army[unit]
        buttons = []
        if here_own:
            buttons = [(f"Leave all Lv{lvl}", lambda: leave_troops(unit, levels[lvl - 1], lvl), levels[lvl - 1] > 0)]
        draw_unit_detail(x, y, unit, levels, buttons)

def set_hero_tab(tab):
    global hero_tab, retire_armed
    hero_tab = tab
    retire_armed = False

def draw_tree_node(rect, title, sub, state, action):
    colors = {"learned": (70, 104, 82), "maxed": (92, 138, 102), "owned": (92, 138, 102), "available": (150, 118, 40),
              "too costly": (70, 60, 40), "locked": (44, 50, 60)}
    col = colors[state]
    if rect.collidepoint(pygame.mouse.get_pos()):
        col = blend(col, WHITE, 0.12)
    pygame.draw.rect(screen, col, rect, border_radius=5)
    pygame.draw.rect(screen, GOLD if state in ("maxed", "owned") else (90, 100, 115), rect, 1, border_radius=5)
    font = next((f for f in NODE_FONTS if f.size(title)[0] <= rect.w - 7), NODE_FONTS[-1])
    while font.size(title)[0] > rect.w - 7 and len(title) > 4:
        title = title[:-2] + "."
    draw_text(screen, title, font, WHITE if state != "locked" else MUTED, (rect.x + 4, rect.y + 2 + (11 - font.get_height()) // 2))
    draw_text(screen, sub, TINY, (255, 220, 150) if state == "available" else MUTED, (rect.x + 4, rect.y + 14))
    ui_buttons.append((rect, action, "node:" + title))

def draw_hero_panel(x, y):
    w = SIDEBAR_W - 36
    gear_tab = "SPELLBOOK" if hero_class == "Mage" else "ARMOURY"
    for i, (tab, label) in enumerate((("general", "GENERAL"), ("abilities", "ABILITIES"), ("gear", gear_tab))):
        ui_button(label, (x + i * 89, y, 85, 22), (92, 138, 102) if hero_tab == tab else (52, 66, 84),
                  lambda t=tab: set_hero_tab(t))
    y += 30
    if hero_tab == "abilities":
        draw_ability_tree(x, y)
    elif hero_tab == "gear":
        draw_gear_tree(x, y)
    else:
        draw_hero_general(x, y)

def draw_hero_general(x, y):
    w = SIDEBAR_W - 36
    need = xp_to_next(hero_level)
    draw_text(screen, f"{hero_class}, level {hero_level}/{MAX_HERO_LEVEL}", FONT if hero_level < 10 else SMALL, GOLD, (x, y))
    xp = f"{hero_xp:,}/{need:,} xp"
    draw_text(screen, xp, TINY, MUTED, (x + w - TINY.size(xp)[0], y + 5))
    y += 26
    pts = f"Skill points to spend: {hero_points}"
    draw_text(screen, pts, SMALL, GOLD if hero_points else MUTED, (x, y))
    y += 22
    for name, value, desc, key in (
            ("Leadership", hero_leadership, f"+{COMMAND_PER_LEADERSHIP} command each (max {SKILL_CAP})", "leadership"),
            ("Strategy", hero_strategy, f"+{round(STRATEGY_BONUS * 100)}% army strength each (max {SKILL_CAP})", "strategy")):
        draw_text(screen, name, SMALL, WHITE, (x, y))
        draw_text(screen, str(value), FONT, GOLD, (x + 100, y - 2))
        draw_text(screen, desc, TINY, MUTED, (x, y + 18))
        ui_button("+", (x + w - 40, y, 40, 28), (150, 118, 40), lambda k=key: spend_point(k),
                  enabled=hero_points > 0 and value < SKILL_CAP)
        y += 40
    units, bonus = ARCHETYPES[hero_class]["army"]
    max_hp, atk, dfn = dg_hero_stats()
    rows = [("Command", f"{command_limit():,} soldiers"),
            ("Army bonus", f"+{round((strategy_mult() * class_army_mult() - 1) * 100)}% strength"),
            ("", f"{hero_class}: {' & '.join(u.lower() for u in units)} +{round(bonus * 100)}%"),
            ("In dungeons", f"HP {max_hp}  Atk {atk}  Def {dfn}")]
    for label, value in rows:
        if label:
            draw_text(screen, label, SMALL, MUTED, (x, y))
            draw_text(screen, value, SMALL, WHITE, (x + 100, y))
            y += 18
        else:
            draw_text(screen, value, TINY, MUTED, (x, y - 2))
            y += 14
    y += 4
    draw_text(screen, "TROOPS THAT WILL FOLLOW YOU", TINY, MUTED, (x, y))
    y += 14
    for i, unit in enumerate(UNIT_COST):
        ok = hero_level >= UNIT_UNLOCK[unit]
        draw_text(screen, f"{unit} (Lv{UNIT_UNLOCK[unit]})", TINY, (120, 210, 140) if ok else MUTED,
                  (x + (i % 2) * 132, y + (i // 2) * 14))
    draw_retire_section(x, y + 3 * 14 + 10)

def tree_layout(x, y, w, tiers):
    nw, nh, pitch = (w - 12) // 3, 27, 31
    def rect(branch, tier):
        col = 1 if branch is None else branch
        return pygame.Rect(x + col * (nw + 6), y + 14 + (tier - 1) * pitch, nw, nh)
    return rect, 14 + tiers * pitch

def draw_ability_tree(x, y):
    w = SIDEBAR_W - 36
    nodes = [a for a, ab in ABILITIES.items() if ab["class"] == hero_class and ab["tier"] > 0]
    rect, height = tree_layout(x, y, w, 8)
    for b, name in enumerate(BRANCH_NAMES[hero_class]):
        r = rect(b, 1)
        draw_text(screen, name.upper(), TINY, GOLD, (r.centerx - TINY.size(name.upper())[0] // 2, y))
    for aid in nodes:  # connecting lines
        ab = ABILITIES[aid]
        if ab["parent"]:
            pa = ABILITIES[ab["parent"]]
            pygame.draw.line(screen, (90, 100, 115), rect(pa["branch"], pa["tier"]).midbottom,
                             rect(ab["branch"], ab["tier"]).midtop, 2)
    hovered = None
    for aid in nodes:
        ab = ABILITIES[aid]
        r = rect(ab["branch"], ab["tier"])
        state = ability_state(aid)
        rank = hero_abilities.get(aid, 0)
        tag = f"[{ab['key']}]" if ab["key"] else ""
        ranks = f"{rank}/{ab['ranks']}" if ab["ranks"] > 1 else ("ok" if rank else "")
        sub = f"{ranks} {tag}".strip() if rank else f"Lv{ab['level']} {tag}".strip()
        draw_tree_node(r, ab["name"], sub, state, lambda a=aid: learn_ability(a))
        if r.collidepoint(pygame.mouse.get_pos()):
            hovered = aid
    y += height + 4
    draw_text(screen, f"Skill points: {hero_points}", SMALL, GOLD if hero_points else MUTED, (x, y))
    lvl = f"Level {hero_level}/{MAX_HERO_LEVEL}"
    draw_text(screen, lvl, TINY, MUTED, (x + w - TINY.size(lvl)[0], y + 4))
    y += 20
    kit = ARCHETYPES[hero_class]["kit"]
    show = hovered or (kit[0] if kit else ARCHETYPES[hero_class]["start"])
    ab = ABILITIES[show]
    rank = hero_abilities.get(show, 0)
    title = ab["name"] + (f" [{ab['key']}]" if ab["key"] else "  (passive)") + (
        "  (always known)" if ab["kit"] else (f"  rank {rank}/{ab['ranks']}" if ab["ranks"] > 1 else ""))
    draw_text(screen, title, SMALL if SMALL.size(title)[0] <= w else TINY, WHITE, (x, y))
    cost = f"{ab['mp']} mana. " if ab["mp"] else ""
    cd = f"Cooldown {ab['cd']}. " if ab["cd"] else ""
    need = "" if ab["kit"] else f" Opens at level {ab['level']}" + (", after any tier-7 talent." if ab["tier"] == 8 else
                                                                    (f", after {ABILITIES[ab['parent']]['name']}." if ab["parent"] else "."))
    wrap_text(screen, cost + cd + ab["desc"] + need, TINY, MUTED, pygame.Rect(x, y + 18, w, 44))
    if kit:
        draw_text(screen, "Always known: " + ", ".join(f"{ABILITIES[k]['name']} [{ABILITIES[k]['key']}]" for k in kit),
                  TINY, MUTED, (x, y + 64))

def draw_gear_tree(x, y):
    w = SIDEBAR_W - 36
    items = [g for g, gd in GEAR.items() if gd["class"] == hero_class]
    rows = max(GEAR[g]["tier"] for g in items)
    place, height = tree_layout(x, y, w, rows)
    for b, name in enumerate(GEAR_BRANCHES[hero_class]):
        r = place(b, 1)
        draw_text(screen, name.upper(), TINY, GOLD, (r.centerx - TINY.size(name.upper())[0] // 2, y))
    hovered = None
    for gid in items:
        gd = GEAR[gid]
        rect = place(gd["branch"], gd["tier"])
        if gd["parent"]:
            p = GEAR[gd["parent"]]
            pygame.draw.line(screen, (90, 100, 115), place(p["branch"], p["tier"]).midbottom, rect.midtop, 2)
        state = gear_state(gid)
        sub = "owned" if state == "owned" else f"{gear_cost(gid)}g"
        draw_tree_node(rect, gd["name"], sub, state, lambda g=gid: buy_gear(g))
        if rect.collidepoint(pygame.mouse.get_pos()):
            hovered = gid
    y += height + 4
    if hero_class == "Mage":
        intro = "Mages wear no armour. Buy tomes to learn new spells, each on its own key."
    else:
        intro = ("Knights' armour is costly but the most protective; shields block blows."
                 if hero_class == "Knight" else "Archers' armour is cheap but light; boots and cloaks add dodge.")
    wrap_text(screen, intro, TINY, MUTED, pygame.Rect(x, y, w, 30))
    y += 32
    if hovered:
        eff = GEAR[hovered]["effect"]
        if "spell" in eff:
            ab = ABILITIES[eff["spell"]]
            text = f"{ab['name']} [{ab['key']}]: {ab['mp']} mana. {ab['desc']}"
        else:
            text = ", ".join(f"{GEAR_STAT_NAMES.get(k, k)} +{round(v * 100)}%" if isinstance(v, float)
                             else f"{GEAR_STAT_NAMES.get(k, k)} +{v}" for k, v in eff.items())
            text = f"{GEAR[hovered]['name']}: {text} (the best piece in each line counts)"
        wrap_text(screen, text, TINY, WHITE, pygame.Rect(x, y, w, 44))
    else:
        if hero_class != "Mage":
            wrap_text(screen, f"Defence +{gear_bonus('defence')}   Block {round(gear_bonus('block') * 100)}%   "
                              f"Dodge {round(gear_bonus('dodge') * 100)}%   Attack +{gear_bonus('atk')}"
                              + (f"   Range +{gear_bonus('range')}" if gear_bonus('range') else ""),
                      TINY, WHITE, pygame.Rect(x, y, w, 30))
        else:
            known = [ABILITIES[GEAR[g]['effect']['spell']]['name'] for g in hero_gear if 'spell' in GEAR[g]['effect']]
            wrap_text(screen, f"Staff: +{gear_bonus('sp')} spell power.  Tomes read: " +
                      (", ".join(known) if known else "none yet"), TINY, WHITE, pygame.Rect(x, y, w, 30))

PAGE_TITLES = {"volunteers": "RECRUIT VOLUNTEERS", "levy": "LEVY GARRISON", "garrison": "MANAGE GARRISON",
               "army": "YOUR ARMY", "hero": "YOUR HERO", "battle": "TO BATTLE", "system": "SAVE / LOAD"}

def draw_map_sidebar():
    x = VIEW_W + 18
    draw_sidebar_header(x)
    y = 186 if panel == "hero" else draw_hero_block(x, 186)
    if panel in PAGE_TITLES:
        ui_button("< BACK", (x, y, 70, 24), (64, 78, 96), lambda: toggle_panel(panel))
        draw_text(screen, PAGE_TITLES[panel], SMALL, GOLD, (x + 80, y + 4))
        y += 34
        if panel == "volunteers":
            draw_volunteer_panel(x, y)
        elif panel == "levy":
            draw_recruit_panel(x, y, selected_province)
        elif panel == "garrison":
            draw_garrison_panel(x, y, selected_province)
        elif panel == "army":
            draw_army_panel(x, y)
        elif panel == "hero":
            draw_hero_panel(x, y)
        elif panel == "battle":
            draw_battle_choice(x, y)
        elif panel == "system":
            draw_system_panel(x, y)
    else:
        draw_province_actions(x, y)
    draw_sidebar_footer(x)

def draw_city_sidebar():
    x = VIEW_W + 18
    w = SIDEBAR_W - 36
    draw_sidebar_header(x)
    if city_page == "build" and city_plot is not None:
        draw_build_menu(x, 188)
        draw_sidebar_footer(x)
        return
    if city_page == "tavern":
        draw_tavern_page(x, 188)
        draw_sidebar_footer(x)
        return
    city = cities[city_pid]
    by_kind = {}
    for it in city["items"]:
        by_kind.setdefault(it["kind"], []).append(it)
    draw_text(screen, "CITY", TINY, MUTED, (x, 188))
    draw_text(screen, PROVINCE_NAMES[city_pid], FONT, GOLD, (x, 204))
    draw_text(screen, FACTIONS[owner[city_pid]][0], SMALL, WHITE, (x, 228))
    y = 258
    rows = [
        ("Castle", by_kind["castle"][0]["name"]),
        ("Tavern", by_kind["tavern"][0]["name"] if "tavern" in by_kind else "none"),
        ("Dungeon", gate_label(city_pid) + " gate" if city_pid in dungeon_gates else "sealed"),
        ("Houses", str(len(by_kind.get("house", [])))),
        ("Empty plots", str(len(by_kind.get("plot", [])))),
    ]
    for label, value in rows:
        draw_text(screen, label, SMALL, MUTED, (x, y))
        draw_text(screen, value, SMALL, WHITE, (x + 100, y))
        y += 22
    y += 10
    ok, why = can_delve()
    label = f"DELVE THE DUNGEON ({dungeon_gates[city_pid]['rank']}-RANK)" if city_pid in dungeon_gates else "DELVE THE DUNGEON"
    ui_button(label, (x, y, w, 34), (120, 60, 60), start_dungeon, enabled=ok)
    y += 40
    if city_pid in dungeon_gates:
        gate = dungeon_gates[city_pid]
        r, t = DUNGEON_RANKS[gate["rank"]], DUNGEON_TRAITS[gate["trait"]]
        info = (f"{r['floors']} floors of {t['desc']}. Suggested hero level {r['level']}. "
                f"Favours: {t['favours']}.")
    else:
        info = ""
    wrap_text(screen, why if not ok else info, TINY, MUTED, pygame.Rect(x, y, w, 40))
    y += 44
    a_ok, a_why = can_arena()
    ui_button("ENTER THE ARENA", (x, y, w, 34), (150, 112, 40), start_arena, enabled=a_ok)
    y += 40
    wrap_text(screen, a_why if not a_ok else "Waves of gladiators until you fall. No soldier dies; "
              "every wave won adds experience for your army.", TINY, MUTED, pygame.Rect(x, y, w, 40))
    y += 44
    ui_button(f"VISIT THE TAVERN  ({len(companions)}/{COMPANION_MAX} companions)", (x, y, w, 30), (110, 80, 50),
              open_tavern)
    y += 38
    ui_button("RETURN TO MAP  (Esc)", (x, y, w, 34), (64, 78, 96), leave_city)
    draw_sidebar_footer(x)

# ------------------------- Game actions -------------------------
def select_province(pid):
    global selected_province, panel, garrison_dest_index, garrison_unit
    if pid != selected_province:
        panel = None
        garrison_dest_index = 0
        garrison_unit = None
    selected_province = pid

def toggle_panel(key):
    global panel, garrison_unit, delete_armed
    panel = None if panel == key or key is None else key
    delete_armed = None
    garrison_unit = None

def open_unit(unit):
    global garrison_unit, garrison_level
    garrison_unit = unit
    garrison_level = 1

def close_unit():
    global garrison_unit
    garrison_unit = None

def set_garrison_level(level):
    global garrison_level
    garrison_level = level

def cycle_garrison_level(step):
    global garrison_level
    garrison_level = (garrison_level - 1 + step) % MAX_LEVEL + 1

def unit_detail_open():
    if view_mode != "map" or garrison_unit is None:
        return False
    if panel == "army":
        return True
    return panel == "garrison" and owner[selected_province] == player_faction

def cycle_garrison_dest():
    global garrison_dest_index
    garrison_dest_index += 1

def recruit(pid, unit, amount):
    global gold, renown, message
    if owner[pid] != player_faction:
        message = "You can only recruit in your own provinces."
        return
    cost = soldier_price(unit, amount)
    if gold < cost:
        message = f"Not enough gold. {amount} {unit.lower()} costs {cost:,} gold."
        return
    gold -= cost
    play_sound("coin")
    troops[pid][unit][1 if built(pid, "barracks") else 0] += amount  # level 1 (level 2 with a barracks)
    renown += max(1, amount // 100)
    message = f"Recruited {amount:,} {unit.lower()} in {PROVINCE_NAMES[pid]} for {cost:,} gold."

def move_troops(src, dst, unit, amount, level=None):
    """Move troops to a bordering province. With level=None they are taken evenly
    from every level; otherwise only from that level."""
    global message
    if owner[src] != player_faction or owner[dst] != player_faction or dst not in NEIGHBOURS[src]:
        message = "Troops can only move between your own bordering provinces."
        return
    stack = troops[src][unit]
    if level is None:
        what = unit.lower()
        if sum(stack) == 0 or amount <= 0:
            message = f"There are no {what} in {PROVINCE_NAMES[src]} to send."
            return
        moved = split_off(stack, amount)
    else:
        what = f"level {level} {unit.lower()}"
        n = max(0, min(amount, stack[level - 1]))
        if n == 0:
            message = f"There are no {what} in {PROVINCE_NAMES[src]} to send."
            return
        moved = empty_levels()
        moved[level - 1] = n
        stack[level - 1] -= n
    add_levels(troops[dst][unit], moved)
    n = sum(moved)
    message = f"Sent {n:,} {what} from {PROVINCE_NAMES[src]} to {PROVINCE_NAMES[dst]}."
    start_march(src, dst, FACTION_COLORS[owner[src]], column_size(n),
                on_done=lambda: add_anim("popup", POPUP_TIME, pid=dst, text=f"+{n:,}"))

attacked_from = {}  # province -> the turn it last launched an attack (one attack per town per turn)

def attack_ready(src):
    """(ok, reason): can the garrison of src attack this turn?"""
    if int(total_troops(src) * PLAYER_SEND) < 1:
        return False, f"{PROVINCE_NAMES[src]} has no garrison to attack with."
    if attacked_from.get(src) == turn:
        return False, f"{PROVINCE_NAMES[src]} has already attacked this turn."
    return True, ""

def attack(src, dst):
    """The player attacks dst from src with half of src's army."""
    global message
    if busy():
        message = busy_message()
        return
    if owner[src] != player_faction or owner[dst] == player_faction or dst not in NEIGHBOURS[src]:
        message = "You can only attack an enemy province that borders one of yours."
        return
    ok, why = attack_ready(src)
    if not ok:
        message = why
        return
    attacked_from[src] = turn
    message = f"Your army marches from {PROVINCE_NAMES[src]} on {PROVINCE_NAMES[dst]}..."
    launch_attack(src, dst, PLAYER_SEND)

def launch_attack(src, dst, send_frac, after=None):
    """Animated attack used by the player and the computer factions:
    march -> sword clash -> resolve -> result banner. `after` runs once it is resolved."""
    attacker_f = owner[src]
    color = FACTION_COLORS[attacker_f]
    n = column_size(int(total_troops(src) * send_frac))

    def begin_clash():
        add_anim("clash", CLASH_TIME, blocking=True,
                 on_done=lambda: finish_attack(src, dst, attacker_f, send_frac, after),
                 src=src, dst=dst, color=color, n=n, stop=MARCH_STOP)

    start_march(src, dst, color, n, stop=MARCH_STOP, blocking=True, on_done=begin_clash)

def finish_attack(src, dst, attacker_f, send_frac, after=None, decided=False):
    global defence_prompt, message
    # Re-check: the map may have changed since the march began.
    if owner[src] != attacker_f or owner[dst] == attacker_f or dst not in NEIGHBOURS[src]:
        if after:
            after()
        return
    if not decided and hero_defends(dst):
        # Your hero is in the town: the rival's turn waits while you choose how to defend it.
        defence_prompt = {"src": src, "dst": dst, "attacker_f": attacker_f, "send_frac": send_frac, "after": after}
        message = f"The {FACTIONS[attacker_f][0]} attacks {PROVINCE_NAMES[dst]}, where you stand! Choose how to defend."
        return
    result = resolve_attack(src, dst, send_frac, hero_joins=(dst == hero_pid and owner[dst] == PLAYER))
    won, defender_f = result["won"], result["defender_f"]
    if attacker_f == player_faction:
        text, color, style = ("VICTORY!", GOLD, "celebrate") if won else ("DEFEAT", DEFEAT_RED, "smoke")
    elif defender_f == player_faction:
        text, color, style = ("DEFEAT", DEFEAT_RED, "smoke") if won else ("DEFENDED!", GOLD, "celebrate")
    elif won:
        text, color, style = "CAPTURED", FACTION_COLORS[attacker_f], "plain"
    else:
        text, color, style = "HELD", FACTION_COLORS[defender_f], "plain"
    add_anim("result", RESULT_TIME, pid=dst, won=won, text=text, color=color, style=style,
             confetti=make_confetti() if style == "celebrate" else [])
    if after:
        after()

def fight(att, dfn, att_mult, def_mult, att_loss=1.0, def_loss=1.0):
    """One battle between two armies ({unit: [count per level]}, changed in place).
    att_mult / def_mult multiply each side's strength (terrain, Strategy...); each side's make-up
    against the other's (MATCHUP) and its variety (combined arms) multiply it too.
    att_loss / def_loss scale each side's casualties (a Healer saves some of yours).
    Returns the outcome: won (attacker), deaths, promotions and each side's strength."""
    raw_attack = army_power(att) * att_mult * composition_mult(att, dfn)
    raw_defence = army_power(dfn) * def_mult * composition_mult(dfn, att)
    attack_power = raw_attack * random.uniform(0.85, 1.15)
    defence_power = raw_defence * random.uniform(0.85, 1.15)
    won = attack_power > defence_power
    if won:
        survival = max(0.25, min(0.9, 1 - 0.5 * defence_power / max(attack_power, 1)))
        attacker_loss, defender_loss = 1 - survival, 0.75
    else:
        # A beaten attack costs the defenders up to 10%, scaled by how strong it was: an empty or
        # token attack kills (almost) nobody.
        attacker_loss = 0.7
        defender_loss = min(0.1, 0.2 * raw_attack / max(raw_defence, 1))
    attacker_loss, defender_loss = attacker_loss * att_loss, defender_loss * def_loss
    att_dead = sum(apply_losses(att[u], attacker_loss) for u in UNIT_COST)
    def_dead = sum(apply_losses(dfn[u], defender_loss) for u in UNIT_COST)
    turn_stats["battles"] += 1
    turn_stats["dead"] += att_dead + def_dead
    # Battle experience: winning teaches more than losing, and a tougher
    # opponent (relative strength) teaches more than an easy one.
    attacker_xp = (XP_WIN if won else XP_LOSS) * max(0.4, min(2.0, raw_defence / max(raw_attack, 1)))
    defender_xp = (XP_LOSS if won else XP_WIN) * max(0.4, min(2.0, raw_attack / max(raw_defence, 1)))
    att_promoted = sum(gain_experience(att[u], attacker_xp) for u in UNIT_COST)
    def_promoted = sum(gain_experience(dfn[u], defender_xp) for u in UNIT_COST)
    return {"won": won, "att_dead": att_dead, "def_dead": def_dead,
            "att_promoted": att_promoted, "def_promoted": def_promoted,
            "raw_attack": raw_attack, "raw_defence": raw_defence}

def defence_multiplier(dst, attackers):
    """Terrain bonus for the defender (forest +15%, mountains +35%). The attackers'
    engineers cancel it: one engineer per ENGINEER_RATIO soldiers cancels it fully."""
    seed_x, seed_y = SEEDS[dst]
    bonus = DEFENCE_BONUS.get(terrain_grid[seed_y][seed_x], 1.0) - 1
    total = sum(sum(levels) for levels in attackers.values())
    siege = min(1.0, sum(attackers["Engineers"]) * ENGINEER_RATIO / max(total, 1))
    walls = 1.25 if built(dst, "walls") else 1.0  # stone walls hold whoever owns the town
    return (1 + bonus * (1 - siege)) * walls

def resolve_attack(src, dst, send_frac=0.5, hero_joins=False):
    """`send_frac` of src's army (taken evenly from every level) attacks dst.
    Strength includes each soldier's level; veterans die less often; survivors on
    both sides gain experience and some are promoted. Winner takes the province.
    If your hero stands in the town (hero_joins), your army fights beside the garrison.
    Returns a dict describing the outcome."""
    global message
    attacker_f, defender_f = owner[src], owner[dst]
    sent = {u: split_off(troops[src][u], int(sum(troops[src][u]) * send_frac)) for u in UNIT_COST}
    defenders = troops[dst]
    def_mult = defence_multiplier(dst, sent)
    att_f_hero, att_hero = rival_hero_at(src)
    def_f_hero, def_hero = rival_hero_at(dst)
    def_mult *= rival_hero_mult(def_hero)
    shares = None
    if hero_joins and army_size():
        shares = {u: sum(army[u]) / max(1, sum(army[u]) + sum(defenders[u])) for u in UNIT_COST}
        power_share = army_power(army) / max(1, army_power(army) + army_power(defenders))
        def_mult *= 1 + (auto_army_mult() - 1) * power_share
        for u in UNIT_COST:
            add_levels(defenders[u], army[u])
            army[u] = empty_levels()
    r = fight(sent, defenders, rival_hero_mult(att_hero), def_mult, def_loss=own_loss_mult() if hero_joins else 1.0)
    if att_hero:
        if r["won"]:
            rival_hero_won(att_f_hero, PROVINCE_NAMES[dst])
            att_hero["pid"] = dst  # the hero leads the army into the conquered town
        elif random.random() < 0.35:
            rival_hero_beaten(att_f_hero, f"is wounded in the failed attack on {PROVINCE_NAMES[dst]}")
    if def_hero:
        if not r["won"]:
            rival_hero_won(def_f_hero, PROVINCE_NAMES[dst])
        elif random.random() < 0.5:
            rival_hero_beaten(def_f_hero, f"falls defending {PROVINCE_NAMES[dst]}")
    if shares:  # your soldiers step back out of the garrison
        for u in UNIT_COST:
            army[u] = split_off(defenders[u], round(sum(defenders[u]) * shares[u]))
    out = apply_attack_outcome(src, dst, attacker_f, defender_f, sent, r)
    if hero_joins:
        note_deed("battles_lost" if r["won"] else "battles_won")
        xp = int(r["raw_attack"] * (0.4 if r["won"] else 1.0)) + 10
        message += f" You fought beside them: +{xp} xp."
        if gain_hero_xp(xp):
            message += f" Now level {hero_level}!"
    return out

def apply_attack_outcome(src, dst, attacker_f, defender_f, sent, r):
    """Move the province, troops and headlines after a battle between src's `sent` army and dst."""
    global renown, owner_version, message
    attacker, defender = FACTIONS[attacker_f][0], FACTIONS[defender_f][0]
    dst_name = PROVINCE_NAMES[dst]
    defenders = troops[dst]
    won, att_dead, def_dead = r["won"], r["att_dead"], r["def_dead"]
    att_promoted, def_promoted = r["att_promoted"], r["def_promoted"]
    if won:
        turn_stats["captures"] += 1
    if won:
        # Surviving defenders fall back to a neighbouring province their faction still holds.
        retreat = sorted(p for p in NEIGHBOURS[dst] if owner[p] == defender_f)
        if retreat:
            for u in UNIT_COST:
                add_levels(troops[retreat[0]][u], defenders[u])
        troops[dst] = sent  # the attackers garrison the conquered province
        owner[dst] = attacker_f
        owner_version += 1
        pending_news.append(f"The {attacker} seizes {dst_name} from the {defender}!")
        if not any(owner[p] == defender_f for p in range(30)):
            pending_news.append(f"The {defender} has fallen! Its last province, {dst_name}, is lost.")
        if defender_f == player_faction:
            player_turn_report["lost"].append(dst_name)
    else:
        for u in UNIT_COST:
            add_levels(troops[src][u], sent[u])  # survivors return home
        pending_news.append(f"The {defender} repels an attack on {dst_name}.")
        if defender_f == player_faction:
            player_turn_report["held"] += 1

    # Messages for battles the player took part in
    if attacker_f == player_faction:
        renown += 5 if won else 1
        casualties = f" Casualties: {att_dead:,} friendly, {def_dead:,} enemy."
        promo = f" {att_promoted:,} soldiers gained a level." if att_promoted else ""
        message = (f"Victory! {dst_name} is ours." if won else f"Assault on {dst_name} repelled.") + casualties + promo
        if att_promoted:
            pending_news.append(f"Battle-hardened {attacker} soldiers earn {att_promoted:,} promotions at {dst_name}.")
    elif defender_f == player_faction:
        casualties = f" Casualties: {def_dead:,} friendly, {att_dead:,} enemy."
        promo = f" {def_promoted:,} defenders gained a level." if def_promoted else ""
        message = (f"{dst_name} has fallen to the {attacker}!" if won
                   else f"{dst_name} held against the {attacker}!") + casualties + promo
        if def_promoted:
            pending_news.append(f"{defender} defenders earn {def_promoted:,} promotions at {dst_name}.")
    return {"won": won, "attacker_f": attacker_f, "defender_f": defender_f,
            "att_dead": att_dead, "def_dead": def_dead,
            "att_promoted": att_promoted, "def_promoted": def_promoted}

# ------------------------- Hero classes: archetypes, abilities, gear -------------------------
ARCHETYPES = {
    "Knight": {
        "color": (196, 200, 214),
        "tagline": "Heavily armoured, but must fight up close.",
        "hp": (40, 8), "atk": (6, 1.5), "def": (3, 1.0), "mp": (0, 0), "range": 1, "melee": 1.0,
        "armour": "Heavy armour and shields (costly, strongest)",
        "unlocks": {"Infantry": 1, "Archers": 1, "Knights": 7, "Cavalry": 13, "Engineers": 13, "Mages": 37},
        "army": (("Infantry", "Knights"), 0.15),
        "kit": [], "start": "bash", "favours": "Brutes",
    },
    "Mage": {
        "color": (160, 110, 230),
        "tagline": "Splash damage and healing spells; weak against large foes.",
        "hp": (26, 4), "atk": (3, 1.0), "def": (1, 0.5), "mp": (12, 2), "range": 4, "melee": 0.5,
        "armour": "No armour: buys spell tomes instead",
        "unlocks": {"Infantry": 1, "Engineers": 1, "Archers": 7, "Mages": 13, "Cavalry": 19, "Knights": 31},
        "army": (("Mages", "Engineers"), 0.25),
        "kit": ["spark", "heal"], "start": "fireball", "favours": "Swarm",
    },
    "Archer": {
        "color": (110, 190, 100),
        "tagline": "Strikes from range, but has little health.",
        "hp": (24, 4), "atk": (6, 1.5), "def": (0, 0.34), "mp": (0, 0), "range": 4, "melee": 0.6,
        "armour": "Light armour, boots and cloaks (cheapest, weakest)",
        "unlocks": {"Infantry": 1, "Archers": 1, "Cavalry": 1, "Engineers": 13, "Knights": 25, "Mages": 37},
        "army": (("Archers", "Cavalry"), 0.15),
        "kit": ["shot"], "start": "power", "favours": "Halls",
    },
}
CLASS_ORDER = ["Knight", "Mage", "Archer"]

# Talent trees. Each class has three branches of seven tiers plus a capstone. A tier opens at a hero
# level (TIER_LEVEL) once the talent above it in the same branch is learned. Many passive talents
# have several ranks: each rank costs a skill point and adds its `stats` again.
# target: adjacent (next to you), ranged (in range and in sight), self.  key: keyboard key.
TIER_LEVEL = {1: 1, 2: 5, 3: 12, 4: 20, 5: 30, 6: 45, 7: 60, 8: 80}
BRANCH_NAMES = {
    "Knight": ["Bulwark", "Blade", "Warlord"],
    "Archer": ["Marksman", "Ranger", "Captain"],
    "Mage": ["Elements", "Wards", "Battle-Sage"],
}

def _ab(cls, name, key, desc, tier=0, branch=None, parent=None, level=None, active=True, cd=0, mp=0,
        target="self", fx="melee", kit=False, gear=False, ranks=1, stats=None):
    return {"class": cls, "name": name, "key": key, "desc": desc, "tier": tier, "branch": branch, "parent": parent,
            "level": level or TIER_LEVEL.get(tier, 1), "active": active, "cd": cd, "mp": mp, "target": target,
            "fx": fx, "kit": kit, "gear": gear, "ranks": ranks, "stats": stats or {}}

def _passive(cls, name, desc, tier, branch, parent=None, ranks=1, **stats):
    return _ab(cls, name, None, desc, tier=tier, branch=branch, parent=parent, active=False, ranks=ranks, stats=stats)

ABILITIES = {
    # ---- Knight: Bulwark (defence)
    "iron":      _passive("Knight", "Iron Skin", "+2 defence per rank.", 1, 0, ranks=3, defence=2),
    "shieldwall": _passive("Knight", "Shield Wall", "+5% chance to block a blow per rank.", 2, 0, "iron", 3, block=0.05),
    "wind":      _passive("Knight", "Second Wind", "Once per fight or floor, heal half your health when you drop below 25%.",
                          3, 0, "shieldwall"),
    "fortitude": _passive("Knight", "Fortitude", "+8% health per rank.", 4, 0, "wind", 3, hp_pct=0.08),
    "thorns":    _passive("Knight", "Thorns", "Foes that strike you take 20% of the blow back per rank.", 5, 0,
                          "fortitude", 2, thorns=0.2),
    "bastion":   _ab("Knight", "Bastion", "Y", "Brace behind your shield: take 50% less damage for 3 turns.",
                     tier=6, branch=0, parent="thorns", cd=8),
    "unbreak":   _passive("Knight", "Unbreakable", "Second Wind can save you twice, and heals 75%.", 7, 0, "bastion"),
    # ---- Knight: Blade (offence)
    "bash":      _ab("Knight", "Shield Bash", "Q", "Strike an adjacent enemy for 150% damage and stun it for a turn.",
                     tier=1, branch=1, cd=4, target="adjacent"),
    "wtrain":    _passive("Knight", "Weapon Drill", "+2 attack per rank.", 2, 1, "bash", 3, atk=2),
    "cleave":    _ab("Knight", "Cleave", "R", "Swing at every enemy around you for 100% damage.",
                     tier=3, branch=1, parent="wtrain", cd=5),
    "precision": _passive("Knight", "Precision", "+5% critical chance per rank.", 4, 1, "cleave", 3, crit=0.05),
    "charge":    _ab("Knight", "Charge", "T", "Rush at an enemy up to 4 tiles away and strike it for 200%.",
                     tier=5, branch=1, parent="precision", cd=6, target="ranged"),
    "bloodlust": _passive("Knight", "Bloodthirst", "Heal 10% of the damage your blows deal per rank.", 6, 1,
                          "charge", 2, lifesteal=0.1),
    "whirl":     _ab("Knight", "Whirlwind", "U", "Spin and strike every enemy within 2 tiles for 150%.",
                     tier=7, branch=1, parent="bloodlust", cd=7),
    # ---- Knight: Warlord (army)
    "k_drill":   _passive("Knight", "Drillmaster", "+3% army strength per rank.", 1, 2, ranks=5, army=0.03),
    "k_lead":    _passive("Knight", "Born Leader", "+25 command per rank.", 2, 2, "k_drill", 3, command=25),
    "warcry":    _ab("Knight", "Battle Cry", "I", "You and every allied figure strike 30% harder for 3 turns.",
                     tier=3, branch=2, parent="k_lead", cd=8),
    "k_harden":  _passive("Knight", "Hardened Ranks", "Your figures take 8% less damage per rank (+2% army strength).",
                          4, 2, "warcry", 2, troop_dr=0.08, army=0.02),
    "k_inspire": _passive("Knight", "Inspiring", "Your figures hold until 15% strength; +5% army strength.", 5, 2,
                          "k_harden", rout=1, army=0.05),
    "k_command": _passive("Knight", "Commander", "+1 move every turn.", 6, 2, "k_inspire", moves=1),
    "k_legend":  _passive("Knight", "Living Legend", "+10% army strength and +100 command.", 7, 2, "k_command",
                          army=0.1, command=100),
    "k_cap":     _passive("Knight", "Avatar of War", "Capstone: +20% health, +4 attack, +4 defence.", 8, None,
                          hp_pct=0.2, atk=4, defence=4),
    # ---- Archer: Marksman
    "shot":      _ab("Archer", "Shoot", "F", "Loose an arrow at an enemy in range.", target="ranged", fx="arrow", kit=True),
    "power":     _ab("Archer", "Power Shot", "Q", "A heavy arrow for 200% damage.", tier=1, branch=0, cd=4,
                     target="ranged", fx="arrow"),
    "eagle":     _passive("Archer", "Eagle Eye", "+2 range and +10% critical chance.", 2, 0, "power", range=2, crit=0.1),
    "steady":    _passive("Archer", "Steady Aim", "+2 attack per rank.", 3, 0, "eagle", 3, atk=2),
    "pierce":    _ab("Archer", "Piercing Arrow", "R", "An arrow that hits every enemy in its path for 150%.",
                     tier=4, branch=0, parent="steady", cd=5, target="ranged", fx="arrow"),
    "deadeye":   _passive("Archer", "Deadeye", "+5% critical chance per rank.", 5, 0, "pierce", 3, crit=0.05),
    "headshot":  _passive("Archer", "Headshot", "Critical hits deal triple damage instead of double.", 6, 0, "deadeye",
                          critx=1),
    "storm":     _ab("Archer", "Arrow Storm", "U", "Rain arrows on a target: 120% to every enemy within 2 tiles of it.",
                     tier=7, branch=0, parent="headshot", cd=7, target="ranged", fx="arrow"),
    # ---- Archer: Ranger
    "evade":     _passive("Archer", "Evasion", "+8% chance to dodge per rank.", 1, 1, ranks=3, dodge=0.08),
    "hide":      _passive("Archer", "Hunter's Hide", "+2 defence per rank.", 2, 1, "evade", 2, defence=2),
    "leap":      _ab("Archer", "Leap Back", "T", "Leap up to 3 tiles away from danger, then shoot the nearest enemy.",
                     tier=3, branch=1, parent="hide", cd=4, fx="arrow"),
    "survival":  _passive("Archer", "Survivalist", "+10% health per rank.", 4, 1, "leap", 3, hp_pct=0.1),
    "poison":    _passive("Archer", "Venom Tips", "Your arrows poison: 25% of your attack each turn for 3 turns.", 5, 1,
                          "survival", poison=1),
    "volley":    _ab("Archer", "Volley", "Y", "Shoot up to 3 different enemies in range at once.",
                     tier=6, branch=1, parent="poison", cd=5, target="ranged", fx="arrow"),
    "shadow":    _passive("Archer", "Shadowstep", "After you dodge a blow, your next shot is a sure critical hit.", 7, 1,
                          "volley", shadow=1),
    # ---- Archer: Captain
    "a_drill":   _passive("Archer", "Archery Drills", "+3% army strength per rank.", 1, 2, ranks=5, army=0.03),
    "a_lead":    _passive("Archer", "Fletchers", "+25 command per rank.", 2, 2, "a_drill", 3, command=25),
    "mark":      _ab("Archer", "Mark Target", "I", "Mark an enemy: it takes 50% more damage from everyone for 4 turns.",
                     tier=3, branch=2, parent="a_lead", cd=5, target="ranged", fx="arrow"),
    "a_hail":    _passive("Archer", "Hail of Arrows", "Your archer figures deal 15% more per rank (+2% army strength).",
                          4, 2, "mark", 2, archer_pct=0.15, army=0.02),
    "a_skirm":   _passive("Archer", "Skirmishers", "Your figures take 8% less damage per rank.", 5, 2, "a_hail", 2,
                          troop_dr=0.08),
    "a_command": _passive("Archer", "Commander", "+1 move every turn.", 6, 2, "a_skirm", moves=1),
    "a_legend":  _passive("Archer", "Living Legend", "+10% army strength and +100 command.", 7, 2, "a_command",
                          army=0.1, command=100),
    "a_cap":     _passive("Archer", "Wind's Eye", "Capstone: +2 range, +10% critical chance, +5 attack.", 8, None,
                          range=2, crit=0.1, atk=5),
    # ---- Mage: kit
    "spark":     _ab("Mage", "Spark", "F", "A free spark of magic (75% spell power).", target="ranged", fx="spark", kit=True),
    "heal":      _ab("Mage", "Heal", "R", "Restore 35% of your health.", mp=5, fx="heal", kit=True),
    # ---- Mage: Elements
    "fireball":  _ab("Mage", "Fireball", "Q", "Burn a target and every enemy beside it (splash).",
                     tier=1, branch=0, mp=4, target="ranged", fx="fire"),
    "pyro":      _passive("Mage", "Pyromancy", "+8% spell power per rank.", 2, 0, "fireball", 3, spell_pct=0.08),
    "chain":     _ab("Mage", "Chain Lightning", "X", "Lightning strikes the target and up to 3 enemies near it.",
                     tier=3, branch=0, parent="pyro", mp=6, target="ranged", fx="zap"),
    "searing":   _passive("Mage", "Searing", "+5% chance per rank for spells to strike critically (x1.5).", 4, 0,
                          "chain", 3, spell_crit=0.05),
    "ignite":    _passive("Mage", "Ignite", "Fireball, Meteor and Inferno leave enemies burning for 3 turns.", 5, 0,
                          "searing", burn=1),
    "inferno":   _ab("Mage", "Inferno", "U", "Flames engulf every enemy within 3 tiles of you: 90% spell power.",
                     tier=6, branch=0, parent="ignite", mp=10, cd=6, fx="fire"),
    "overload":  _passive("Mage", "Overload", "Spells cost 1 less mana and +10% spell power.", 7, 0, "inferno",
                          mp_less=1, spell_pct=0.1),
    # ---- Mage: Wards
    "frost":     _ab("Mage", "Frost Nova", "Z", "Damage every enemy around you and freeze them for 2 turns.",
                     tier=1, branch=1, mp=4, fx="frost"),
    "arcane":    _passive("Mage", "Arcane Reserves", "+5 max mana per rank.", 2, 1, "frost", 3, mp=5),
    "greater":   _passive("Mage", "Greater Healing", "Heal restores 60% and costs 1 less mana.", 3, 1, "arcane"),
    "flow":      _passive("Mage", "Mana Flow", "+1 mana every turn per rank.", 4, 1, "greater", 2, regen=1),
    "icearmor":  _passive("Mage", "Ice Armour", "+2 defence per rank.", 5, 1, "flow", 3, defence=2),
    "timewarp":  _ab("Mage", "Time Warp", "Y", "Freeze every enemy within 4 tiles for 2 turns.",
                     tier=6, branch=1, parent="icearmor", mp=8, cd=10, fx="frost"),
    "spellward": _passive("Mage", "Spell Ward", "Take 15% less damage from every blow.", 7, 1, "timewarp", dr=0.15),
    # ---- Mage: Battle-Sage
    "m_tutor":   _passive("Mage", "Tutelage", "+3% army strength per rank.", 1, 2, ranks=5, army=0.03),
    "m_lead":    _passive("Mage", "Scholars", "+25 command per rank.", 2, 2, "m_tutor", 3, command=25),
    "bless":     _ab("Mage", "Blessing", "I", "Heal every allied figure within 3 tiles by 25%, and yourself by 15%.",
                     tier=3, branch=2, parent="m_lead", mp=6, cd=6, fx="heal"),
    "m_empower": _passive("Mage", "Empowered", "Your mage figures deal 20% more per rank (+2% army strength).", 4, 2,
                          "bless", 2, mage_pct=0.2, army=0.02),
    "m_wards":   _passive("Mage", "Battle Wards", "Your figures take 8% less damage per rank.", 5, 2, "m_empower", 2,
                          troop_dr=0.08),
    "m_command": _passive("Mage", "Commander", "+1 move every turn.", 6, 2, "m_wards", moves=1),
    "m_legend":  _passive("Mage", "Living Legend", "+10% army strength and +100 command.", 7, 2, "m_command",
                          army=0.1, command=100),
    "m_cap":     _passive("Mage", "Archmage", "Capstone: +25% spell power, +10 mana, +2 range.", 8, None,
                          spell_pct=0.25, mp=10, range=2),
    # ---- Mage spellbook (bought with gold)
    "lance":     _ab("Mage", "Ice Lance", "C", "A piercing shard of ice for 160% spell power.", mp=3, target="ranged",
                     fx="ice", gear=True),
    "meteor":    _ab("Mage", "Meteor", "V", "A meteor crashes down on the target: 120% to everything within 2 tiles.",
                     mp=9, cd=3, target="ranged", fx="meteor", gear=True),
    "thunder":   _ab("Mage", "Thunderstorm", "N", "Lightning strikes up to 3 enemies in range for 130% each.",
                     mp=8, cd=4, target="ranged", fx="zap", gear=True),
    "blink":     _ab("Mage", "Blink", "B", "Teleport up to 4 tiles away from your enemies.", mp=3, fx="blink", gear=True),
    "manashield": _ab("Mage", "Mana Shield", "G", "A barrier that absorbs damage equal to twice your spell power.",
                      mp=4, cd=6, fx="shield", gear=True),
    "renew":     _ab("Mage", "Renewal", "M", "Restore half your health.", mp=7, cd=5, fx="heal", gear=True),
}

# Gear, bought with gold on the HERO page: three lines per class; the best piece in a line counts.
# Knights: protective but costly. Archers: cheap but light. Mages wear no armour: tomes and staves.
def _gear(cls, branch, tier, name, cost, parent=None, **effect):
    return {"class": cls, "branch": branch, "tier": tier, "name": name, "cost": cost, "parent": parent, "effect": effect}

GEAR_BRANCHES = {"Knight": ["Armour", "Shields", "Swords"], "Archer": ["Armour", "Cloaks", "Bows"],
                 "Mage": ["Tomes I", "Tomes II", "Staves"]}
GEAR = {
    "k_gambeson": _gear("Knight", 0, 1, "Gambeson", 80, defence=2),
    "k_chain":    _gear("Knight", 0, 2, "Chainmail", 220, "k_gambeson", defence=4),
    "k_plate":    _gear("Knight", 0, 3, "Plate Armour", 550, "k_chain", defence=7),
    "k_full":     _gear("Knight", 0, 4, "Full Plate", 1200, "k_plate", defence=11),
    "k_gilded":   _gear("Knight", 0, 5, "Gilded Plate", 2500, "k_full", defence=15),
    "k_dragon":   _gear("Knight", 0, 6, "Dragonscale", 5000, "k_gilded", defence=20),
    "k_kite":     _gear("Knight", 1, 1, "Kite Shield", 120, block=0.10),
    "k_tower":    _gear("Knight", 1, 2, "Tower Shield", 400, "k_kite", block=0.20),
    "k_aegis":    _gear("Knight", 1, 3, "Aegis", 900, "k_tower", block=0.27),
    "k_kings":    _gear("Knight", 1, 4, "King's Wall", 2000, "k_aegis", block=0.33),
    "k_long":     _gear("Knight", 2, 1, "Longsword", 150, atk=2),
    "k_bastard":  _gear("Knight", 2, 2, "Bastard Sword", 400, "k_long", atk=4),
    "k_rune":     _gear("Knight", 2, 3, "Runeblade", 1000, "k_bastard", atk=7),
    "k_fang":     _gear("Knight", 2, 4, "Dragonfang", 2400, "k_rune", atk=11),
    "a_leather":  _gear("Archer", 0, 1, "Leather Jerkin", 30, defence=1),
    "a_studded":  _gear("Archer", 0, 2, "Studded Hide", 90, "a_leather", defence=2),
    "a_mail":     _gear("Archer", 0, 3, "Ranger's Mail", 220, "a_studded", defence=3),
    "a_weave":    _gear("Archer", 0, 4, "Shadow Weave", 480, "a_mail", defence=5),
    "a_wyvern":   _gear("Archer", 0, 5, "Wyvernhide", 1000, "a_weave", defence=7),
    "a_star":     _gear("Archer", 0, 6, "Starweave", 2200, "a_wyvern", defence=10),
    "a_boots":    _gear("Archer", 1, 1, "Light Boots", 60, dodge=0.05),
    "a_cloak":    _gear("Archer", 1, 2, "Ranger Cloak", 200, "a_boots", dodge=0.10),
    "a_elven":    _gear("Archer", 1, 3, "Elven Cloak", 600, "a_cloak", dodge=0.14),
    "a_mantle":   _gear("Archer", 1, 4, "Shadow Mantle", 1400, "a_elven", dodge=0.18),
    "a_hunting":  _gear("Archer", 2, 1, "Hunting Bow", 100, atk=2),
    "a_comp":     _gear("Archer", 2, 2, "Composite Bow", 300, "a_hunting", atk=4),
    "a_longbow":  _gear("Archer", 2, 3, "Longbow", 800, "a_comp", atk=6, range=1),
    "a_dragon":   _gear("Archer", 2, 4, "Dragonbone Bow", 2000, "a_longbow", atk=10, range=1),
    "m_lance":    _gear("Mage", 0, 1, "Ice Lance", 120, spell="lance"),
    "m_meteor":   _gear("Mage", 0, 2, "Meteor", 500, "m_lance", spell="meteor"),
    "m_thunder":  _gear("Mage", 0, 3, "Thunderstorm", 1100, "m_meteor", spell="thunder"),
    "m_blink":    _gear("Mage", 1, 1, "Blink", 150, spell="blink"),
    "m_shield":   _gear("Mage", 1, 2, "Mana Shield", 300, "m_blink", spell="manashield"),
    "m_renew":    _gear("Mage", 1, 3, "Renewal", 700, "m_shield", spell="renew"),
    "m_oak":      _gear("Mage", 2, 1, "Oak Staff", 120, sp=2),
    "m_crystal":  _gear("Mage", 2, 2, "Crystal Staff", 400, "m_oak", sp=5),
    "m_ember":    _gear("Mage", 2, 3, "Ember Staff", 1000, "m_crystal", sp=9),
    "m_arch":     _gear("Mage", 2, 4, "Archstaff", 2400, "m_ember", sp=14),
}
GEAR_STAT_NAMES = {"defence": "defence", "block": "block", "dodge": "dodge", "atk": "attack", "range": "range",
                   "sp": "spell power"}

class TalentRanks(dict):
    """Learned talents: id -> rank. add() learns a talent at full rank (used for starting talents)."""
    def add(self, aid):
        self[aid] = ABILITIES[aid]["ranks"]

def talent(stat):
    """Sum of a stat over your learned talents, times their ranks."""
    return sum(ABILITIES[a]["stats"].get(stat, 0) * r for a, r in hero_abilities.items()
               if a in ABILITIES and ABILITIES[a]["class"] == hero_class)

hero_abilities = TalentRanks()

def set_archetype(name):
    """Choose the hero's class: resets abilities and gear, sets which troops follow you."""
    global hero_class
    hero_class = name
    hero_abilities.clear()
    hero_abilities.add(ARCHETYPES[name]["start"])
    hero_gear.clear()
    UNIT_UNLOCK.update(ARCHETYPES[name]["unlocks"])

def has_ability(aid):
    return hero_abilities.get(aid, 0) > 0 or (ABILITIES[aid]["kit"] and ABILITIES[aid]["class"] == hero_class)

def gear_bonus(stat):
    """The best value of a stat among the gear you own (each line's best piece counts)."""
    return max([GEAR[g]["effect"].get(stat, 0) for g in hero_gear if not isinstance(GEAR[g]["effect"].get(stat, 0), str)]
               or [0])

def class_actives():
    """Active abilities the hero can use in a dungeon, in display order."""
    kit = ARCHETYPES[hero_class]["kit"]
    tree = [a for a, ab in ABILITIES.items()
            if ab["class"] == hero_class and ab["active"] and not ab["kit"] and not ab["gear"] and a in hero_abilities]
    spells = [GEAR[g]["effect"]["spell"] for g in GEAR if g in hero_gear and "spell" in GEAR[g]["effect"]]
    return kit + tree + spells

def talent_prereq_ok(ab):
    if ab["tier"] == 8:  # a capstone needs any tier-7 talent
        return any(ABILITIES[a]["tier"] == 7 and ABILITIES[a]["class"] == hero_class for a in hero_abilities)
    return ab["parent"] is None or ab["parent"] in hero_abilities

def ability_state(aid):
    """'maxed' (every rank), 'available' (a point can go here now), 'learned' (some ranks) or 'locked'."""
    ab = ABILITIES[aid]
    rank = hero_abilities.get(aid, 0)
    if rank >= ab["ranks"]:
        return "maxed"
    if hero_points > 0 and hero_level >= ab["level"] and talent_prereq_ok(ab):
        return "available"
    return "learned" if rank else "locked"

def learn_ability(aid):
    global hero_points, message
    ab = ABILITIES[aid]
    if ab["class"] != hero_class:
        return
    state = ability_state(aid)
    if state != "available":
        if state == "maxed":
            message = f"{ab['name']} is already at full rank."
        else:
            need = [f"hero level {ab['level']}"]
            if ab["tier"] == 8:
                need.append("any tier-7 talent")
            elif ab["parent"] and ab["parent"] not in hero_abilities:
                need.append(ABILITIES[ab["parent"]]["name"])
            message = f"{ab['name']} needs a skill point and " + " and ".join(need) + "."
        return
    hero_points -= 1
    hero_abilities[aid] = hero_abilities.get(aid, 0) + 1
    rank = f" (rank {hero_abilities[aid]}/{ab['ranks']})" if ab["ranks"] > 1 else ""
    message = f"You learn {ab['name']}{rank}: {ab['desc']}"

def gear_state(gid):
    g = GEAR[gid]
    if gid in hero_gear:
        return "owned"
    if g["parent"] is None or g["parent"] in hero_gear:
        return "available" if gold >= gear_cost(gid) else "too costly"
    return "locked"

def buy_gear(gid):
    global gold, message
    g = GEAR[gid]
    if g["class"] != hero_class:
        message = f"Only a {g['class'].lower()} can use the {g['name']}."
        return
    state = gear_state(gid)
    if state != "available":
        message = {"owned": f"You already own the {g['name']}.",
                   "too costly": f"The {g['name']} costs {gear_cost(gid)} gold.",
                   "locked": f"Buy the {GEAR[g['parent']]['name']} first."}[state]
        return
    gold -= gear_cost(gid)
    play_sound("coin")
    hero_gear.add(gid)
    eff = g["effect"]
    if "spell" in eff:
        ab = ABILITIES[eff["spell"]]
        message = f"You learn the spell {ab['name']} [{ab['key']}]: {ab['desc']}"
    else:
        bits = [f"{GEAR_STAT_NAMES[k]} +{round(v * 100)}%" if isinstance(v, float) else f"{GEAR_STAT_NAMES[k]} +{v}"
                for k, v in eff.items() if k in GEAR_STAT_NAMES and k not in ("defence", "block", "dodge")]
        if "defence" in eff:
            bits.append(f"defence +{eff['defence']}")
        if "block" in eff:
            bits.append(f"{round(eff['block'] * 100)}% block")
        if "dodge" in eff:
            bits.append(f"+{round(eff['dodge'] * 100)}% dodge")
        message = f"You buy the {g['name']} for {gear_cost(gid)} gold ({', '.join(bits)})."

def class_army_mult():
    """Each class inspires its favoured troops (bonus x their share of your army); army talents add on."""
    units, bonus = ARCHETYPES[hero_class]["army"]
    total = army_size()
    share = sum(sum(army[u]) for u in units) / total if total else 0
    return (1 + bonus * share) * (1 + talent("army"))

# ------------------------- Hero: stats, travel, army, battles -------------------------
def army_size():
    return sum(sum(levels) for levels in army.values())

def power_level():
    """Your level on the stat scale: level 1 = 1.0, level 100 = 17.5. Stats grow a little every level."""
    return 1 + (hero_level - 1) / LEVEL_SCALE

def max_moves():
    return MOVES_PER_TURN + int(talent("moves"))

def command_limit():
    return (COMMAND_BASE + int(COMMAND_PER_LEVEL * (hero_level - 1)) + COMMAND_PER_LEADERSHIP * hero_leadership
            + int(talent("command")))

def strategy_mult():
    return 1 + STRATEGY_BONUS * hero_strategy

def xp_to_next(level):
    return int(10 + 0.7 * level ** 1.5)

def gain_hero_xp(amount):
    """Add experience; level up as often as it allows. Returns the number of levels gained."""
    global hero_xp, hero_level, hero_points
    if hero_level >= MAX_HERO_LEVEL:
        hero_xp = 0
        return 0
    hero_xp += max(0, int(amount))
    gained = 0
    while hero_xp >= xp_to_next(hero_level) and hero_level < MAX_HERO_LEVEL:
        hero_xp -= xp_to_next(hero_level)
        hero_level += 1
        hero_points += 1
        gained += 1
    if gained:
        play_sound("levelup")
    if gained and not any(a["kind"] == "popup" and a.get("text") == "LEVEL UP!" for a in animations):
        add_anim("popup", POPUP_TIME * 1.4, pid=hero_pid, text="LEVEL UP!", color=GOLD)
    if gained:
        pending_news.append(f"Tales spread of the rising hero {hero_name}, now level {hero_level}.")
    return gained

def spend_point(skill):
    global hero_points, hero_leadership, hero_strategy, message
    if hero_points <= 0:
        return
    if (hero_leadership if skill == "leadership" else hero_strategy) >= SKILL_CAP:
        message = f"{skill.title()} is already at its limit of {SKILL_CAP}."
        return
    hero_points -= 1
    if skill == "leadership":
        hero_leadership += 1
        message = f"Leadership {hero_leadership}: you can now command {command_limit()} soldiers."
    else:
        hero_strategy += 1
        message = f"Strategy {hero_strategy}: your army fights at +{round((strategy_mult() - 1) * 100)}% strength."

def hero_travel(dst):
    global hero_moves, hero_traveling, message
    if busy():
        message = busy_message()
        return
    if dst not in NEIGHBOURS[hero_pid]:
        message = "You can only travel to a neighbouring province."
        return
    if hero_moves <= 0:
        message = "No moves left this turn. End the turn (Tab) to rest."
        return
    hero_moves -= 1
    hero_traveling = True
    src = hero_pid
    message = f"You ride from {PROVINCE_NAMES[src]} to {PROVINCE_NAMES[dst]}..."

    def arrive():
        global hero_pid, hero_traveling, message
        hero_pid = dst
        hero_traveling = False
        select_province(dst)
        message = f"You arrive at {PROVINCE_NAMES[dst]}."
        if dst in bandit_camps:
            message += " Bandits are camped nearby!"

    n = 1 if army_size() == 0 else column_size(army_size())
    start_march(src, dst, FACTION_COLORS[PLAYER], n, blocking=True, on_done=arrive)

def recruit_volunteers(unit, amount):
    """Hire soldiers into the hero's army in the town where the hero stands."""
    global gold, renown, message
    if hero_level < UNIT_UNLOCK[unit]:
        message = f"{unit} only follow a hero of level {UNIT_UNLOCK[unit]} or higher."
        return
    room = command_limit() - army_size()
    if room <= 0:
        message = "Your army is at its command limit. Level up or raise Leadership to lead more."
        return
    n = min(amount, room)
    while n > 0 and soldier_price(unit, n) > gold:
        n -= 1
    if n <= 0:
        message = f"Not enough gold: {unit.lower()} cost {UNIT_COST[unit]} gold each."
        return
    cost = soldier_price(unit, n)
    gold -= cost
    play_sound("coin")
    army[unit][1 if owner[hero_pid] == PLAYER and built(hero_pid, "barracks") else 0] += n
    message = f"{n} {unit.lower()} join your army in {PROVINCE_NAMES[hero_pid]} for {cost} gold."
    if n < amount:
        message += " (limited by command)" if n == room else " (limited by gold)"

def leave_troops(unit, amount, level=None):
    """Army -> garrison of the town the hero is in (must be yours)."""
    global message
    if owner[hero_pid] != PLAYER:
        message = "You can only garrison towns you own."
        return
    if level is None:
        moved = split_off(army[unit], amount)
    else:
        moved = empty_levels()
        moved[level - 1] = min(amount, army[unit][level - 1])
        army[unit][level - 1] -= moved[level - 1]
    add_levels(troops[hero_pid][unit], moved)
    message = f"{sum(moved)} {unit.lower()} now garrison {PROVINCE_NAMES[hero_pid]}."

def take_troops(unit, amount):
    """Garrison -> army, limited by command."""
    global message
    if owner[hero_pid] != PLAYER:
        message = "You can only take troops from towns you own."
        return
    room = command_limit() - army_size()
    moved = split_off(troops[hero_pid][unit], min(amount, room))
    add_levels(army[unit], moved)
    message = f"{sum(moved)} {unit.lower()} leave the garrison and join your army."

# ----- Bandit camps -----
BANDIT_NAMES = ["Forest Outlaws", "Red Hand Brigands", "Deserters", "Hill Raiders", "Grave Robbers", "Smugglers"]
MAX_BANDIT_CAMPS = 5
bandit_camps = {}  # pid -> {"name": str, "army": {unit: levels}}

def camp_size(pid):
    return sum(sum(v) for v in bandit_camps[pid]["army"].values())

def make_bandits(size):
    """Mostly infantry and archers; levels creep up as the game goes on."""
    band = {u: empty_levels() for u in UNIT_COST}
    top = min(MAX_LEVEL, 1 + turn // 6)
    counts = {"Infantry": int(size * 0.6), "Archers": int(size * 0.3)}
    counts["Cavalry"] = size - counts["Infantry"] - counts["Archers"]
    for unit, n in counts.items():
        for _ in range(n):
            band[unit][min(random.randint(1, top), random.randint(1, top)) - 1] += 1
    return band

def spawn_bandits(pid=None, size=None):
    if pid is None:
        options = [p for p in range(30) if p not in bandit_camps and p != hero_pid]
        if not options:
            return None
        pid = random.choice(options)
    if size is None:
        size = random.randint(12, 30) + turn * 3
    bandit_camps[pid] = {"name": random.choice(BANDIT_NAMES), "army": make_bandits(size)}
    return pid

def start_adventure(home):
    """Place the hero in their homeland with no army; scatter the first bandit camps."""
    global hero_pid, selected_province
    hero_pid = home
    selected_province = home
    bandit_camps.clear()
    near = sorted(NEIGHBOURS[home])
    spawn_bandits(random.choice(near), random.randint(8, 14))  # a weak first target close by
    for _ in range(2):
        spawn_bandits()
    dungeon_gates.clear()
    spawn_gate(home, "E")  # an easy dungeon right at home to start with
    for _ in range(2):
        spawn_gate()

def hero_battle(kind):
    """Your army fights where you stand: kind "bandits" (the camp) or "assault" (the town)."""
    global message, hero_moves
    pid = hero_pid
    if busy():
        message = busy_message()
        return
    if army_size() == 0:
        message = "You have no army. Recruit volunteers first."
        return
    if hero_moves <= 0:
        message = "No moves left this turn."
        return
    if (kind == "bandits" and pid not in bandit_camps) or (kind == "assault" and owner[pid] == PLAYER):
        return
    hero_moves -= 1
    toggle_panel(None)
    message = ("You lead the charge into the bandit camp..." if kind == "bandits"
               else f"You storm the walls of {PROVINCE_NAMES[pid]}...")
    add_anim("clash", CLASH_TIME, blocking=True, on_done=lambda: finish_hero_battle(kind, pid),
             src=pid, dst=pid, color=FACTION_COLORS[PLAYER], n=0, stop=1.0)

def finish_hero_battle(kind, pid):
    """Auto-resolved hero battle: the armies' strength decides it."""
    foe = hero_battle_foe(kind, pid)
    if foe is None:
        return
    defenders, mult, _, _ = foe
    siege = siege_auto_mult() if kind == "assault" else 1.0
    r = fight(army, defenders, auto_army_mult() * siege, mult, att_loss=own_loss_mult())
    conclude_hero_battle(kind, pid, r)

def conclude_hero_battle(kind, pid, r, bonus_xp=0):
    """Loot, conquest, experience and headlines after a hero battle (auto or led on the field)."""
    global gold, renown, message, owner_version, had_realm
    foe_info = hero_battle_foe(kind, pid)
    if foe_info is None:
        return
    defenders, _, foe, defender_f = foe_info
    name = PROVINCE_NAMES[pid]
    enemy_count = force_size(defenders) + r["def_dead"]
    won = r["won"]
    xp = int(r["raw_defence"] * (1.5 if won else 0.5)) + (20 if won else 5) + bonus_xp
    casualties = f" Casualties: {r['att_dead']:,} friendly, {r['def_dead']:,} enemy."
    defending_hero = ((owner[pid], rival_heroes[owner[pid]]) if kind == "assault" and owner[pid] in rival_heroes
                      and rival_heroes[owner[pid]]["pid"] == pid and not rival_heroes[owner[pid]]["down"]
                      else (None, None))
    note_deed("battles_won" if won else "battles_lost")
    if kind == "assault" and won:
        note_deed("towns_taken")
    if kind == "bandits":
        if won:
            loot = int(40 + enemy_count * random.uniform(3, 5))
            gold += loot
            play_sound("coin")
            renown += 2
            del bandit_camps[pid]
            pending_news.append(f"A free company scatters the {foe} near {name}.")
            message = f"The {foe} are scattered! +{loot} gold, +{xp} xp." + casualties
        else:
            message = f"The {foe} drive you off. +{xp} xp." + casualties
    else:
        if won:
            retreat = sorted(p for p in NEIGHBOURS[pid] if owner[p] == defender_f)
            if retreat:
                for u in UNIT_COST:
                    add_levels(troops[retreat[0]][u], defenders[u])
            troops[pid] = {u: empty_levels() for u in UNIT_COST}
            owner[pid] = PLAYER
            owner_version += 1
            had_realm = True
            renown += 10
            pending_news.append(f"The upstart hero {hero_name} seizes {name} from the {foe}!")
            if not any(owner[p] == defender_f for p in range(30)):
                pending_news.append(f"The {foe} has fallen! Its last town, {name}, is lost.")
            message = f"{name} is yours! Garrison it from ARMY. +{xp} xp." + casualties
            turn_stats["captures"] += 1
        else:
            renown += 1
            message = f"The walls of {name} hold. +{xp} xp." + casualties
            lose_engines("wrecked under the walls")
    if defending_hero[1]:
        if won:
            rival_hero_beaten(defending_hero[0], f"is driven from {name} by your company")
            message += f" {defending_hero[1]['name']} flees!"
        else:
            rival_hero_won(defending_hero[0], name)
    if r["att_promoted"]:
        message += f" {r['att_promoted']} soldiers gained a level."
    if gain_hero_xp(xp):
        message += f" Now level {hero_level}!"
    add_anim("result", RESULT_TIME, pid=pid, won=won, text="VICTORY!" if won else "DEFEAT",
             color=GOLD if won else DEFEAT_RED, style="celebrate" if won else "smoke",
             confetti=make_confetti() if won else [])

# ------------------------- Dungeon delve (mini-game) -------------------------
# Dungeon gates open in different towns each turn, ranked E (easiest) to S (deadliest), each
# with a trait that suits one class. Inside it is turn-based: every action you take, the
# monsters act. Gold you carry is lost if you fall; experience is kept.
DG_W, DG_H = 19, 13
RANK_ORDER = "EDCBAS"
DUNGEON_RANKS = {
    # floors, monster strength, loot, suggested hero level, colour, how often it appears
    "E": {"floors": 3, "power": 0.8, "loot": 1.0, "level": 1, "color": (176, 176, 176), "weight": 30},
    "D": {"floors": 4, "power": 1.0, "loot": 1.5, "level": 13, "color": (110, 200, 120), "weight": 26},
    "C": {"floors": 5, "power": 1.15, "loot": 2.2, "level": 25, "color": (90, 150, 235), "weight": 20},
    "B": {"floors": 6, "power": 1.35, "loot": 3.2, "level": 43, "color": (175, 115, 235), "weight": 12},
    "A": {"floors": 7, "power": 1.6, "loot": 4.5, "level": 61, "color": (240, 170, 60), "weight": 8},
    "S": {"floors": 8, "power": 2.0, "loot": 7.0, "level": 85, "color": (235, 70, 70), "weight": 4},
}
RANK_POOLS = {"E": ["Giant Rat", "Slime", "Goblin"], "D": ["Slime", "Goblin", "Skeleton"],
              "C": ["Goblin", "Skeleton", "Cultist", "Ghoul"], "B": ["Cultist", "Ghoul", "Ogre"],
              "A": ["Ghoul", "Ogre", "Wraith", "Troll"], "S": ["Wraith", "Troll", "Ogre"]}
DUNGEON_TRAITS = {
    "Swarm":  {"desc": "hordes of weak monsters", "favours": "Mage", "count": 1.7, "hp": 0.6, "sight": 4.6},
    "Brutes": {"desc": "a few hulking monsters", "favours": "Knight", "count": 0.55, "hp": 1.7, "atk": 1.15,
               "hulking": True, "sight": 4.6},
    "Halls":  {"desc": "wide halls, long sightlines", "favours": "Archer", "count": 1.0, "hp": 1.0, "sight": 7.0,
               "big_rooms": True},
    "Crypt":  {"desc": "dark tombs of the undead", "favours": "Knight or Mage", "count": 1.0, "hp": 1.1, "sight": 3.3,
               "undead": True},
}
MONSTERS = {
    "Giant Rat": {"hp": 6, "atk": 3, "def": 0, "gold": 3, "xp": 4, "color": (150, 120, 100)},
    "Slime":     {"hp": 10, "atk": 3, "def": 1, "gold": 5, "xp": 6, "color": (90, 200, 120)},
    "Goblin":    {"hp": 12, "atk": 5, "def": 1, "gold": 8, "xp": 9, "color": (120, 170, 70)},
    "Skeleton":  {"hp": 16, "atk": 6, "def": 2, "gold": 10, "xp": 12, "color": (225, 225, 210), "undead": True},
    "Cultist":   {"hp": 18, "atk": 8, "def": 2, "gold": 16, "xp": 16, "color": (150, 70, 160)},
    "Ghoul":     {"hp": 26, "atk": 9, "def": 3, "gold": 20, "xp": 22, "color": (120, 140, 130), "undead": True},
    "Ogre":      {"hp": 40, "atk": 12, "def": 4, "gold": 35, "xp": 35, "color": (170, 130, 90), "large": True},
    "Wraith":    {"hp": 34, "atk": 14, "def": 5, "gold": 45, "xp": 45, "color": (170, 190, 230), "undead": True},
    "Troll":     {"hp": 55, "atk": 13, "def": 5, "gold": 50, "xp": 55, "color": (110, 140, 90), "large": True},
}
GUARDIAN = {"hp": 36, "atk": 8, "def": 2, "gold": 120, "xp": 100}
GATE_LIFETIME = 3   # turns a gate stays open
MAX_GATES = 7
dungeon_gates = {}  # pid -> {"rank", "trait", "turns"}
dg = None           # the current delve, or None

# ----- Gates on the map -----
def spawn_gate(pid=None, rank=None, trait=None):
    if pid is None:
        options = [p for p in range(30) if p not in dungeon_gates]
        if not options:
            return None
        pid = random.choice(options)
    if rank is None:
        # Ranks near your level turn up more often, so there is usually a fair fight somewhere.
        weights = [DUNGEON_RANKS[r]["weight"] * (2.5 if abs(DUNGEON_RANKS[r]["level"] - hero_level) <= 12 else 1)
                   for r in RANK_ORDER]
        rank = random.choices(RANK_ORDER, weights)[0]
    if trait is None:
        trait = random.choice(list(DUNGEON_TRAITS))
    dungeon_gates[pid] = {"rank": rank, "trait": trait, "turns": GATE_LIFETIME}
    return pid

def tick_gates(events):
    """End of turn: old gates close, new ones open."""
    for pid in list(dungeon_gates):
        dungeon_gates[pid]["turns"] -= 1
        if dungeon_gates[pid]["turns"] <= 0:
            del dungeon_gates[pid]
    for _ in range(2):
        if len(dungeon_gates) < MAX_GATES:
            pid = spawn_gate()
            if pid is not None:
                gate = dungeon_gates[pid]
                events.append(f"A {gate['rank']}-rank dungeon gate ({gate['trait']}) opens beneath {PROVINCE_NAMES[pid]}.")

def gate_label(pid):
    g = dungeon_gates[pid]
    return f"{g['rank']}-rank {g['trait']}"

# ----- Hero stats underground -----
def dg_hero_stats():
    """Max HP, attack and defence in a dungeon: class base + growth per level + armour + passives."""
    a = ARCHETYPES[hero_class]
    lv = power_level() - 1
    max_hp = int((a["hp"][0] + a["hp"][1] * lv) * (1 + 0.1 * min(3, realm_buildings("shrine")) + talent("hp_pct")))
    atk = int(a["atk"][0] + a["atk"][1] * lv) + gear_bonus("atk") + int(talent("atk"))
    dfn = int(a["def"][0] + a["def"][1] * lv) + gear_bonus("defence") + int(talent("defence"))
    return max_hp, atk, dfn

def dg_max_mp():
    a = ARCHETYPES[hero_class]
    if not a["mp"][0]:
        return 0
    return int(a["mp"][0] + a["mp"][1] * (power_level() - 1) + talent("mp"))

def spell_power():
    base = 8 + 2 * (power_level() - 1) + 2 * min(3, realm_buildings("tower")) + gear_bonus("sp")
    return int(base * (1 + talent("spell_pct")))

def hero_range():
    return ARCHETYPES[hero_class]["range"] + int(talent("range")) + gear_bonus("range")

def ability_mp(aid):
    mp = ABILITIES[aid]["mp"]
    if not mp:
        return 0
    return max(1, mp - (1 if aid == "heal" and has_ability("greater") else 0) - int(talent("mp_less")))

# ----- Entering and leaving -----
def can_delve():
    if city_pid != hero_pid:
        return False, "Your hero must be in this town to delve its dungeon."
    if city_pid not in dungeon_gates:
        return False, "The dungeon here is sealed. Gates open in different towns each turn: look for them on the map."
    if dungeon_used_turn == turn:
        return False, "You have already delved this turn. Come back next turn."
    return True, ""

def start_dungeon():
    global dg, view_mode, dungeon_used_turn, message
    ok, why = can_delve()
    if not ok:
        message = why
        return
    dungeon_used_turn = turn
    gate = dungeon_gates[city_pid]
    max_hp, _, _ = dg_hero_stats()
    dg = {"pid": city_pid, "rank": gate["rank"], "trait": gate["trait"],
          "floors": DUNGEON_RANKS[gate["rank"]]["floors"], "sight": DUNGEON_TRAITS[gate["trait"]]["sight"],
          "floor": 1, "deepest": 1, "hp": max_hp, "max_hp": max_hp, "mp": dg_max_mp(), "max_mp": dg_max_mp(),
          "gold": 0, "xp": 0, "kills": 0, "over": False, "cleared": False, "floats": [], "effects": [],
          "cooldowns": {}, "target": None, "shield": 0, "facing": (1, 0), "hero_anim": None}
    dg_new_floor()
    play_sound("gate")
    view_mode = "dungeon"
    dg_log(f"You enter the {gate['rank']}-rank dungeon beneath {PROVINCE_NAMES[city_pid]}: "
           f"{DUNGEON_TRAITS[gate['trait']]['desc']}. {dg['floors']} floors; a Guardian waits at the bottom.")

def dg_log(text):
    global message
    message = text

def dg_new_floor():
    f = dg["floor"]
    trait = DUNGEON_TRAITS[dg["trait"]]
    big = trait.get("big_rooms")
    grid = [[0] * DG_W for _ in range(DG_H)]
    rooms = []
    for _ in range(80):
        if len(rooms) >= (5 if big else 7):
            break
        w = random.randint(5, 8) if big else random.randint(3, 6)
        h = random.randint(4, 5) if big else random.randint(3, 4)
        if w >= DG_W - 2 or h >= DG_H - 2:
            continue
        r = pygame.Rect(random.randint(1, DG_W - w - 1), random.randint(1, DG_H - h - 1), w, h)
        if any(r.inflate(2, 2).colliderect(o) for o in rooms):
            continue
        rooms.append(r)
    if len(rooms) < 2:
        rooms = [pygame.Rect(1, 1, 5, 4), pygame.Rect(DG_W - 7, DG_H - 6, 5, 4)]
    for r in rooms:
        for yy in range(r.top, r.bottom):
            for xx in range(r.left, r.right):
                grid[yy][xx] = 1
    rooms.sort(key=lambda r: r.centerx)
    for a, b in zip(rooms, rooms[1:]):  # L-shaped corridors joining the rooms in order
        (x1, y1), (x2, y2) = a.center, b.center
        corner = (x2, y1) if random.random() < 0.5 else (x1, y2)
        for (ax, ay), (bx, by) in (((x1, y1), corner), (corner, (x2, y2))):
            for xx in range(min(ax, bx), max(ax, bx) + 1):
                for yy in range(min(ay, by), max(ay, by) + 1):
                    grid[yy][xx] = 1
    up, down = rooms[0].center, rooms[-1].center
    final = f >= dg["floors"]
    dg.update({"grid": grid, "up": up, "down": down, "px": up[0], "py": up[1], "final": final,
               "explored": set(), "items": {}, "monsters": [], "target": None, "wind_used": False})
    free = [(xx, yy) for yy in range(DG_H) for xx in range(DG_W)
            if grid[yy][xx] and (xx, yy) not in (up, down) and abs(xx - up[0]) + abs(yy - up[1]) > 3]
    random.shuffle(free)
    pool = RANK_POOLS[dg["rank"]]
    if trait.get("undead"):
        pool = [m for m in pool if MONSTERS[m].get("undead")] or ["Skeleton"]
    count = min(12, max(2, round((3 + f) * trait["count"])))
    for _ in range(count):
        if free:
            dg_add_monster(random.choice(pool), free.pop())
    if final:
        spot = next((c for c in free if abs(c[0] - down[0]) + abs(c[1] - down[1]) <= 2), None) or down
        if spot in free:
            free.remove(spot)
        dg_add_monster("Guardian", spot, boss=True)
    loot = DUNGEON_RANKS[dg["rank"]]["loot"]
    for _ in range(random.randint(3, 5)):
        if free:
            dg["items"][free.pop()] = ("gold", int(random.randint(5, 15) * f * loot))
    for _ in range(1 if random.random() < 0.6 else 2):
        if free:
            dg["items"][free.pop()] = ("potion", 0)
    if free and random.random() < 0.6:
        dg["items"][free.pop()] = ("chest", int(random.randint(25, 50) * f * loot))
    dg_update_sight()

def dg_add_monster(name, pos, boss=False):
    """Create a monster scaled for this dungeon's rank, trait and floor."""
    rank = DUNGEON_RANKS[dg["rank"]]
    trait = DUNGEON_TRAITS[dg["trait"]]
    f = dg["floor"]
    base = GUARDIAN if boss else MONSTERS[name]
    hulking = bool(trait.get("hulking")) and not boss
    label = f"{dg['rank']}-rank Guardian" if boss else (f"Hulking {name}" if hulking else name)
    power = rank["power"] * (1 + 0.08 * (f - 1))
    hp = int(base["hp"] * power * (1.0 if boss else trait["hp"]))
    atk = round(base["atk"] * power ** 0.7 * (trait.get("atk", 1.0) if hulking else 1.0))
    m = {"name": label, "kind": "Guardian" if boss else name, "x": pos[0], "y": pos[1], "hp": max(1, hp),
         "max_hp": max(1, hp), "atk": atk, "def": base["def"] + RANK_ORDER.index(dg["rank"]) // 2,
         "gold": int(base["gold"] * rank["loot"] * (1 + 0.1 * (f - 1)) * (1.5 if hulking else 1)),
         "xp": int(base["xp"] * rank["power"] * (1 + 0.1 * (f - 1)) * (1.4 if hulking else 1)),
         "color": rank["color"] if boss else base["color"],
         "large": bool(base.get("large")) or hulking or (boss and bool(trait.get("hulking"))), "boss": boss, "stun": 0,
         "hit_t": -9.0, "lunge_t": -9.0, "lunge": (0, 0)}
    dg["monsters"].append(m)
    return m

def dg_update_sight():
    px, py = dg["px"], dg["py"]
    for yy in range(DG_H):
        for xx in range(DG_W):
            if math.hypot(xx - px, yy - py) <= dg["sight"]:
                dg["explored"].add((xx, yy))

def dg_visible(xx, yy):
    return math.hypot(xx - dg["px"], yy - dg["py"]) <= dg["sight"]

def dg_monster_at(xx, yy):
    return next((m for m in dg["monsters"] if m["x"] == xx and m["y"] == yy), None)

def dg_float(xx, yy, text, color):
    dg["floats"].append({"x": xx, "y": yy, "text": text, "color": color, "t": now()})

def dg_fx(kind, a, b, color, dur=0.3, **extra):
    """Queue a visual effect between tiles a and b (purely cosmetic)."""
    fx = {"kind": kind, "a": a, "b": b, "color": color, "t": now(), "dur": dur}
    fx.update(extra)
    dg["effects"].append(fx)

def dg_pose(kind, target):
    """Hero attack pose: swing (knight), shoot (archer) or cast (mage), facing the target tile."""
    dx, dy = target[0] - dg["px"], target[1] - dg["py"]
    if dx or dy:
        dg["facing"] = (dx, dy)
    dg["hero_anim"] = {"kind": kind, "t": now(), "to": target}
    if kind in ("swing", "stab", "staff"):
        play_sound("swing")
        play_sound("clash", 0.7)
    elif kind == "shoot":
        play_sound("arrow")
    elif kind == "cast":
        play_sound("spell")

def dg_line(a, b):
    """Tiles on a straight line from a to b (Bresenham), not including a."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err, cells = dx + dy, []
    while (x0, y0) != (x1, y1):
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy
        cells.append((x0, y0))
    return cells

def dg_clear_shot(m):
    if dg.get("battle"):
        return True  # on the battlefield arrows and spells arc over the lines
    for c in dg_line((dg["px"], dg["py"]), (m["x"], m["y"]))[:-1]:
        if not dg["grid"][c[1]][c[0]] or dg_monster_at(*c):
            return False
    return True

def dg_pick_target(adjacent=False, rng=None):
    """The clicked target if it is valid, otherwise the nearest valid enemy."""
    px, py = dg["px"], dg["py"]
    cands = [m for m in dg["monsters"] if dg_visible(m["x"], m["y"])]
    if adjacent:
        cands = [m for m in cands if abs(m["x"] - px) + abs(m["y"] - py) == 1]
    else:
        cands = [m for m in cands if math.hypot(m["x"] - px, m["y"] - py) <= rng + 0.01 and dg_clear_shot(m)]
    if dg["target"] in cands:
        return dg["target"]
    return min(cands, key=lambda m: math.hypot(m["x"] - px, m["y"] - py)) if cands else None

# ----- Damage -----
def dg_hit(m, dmg, crit=False, color=WHITE):
    if m.get("marked"):
        dmg = int(dmg * 1.5)
    m["hp"] -= dmg
    m["hit_t"] = now()
    dg_float(m["x"], m["y"], f"-{dmg}{'!' if crit else ''}", (255, 230, 120) if crit else color)
    if m["hp"] <= 0:
        dg_kill(m)
        return True
    return False

def dg_weapon_hit(m, mult):
    """Sword or arrow damage: attack x mult, minus the monster's defence. Can crit."""
    _, atk, _ = dg_hero_stats()
    dmg = max(1, int(atk * mult * (1.3 if dg.get("rally") else 1.0)) + random.randint(-1, 2) - m["def"])
    crit = dg.pop("sure_crit", False) or random.random() < 0.1 + talent("crit")
    if crit:
        dmg *= 3 if talent("critx") else 2
    if talent("lifesteal") and dg["hp"] > 0:
        heal = int(dmg * talent("lifesteal"))
        if heal:
            dg["hp"] = min(dg["max_hp"], dg["hp"] + heal)
    if talent("poison") and hero_class == "Archer":
        m["poison"] = (3, max(1, int(atk * 0.25)), (140, 220, 90))
    return dg_hit(m, dmg, crit)

def dg_spell_hit(m, mult, color=(255, 190, 120)):
    """Spell damage: spell power x mult, half the monster's defence. Large monsters take half."""
    dmg = max(1, int(spell_power() * mult * (1.3 if dg.get("rally") else 1.0)) + random.randint(0, 3) - m["def"] // 2)
    if m["large"]:
        dmg = max(1, dmg // 2)
    crit = random.random() < talent("spell_crit")
    if crit:
        dmg = int(dmg * 1.5)
    return dg_hit(m, dmg, crit, color=color)

def dg_kill(m):
    play_sound("kill")
    if dg.get("battle"):
        field_kill(m, by_hero=True)
        return
    if m in dg["monsters"]:
        dg["monsters"].remove(m)
    if dg["target"] is m:
        dg["target"] = None
    loot = int(m["gold"] * random.uniform(0.8, 1.3))
    dg["gold"] += loot
    note_deed("kills")
    dg["kills"] += 1
    dg["xp"] += m["xp"]
    dg_fx("burst", (m["x"], m["y"]), (m["x"], m["y"]), m["color"], 0.4, radius=0.7)
    text = f"You slay the {m['name']}! +{loot} gold, +{m['xp']} xp."
    if m["boss"]:
        dg["cleared"] = True
        text += " The Guardian falls: the dungeon is cleared! Return to the stairs up for your reward."
    if gain_hero_xp(m["xp"]):
        new_max, _, _ = dg_hero_stats()
        dg["hp"] += new_max - dg["max_hp"]
        dg["max_hp"] = new_max
        dg["max_mp"] = dg_max_mp()
        text += f" Level up: you are level {hero_level}!"
    dg_log(text)

def dg_hero_takes(m, dmg):
    """A monster's blow lands on the hero: dodge, block, mana shield, then HP."""
    px, py = dg["px"], dg["py"]
    m["lunge_t"], m["lunge"] = now(), (px - m["x"], py - m["y"])
    dodge = talent("dodge") + gear_bonus("dodge")
    if random.random() < dodge:
        dg_float(px, py, "dodge", (180, 220, 255))
        if talent("shadow"):
            dg["sure_crit"] = True
        return
    if random.random() < gear_bonus("block") + talent("block"):
        dg_float(px, py, "block", (200, 200, 220))
        return
    if dg["shield"] > 0:
        absorbed = min(dg["shield"], dmg)
        dg["shield"] -= absorbed
        dmg -= absorbed
        if absorbed:
            dg_float(px, py, f"({absorbed})", (150, 190, 255))
        if dmg <= 0:
            return
    reduce = talent("dr") + (0.5 if dg.get("bastion") else 0)
    dmg = max(1, int(dmg * (1 - min(0.8, reduce)) + 0.5))
    dg["hp"] -= dmg
    play_sound("hurt")
    dg_float(px, py, f"-{dmg}", (255, 110, 100))
    if talent("thorns") and abs(m["x"] - px) + abs(m["y"] - py) == 1 and m["hp"] > 0:
        back = max(1, int(dmg * talent("thorns")))
        dg_hit(m, back, color=(200, 200, 220))
    if dg["hp"] <= 0:
        dg_die(m)
        return
    saves = 2 if has_ability("unbreak") else 1
    if has_ability("wind") and int(dg["wind_used"]) < saves and dg["hp"] < dg["max_hp"] * 0.25:
        heal = int(dg["max_hp"] * (0.75 if has_ability("unbreak") else 0.5))
        dg["hp"] = min(dg["max_hp"], dg["hp"] + heal)
        dg["wind_used"] = int(dg["wind_used"]) + 1
        dg_float(px, py, f"+{heal}", (120, 230, 120))
        dg_log("Second Wind! You rally and recover half your health.")

# ----- Turns -----
def dg_end_turn():
    """After every hero action: cooldowns tick, mana returns, monsters act."""
    for k in list(dg["cooldowns"]):
        dg["cooldowns"][k] = max(0, dg["cooldowns"][k] - 1)
    if dg["max_mp"]:
        dg["mp"] = min(dg["max_mp"], dg["mp"] + 1 + int(talent("regen")))
    tick_conditions()
    if dg["over"]:
        return
    if dg.get("battle"):
        field_check_end()
        if not dg["over"]:
            field_round()
    else:
        dg_monsters_act()
    if dg and not dg["over"]:
        dg_update_sight()

def dg_monsters_act():
    _, _, hero_def = dg_hero_stats()
    px, py = dg["px"], dg["py"]
    for m in list(dg["monsters"]):
        if dg["over"]:
            return
        if m["stun"] > 0:
            m["stun"] -= 1
            continue
        dist = abs(m["x"] - px) + abs(m["y"] - py)
        if dist == 1:
            dg_hero_takes(m, max(1, m["atk"] + random.randint(-1, 1) - hero_def))
        elif dist <= 8:
            sx = (px > m["x"]) - (px < m["x"])
            sy = (py > m["y"]) - (py < m["y"])
            steps = [(sx, 0), (0, sy)] if abs(px - m["x"]) >= abs(py - m["y"]) else [(0, sy), (sx, 0)]
            for dx, dy in steps:
                nx, ny = m["x"] + dx, m["y"] + dy
                if (dx or dy) and dg["grid"][ny][nx] and not dg_monster_at(nx, ny) and (nx, ny) != (px, py):
                    m["x"], m["y"] = nx, ny
                    break
        elif random.random() < 0.3:
            dx, dy = random.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
            nx, ny = m["x"] + dx, m["y"] + dy
            if dg["grid"][ny][nx] and not dg_monster_at(nx, ny) and (nx, ny) != (px, py):
                m["x"], m["y"] = nx, ny

def dg_try_move(dx, dy):
    if dg is None or dg["over"]:
        return
    nx, ny = dg["px"] + dx, dg["py"] + dy
    if not (0 <= nx < DG_W and 0 <= ny < DG_H) or not dg["grid"][ny][nx]:
        return
    dg["facing"] = (dx, dy)
    m = dg_monster_at(nx, ny)
    ally = dg_ally_at(nx, ny)
    if m:
        dg["target"] = m
        dg_melee(m)
    elif ally:  # swap places with one of your own soldiers
        ally["from"], ally["move_t"] = (nx, ny), now()
        ally["x"], ally["y"] = dg["px"], dg["py"]
        dg["px"], dg["py"] = nx, ny
    else:
        dg["px"], dg["py"] = nx, ny
        dg_pickup()
        if (nx, ny) == dg["down"] and not dg["final"]:
            dg_log("Stairs down (>): press E to go deeper.")
        elif (nx, ny) == dg["up"]:
            dg_log("Stairs up (<): press E to leave with your loot.")
    dg_end_turn()

def dg_melee(m):
    """Walking into a monster: knights swing a sword; archers and mages fight poorly up close."""
    dg_pose("swing" if hero_class == "Knight" else ("stab" if hero_class == "Archer" else "staff"), (m["x"], m["y"]))
    dg_fx("slash", (m["x"], m["y"]), (m["x"], m["y"]), (235, 235, 245), 0.25)
    dg_weapon_hit(m, ARCHETYPES[hero_class]["melee"])

def dg_wait():
    if dg and not dg["over"]:
        dg_end_turn()

def dg_pickup():
    item = dg["items"].pop((dg["px"], dg["py"]), None)
    if not item:
        return
    kind, amount = item
    if kind == "potion":
        heal = max(1, int(dg["max_hp"] * 0.4))
        dg["hp"] = min(dg["max_hp"], dg["hp"] + heal)
        play_sound("heal")
        dg_float(dg["px"], dg["py"], f"+{heal} HP", (120, 230, 120))
        dg_log(f"You drink a healing potion (+{heal} HP).")
    else:
        dg["gold"] += amount
        play_sound("coin")
        dg_float(dg["px"], dg["py"], f"+{amount}g", GOLD)
        dg_log(f"You find {amount} gold{' in a chest' if kind == 'chest' else ''}.")

# ----- Abilities and spells -----
def dg_use_ability(aid):
    if dg is None or dg["over"] or aid not in class_actives():
        return
    ab = ABILITIES[aid]
    wait = dg["cooldowns"].get(aid, 0)
    if wait:
        dg_log(f"{ab['name']} is ready in {wait} turn{'s' if wait != 1 else ''}.")
        return
    cost = ability_mp(aid)
    if dg["mp"] < cost:
        dg_log(f"Not enough mana for {ab['name']} ({cost} needed).")
        return
    m = None
    if ab["target"] == "adjacent":
        m = dg_pick_target(adjacent=True)
        if m is None:
            dg_log(f"{ab['name']}: no enemy next to you.")
            return
    elif ab["target"] == "ranged":
        m = dg_pick_target(rng=4 if aid == "charge" else hero_range())
        if m is None:
            dg_log(f"{ab['name']}: no enemy in range and in sight.")
            return
    if ABILITY_EFFECTS[aid](m) is False:
        return
    dg["mp"] -= cost
    if ab["cd"]:
        dg["cooldowns"][aid] = ab["cd"] + 1  # +1: the end of this turn ticks it once
    dg_end_turn()

def _shoot(m, mult):
    dg_pose("shoot", (m["x"], m["y"]))
    dg_fx("arrow", (dg["px"], dg["py"]), (m["x"], m["y"]), (235, 225, 190), 0.22)
    return dg_weapon_hit(m, mult)

def _cast(m, mult, fx, color):
    dg_pose("cast", (m["x"], m["y"]))
    dg_fx(fx, (dg["px"], dg["py"]), (m["x"], m["y"]), color, 0.28)
    return dg_spell_hit(m, mult, color=color)

def _around(x, y, radius=1, exclude=None):
    return [o for o in list(dg["monsters"]) if o is not exclude and max(abs(o["x"] - x), abs(o["y"] - y)) <= radius]

def eff_bash(m):
    dg_pose("swing", (m["x"], m["y"]))
    dg_fx("slash", (m["x"], m["y"]), (m["x"], m["y"]), (120, 200, 255), 0.3)
    if not dg_weapon_hit(m, 1.5):
        m["stun"] = max(m["stun"], 1)
        dg_float(m["x"], m["y"] - 0.4, "stunned", (150, 200, 255))

def eff_cleave(m):
    foes = _around(dg["px"], dg["py"])
    if not foes:
        dg_log("Cleave: no enemies around you.")
        return False
    dg_pose("swing", (foes[0]["x"], foes[0]["y"]))
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (235, 235, 245), 0.3, radius=1.3)
    for o in foes:
        dg_weapon_hit(o, 1.0)

def eff_charge(m):
    goal = {(m["x"] + dx, m["y"] + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))}
    start = (dg["px"], dg["py"])
    prev, q = {start: None}, [start]
    found = start if start in goal else None
    while q and not found:
        c = q.pop(0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + dx, c[1] + dy)
            if n not in prev and dg["grid"][n[1]][n[0]] and not dg_occupied(*n):
                prev[n] = c
                if n in goal:
                    found = n
                    break
                q.append(n)
    if not found:
        dg_log("Charge: no path to that enemy.")
        return False
    path = []
    while found != start:
        path.append(found)
        found = prev[found]
    if len(path) > 4:
        dg_log("Charge: that enemy is too far to reach.")
        return False
    dest = path[0] if path else start  # already beside it: strike without moving
    if dest != start:
        dg_fx("dash", start, dest, (220, 220, 240), 0.2)
    dg["px"], dg["py"] = dest
    dg_pickup()
    dg_pose("swing", (m["x"], m["y"]))
    dg_fx("slash", (m["x"], m["y"]), (m["x"], m["y"]), (255, 220, 140), 0.3)
    dg_weapon_hit(m, 2.0)

def eff_shot(m):
    _shoot(m, 1.0)

def eff_power(m):
    _shoot(m, 2.0)

def eff_pierce(m):
    px, py = dg["px"], dg["py"]
    dx, dy = m["x"] - px, m["y"] - py
    scale = hero_range() / max(abs(dx), abs(dy))
    end = (round(px + dx * scale), round(py + dy * scale))
    dg_pose("shoot", (m["x"], m["y"]))
    hits, last = [], (m["x"], m["y"])
    for c in dg_line((px, py), end):
        if not (0 <= c[0] < DG_W and 0 <= c[1] < DG_H) or not dg["grid"][c[1]][c[0]]:
            break
        o = dg_monster_at(*c)
        if o:
            hits.append(o)
        last = c
    dg_fx("arrow", (px, py), last, (255, 235, 160), 0.25)
    for o in hits:
        dg_weapon_hit(o, 1.5)

def eff_leap(m):
    start = (dg["px"], dg["py"])
    def danger(c):
        return min([abs(o["x"] - c[0]) + abs(o["y"] - c[1]) for o in dg["monsters"]] or [99])
    seen, frontier, best = {start}, [start], start
    for _ in range(3):
        nxt = []
        for c in frontier:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if n not in seen and dg["grid"][n[1]][n[0]] and not dg_occupied(*n):
                    seen.add(n)
                    nxt.append(n)
                    if danger(n) > danger(best):
                        best = n
        frontier = nxt
    dg_fx("dash", start, best, (150, 220, 140), 0.2)
    dg["px"], dg["py"] = best
    dg_pickup()
    dg_update_sight()
    target = dg_pick_target(rng=hero_range())
    if target:
        _shoot(target, 1.0)
    else:
        dg_log("You leap clear of danger.")

def eff_spark(m):
    _cast(m, 0.75, "bolt", (140, 200, 255))

def eff_heal(m):
    pct = 0.6 if has_ability("greater") else 0.35
    heal = max(1, int(dg["max_hp"] * pct))
    dg["hp"] = min(dg["max_hp"], dg["hp"] + heal)
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("sparkle", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (120, 235, 140), 0.6)
    dg_float(dg["px"], dg["py"], f"+{heal} HP", (120, 230, 120))
    dg_log(f"You heal for {heal}.")
    play_sound("heal")

def eff_fireball(m):
    cx, cy = m["x"], m["y"]
    splash = _around(cx, cy, 1, exclude=m)
    dg_pose("cast", (cx, cy))
    dg_fx("bolt", (dg["px"], dg["py"]), (cx, cy), (255, 140, 50), 0.25, size=0.22)
    dg_fx("burst", (cx, cy), (cx, cy), (255, 120, 40), 0.45, radius=1.5)
    play_sound("boom", 0.7)
    if not dg_spell_hit(m, 1.0):
        burn(m)
    for o in splash:
        if not dg_spell_hit(o, 0.7):
            burn(o)

def eff_frost(m):
    foes = _around(dg["px"], dg["py"])
    if not foes:
        dg_log("Frost Nova: no enemies around you.")
        return False
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (150, 220, 255), 0.45, radius=1.6)
    for o in foes:
        if not dg_spell_hit(o, 0.6, color=(170, 220, 255)):
            o["stun"] = max(o["stun"], 2)

def eff_chain(m):
    others = sorted((o for o in dg["monsters"] if o is not m and math.hypot(o["x"] - m["x"], o["y"] - m["y"]) <= 3),
                    key=lambda o: math.hypot(o["x"] - m["x"], o["y"] - m["y"]))[:3]
    chain = [m] + others
    dg_pose("cast", (m["x"], m["y"]))
    points = [(dg["px"], dg["py"])] + [(o["x"], o["y"]) for o in chain]
    dg_fx("zap", points[0], points[-1], (200, 220, 255), 0.35, points=points)
    for o, mult in zip(chain, (1.0, 0.8, 0.65, 0.5)):
        dg_spell_hit(o, mult, color=(200, 220, 255))

def eff_lance(m):
    _cast(m, 1.6, "ice", (150, 230, 255))

def eff_meteor(m):
    cx, cy = m["x"], m["y"]
    dg_pose("cast", (cx, cy))
    dg_fx("meteor", (cx, cy), (cx, cy), (255, 110, 40), 0.5)
    play_sound("boom")
    for o in _around(cx, cy, 2):
        if not dg_spell_hit(o, 1.2):
            burn(o)

def eff_blink(m):
    start = (dg["px"], dg["py"])
    def danger(c):
        return min([math.hypot(o["x"] - c[0], o["y"] - c[1]) for o in dg["monsters"]] or [99])
    spots = [(xx, yy) for yy in range(DG_H) for xx in range(DG_W)
             if dg["grid"][yy][xx] and not dg_occupied(xx, yy) and 0 < math.hypot(xx - start[0], yy - start[1]) <= 4
             and (xx, yy) in dg["explored"]]
    if not spots:
        dg_log("Blink: nowhere to go.")
        return False
    dest = max(spots, key=danger)
    dg_pose("cast", dest)
    dg_fx("blink", start, dest, (190, 150, 255), 0.3)
    dg["px"], dg["py"] = dest
    dg_pickup()

def eff_manashield(m):
    dg["shield"] = spell_power() * 2
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (140, 180, 255), 0.4, radius=0.8)
    dg_log(f"A mana shield surrounds you (absorbs {dg['shield']}).")

def eff_bastion(m):
    dg["bastion"] = 4  # the end of this turn ticks it once: 3 turns of cover
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (200, 210, 240), 0.45, radius=0.9)
    dg_float(dg["px"], dg["py"] - 0.4, "BASTION", (200, 210, 240))
    dg_log("You brace behind your shield: half damage for 3 turns.")

def eff_whirl(m):
    foes = _around(dg["px"], dg["py"], 2)
    if not foes:
        dg_log("Whirlwind: no enemies within reach.")
        return False
    dg_pose("swing", (foes[0]["x"], foes[0]["y"]))
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (235, 235, 245), 0.4, radius=2.4)
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (255, 220, 140), 0.3, radius=1.4)
    for o in foes:
        dg_weapon_hit(o, 1.5)

def eff_warcry(m):
    dg["rally"] = 4
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), GOLD, 0.6, radius=3.2)
    dg_float(dg["px"], dg["py"] - 0.4, "FOR GLORY!", GOLD)
    dg_log("Your battle cry rings out: you" + (" and your soldiers" if dg.get("battle") else "") +
           " strike 30% harder for 3 turns.")

def eff_storm(m):
    cx, cy = m["x"], m["y"]
    dg_pose("shoot", (cx, cy))
    foes = _around(cx, cy, 2)
    for k, o in enumerate(foes[:8]):
        dg_fx("arrow", (dg["px"], dg["py"]), (o["x"], o["y"]), (235, 225, 190), 0.22 + 0.04 * k)
    dg_fx("burst", (cx, cy), (cx, cy), (235, 225, 190), 0.45, radius=2.2)
    for o in foes:
        dg_weapon_hit(o, 1.2)

def eff_volley(m):
    targets = [m] + sorted((o for o in dg["monsters"] if o is not m and dg_visible(o["x"], o["y"])
                            and math.hypot(o["x"] - dg["px"], o["y"] - dg["py"]) <= hero_range() + 0.01
                            and dg_clear_shot(o)),
                           key=lambda o: math.hypot(o["x"] - dg["px"], o["y"] - dg["py"]))[:2]
    for o in targets:
        _shoot(o, 1.0)

def eff_mark(m):
    m["marked"] = 5
    dg_pose("shoot", (m["x"], m["y"]))
    dg_fx("arrow", (dg["px"], dg["py"]), (m["x"], m["y"]), (255, 120, 90), 0.22)
    dg_float(m["x"], m["y"] - 0.4, "MARKED", (255, 140, 100))
    dg_log(f"The {m['name']} is marked: it takes 50% more damage for 4 turns.")

def eff_inferno(m):
    foes = [o for o in list(dg["monsters"]) if math.hypot(o["x"] - dg["px"], o["y"] - dg["py"]) <= 3.01]
    if not foes:
        dg_log("Inferno: no enemies within 3 tiles.")
        return False
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("burst", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (255, 110, 40), 0.6, radius=3.3)
    play_sound("boom")
    for o in foes:
        if not dg_spell_hit(o, 0.9):
            burn(o)

def eff_timewarp(m):
    foes = [o for o in list(dg["monsters"]) if math.hypot(o["x"] - dg["px"], o["y"] - dg["py"]) <= 4.01]
    if not foes:
        dg_log("Time Warp: no enemies within 4 tiles.")
        return False
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("ring", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (190, 150, 255), 0.7, radius=4.2)
    for o in foes:
        o["stun"] = max(o["stun"], 2)
        dg_float(o["x"], o["y"] - 0.4, "frozen", (190, 170, 255))
    dg_log(f"Time stands still for {len(foes)} enem{'y' if len(foes) == 1 else 'ies'}.")

def eff_bless(m):
    heal = max(1, int(dg["max_hp"] * 0.15))
    dg["hp"] = min(dg["max_hp"], dg["hp"] + heal)
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("sparkle", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (255, 240, 150), 0.7)
    dg_float(dg["px"], dg["py"], f"+{heal}", (120, 230, 120))
    blessed = 0
    for t in dg.get("allies", []):
        if math.hypot(t["x"] - dg["px"], t["y"] - dg["py"]) <= 3.01 and t["hp"] < t["max_hp"]:
            amount = max(1, int(t["max_hp"] * 0.25))
            t["hp"] = min(t["max_hp"], t["hp"] + amount)
            dg_fx("sparkle", (t["x"], t["y"]), (t["x"], t["y"]), (255, 240, 150), 0.6)
            dg_float(t["x"], t["y"], f"+{amount}", (120, 230, 120))
            blessed += 1
    dg_log(f"A blessing heals you for {heal}" + (f" and {blessed} of your figures." if blessed else "."))

def eff_thunder(m):
    others = [o for o in dg["monsters"] if o is not m
              and math.hypot(o["x"] - dg["px"], o["y"] - dg["py"]) <= hero_range() + 0.01]
    random.shuffle(others)
    targets = [m] + others[:2]
    dg_pose("cast", (m["x"], m["y"]))
    for o in targets:
        dg_fx("zap", (o["x"], o["y"] - 3), (o["x"], o["y"]), (220, 230, 255), 0.35,
              points=[(o["x"], o["y"] - 3), (o["x"], o["y"])])
    for o in targets:
        dg_spell_hit(o, 1.3, color=(220, 230, 255))

def eff_renew(m):
    heal = max(1, int(dg["max_hp"] * 0.5))
    dg["hp"] = min(dg["max_hp"], dg["hp"] + heal)
    dg_pose("cast", (dg["px"], dg["py"] - 1))
    dg_fx("sparkle", (dg["px"], dg["py"]), (dg["px"], dg["py"]), (120, 235, 140), 0.7)
    dg_float(dg["px"], dg["py"], f"+{heal} HP", (120, 230, 120))
    dg_log(f"Renewal restores {heal} health.")

def burn(m):
    """Ignite: burning for 3 turns at a quarter of your spell power."""
    if talent("burn"):
        m["poison"] = (3, max(1, int(spell_power() * 0.25)), (255, 140, 60))

def tick_conditions():
    """Each turn: poison and burning hurt, marks and hero buffs wear off."""
    for m in list(dg["monsters"]):
        if m.get("poison"):
            turns, dmg, color = m["poison"]
            m["poison"] = (turns - 1, dmg, color) if turns > 1 else None
            dg_hit(m, dmg, color=color)
        if m.get("marked"):
            m["marked"] -= 1
    for key in ("rally", "bastion"):
        if dg.get(key):
            dg[key] -= 1

ABILITY_EFFECTS = {"bastion": eff_bastion, "whirl": eff_whirl, "warcry": eff_warcry, "storm": eff_storm,
                   "volley": eff_volley, "mark": eff_mark, "inferno": eff_inferno, "timewarp": eff_timewarp,
                   "bless": eff_bless, "thunder": eff_thunder, "renew": eff_renew, "bash": eff_bash, "cleave": eff_cleave, "charge": eff_charge, "shot": eff_shot,
                   "power": eff_power, "pierce": eff_pierce, "leap": eff_leap, "spark": eff_spark,
                   "heal": eff_heal, "fireball": eff_fireball, "frost": eff_frost, "chain": eff_chain,
                   "lance": eff_lance, "meteor": eff_meteor, "blink": eff_blink, "manashield": eff_manashield}

# ----- Stairs, death, leaving -----
def dg_die(killer):
    if dg.get("battle"):
        field_hero_down()
        return
    dg["hp"] = 0
    dg["over"] = True
    dg["dead"] = True
    dg["lost"] = dg["gold"]
    dg["gold"] = 0
    dg_log(f"The {killer['name']} strikes you down. The town watch drags you out; your {dg['lost']} gold is lost.")

def dg_use_stairs():
    if dg is None or dg["over"]:
        return
    if dg.get("battle"):
        dg_wait()
        return
    here = (dg["px"], dg["py"])
    if here == dg["up"]:
        dg_leave()
    elif here == dg["down"] and not dg["final"]:
        dg["floor"] += 1
        dg["deepest"] = max(dg["deepest"], dg["floor"])
        dg_new_floor()
        play_sound("gate", 0.7)
        extra = " The Guardian waits on this floor!" if dg["final"] else ""
        dg_log(f"You descend to floor {dg['floor']} of {dg['floors']}.{extra}")
    else:
        dg_log("Stand on the stairs to use them: < to leave, > to go deeper.")

def dg_leave(flee=False):
    """Leave the dungeon. Fleeing (not on the stairs up) drops the gold you carry."""
    global gold, view_mode, dg, message
    if dg is None:
        return
    name = PROVINCE_NAMES[dg["pid"]]
    if dg.get("dead"):
        summary = f"You wake in {name} with nothing but bruises. Lost {dg['lost']} gold; kept {dg['xp']} xp."
    elif flee:
        summary = f"You flee the dungeon, dropping {dg['gold']} gold. Kept {dg['xp']} xp."
    else:
        bonus = 0
        if dg["cleared"]:
            note_deed("dungeons")
            bonus = int(60 * DUNGEON_RANKS[dg["rank"]]["loot"] * dg["floors"])
            dungeon_gates.pop(dg["pid"], None)
            pending_news.append(f"A hero clears the {dg['rank']}-rank dungeon beneath {name}; the gate seals.")
        gold += dg["gold"] + bonus
        if dg["gold"] + bonus:
            play_sound("coin")
        summary = (f"You escape with {dg['gold']} gold" + (f" + {bonus} clearing bonus" if bonus else "") +
                   f" and {dg['xp']} xp ({dg['kills']} kills, floor {dg['deepest']}/{dg['floors']}).")
    dg = None
    view_mode = "city"
    message = summary

# ----- Input -----
def dungeon_geometry():
    ts = int(min((VIEW_W - 40) / DG_W, (SCREEN_H - 150) / DG_H))
    ox = (VIEW_W - ts * DG_W) // 2
    oy = 90 + ((SCREEN_H - 150) - ts * DG_H) // 2
    return ts, ox, oy

def ability_for_key(event):
    letter = (event.unicode or "").upper()
    actives = class_actives()
    for aid in actives:
        if ABILITIES[aid]["key"] == letter:
            return aid
    if letter.isdigit() and letter != "0" and int(letter) <= len(actives):
        return actives[int(letter) - 1]
    return None

def handle_dungeon_key(event):
    if dg is None:
        return
    if dg["over"]:
        if event.key in (pygame.K_RETURN, pygame.K_e, pygame.K_ESCAPE, pygame.K_SPACE):
            dg_leave()
        return
    moves = {pygame.K_UP: (0, -1), pygame.K_w: (0, -1), pygame.K_DOWN: (0, 1), pygame.K_s: (0, 1),
             pygame.K_LEFT: (-1, 0), pygame.K_a: (-1, 0), pygame.K_RIGHT: (1, 0), pygame.K_d: (1, 0)}
    if event.key in moves:
        dg_try_move(*moves[event.key])
    elif event.key == pygame.K_SPACE:
        dg_wait()
    elif event.key in (pygame.K_e, pygame.K_RETURN):
        dg_use_stairs()
    elif event.key == pygame.K_ESCAPE:
        dg_log("To leave, stand on the stairs up (<) and press E, or press FLEE to drop your loot and run.")
    else:
        aid = ability_for_key(event)
        if aid:
            dg_use_ability(aid)

def dungeon_click(pos):
    if dg is None:
        return
    if dg["over"]:
        dg_leave()
        return
    ts, ox, oy = dungeon_geometry()
    tx, ty = (pos[0] - ox) // ts, (pos[1] - oy) // ts
    m = dg_monster_at(tx, ty) if dg_visible(tx, ty) else None
    if m:
        dg["target"] = m
        primary = next((a for a in ARCHETYPES[hero_class]["kit"] if ABILITIES[a]["target"] == "ranged"), None)
        if primary and math.hypot(m["x"] - dg["px"], m["y"] - dg["py"]) <= hero_range() + 0.01 and dg_clear_shot(m):
            dg_use_ability(primary)
            return
    dx, dy = tx - dg["px"], ty - dg["py"]
    if dx == 0 and dy == 0:
        dg_use_stairs()
    elif abs(dx) >= abs(dy):
        dg_try_move((dx > 0) - (dx < 0), 0)
    else:
        dg_try_move(0, (dy > 0) - (dy < 0))

# ----- Drawing -----
def draw_dg_humanoid(surface, cx, cy, ts, body, head, size=1.0, weapon=True, crown=False):
    s = ts / 40 * size
    pygame.draw.ellipse(surface, (16, 14, 18), (cx - 10 * s, cy + 11 * s, 20 * s, 6 * s))
    pygame.draw.line(surface, (40, 34, 30), (cx - 3 * s, cy + 4 * s), (cx - 4 * s, cy + 13 * s), max(2, int(2 * s)))
    pygame.draw.line(surface, (40, 34, 30), (cx + 3 * s, cy + 4 * s), (cx + 4 * s, cy + 13 * s), max(2, int(2 * s)))
    pygame.draw.rect(surface, body, (cx - 6 * s, cy - 6 * s, 12 * s, 12 * s), border_radius=max(1, int(2 * s)))
    pygame.draw.circle(surface, head, (int(cx), int(cy - 10 * s)), max(3, int(5 * s)))
    pygame.draw.circle(surface, (20, 16, 16), (int(cx - 2 * s), int(cy - 11 * s)), max(1, int(1.2 * s)))
    pygame.draw.circle(surface, (20, 16, 16), (int(cx + 2 * s), int(cy - 11 * s)), max(1, int(1.2 * s)))
    if crown:
        pygame.draw.polygon(surface, GOLD, [(cx - 5 * s, cy - 14 * s), (cx - 5 * s, cy - 19 * s), (cx - 2 * s, cy - 16 * s),
                                            (cx, cy - 20 * s), (cx + 2 * s, cy - 16 * s), (cx + 5 * s, cy - 19 * s),
                                            (cx + 5 * s, cy - 14 * s)])
    if weapon:
        pygame.draw.line(surface, (200, 200, 210), (cx + 8 * s, cy + 2 * s), (cx + 14 * s, cy - 12 * s), max(2, int(2 * s)))

def draw_dg_monster(surface, m, cx, cy, ts):
    t = now()
    # Lunge toward the hero when attacking, shake when hit.
    lu = (t - m["lunge_t"]) / 0.18
    if 0 <= lu < 1:
        k = math.sin(math.pi * lu) * ts * 0.25
        n = math.hypot(*m["lunge"]) or 1
        cx += m["lunge"][0] / n * k
        cy += m["lunge"][1] / n * k
    hu = (t - m["hit_t"]) / 0.18
    if 0 <= hu < 1:
        cx += math.sin(hu * 40) * ts * 0.06
    s = ts / 40 * (1.3 if m["large"] else 1.0)
    c = m["color"]
    kind = m["kind"]
    if kind == "Giant Rat":
        pygame.draw.line(surface, (190, 150, 140), (cx + 8 * s, cy + 6 * s), (cx + 16 * s, cy + 2 * s), max(1, int(2 * s)))
        pygame.draw.ellipse(surface, c, (cx - 10 * s, cy - 2 * s, 20 * s, 12 * s))
        pygame.draw.circle(surface, c, (int(cx - 10 * s), int(cy + 2 * s)), max(3, int(5 * s)))
        pygame.draw.circle(surface, (230, 60, 60), (int(cx - 12 * s), int(cy)), max(1, int(1.5 * s)))
    elif kind == "Slime":
        pygame.draw.ellipse(surface, c, (cx - 12 * s, cy - 6 * s, 24 * s, 20 * s))
        pygame.draw.rect(surface, c, (cx - 12 * s, cy + 4 * s, 24 * s, 8 * s))
        pygame.draw.ellipse(surface, blend(c, WHITE, 0.5), (cx - 6 * s, cy - 3 * s, 6 * s, 4 * s))
        for ex in (-4, 4):
            pygame.draw.circle(surface, (20, 30, 20), (int(cx + ex * s), int(cy + 2 * s)), max(1, int(2 * s)))
    elif kind == "Wraith":
        pts = [(cx - 10 * s, cy + 12 * s), (cx - 11 * s, cy - 6 * s), (cx, cy - 16 * s), (cx + 11 * s, cy - 6 * s),
               (cx + 10 * s, cy + 12 * s), (cx + 5 * s, cy + 7 * s), (cx, cy + 12 * s), (cx - 5 * s, cy + 7 * s)]
        pygame.draw.polygon(surface, c, pts)
        for ex in (-4, 4):
            pygame.draw.circle(surface, (120, 230, 255), (int(cx + ex * s), int(cy - 6 * s)), max(1, int(2 * s)))
    else:
        head = {"Skeleton": (240, 238, 225), "Ghoul": (150, 170, 150), "Troll": (130, 160, 110),
                "Guardian": shade(c, 0.6)}.get(kind, blend(c, (230, 200, 170), 0.5))
        size = (1.3 if m["large"] else 1.0) * (1.15 if m["boss"] else 1.0)
        draw_dg_humanoid(surface, cx, cy, ts, c, head, size, crown=m["boss"])
    if 0 <= hu < 1:
        flash = pygame.Surface((ts, ts), pygame.SRCALPHA)
        pygame.draw.circle(flash, (255, 255, 255, int(120 * (1 - hu))), (ts // 2, ts // 2), ts // 2 - 2)
        surface.blit(flash, (cx - ts / 2, cy - ts / 2))
    if m["stun"]:
        draw_centered("*", SMALL, (150, 210, 255), cx + ts * 0.3, cy - ts * 0.45)
    bw = ts * 0.8
    pygame.draw.rect(surface, (40, 20, 20), (cx - bw / 2, cy - ts * 0.58, bw, 4))
    pygame.draw.rect(surface, (220, 70, 60), (cx - bw / 2, cy - ts * 0.58, bw * max(0, m["hp"]) / m["max_hp"], 4))

def draw_dg_hero(surface, cx, cy, ts):
    """The hero, by class, in an idle stance or mid-attack: sword swing, bow draw, spell cast."""
    s = ts / 40
    color = ARCHETYPES[hero_class]["color"]
    anim = dg.get("hero_anim")
    t = now()
    u = (t - anim["t"]) / 0.3 if anim else 9
    fx_dir = dg["facing"]
    if anim and u < 1:
        fx_dir = (anim["to"][0] - dg["px"], anim["to"][1] - dg["py"]) or fx_dir
    n = math.hypot(*fx_dir) or 1
    dx, dy = fx_dir[0] / n, fx_dir[1] / n
    side = 1 if dx >= 0 else -1
    if anim and u < 1 and anim["kind"] in ("swing", "stab", "staff"):
        k = math.sin(math.pi * u) * ts * 0.12  # step into the blow
        cx += dx * k
        cy += dy * k
    pygame.draw.ellipse(surface, (16, 14, 18), (cx - 10 * s, cy + 11 * s, 20 * s, 6 * s))
    for lx in (-3, 3):
        pygame.draw.line(surface, (50, 42, 36), (cx + lx * s, cy + 4 * s), (cx + (lx * 1.3) * s, cy + 13 * s), max(2, int(2 * s)))
    hand = (cx + 7 * s * side, cy - 1 * s)
    if hero_class == "Knight":
        pygame.draw.rect(surface, (150, 156, 170), (cx - 7 * s, cy - 7 * s, 14 * s, 13 * s), border_radius=max(1, int(2 * s)))
        pygame.draw.line(surface, (110, 115, 130), (cx, cy - 7 * s), (cx, cy + 6 * s), max(1, int(s)))
        pygame.draw.circle(surface, (170, 175, 190), (int(cx), int(cy - 11 * s)), max(3, int(5.5 * s)))
        pygame.draw.line(surface, (40, 40, 50), (cx - 3 * s, cy - 11 * s), (cx + 3 * s, cy - 11 * s), max(1, int(1.5 * s)))
        shield = pygame.Rect(0, 0, 9 * s, 12 * s)
        shield.center = (cx - 7 * s * side, cy)
        pygame.draw.rect(surface, FACTION_COLORS[PLAYER], shield, border_radius=max(1, int(3 * s)))
        pygame.draw.rect(surface, (230, 230, 240), shield, max(1, int(s)), border_radius=max(1, int(3 * s)))
        # Sword: rests raised; a swing sweeps it across the target direction.
        base = math.atan2(dy, dx)
        if anim and u < 1 and anim["kind"] == "swing":
            ang = base - 1.3 + 2.6 * ease_in_out(u)
        else:
            ang = -math.pi / 2 + 0.5 * side
        tip = (hand[0] + math.cos(ang) * 17 * s, hand[1] + math.sin(ang) * 17 * s)
        pygame.draw.line(surface, (225, 228, 238), hand, tip, max(2, int(2.6 * s)))
        guard = (math.cos(ang + math.pi / 2) * 3.5 * s, math.sin(ang + math.pi / 2) * 3.5 * s)
        pygame.draw.line(surface, (200, 160, 60), (hand[0] - guard[0], hand[1] - guard[1]),
                         (hand[0] + guard[0], hand[1] + guard[1]), max(2, int(2 * s)))
    elif hero_class == "Archer":
        pygame.draw.rect(surface, (70, 128, 70), (cx - 6 * s, cy - 6 * s, 12 * s, 12 * s), border_radius=max(1, int(2 * s)))
        pygame.draw.circle(surface, (226, 204, 168), (int(cx), int(cy - 10 * s)), max(3, int(4.5 * s)))
        pygame.draw.polygon(surface, (60, 110, 60), [(cx - 6 * s, cy - 9 * s), (cx, cy - 17 * s), (cx + 6 * s, cy - 9 * s)])
        # Bow: held toward the facing; drawn back while aiming, released as the arrow flies.
        drawn = anim is not None and anim["kind"] == "shoot" and u < 0.55
        px_, py_ = -dy, dx
        center = (cx + dx * 9 * s, cy - 2 * s + dy * 9 * s)
        curve = []
        for i in range(9):
            v = -1 + i / 4
            bulge = (1 - v * v) * 4 * s
            curve.append((center[0] + px_ * v * 11 * s + dx * bulge, center[1] + py_ * v * 11 * s + dy * bulge))
        pygame.draw.lines(surface, (130, 85, 45), False, curve, max(2, int(2.2 * s)))
        pull = 7 * s if drawn else 0
        nock = (center[0] - dx * pull, center[1] - dy * pull)
        pygame.draw.line(surface, (230, 230, 220), curve[0], nock, 1)
        pygame.draw.line(surface, (230, 230, 220), curve[-1], nock, 1)
        if drawn:
            pygame.draw.line(surface, (210, 190, 150), nock, (center[0] + dx * 9 * s, center[1] + dy * 9 * s), max(1, int(1.5 * s)))
        elif anim and anim["kind"] == "stab" and u < 1:
            pygame.draw.line(surface, (210, 210, 220), hand, (hand[0] + dx * 10 * s, hand[1] + dy * 10 * s), max(2, int(2 * s)))
    else:  # Mage
        pygame.draw.polygon(surface, (110, 70, 170), [(cx - 8 * s, cy + 8 * s), (cx, cy - 8 * s), (cx + 8 * s, cy + 8 * s)])
        pygame.draw.circle(surface, (226, 204, 168), (int(cx), int(cy - 10 * s)), max(3, int(4.5 * s)))
        pygame.draw.polygon(surface, (90, 55, 150), [(cx - 7 * s, cy - 11 * s), (cx + 1 * s, cy - 24 * s), (cx + 7 * s, cy - 11 * s)])
        casting = anim is not None and anim["kind"] in ("cast", "staff") and u < 1
        lift = math.sin(math.pi * min(1, u)) * 6 * s if casting else 0
        top = (hand[0], hand[1] - 16 * s - lift)
        pygame.draw.line(surface, (120, 85, 50), (hand[0], hand[1] + 9 * s), top, max(2, int(2 * s)))
        glow = 3.5 * s + (3 * s * math.sin(math.pi * min(1, u)) if casting else math.sin(t * 4) * 0.6 * s)
        pygame.draw.circle(surface, (150, 200, 255), (int(top[0]), int(top[1])), max(2, int(glow)))
        pygame.draw.circle(surface, (235, 245, 255), (int(top[0]), int(top[1])), max(1, int(glow * 0.45)))
    if dg["shield"] > 0:
        ring = pygame.Surface((int(ts * 1.2), int(ts * 1.2)), pygame.SRCALPHA)
        pygame.draw.circle(ring, (140, 180, 255, 70), (ring.get_width() // 2, ring.get_height() // 2), int(ts * 0.55))
        pygame.draw.circle(ring, (170, 200, 255, 160), (ring.get_width() // 2, ring.get_height() // 2), int(ts * 0.55), 2)
        surface.blit(ring, (cx - ring.get_width() / 2, cy - ring.get_height() / 2))

def draw_dg_effects(surface, ts, ox, oy):
    t = now()
    dg["effects"] = [e for e in dg["effects"] if t - e["t"] < e["dur"]]
    def centre(p):
        return ox + p[0] * ts + ts / 2, oy + p[1] * ts + ts / 2
    for e in dg["effects"]:
        u = (t - e["t"]) / e["dur"]
        a, b = centre(e["a"]), centre(e["b"])
        col = e["color"]
        kind = e["kind"]
        if kind == "slash":
            r = pygame.Rect(0, 0, ts * 0.9, ts * 0.9)
            r.center = b
            start = -1.0 + 2.2 * u
            pygame.draw.arc(surface, col, r, start, start + 1.4, max(2, int(ts * 0.08)))
            pygame.draw.arc(surface, blend(col, WHITE, 0.5), r.inflate(-ts * 0.2, -ts * 0.2), start + 0.2, start + 1.2, 1)
        elif kind == "arrow":
            p = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
            tail = (p[0] - ux * ts * 0.4, p[1] - uy * ts * 0.4)
            pygame.draw.line(surface, (150, 110, 70), tail, p, max(2, int(ts * 0.05)))
            pygame.draw.polygon(surface, col, [p, (p[0] - ux * 6 - uy * 3, p[1] - uy * 6 + ux * 3),
                                               (p[0] - ux * 6 + uy * 3, p[1] - uy * 6 - ux * 3)])
        elif kind in ("bolt", "ice"):
            p = (a[0] + (b[0] - a[0]) * min(1, u * 1.4), a[1] + (b[1] - a[1]) * min(1, u * 1.4))
            if u * 1.4 < 1:
                if kind == "ice":
                    d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
                    ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
                    pygame.draw.line(surface, col, (p[0] - ux * ts * 0.35, p[1] - uy * ts * 0.35), p, max(3, int(ts * 0.1)))
                else:
                    rad = ts * e.get("size", 0.14)
                    pygame.draw.circle(surface, col, (int(p[0]), int(p[1])), max(3, int(rad)))
                    pygame.draw.circle(surface, WHITE, (int(p[0]), int(p[1])), max(1, int(rad * 0.45)))
            else:
                pygame.draw.circle(surface, col, (int(b[0]), int(b[1])), max(2, int(ts * 0.35 * (1 - u))), 2)
        elif kind in ("burst", "ring", "meteor"):
            if kind == "meteor" and u < 0.45:
                fall = u / 0.45
                p = (b[0] - ts * 2 * (1 - fall), b[1] - ts * 4 * (1 - fall))
                pygame.draw.circle(surface, col, (int(p[0]), int(p[1])), max(4, int(ts * 0.3)))
                pygame.draw.circle(surface, (255, 230, 150), (int(p[0]), int(p[1])), max(2, int(ts * 0.15)))
                continue
            uu = u if kind != "meteor" else (u - 0.45) / 0.55
            radius = ts * e.get("radius", 2.5 if kind == "meteor" else 1.0) * (0.3 + 0.7 * uu)
            surf = pygame.Surface((int(radius * 2 + 4), int(radius * 2 + 4)), pygame.SRCALPHA)
            centre_pt = (surf.get_width() // 2, surf.get_height() // 2)
            alpha = int(200 * (1 - uu))
            if kind != "ring":
                pygame.draw.circle(surf, (*col, alpha // 2), centre_pt, int(radius))
            pygame.draw.circle(surf, (*col, alpha), centre_pt, int(radius), max(2, int(ts * 0.06)))
            surface.blit(surf, (b[0] - centre_pt[0], b[1] - centre_pt[1]))
        elif kind == "zap":
            pts = [centre(p) for p in e["points"]]
            rng = random.Random(int(t * 30))
            for p, q in zip(pts, pts[1:]):
                jag = [p]
                for k in range(1, 5):
                    f = k / 5
                    jag.append((p[0] + (q[0] - p[0]) * f + rng.uniform(-6, 6), p[1] + (q[1] - p[1]) * f + rng.uniform(-6, 6)))
                jag.append(q)
                pygame.draw.lines(surface, col, False, jag, 2)
        elif kind == "sparkle":
            rng = random.Random(7)
            for _ in range(10):
                sx = a[0] + rng.uniform(-0.45, 0.45) * ts
                sy = a[1] + ts * 0.3 - u * ts * rng.uniform(0.6, 1.1)
                pygame.draw.circle(surface, col, (int(sx), int(sy)), max(1, int(ts * 0.05 * (1 - u) + 1)))
        elif kind == "dust":  # chunky pixel puffs where a squad set off
            px = max(2, ts // 16)
            rng = random.Random(int(e["t"] * 1000))
            for _ in range(5):
                dx, dy = rng.uniform(-0.4, 0.4), rng.uniform(0.1, 0.4)
                size = px * (1 + int(u * 2))
                c = blend(col, (60, 60, 60), u)
                surface.fill(c, (a[0] + dx * ts * (1 + u) - size / 2, a[1] + dy * ts - u * px * 3, size, size))
        elif kind == "spark":  # short rays where a blow lands
            rng = random.Random(int(e["t"] * 1000))
            for _ in range(6):
                ang = rng.uniform(0, 2 * math.pi)
                r0, r1 = ts * 0.1 * (1 + u), ts * (0.2 + 0.25 * u)
                pygame.draw.line(surface, col, (b[0] + math.cos(ang) * r0, b[1] + math.sin(ang) * r0),
                                 (b[0] + math.cos(ang) * r1, b[1] + math.sin(ang) * r1), max(1, ts // 24))
        elif kind in ("dash", "blink"):
            steps = 6
            for k in range(steps):
                f = k / steps
                p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
                alpha_r = max(1, int(ts * 0.25 * (1 - u) * (0.4 + f)))
                pygame.draw.circle(surface, col, (int(p[0]), int(p[1])), alpha_r, 1)

def draw_dungeon_view(surface):
    view = pygame.Rect(0, 0, VIEW_W, SCREEN_H)
    old_clip = surface.get_clip()
    surface.set_clip(view)
    surface.fill((8, 7, 12), view)
    ts, ox, oy = dungeon_geometry()
    grid = dg["grid"]
    for yy in range(DG_H):
        for xx in range(DG_W):
            if (xx, yy) not in dg["explored"]:
                continue
            r = pygame.Rect(ox + xx * ts, oy + yy * ts, ts, ts)
            dim = 1.0 if dg_visible(xx, yy) else 0.45
            if grid[yy][xx]:
                base = (82, 72, 66) if (xx + yy) % 2 else (76, 67, 62)
                pygame.draw.rect(surface, shade(base, dim), r)
                pygame.draw.rect(surface, shade((60, 52, 48), dim), r, 1)
            else:
                pygame.draw.rect(surface, shade((44, 40, 54), dim), r)
                pygame.draw.line(surface, shade((70, 64, 82), dim), r.topleft, r.topright, 2)
    stairs = [(dg["up"], True)] + ([] if dg["final"] else [(dg["down"], False)])
    for (sx, sy), up in stairs:
        if (sx, sy) in dg["explored"]:
            r = pygame.Rect(ox + sx * ts, oy + sy * ts, ts, ts).inflate(-ts * 0.2, -ts * 0.2)
            pygame.draw.rect(surface, (150, 140, 110) if up else (20, 16, 22), r, border_radius=3)
            for k in range(4):
                yk = r.y + r.h * (k + 1) / 5
                pygame.draw.line(surface, (90, 80, 60) if up else (90, 84, 100), (r.x + 3, yk), (r.right - 3, yk), 2)
            draw_centered("<" if up else ">", SMALL, (40, 30, 20) if up else (230, 220, 240), r.centerx, r.centery)
    for (ix, iy), (kind, _) in dg["items"].items():
        if (ix, iy) not in dg["explored"]:
            continue
        cx, cy = ox + ix * ts + ts // 2, oy + iy * ts + ts // 2
        s = ts / 40
        if kind == "gold":
            for ddx, ddy in ((-4, 3), (3, 4), (0, -1)):
                pygame.draw.circle(surface, GOLD, (int(cx + ddx * s), int(cy + ddy * s)), max(2, int(4 * s)))
                pygame.draw.circle(surface, (150, 110, 30), (int(cx + ddx * s), int(cy + ddy * s)), max(2, int(4 * s)), 1)
        elif kind == "potion":
            pygame.draw.circle(surface, (210, 50, 70), (int(cx), int(cy + 3 * s)), max(3, int(7 * s)))
            pygame.draw.rect(surface, (200, 200, 210), (cx - 2 * s, cy - 9 * s, 4 * s, 6 * s))
        else:
            box = pygame.Rect(0, 0, 22 * s, 15 * s)
            box.center = (cx, cy + 2 * s)
            pygame.draw.rect(surface, (120, 76, 40), box, border_radius=3)
            pygame.draw.rect(surface, GOLD, box, max(1, int(2 * s)), border_radius=3)
            pygame.draw.line(surface, GOLD, (box.x, box.y + box.h * 0.4), (box.right, box.y + box.h * 0.4), max(1, int(2 * s)))
    for m in dg["monsters"]:
        if dg_visible(m["x"], m["y"]):
            mx, my = ox + m["x"] * ts + ts // 2, oy + m["y"] * ts + ts // 2
            draw_dg_monster(surface, m, mx, my, ts)
            if m is dg["target"]:
                r = pygame.Rect(0, 0, ts - 4, ts - 4)
                r.center = (mx, my)
                for corner in ((r.left, r.top, 1, 1), (r.right, r.top, -1, 1), (r.left, r.bottom, 1, -1), (r.right, r.bottom, -1, -1)):
                    x0, y0, sx, sy = corner
                    pygame.draw.line(surface, GOLD, (x0, y0), (x0 + sx * ts * 0.25, y0), 2)
                    pygame.draw.line(surface, GOLD, (x0, y0), (x0, y0 + sy * ts * 0.25), 2)
    if not dg.get("dead"):
        draw_dg_hero(surface, ox + dg["px"] * ts + ts // 2, oy + dg["py"] * ts + ts // 2, ts)
    draw_dg_effects(surface, ts, ox, oy)
    t = now()
    dg["floats"] = [f for f in dg["floats"] if t - f["t"] < 0.9]
    for f in dg["floats"]:
        u = (t - f["t"]) / 0.9
        draw_popup_text(surface, f["text"], SMALL, f["color"], ox + f["x"] * ts + ts // 2,
                        oy + f["y"] * ts + ts * 0.1 - 22 * u, int(255 * (1 - u)), plate=False)
    rank = DUNGEON_RANKS[dg["rank"]]
    draw_text(surface, f"{dg['rank']}-rank {dg['trait']}", TITLE, rank["color"], (24, 18))
    title_w = TITLE.size(f"{dg['rank']}-rank {dg['trait']}")[0]
    draw_text(surface, f"  beneath {PROVINCE_NAMES[dg['pid']]}  -  Floor {dg['floor']}/{dg['floors']}", TITLE, GOLD,
              (24 + title_w, 18))
    keys = "  ".join(f"{ABILITIES[a]['key']}: {ABILITIES[a]['name']}" for a in class_actives()[:4])
    draw_text(surface, f"Arrows/WASD: move & melee   Space: wait   E: stairs   {keys}", SMALL, MUTED, (24, 52))
    if dg["over"]:
        draw_popup_text(surface, "YOU HAVE FALLEN", BIG, DEFEAT_RED, VIEW_W / 2, SCREEN_H / 2 - 20, 255)
        draw_popup_text(surface, "Click or press Enter to return to town", SMALL, WHITE, VIEW_W / 2, SCREEN_H / 2 + 30, 255)
    surface.set_clip(old_clip)

def draw_dungeon_sidebar():
    x = VIEW_W + 18
    w = SIDEBAR_W - 36
    draw_sidebar_header(x)
    max_hp, atk, dfn = dg_hero_stats()
    y = 188
    rank = DUNGEON_RANKS[dg["rank"]]
    draw_text(screen, f"{dg['rank']}-RANK {dg['trait'].upper()} DUNGEON", TINY, rank["color"], (x, y))
    y += 14
    draw_text(screen, f"Floor {dg['floor']}/{dg['floors']}", FONT, GOLD, (x, y))
    who = f"{hero_class} Lv{hero_level}"
    draw_text(screen, who, SMALL, ARCHETYPES[hero_class]["color"], (x + w - SMALL.size(who)[0], y + 3))
    y += 26
    for label, val, top, col, back in (("HP", max(0, dg["hp"]), dg["max_hp"], (200, 60, 60), (50, 24, 24)),
                                       ("MP", dg["mp"], dg["max_mp"], (80, 120, 230), (24, 30, 60))):
        if not top:
            continue
        bar = pygame.Rect(x, y, w, 14)
        pygame.draw.rect(screen, back, bar, border_radius=4)
        fill = bar.copy()
        fill.w = int(bar.w * val / top)
        if fill.w:
            pygame.draw.rect(screen, col, fill, border_radius=4)
        extra = f"  +{dg['shield']} shield" if label == "HP" and dg["shield"] else ""
        draw_centered(f"{label} {val} / {top}{extra}", TINY, WHITE, bar.centerx, bar.centery)
        y += 18
    y += 2
    for label, value, color in (("Attack / Defence", f"{atk} / {dfn}", WHITE),
                                ("Spell power" if dg["max_mp"] else "Range", str(spell_power()) if dg["max_mp"] else
                                 ("melee" if hero_range() <= 1 else f"{hero_range()} tiles"), WHITE),
                                ("Gold carried", f"{dg['gold']:,}", GOLD),
                                ("Kills / xp", f"{dg['kills']} / {dg['xp']}", WHITE)):
        draw_text(screen, label, SMALL, MUTED, (x, y))
        draw_text(screen, value, SMALL, color, (x + w - SMALL.size(value)[0], y))
        y += 18
    y += 6
    draw_text(screen, "ABILITIES  (press the key, or click)", TINY, MUTED, (x, y))
    y += 14
    for i, aid in enumerate(class_actives()):
        ab = ABILITIES[aid]
        cd = dg["cooldowns"].get(aid, 0)
        cost = ability_mp(aid)
        ok = not dg["over"] and cd == 0 and dg["mp"] >= cost
        rect = pygame.Rect(x + (i % 2) * 134, y + (i // 2) * 28, 130, 24)
        ui_button(f"[{ab['key']}] {ab['name']}", rect, (70, 70, 110) if ab["fx"] != "melee" else (80, 70, 60),
                  lambda a=aid: dg_use_ability(a), enabled=ok)
        status = f"{cd}t" if cd else (f"{cost}mp" if cost else "")
        if status:
            draw_text(screen, status, TINY, (255, 200, 120), (rect.right - TINY.size(status)[0] - 3, rect.y - 1))
    y += ((len(class_actives()) + 1) // 2) * 28 + 6
    here = (dg["px"], dg["py"])
    if dg["over"]:
        ui_button("RETURN TO TOWN", (x, y, w, 30), (64, 78, 96), dg_leave)
    else:
        ui_button("DESCEND  (E on >)", (x, y, w, 26), (80, 60, 110), dg_use_stairs,
                  enabled=here == dg["down"] and not dg["final"])
        y += 30
        ui_button("LEAVE WITH LOOT  (E on <)", (x, y, w, 26), (64, 111, 79), dg_use_stairs, enabled=here == dg["up"])
        y += 30
        ui_button("FLEE  (drop your gold)", (x, y, w, 26), (120, 60, 60), lambda: dg_leave(flee=True))
    msg_y = SCREEN_H - 100
    draw_text(screen, "LOG", TINY, MUTED, (x, msg_y))
    wrap_text(screen, message, SMALL, WHITE, pygame.Rect(x, msg_y + 16, w, 80))

# ------------------------- Army composition: matchups and combined arms -------------------------
# How hard each soldier type hits each other type (attacker row, defender column). Spears stop
# horses, horses ride down archers and mages, arrows and spells cut through infantry but glance
# off plate, and engineers' pikes and crossbows break knights. Every battle uses this: auto-resolved
# battles weigh both armies' make-up, and on the battle grid each figure's blows are multiplied.
MATCHUP = {
    "Infantry":  {"Infantry": 1.0, "Cavalry": 1.3, "Archers": 1.1, "Knights": 0.75, "Mages": 1.0, "Engineers": 1.1},
    "Cavalry":   {"Infantry": 0.75, "Cavalry": 1.0, "Archers": 1.4, "Knights": 0.85, "Mages": 1.35, "Engineers": 1.2},
    "Archers":   {"Infantry": 1.25, "Cavalry": 0.9, "Archers": 1.0, "Knights": 0.6, "Mages": 1.15, "Engineers": 1.1},
    "Knights":   {"Infantry": 1.3, "Cavalry": 1.0, "Archers": 1.2, "Knights": 1.0, "Mages": 1.0, "Engineers": 0.8},
    "Mages":     {"Infantry": 1.4, "Cavalry": 0.85, "Archers": 1.2, "Knights": 0.6, "Mages": 1.0, "Engineers": 1.2},
    "Engineers": {"Infantry": 1.0, "Cavalry": 0.9, "Archers": 1.0, "Knights": 1.35, "Mages": 0.9, "Engineers": 1.0},
}
COMBINED_ARMS_STEP = 0.04   # bonus per soldier type beyond the second (each must be 10%+ of the army)
COMBINED_ARMS_MAX = 0.12
UNIT_SHORT = {"Infantry": "Inf", "Cavalry": "Cav", "Archers": "Arc", "Knights": "Kni", "Mages": "Mag", "Engineers": "Eng"}

def power_shares(force):
    """Share of an army's strength in each soldier type."""
    per = {u: UNIT_POWER[u] * sum(c * level_mult(i + 1) for i, c in enumerate(levels))
           for u, levels in force.items() if u in UNIT_POWER}
    total = sum(per.values())
    return {u: p / total for u, p in per.items() if p > 0} if total else {}

def matchup_mult(att, dfn):
    """How well att's soldier types fare against dfn's, weighted by strength (1.0 = even)."""
    a, d = power_shares(att), power_shares(dfn)
    if not a or not d:
        return 1.0
    return sum(sa * sum(sd * MATCHUP[u][v] for v, sd in d.items()) for u, sa in a.items())

def combined_arms(force):
    """A varied army covers its weaknesses: +4% per soldier type beyond the second, up to +12%."""
    kinds = sum(1 for s in power_shares(force).values() if s >= 0.1)
    return 1 + min(COMBINED_ARMS_MAX, COMBINED_ARMS_STEP * max(0, kinds - 2))

def composition_mult(att, dfn):
    return matchup_mult(att, dfn) * combined_arms(att)

def best_counter(dfn):
    d = power_shares(dfn)
    if not d:
        return None
    return max(MATCHUP, key=lambda u: sum(sd * MATCHUP[u][v] for v, sd in d.items()))

# ------------------------- Buildings on empty plots -------------------------
# Each town you own can raise one of each building on its empty plots. Town buildings help the
# town (walls, barracks); realm buildings help you wherever you are (markets, forges, towers, shrines).
BUILDINGS = {
    "market":   {"name": "Market", "cost": 250, "top": 1.2, "desc": "+25 gold every turn while the town is yours."},
    "barracks": {"name": "Barracks", "cost": 300, "top": 1.6,
                 "desc": "Soldiers you hire or levy in this town start at level 2."},
    "walls":    {"name": "Stone Walls", "cost": 350, "top": 1.3,
                 "desc": "The garrison defends at +25%, and attackers face a tighter palisade."},
    "forge":    {"name": "Forge", "cost": 400, "top": 1.9, "desc": "Your gear costs 20% less (one forge is enough)."},
    "tower":    {"name": "Mage Tower", "cost": 450, "top": 4.0,
                 "desc": "+2 spell power for your hero (counts up to 3 towers)."},
    "shrine":   {"name": "Shrine", "cost": 300, "top": 1.9,
                 "desc": "+10% hero health in dungeons and battles (counts up to 3 shrines)."},
}
ITEM_TOP.update({b: d["top"] for b, d in BUILDINGS.items()})
city_plot = None   # the empty plot whose build menu is open
city_page = None   # None, "build" or "tavern"

def built(pid, bid):
    return pid in cities and any(it["kind"] == bid for it in cities[pid]["items"])

def realm_buildings(bid):
    """How many towns you own have this building."""
    return sum(1 for pid in cities if owner[pid] == PLAYER and built(pid, bid))

def gear_cost(gid):
    return int(GEAR[gid]["cost"] * (0.8 if realm_buildings("forge") else 1.0))

def open_plot(it):
    global city_plot, city_page, message
    if owner[city_pid] != PLAYER:
        message = f"This plot is empty. Take {PROVINCE_NAMES[city_pid]} to build on it."
        return
    city_plot, city_page = it, "build"
    message = "Choose a building for this plot."

def close_city_page():
    global city_plot, city_page
    city_plot, city_page = None, None

def build(bid):
    global gold, message, renown
    b = BUILDINGS[bid]
    it = city_plot
    if it is None or it["kind"] != "plot" or owner[city_pid] != PLAYER:
        return
    if built(city_pid, bid):
        message = f"{PROVINCE_NAMES[city_pid]} already has a {b['name']}."
        return
    if gold < b["cost"]:
        message = f"A {b['name']} costs {b['cost']} gold."
        return
    gold -= b["cost"]
    play_sound("coin")
    play_sound("hammer")
    renown += 2
    it.update({"kind": bid, "name": b["name"], "desc": b["desc"]})
    close_city_page()
    message = f"Masons raise a {b['name']} in {PROVINCE_NAMES[city_pid]}. {b['desc']}"
    pending_news.append(f"A new {b['name'].lower()} rises in {PROVINCE_NAMES[city_pid]}.")

def draw_build_menu(x, y):
    w = SIDEBAR_W - 36
    ui_button("< BACK", (x, y, 70, 24), (64, 78, 96), close_city_page)
    draw_text(screen, "BUILD ON THIS PLOT", SMALL, GOLD, (x + 80, y + 4))
    y += 34
    for bid, b in BUILDINGS.items():
        have = built(city_pid, bid)
        label = f"{b['name'].upper()}  -  {'built' if have else str(b['cost']) + 'g'}"
        ui_button(label, (x, y, w, 26), (92, 80, 136), lambda b=bid: build(b),
                  enabled=not have and gold >= b["cost"])
        y += 28
        wrap_text(screen, b["desc"], TINY, MUTED, pygame.Rect(x, y, w, 28))
        y += 30

# ----- Drawing the buildings -----
def draw_market(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    for k, (ox, oy) in enumerate(((0.2, 0.2), (1.1, 0.25), (0.25, 1.1), (1.1, 1.1))):
        H = 0.45 * th
        wood = (150, 112, 70)
        iso_block(s, geo, gx + ox, gy + oy, 0.65, 0.65, H, wood, shade(wood, 0.85), shade(wood, 0.7))
        awning = [(214, 70, 60), (236, 200, 90), (80, 130, 200), (90, 170, 100)][k]
        iso_roof(s, geo, gx + ox - 0.05, gy + oy - 0.05, 0.75, 0.75, H + 0.25 * th, 0.3 * th, awning, shade(awning, 0.7))
    for ox, oy in ((0.95, 0.95), (0.8, 1.0)):
        p = city_pt(geo, gx + ox, gy + oy)
        pygame.draw.rect(s, (120, 86, 50), (p[0] - 4, p[1] - 7, 8, 7))

def draw_barracks(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    H = 0.9 * th
    wall = (150, 140, 124)
    T, R, B, L = iso_block(s, geo, gx + 0.15, gy + 0.3, 1.7, 1.2, H, (110, 100, 92), shade(wall, 0.9), shade(wall, 0.72))
    for t0 in (0.15, 0.45, 0.75):
        pygame.draw.polygon(s, (40, 34, 30), face_quad(B, R, t0, t0 + 0.1, 0.4 * H, 0.75 * H))
    pygame.draw.polygon(s, (70, 50, 34), face_quad(L, B, 0.35, 0.6, 0, 0.6 * H))
    top = city_pt(geo, gx + 1.6, gy + 0.4, H)
    pole = (top[0], top[1] - 1.1 * th)
    pygame.draw.line(s, (90, 66, 44), top, pole, 2)
    pygame.draw.polygon(s, FACTION_COLORS[PLAYER], [pole, (pole[0] + 0.45 * th, pole[1] + 0.15 * th), (pole[0], pole[1] + 0.3 * th)])

def draw_walls(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    stone = (160, 156, 146)
    H = 0.7 * th
    for ox, oy, w, h in ((0.1, 0.1, 1.8, 0.3), (0.1, 0.1, 0.3, 1.8), (1.6, 0.1, 0.3, 1.8), (0.1, 1.6, 1.8, 0.3)):
        iso_block(s, geo, gx + ox, gy + oy, w, h, H, stone, shade(stone, 0.85), shade(stone, 0.7))
    for ox, oy in ((0.05, 0.05), (1.5, 1.5)):
        iso_block(s, geo, gx + ox, gy + oy, 0.45, 0.45, 1.2 * th, shade(stone, 1.05), shade(stone, 0.85), shade(stone, 0.68))

def draw_forge(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    H = 0.9 * th
    stone = (120, 112, 104)
    T, R, B, L = iso_block(s, geo, gx + 0.2, gy + 0.2, 1.6, 1.6, H, stone, shade(stone, 0.85), shade(stone, 0.68))
    glow = 0.6 + 0.4 * math.sin(now() * 6)
    pygame.draw.polygon(s, blend((140, 60, 20), (255, 170, 60), glow), face_quad(L, B, 0.3, 0.65, 0, 0.7 * H))
    iso_roof(s, geo, gx + 0.12, gy + 0.12, 1.76, 1.76, H, 0.6 * th, (70, 60, 56), shade(stone, 0.68))
    iso_block(s, geo, gx + 1.25, gy + 0.35, 0.3, 0.3, 1.2 * th, (90, 84, 80), (76, 70, 66), (64, 58, 54), base=H)
    tip = city_pt(geo, gx + 1.4, gy + 0.5, H + 1.3 * th)
    for k in range(3):
        u = (now() * 0.6 + k / 3) % 1
        pygame.draw.circle(s, (150, 150, 150), (int(tip[0] + u * 8), int(tip[1] - u * 18)), max(2, int(2 + u * 4)))

def draw_tower(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    stone = (150, 140, 170)
    H = 3.0 * th
    T, R, B, L = iso_block(s, geo, gx + 0.55, gy + 0.55, 0.9, 0.9, H, stone, shade(stone, 0.88), shade(stone, 0.7))
    for z in (0.35, 0.65):
        pygame.draw.polygon(s, (190, 160, 255), face_quad(B, R, 0.4, 0.6, z * H, z * H + 0.25 * th))
    apex = city_pt(geo, gx + 1.0, gy + 1.0, H + 1.1 * th)
    base = [city_pt(geo, gx + 0.45, gy + 1.55, H), city_pt(geo, gx + 1.55, gy + 1.55, H), city_pt(geo, gx + 1.55, gy + 0.45, H)]
    pygame.draw.polygon(s, (90, 60, 150), [base[0], base[1], apex])
    pygame.draw.polygon(s, (70, 46, 120), [base[1], base[2], apex])
    pygame.draw.lines(s, EDGE, False, [base[0], apex, base[2]], 1)
    pulse = 3 + math.sin(now() * 3) * 1.5
    pygame.draw.circle(s, (200, 170, 255), (int(apex[0]), int(apex[1] - 4)), int(pulse + 2))
    pygame.draw.circle(s, WHITE, (int(apex[0]), int(apex[1] - 4)), max(1, int(pulse / 2)))

def draw_shrine(s, geo, it):
    gx, gy = it["gx"], it["gy"]
    th = geo[1]
    marble = (226, 222, 210)
    iso_block(s, geo, gx + 0.2, gy + 0.2, 1.6, 1.6, 0.2 * th, marble, shade(marble, 0.85), shade(marble, 0.7))
    for ox, oy in ((0.35, 0.35), (1.45, 0.35), (0.35, 1.45), (1.45, 1.45)):
        iso_block(s, geo, gx + ox, gy + oy, 0.2, 0.2, 1.0 * th, marble, shade(marble, 0.88), shade(marble, 0.72), base=0.2 * th)
    iso_block(s, geo, gx + 0.25, gy + 0.25, 1.5, 1.5, 0.15 * th, marble, shade(marble, 0.85), shade(marble, 0.7), base=1.2 * th)
    c = city_pt(geo, gx + 1.0, gy + 1.0, 1.35 * th)
    pygame.draw.circle(s, GOLD, (int(c[0]), int(c[1] - 0.25 * th)), max(4, int(0.3 * th)))
    pygame.draw.circle(s, (255, 240, 180), (int(c[0] - 2), int(c[1] - 0.32 * th)), max(1, int(0.1 * th)))

ITEM_DRAWERS.update({"market": draw_market, "barracks": draw_barracks, "walls": draw_walls,
                     "forge": draw_forge, "tower": draw_tower, "shrine": draw_shrine})

# ------------------------- Companions (hired at the tavern) -------------------------
# Named heroes for hire. Up to three follow you. On the battle grid each is a figure of their own;
# in auto-resolved battles each lends a bonus. They are never killed: a beaten companion is
# carried off the field and is back for the next fight.
COMPANION_MAX = 3
COMPANION_ROLES = {
    "Healer":          {"cost": 220, "hp": 20, "atk": 3, "def": 0, "range": 3, "auto": 0.0, "color": (120, 220, 150),
                        "desc": "Mends your most wounded figure each round. Auto-battles: 20% fewer of your soldiers die.",
                        "epithets": ["the Mender", "Gentlehands", "of the White Hand"]},
    "Standard-Bearer": {"cost": 260, "hp": 32, "atk": 6, "def": 2, "range": 1, "auto": 0.10, "color": (230, 200, 90),
                        "desc": "Your figures strike 10% harder and only break at 15% strength. Auto-battles: +10% strength.",
                        "epithets": ["the Steadfast", "Banner-Bold", "the Unbroken"]},
    "Champion":        {"cost": 300, "hp": 64, "atk": 14, "def": 3, "range": 1, "auto": 0.08, "color": (220, 90, 80),
                        "desc": "A peerless duelist who fights as a mighty figure. Auto-battles: +8% strength.",
                        "epithets": ["the Unbowed", "Ironarm", "the Red Blade"]},
    "Marksman":        {"cost": 260, "hp": 24, "atk": 12, "def": 0, "range": 5, "auto": 0.08, "color": (140, 200, 110),
                        "desc": "A deadly bow with the longest range on the field. Auto-battles: +8% strength.",
                        "epithets": ["Hawkeye", "the Quiet", "Longshot"]},
    "Battle-Mage":     {"cost": 320, "hp": 26, "atk": 12, "def": 0, "range": 3, "auto": 0.08, "splash": True,
                        "color": (190, 130, 255),
                        "desc": "Hurls fire that splashes the foes beside the target. Auto-battles: +8% strength.",
                        "epithets": ["the Ember", "Stormcaller", "of the Ashen Robe"]},
    "Quartermaster":   {"cost": 200, "auto": 0.0, "color": (200, 170, 120), "fights": False,
                        "desc": "Keeps the purse: soldiers cost 15% less to hire and levy. Stays with the baggage.",
                        "epithets": ["Coin-Counter", "the Thrifty", "Ledgerkeep"]},
}
COMPANION_FIRST = ["Maren", "Aldric", "Tamsin", "Garrick", "Isolde", "Brannoc", "Wenna", "Corwin", "Edda",
                   "Rhodri", "Sable", "Osric", "Lysa", "Dunstan", "Yvaine", "Halvard"]
companions = []  # [{"name", "role"}]

def has_companion(role):
    return any(c["role"] == role for c in companions)

def companion_auto_mult():
    return 1 + sum(COMPANION_ROLES[c["role"]]["auto"] for c in companions)

def auto_army_mult():
    """Your army's strength multiplier in an auto-resolved battle: Strategy, class, companions."""
    return army_mult() * companion_auto_mult()

def own_loss_mult():
    return 0.8 if has_companion("Healer") else 1.0

def soldier_price(unit, n):
    """Gold for n soldiers (the Quartermaster haggles 15% off)."""
    return math.ceil(UNIT_COST[unit] * n * (0.85 if has_companion("Quartermaster") else 1.0))

def tavern_offers(pid):
    """Up to three companions for hire in this tavern; the faces change every few turns."""
    rng = random.Random(pid * 7919 + (turn // 4) * 31)
    roles = [r for r in COMPANION_ROLES if not has_companion(r)]
    rng.shuffle(roles)
    taken = {c["name"] for c in companions}
    offers = []
    for role in roles[:3]:
        name = f"{rng.choice(COMPANION_FIRST)} {rng.choice(COMPANION_ROLES[role]['epithets'])}"
        if name not in taken:
            offers.append({"name": name, "role": role})
    return offers

def hire_companion(offer):
    global gold, message
    role = COMPANION_ROLES[offer["role"]]
    if city_pid != hero_pid:
        message = "Your hero must be in this town to hire anyone at its tavern."
    elif len(companions) >= COMPANION_MAX:
        message = f"You already lead {COMPANION_MAX} companions. Dismiss one to make room."
    elif gold < role["cost"]:
        message = f"{offer['name']} wants {role['cost']} gold to join you."
    else:
        gold -= role["cost"]
        play_sound("coin")
        companions.append(dict(offer))
        message = f"{offer['name']} the {offer['role']} joins your company! {role['desc']}"
        pending_news.append(f"{offer['name']}, a {offer['role'].lower()} of some renown, joins a rising free company.")

def dismiss_companion(c):
    global message
    if c in companions:
        companions.remove(c)
        message = f"{c['name']} returns to the taverns."

def open_tavern():
    global city_page, city_plot, message
    city_page, city_plot = "tavern", None
    message = "Sellswords and wanderers drink here. Some might follow you for gold."

def draw_tavern_page(x, y):
    w = SIDEBAR_W - 36
    ui_button("< BACK", (x, y, 70, 24), (64, 78, 96), close_city_page)
    draw_text(screen, "THE TAVERN", SMALL, GOLD, (x + 80, y + 4))
    y += 32
    here = city_pid == hero_pid
    offers = tavern_offers(city_pid)
    if not offers:
        draw_text(screen, "No one here is looking for work.", TINY, MUTED, (x, y))
        y += 18
    for off in offers:
        role = COMPANION_ROLES[off["role"]]
        draw_text(screen, off["name"], SMALL if SMALL.size(off["name"])[0] < w - 98 else TINY, role["color"], (x, y))
        draw_text(screen, off["role"], TINY, MUTED, (x, y + 17))
        ui_button(f"HIRE {role['cost']}g", (x + w - 92, y + 2, 92, 24), (150, 112, 40),
                  lambda o=off: hire_companion(o),
                  enabled=here and len(companions) < COMPANION_MAX and gold >= role["cost"])
        lines = wrap_lines(role["desc"], TINY, w)
        for i, line in enumerate(lines):
            draw_text(screen, line, TINY, WHITE, (x, y + 31 + 13 * i))
        y += 38 + 13 * len(lines)
    if not here:
        wrap_text(screen, "Your hero must be in this town to hire.", TINY, MUTED, pygame.Rect(x, y, w, 16))
        y += 18
    y += 4
    draw_text(screen, f"YOUR COMPANIONS  {len(companions)}/{COMPANION_MAX}", TINY, MUTED, (x, y))
    y += 16
    for c in companions:
        draw_text(screen, f"{c['name']}", SMALL, COMPANION_ROLES[c["role"]]["color"], (x, y + 3))
        ui_button("DISMISS", (x + w - 70, y, 70, 22), (100, 60, 60), lambda c=c: dismiss_companion(c))
        y += 26
    if not companions:
        draw_text(screen, "none yet", TINY, MUTED, (x, y))

def companion_tokens(scale):
    """Your companions as battle figures, as strong as figures of soldiers in this battle."""
    tokens = []
    f = (1 + 0.1 * (power_level() - 1)) * scale ** 0.45
    for c in companions:
        r = COMPANION_ROLES[c["role"]]
        if r.get("fights") is False:
            continue
        hp = max(1, round(r["hp"] * f))
        tokens.append({"name": c["name"], "kind": c["role"], "unit": c["role"], "side": "ally", "count": 0,
                       "level": hero_level, "x": 0, "y": 0, "hp": hp, "max_hp": hp, "atk": max(1, round(r["atk"] * f)),
                       "def": r["def"] + int(power_level()) // 4, "range": r["range"], "speed": 1,
                       "splash": r.get("splash", False), "large": False, "boss": False, "stun": 0, "gold": 0, "xp": 0,
                       "hit_t": -9.0, "lunge_t": -9.0, "lunge": (0, 0), "color": r["color"], "from": None,
                       "move_t": -9.0, "companion": c["name"]})
    return tokens

def field_add_companions():
    """Companions join the allied line; a Standard-Bearer steels every figure."""
    toks = companion_tokens(dg["scale"])
    dg["allies"].extend(toks)
    dg["a_all"].extend(toks)
    if has_companion("Standard-Bearer"):
        for t in dg["allies"]:
            t["atk"] = max(1, round(t["atk"] * 1.1))
        dg["ally_rout"] = 0.15
    if talent("rout"):
        dg["ally_rout"] = 0.15
    dg["a_start"] = max(1, field_strength(dg["allies"]))
    return toks

def field_heal(u):
    """A Healer mends the most wounded ally in reach instead of attacking. True if it healed."""
    hurt = [t for t in dg["allies"] if t["hp"] < t["max_hp"] * 0.85
            and math.hypot(t["x"] - u["x"], t["y"] - u["y"]) <= 3.01]
    if not hurt:
        return False
    t = min(hurt, key=lambda t: t["hp"] / t["max_hp"])
    amount = max(1, int(t["max_hp"] * 0.3))
    t["hp"] = min(t["max_hp"], t["hp"] + amount)
    dg_fx("sparkle", (t["x"], t["y"]), (t["x"], t["y"]), (120, 235, 140), 0.6)
    dg_float(t["x"], t["y"], f"+{amount}", (120, 230, 120))
    return True

# ------------------------- Rivals marching on your towns -------------------------
# When a rival attacks the town your hero is standing in, their turn pauses and you choose:
# auto-resolve (your army joins the garrison), or lead the defence on the battle grid.
defence_prompt = None   # {"src", "dst", "attacker_f", "send_frac", "after"} while you decide

def hero_defends(dst):
    return (owner[dst] == PLAYER and dst == hero_pid and not skip_turns
            and army_size() + total_troops(dst) > 0 and view_mode == "map")

def defence_preview():
    p = defence_prompt
    src, dst = p["src"], p["dst"]
    sent = {u: [c * p["send_frac"] for c in troops[src][u]] for u in UNIT_COST}
    mine = {u: [a + b for a, b in zip(troops[dst][u], army[u])] for u in UNIT_COST}
    return sent, mine

def defence_auto():
    global defence_prompt
    p, defence_prompt = defence_prompt, None
    if p is None:
        return
    finish_attack(p["src"], p["dst"], p["attacker_f"], p["send_frac"], p["after"], decided=True)

def defence_lead():
    """Fight the defence yourself: garrison and army stand together behind the palisade."""
    global defence_prompt, view_mode, message
    p, defence_prompt = defence_prompt, None
    if p is None:
        return
    src, dst, f = p["src"], p["dst"], p["attacker_f"]
    if owner[src] != f or owner[dst] != PLAYER:
        if p["after"]:
            p["after"]()
        return
    sent = {u: split_off(troops[src][u], int(sum(troops[src][u]) * p["send_frac"])) for u in UNIT_COST}
    mine = {u: [a + b for a, b in zip(troops[dst][u], army[u])] for u in UNIT_COST}
    share = army_power(army) / max(1, army_power(mine))
    mult = defence_multiplier(dst, sent) * (1 + (army_mult() - 1) * share)
    field_new_state("defend", dst)
    scale = field_scale(force_size(mine), force_size(sent))
    dg.update({"foe": FACTIONS[f][0], "scale": scale, "defender_f": PLAYER, "attacker_f": f, "src": src,
               "sent": sent, "after": p["after"],
               "raw_attack": army_power(sent) * composition_mult(sent, mine),
               "raw_defence": army_power(mine) * mult * composition_mult(mine, sent)})
    field_start_side(field_tokens(mine, scale, mult, "ally", FACTION_COLORS[PLAYER]), False)
    field_start_side(field_tokens(sent, scale, 1.0, "enemy", FACTION_COLORS[f]), True)
    af, ah = rival_hero_at(src)
    if ah:
        tok = rival_hero_token(af, scale)
        dg["monsters"].append(tok)
        dg["e_all"].append(tok)
        dg["e_start"] = max(1, field_strength(dg["monsters"]))
    field_add_companions()
    field_deploy(dg["allies"], [4, 3, 2, 1, 5])
    field_deploy(dg["monsters"], [14, 15, 16, 17, 13])
    play_sound("drum")
    view_mode = "battle"
    dg_log(f"The {FACTIONS[f][0]} storms {PROVINCE_NAMES[dst]}! Hold the palisade: your garrison and army "
           f"({len(dg['allies'])} figures) against {len(dg['monsters'])} (1 figure = {scale} soldiers). "
           "If the attack stalls, the town holds.")

def defence_finish(state):
    """After a led defence: apply the outcome as if the rival's attack had been resolved."""
    src, dst, f = state["src"], state["pid"], state["attacker_f"]
    r = state["result"]
    sent = state["sent"]
    apply_attack_outcome(src, dst, f, PLAYER, sent, r)
    held = not r["won"]
    note_deed("battles_won" if held else "battles_lost")
    xp = int(r["raw_attack"] * (1.0 if held else 0.4)) + 10 + 4 * state["hero_kills"]
    global message
    message += f" +{xp} xp."
    if gain_hero_xp(xp):
        message += f" Now level {hero_level}!"
    text, color, style = ("DEFENDED!", GOLD, "celebrate") if held else ("DEFEAT", DEFEAT_RED, "smoke")
    add_anim("result", RESULT_TIME, pid=dst, won=not held, text=text, color=color, style=style,
             confetti=make_confetti() if style == "celebrate" else [])
    if state["after"]:
        add_anim("wait", 0.3, blocking=True, on_done=state["after"])

def draw_defence_prompt(surface):
    p = defence_prompt
    sent, mine = defence_preview()
    w, h = 520, 250
    box = pygame.Rect((VIEW_W - w) // 2, (SCREEN_H - h) // 2, w, h)
    shade_s = pygame.Surface((VIEW_W, SCREEN_H), pygame.SRCALPHA)
    shade_s.fill((0, 0, 0, 120))
    surface.blit(shade_s, (0, 0))
    pygame.draw.rect(surface, (18, 24, 34), box, border_radius=10)
    pygame.draw.rect(surface, FACTION_COLORS[p["attacker_f"]], box, 3, border_radius=10)
    x, y = box.x + 24, box.y + 18
    draw_text(surface, f"{PROVINCE_NAMES[p['dst']]} is under attack!", TITLE, DEFEAT_RED, (x, y))
    y += 38
    lines = [f"The {FACTIONS[p['attacker_f']][0]} sends {force_size(sent):,.0f} soldiers from "
             f"{PROVINCE_NAMES[p['src']]}.",
             f"You stand here with {army_size():,} soldiers and a garrison of {total_troops(p['dst']):,}."]
    for line in lines:
        wrap_text(surface, line, SMALL, WHITE, pygame.Rect(x, y, w - 48, 40))
        y += 40 if SMALL.size(line)[0] > w - 48 else 22
    ratio = (army_power(mine) * defence_multiplier(p["dst"], sent) * composition_mult(mine, sent)) / \
        max(1, army_power(sent) * composition_mult(sent, mine))
    odds = ("Overwhelming" if ratio > 2 else "Favourable" if ratio > 1.25 else "Even" if ratio > 0.8
            else "Risky" if ratio > 0.5 else "Grim")
    draw_text(surface, f"Odds: {odds}", SMALL, GOLD, (x, y + 4))
    y += 34
    bw = (w - 60) // 2
    ui_button("AUTO-RESOLVE", (x, y, bw, 34), (140, 62, 52), defence_auto)
    ui_button("LEAD THE DEFENCE", (x + bw + 12, y, bw, 34), (150, 112, 40), defence_lead)
    draw_text(surface, "Your army joins the garrison either way.", TINY, MUTED, (x, y + 42))

# ------------------------- Field battles and the arena -------------------------
# Instead of auto-resolving a battle, the hero can lead it on a grid. Big armies are scaled
# down by their ratio (100 v 70 becomes about 14 v 10 figures, each figure standing for
# several soldiers). You control only your hero; an algorithm moves every figure on both sides.
# A field battle reuses the dungeon's state dict (dg) and its ability code, so every ability,
# spell, passive and piece of gear works exactly as it does underground.
FIELD_MAX = 14            # figures on the larger side
ROUT_AT = 0.25            # a side breaks when its strength falls below this share of its start
FIELD_ROUND_LIMIT = 60    # after this many rounds the attack stalls and the defender holds
FIELD_AUTO_STEP = 0.45    # seconds between rounds while the battle plays itself
ARENA_HEAL = 0.3          # share of lost health restored between arena waves
ARENA_COLOR = (196, 64, 58)
BANDIT_COLOR = (150, 72, 52)
DIRS4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
# One figure of each soldier type at level 1 (before level, numbers and side bonuses).
TOKEN_STATS = {
    "Infantry":  {"hp": 12, "atk": 4, "def": 0, "range": 1, "speed": 1},
    "Archers":   {"hp": 10, "atk": 6, "def": 0, "range": 4, "speed": 1},
    "Cavalry":   {"hp": 20, "atk": 6, "def": 1, "range": 1, "speed": 2, "large": True},
    "Engineers": {"hp": 16, "atk": 6, "def": 1, "range": 1, "speed": 1},
    "Knights":   {"hp": 34, "atk": 8, "def": 2, "range": 1, "speed": 1, "large": True},
    "Mages":     {"hp": 22, "atk": 13, "def": 0, "range": 3, "speed": 1, "splash": True},
}
battle_kind = None        # "bandits" or "assault": the battle the choice page is about
arena_used_turn = 0       # the turn the arena was last fought (once per turn)

# ----- Who is fighting -----
def hero_battle_foe(kind, pid):
    """(defending army, defence multiplier, foe name, defending faction) or None."""
    if kind == "bandits":
        if pid not in bandit_camps:
            return None
        return bandit_camps[pid]["army"], 1.0, bandit_camps[pid]["name"], None
    if owner[pid] == PLAYER:
        return None
    mult = defence_multiplier(pid, army) * rival_hero_mult(rival_hero_at(pid)[1])
    if built(pid, "walls") and ready_engines():
        mult /= 1.25  # your siege engines make short work of stone walls
    return troops[pid], mult, FACTIONS[owner[pid]][0], owner[pid]

def army_mult():
    return strategy_mult() * class_army_mult()

def field_scale(*counts):
    """Soldiers per figure, so the larger side has at most FIELD_MAX figures."""
    return max(1, math.ceil(max(counts) / FIELD_MAX))

def force_size(force):
    return sum(sum(v) for v in force.values())

def battle_preview(kind):
    foe = hero_battle_foe(kind, hero_pid)
    if foe is None:
        return None
    defenders, mult, name, _ = foe
    a, d = army_size(), force_size(defenders)
    scale = field_scale(a, d)
    return {"name": name, "mine": a, "theirs": d, "scale": scale, "mult": mult,
            "my_figs": max(1, int(a / scale + 0.5)), "their_figs": max(1, int(d / scale + 0.5)),
            "my_power": army_power(army) * auto_army_mult() * composition_mult(army, defenders),
            "their_power": army_power(defenders) * mult * composition_mult(defenders, army),
            "matchup": matchup_mult(army, defenders), "arms": combined_arms(army), "counter": best_counter(defenders)}

def open_battle_choice(kind):
    global battle_kind, panel, garrison_unit, message
    if busy():
        message = busy_message()
        return
    battle_kind = kind
    panel = "battle"
    garrison_unit = None

# ----- Figures -----
def field_tokens(force, scale, mult, side, color, label=""):
    """Turn an army into figures. Each figure stands for `count` soldiers of one type; its health
    and attack grow with the soldiers' level, how many it stands for, and the side's bonuses."""
    total = force_size(force)
    if total == 0:
        return []
    want = max(1, int(total / scale + 0.5))
    exact = {u: sum(force[u]) / total * want for u in UNIT_COST if sum(force[u])}
    alloc = {u: int(e) for u, e in exact.items()}
    for u in sorted(exact, key=lambda u: exact[u] - alloc[u], reverse=True)[:want - sum(alloc.values())]:
        alloc[u] += 1
    tokens = []
    for u, n in alloc.items():
        if not n:
            continue
        count = sum(force[u]) / n
        lv = avg_level(force[u])
        st = TOKEN_STATS[u]
        f = math.sqrt(level_mult(lv) * mult * count / scale) * scale ** 0.45
        hp = max(1, round(st["hp"] * f))
        for _ in range(n):
            tokens.append({"name": f"{label}{u}", "kind": u, "unit": u, "side": side, "count": count,
                           "level": max(1, round(lv)), "x": 0, "y": 0, "hp": hp, "max_hp": hp,
                           "atk": max(1, round(st["atk"] * f)), "def": st["def"] + int(lv - 1) // 3,
                           "range": st["range"], "speed": st["speed"], "splash": st.get("splash", False),
                           "large": st.get("large", False), "boss": False, "stun": 0, "gold": 0, "xp": 0,
                           "hit_t": -9.0, "lunge_t": -9.0, "lunge": (0, 0), "color": color,
                           "from": None, "move_t": -9.0})
    return tokens

def field_strength(tokens):
    return sum(max(0, t["hp"]) * t["atk"] for t in tokens)

def field_deploy(tokens, cols):
    """Melee figures in the front column, ranged behind, spread out from the middle row."""
    taken = {(t["x"], t["y"]) for t in dg["allies"] + dg["monsters"] if t not in tokens}
    taken.add((dg["px"], dg["py"]))
    mid = DG_H // 2
    spots = [(c, y) for c in cols for y in sorted(range(1, DG_H - 1), key=lambda y: (abs(y - mid), y))
             if dg["grid"][y][c] and (c, y) not in taken]
    order = sorted(tokens, key=lambda t: (t["range"] > 1, -t["max_hp"]))
    left = cols[0] < DG_W // 2
    for t in order:
        if not spots:  # every deployment column is full: any free tile on our side of the field
            spots = sorted(((x, y) for y in range(DG_H) for x in range(DG_W) if dg["grid"][y][x]
                            and (x, y) not in taken), key=lambda c: c[0] if left else -c[0])[:1]
        if spots:
            t["x"], t["y"] = spots.pop(0)
            taken.add((t["x"], t["y"]))

def field_grid(kind):
    """The battlefield: open ground ringed by hedges, with trees or rocks from the province's
    terrain. An assault puts a palisade with gates (more gates with engineers) before the town;
    the arena is an oval of sand."""
    grid = [[0] * DG_W for _ in range(DG_H)]
    props = {}
    for y in range(1, DG_H - 1):
        for x in range(1, DG_W - 1):
            grid[y][x] = 1
    if kind == "arena":
        cx, cy = (DG_W - 1) / 2, (DG_H - 1) / 2
        for y in range(DG_H):
            for x in range(DG_W):
                if ((x - cx) / (cx + 0.3)) ** 2 + ((y - cy) / (cy + 0.3)) ** 2 > 1:
                    grid[y][x] = 0
        return grid, props, "arena"
    sx, sy = SEEDS[hero_pid]
    land = terrain_grid[sy][sx]
    style = {1: "tree", 2: "rock"}.get(land, "bush")
    count = {"tree": 9, "rock": 7}.get(style, 4)
    for _ in range(count):
        x, y = random.randint(6, 11), random.randint(1, DG_H - 2)
        grid[y][x] = 0
        props[(x, y)] = style
    if kind in ("assault", "defend"):
        if kind == "assault":
            siege = min(1.0, sum(army["Engineers"]) * ENGINEER_RATIO / max(army_size(), 1))
            gates = 2 + round(5 * siege)  # engineers breach the palisade
            col = 12
        else:
            gates, col = 4, 6
        if built(hero_pid, "walls"):
            gates = max(1, gates - 2)  # stone walls leave fewer ways in
        rows = list(range(1, DG_H - 1))
        open_rows = set(random.sample(rows, gates))
        for y in rows:
            props.pop((col, y), None)
            if y in open_rows:
                grid[y][col] = 1
            else:
                grid[y][col] = 0
                props[(col, y)] = "wall"
    return grid, props, {0: "plains", 1: "forest", 2: "hills", 4: "plains"}.get(land, "plains")

def field_new_state(kind, pid, arena=False):
    global dg
    max_hp, _, _ = dg_hero_stats()
    grid, props, ground = field_grid("arena" if arena else kind)
    hero_x = 4 if hero_class == "Knight" else 2
    if arena:
        hero_x = 4
    dg = {"battle": True, "arena": arena, "kind": kind, "pid": pid, "ground": ground, "props": props,
          "grid": grid, "px": hero_x, "py": DG_H // 2, "hp": max_hp, "max_hp": max_hp,
          "mp": dg_max_mp(), "max_mp": dg_max_mp(), "sight": 99, "explored": set(), "items": {},
          "monsters": [], "allies": [], "fled": [], "a_all": [], "e_all": [], "floats": [], "effects": [],
          "cooldowns": {}, "target": None, "shield": 0, "facing": (1, 0), "hero_anim": None,
          "wind_used": False, "up": (-1, -1), "down": (-1, -1), "final": True, "gold": 0, "xp": 0,
          "kills": 0, "hero_kills": 0, "over": False, "won": False, "hero_down": False, "auto": False,
          "auto_t": 0.0, "round": 0, "wave": 1, "waves_won": 0, "xp_bank": 0, "hero_xp_bank": 0,
          "result": None}
    dg["explored"] = {(x, y) for y in range(DG_H) for x in range(DG_W)}
    return dg

def field_start_side(tokens, enemy):
    key, all_key, start_key = ("monsters", "e_all", "e_start") if enemy else ("allies", "a_all", "a_start")
    dg[key] = tokens
    dg[all_key].extend(tokens)
    dg[start_key] = max(1, field_strength(tokens))

# ----- Starting and ending a field battle -----
def start_field_battle(kind):
    """Lead the battle yourself: uses a move, like an auto-resolved battle."""
    global hero_moves, view_mode, message, panel
    pid = hero_pid
    if busy():
        message = busy_message()
        return
    if army_size() == 0:
        message = "You have no army. Recruit volunteers first."
        return
    if hero_moves <= 0:
        message = "No moves left this turn."
        return
    foe = hero_battle_foe(kind, pid)
    if foe is None:
        return
    defenders, mult, name, defender_f = foe
    hero_moves -= 1
    panel = None
    field_new_state(kind, pid)
    scale = field_scale(army_size(), force_size(defenders))
    color = BANDIT_COLOR if kind == "bandits" else FACTION_COLORS[defender_f]
    dg.update({"foe": name, "scale": scale, "defender_f": defender_f,
               "raw_attack": army_power(army) * army_mult() * composition_mult(army, defenders),
               "raw_defence": army_power(defenders) * mult * composition_mult(defenders, army)})
    field_start_side(field_tokens(army, scale, army_mult(), "ally", FACTION_COLORS[PLAYER]), False)
    field_start_side(field_tokens(defenders, scale, mult, "enemy", color), True)
    rf, rh = rival_hero_at(pid)
    if rh and kind == "assault":
        tok = rival_hero_token(rf, scale)
        dg["monsters"].append(tok)
        dg["e_all"].append(tok)
        dg["e_start"] = max(1, field_strength(dg["monsters"]))
    if kind == "assault":
        engines = engine_tokens(scale)
        dg["allies"].extend(engines)
        dg["a_all"].extend(engines)
        wall_hp = int(40 * scale ** 0.45 * (1.6 if built(pid, "walls") else 1.0))
        dg["wall_hp"] = {c: wall_hp for c, k in dg["props"].items() if k == "wall"}
    field_add_companions()
    field_deploy(dg["allies"], [4, 3, 2, 1, 5])
    field_deploy(dg["monsters"], [13, 14, 15, 16, 17] if kind == "assault" else [14, 15, 16, 17, 13])
    play_sound("drum")
    view_mode = "battle"
    where = f"the camp of the {name}" if kind == "bandits" else f"the walls of {PROVINCE_NAMES[pid]}"
    dg_log(f"Battle at {where}! Your {len(dg['allies'])} figures face {len(dg['monsters'])} "
           f"(1 figure = {scale} soldier{'s' if scale != 1 else ''}). Move with arrows/WASD and use your abilities; "
           f"your soldiers and the enemy move on their own.")

def field_losses(tokens):
    """Share of each soldier type lost: a fallen figure loses 80% of its soldiers (the rest
    are wounded and recover); a figure still standing loses half its share of lost health."""
    per = {}
    for t in tokens:
        if t.get("companion") or t.get("engine") or t.get("rival_hero") is not None:
            continue  # companions, heroes and engines are not soldiers
        dead = 0.8 if t["hp"] <= 0 else 0.5 * (1 - t["hp"] / t["max_hp"])
        a = per.setdefault(t["unit"], [0.0, 0.0])
        a[0] += t["count"] * dead
        a[1] += t["count"]
    total = sum(a[1] for a in per.values())
    overall = sum(a[0] for a in per.values()) / total if total else 0
    return {u: per[u][0] / per[u][1] if u in per else overall for u in UNIT_COST}

def field_end(won, why=""):
    """The battle is decided: apply casualties and experience now; the town, loot and
    headlines follow when you return to the map."""
    if dg["over"]:
        return
    dg["over"], dg["won"] = True, won
    play_sound("victory" if won else "defeat")
    if dg["arena"]:
        arena_finish(why)
        return
    if dg["kind"] == "defend":
        field_end_defence(won, why)
        return
    foe = hero_battle_foe(dg["kind"], dg["pid"])
    defenders = foe[0] if foe else {u: empty_levels() for u in UNIT_COST}
    a_loss, e_loss = field_losses(dg["a_all"]), field_losses(dg["e_all"])
    att_dead = sum(apply_losses(army[u], a_loss[u]) for u in UNIT_COST)
    def_dead = sum(apply_losses(defenders[u], e_loss[u]) for u in UNIT_COST)
    raw_a, raw_d = dg["raw_attack"], dg["raw_defence"]
    att_xp = (XP_WIN if won else XP_LOSS) * max(0.4, min(2.0, raw_d / max(raw_a, 1)))
    def_xp = (XP_LOSS if won else XP_WIN) * max(0.4, min(2.0, raw_a / max(raw_d, 1)))
    r = {"won": won, "att_dead": att_dead, "def_dead": def_dead,
         "att_promoted": sum(gain_experience(army[u], att_xp) for u in UNIT_COST),
         "def_promoted": sum(gain_experience(defenders[u], def_xp) for u in UNIT_COST),
         "raw_attack": raw_a, "raw_defence": raw_d}
    dg["result"] = r
    turn_stats["battles"] += 1
    turn_stats["dead"] += att_dead + def_dead
    head = "VICTORY! " if won else "DEFEAT. "
    dg_log(head + (why + " " if why else "") + f"Casualties: {att_dead:,} friendly, {def_dead:,} enemy. "
           f"You personally felled {dg['hero_kills']} figure{'s' if dg['hero_kills'] != 1 else ''}. "
           "Click or press Enter to return to the map.")

def field_end_defence(held, why):
    """Your garrison and army share the losses by type; the rival's attackers take theirs."""
    pid, sent = dg["pid"], dg["sent"]
    a_loss, e_loss = field_losses(dg["a_all"]), field_losses(dg["e_all"])
    def_dead = sum(apply_losses(troops[pid][u], a_loss[u]) + apply_losses(army[u], a_loss[u]) for u in UNIT_COST)
    att_dead = sum(apply_losses(sent[u], e_loss[u]) for u in UNIT_COST)
    raw_a, raw_d = dg["raw_attack"], dg["raw_defence"]
    att_xp = (XP_LOSS if held else XP_WIN) * max(0.4, min(2.0, raw_d / max(raw_a, 1)))
    def_xp = (XP_WIN if held else XP_LOSS) * max(0.4, min(2.0, raw_a / max(raw_d, 1)))
    dg["result"] = {"won": not held, "att_dead": att_dead, "def_dead": def_dead,
                    "att_promoted": sum(gain_experience(sent[u], att_xp) for u in UNIT_COST),
                    "def_promoted": sum(gain_experience(troops[pid][u], def_xp) + gain_experience(army[u], def_xp)
                                        for u in UNIT_COST),
                    "raw_attack": raw_a, "raw_defence": raw_d}
    dg_log(("THE TOWN HOLDS! " if held else "THE TOWN FALLS. ") + (why + " " if why else "") +
           f"Casualties: {def_dead:,} friendly, {att_dead:,} enemy. Click or press Enter to return to the map.")

def field_leave():
    global dg, view_mode
    if dg is None or not dg.get("battle"):
        return
    if not dg["over"]:
        field_end(False, "You sound the retreat.")
    state = dg
    dg = None
    if state["arena"]:
        view_mode = "city"
        arena_payout(state)
        return
    view_mode = "map"
    if state["kind"] == "defend":
        defence_finish(state)
    elif state["result"]:
        conclude_hero_battle(state["kind"], state["pid"], state["result"], bonus_xp=4 * state["hero_kills"])

def field_retreat():
    if dg and not dg["over"]:
        if dg["arena"]:
            field_end(False, "You yield the fight.")
        elif dg["kind"] == "defend":
            field_end(False, "You abandon the town; your soldiers slip out the back gate.")
        else:
            field_end(False, "You sound the retreat; your army falls back.")

def field_toggle_auto():
    if dg and not dg["over"]:
        dg["auto"] = not dg["auto"]
        dg["auto_t"] = now()
        dg_log("The battle plays out on its own; your hero fights by instinct. Press P to take control again."
               if dg["auto"] else "You take control of your hero again.")

# ----- Rounds -----
def field_hero_target():
    return {"hero": True, "x": dg["px"], "y": dg["py"]}

def field_foes(side):
    if side == "ally":
        return dg["monsters"]
    return dg["allies"] + ([] if dg["hero_down"] else [field_hero_target()])

def dg_ally_at(x, y):
    if not dg or not dg.get("battle"):
        return None
    return next((a for a in dg["allies"] if a["x"] == x and a["y"] == y), None)

def dg_occupied(x, y):
    return dg_monster_at(x, y) or dg_ally_at(x, y)

def field_in_range(u, a, b):
    if u["range"] <= 1:
        return abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1
    d = math.hypot(a[0] - b[0], a[1] - b[1])
    return 0 < d <= u["range"] + 0.01

def field_path(u, target):
    """Shortest walk to a tile from which u can hit target; failing that, the reachable tile
    closest to it (so blocked figures still edge forward)."""
    start = (u["x"], u["y"])
    goal_pt = (target["x"], target["y"])
    blocked = {(t["x"], t["y"]) for t in dg["allies"] + dg["monsters"] if t is not u}
    if not dg["hero_down"]:
        blocked.add((dg["px"], dg["py"]))
    prev, q, goal = {start: None}, [start], None
    best, best_d = start, math.hypot(start[0] - goal_pt[0], start[1] - goal_pt[1])
    i = 0
    while i < len(q):
        c = q[i]
        i += 1
        if c != start and field_in_range(u, c, goal_pt):
            goal = c
            break
        for dx, dy in DIRS4:
            n = (c[0] + dx, c[1] + dy)
            if n in prev or n in blocked or not dg["grid"][n[1]][n[0]]:
                continue
            prev[n] = c
            q.append(n)
            d = math.hypot(n[0] - goal_pt[0], n[1] - goal_pt[1])
            if d < best_d - 0.01:
                best, best_d = n, d
    goal = goal or best
    path = []
    while goal != start:
        path.append(goal)
        goal = prev[goal]
    return path[::-1]

def field_unit_act(u):
    if u["stun"] > 0:
        u["stun"] -= 1
        return
    if u["unit"] == "Healer" and field_heal(u):
        return
    if u.get("engine") and field_engine_act(u):
        return
    foes = field_foes(u["side"])
    if not foes:
        return
    here = (u["x"], u["y"])
    target = min(foes, key=lambda f: (not field_in_range(u, here, (f["x"], f["y"])),
                                      math.hypot(f["x"] - u["x"], f["y"] - u["y"]), f.get("hp", 0)))
    moved = False
    if not field_in_range(u, here, (target["x"], target["y"])):
        path = field_path(u, target)
        for c in path[:u["speed"]]:
            if not moved:
                u["from"], u["move_t"] = (u["x"], u["y"]), now()
                dg_fx("dust", (u["x"], u["y"]), (u["x"], u["y"]), (176, 160, 128), 0.45)
            u["x"], u["y"] = c
            moved = True
            if field_in_range(u, c, (target["x"], target["y"])):
                break
    if field_in_range(u, (u["x"], u["y"]), (target["x"], target["y"])):
        field_strike(u, target, charge=moved and u["unit"] == "Cavalry")

def field_strike(u, target, charge=False):
    tx, ty = target["x"], target["y"]
    a = (u["x"], u["y"])
    if u["unit"] in ("Archers", "Marksman") or (u["range"] > 1 and not u["splash"]):
        dg_fx("arrow", a, (tx, ty), (235, 225, 190), 0.22)
        play_sound("arrow", 0.45)
    elif u["unit"] in ("Mages", "Battle-Mage") or u["splash"]:
        dg_fx("bolt", a, (tx, ty), (200, 140, 255), 0.25)
        play_sound("spell", 0.35)
        dg_fx("burst", (tx, ty), (tx, ty), (200, 140, 255), 0.35, radius=1.2)
    else:
        u["lunge_t"], u["lunge"] = now(), (tx - u["x"], ty - u["y"])
        dg_fx("slash", (tx, ty), (tx, ty), (255, 220, 140) if charge else (235, 235, 245), 0.25)
        dg_fx("spark", (tx, ty), (tx, ty), (255, 236, 170), 0.22)
        play_sound("clash", 0.5)
    dmg = u["atk"] * (1.3 if charge else 1.0) * MATCHUP.get(u["unit"], {}).get(target.get("unit"), 1.0) \
        + random.randint(-1, 1)
    if u["side"] == "ally":
        dmg *= (1.3 if dg.get("rally") else 1.0) * (1 + talent("archer_pct") * (u["unit"] == "Archers")
                                                    + talent("mage_pct") * (u["unit"] == "Mages"))
    if target.get("hero"):
        _, _, hero_def = dg_hero_stats()
        lunge = u["lunge_t"], u["lunge"]
        dg_hero_takes(u, max(1, int(dmg) - hero_def))
        if u["range"] > 1:
            u["lunge_t"], u["lunge"] = lunge  # archers and mages don't step into the blow
    else:
        field_damage(target, max(1, int(dmg) - target["def"]))
    if u["splash"]:
        for o in [f for f in field_foes(u["side"]) if not f.get("hero") and f is not target
                  and max(abs(f["x"] - tx), abs(f["y"] - ty)) <= 1]:
            vs = MATCHUP.get(u["unit"], {}).get(o["unit"], 1.0) / MATCHUP.get(u["unit"], {}).get(target.get("unit"), 1.0)
            field_damage(o, max(1, int(dmg * 0.5 * vs) - o["def"]))

def field_damage(t, dmg):
    if t["side"] == "ally" and talent("troop_dr"):
        dmg = max(1, int(dmg * (1 - min(0.5, talent("troop_dr")))))
    if t.get("marked"):
        dmg = int(dmg * 1.5)
    t["hp"] -= dmg
    t["hit_t"] = now()
    dg_float(t["x"], t["y"], f"-{dmg}", (255, 150, 140) if t["side"] == "ally" else WHITE)
    if t["hp"] <= 0:
        field_kill(t)

def field_kill(t, by_hero=False):
    play_sound("kill", 0.6)
    for key in ("monsters", "allies"):
        if t in dg[key]:
            dg[key].remove(t)
    if dg["target"] is t:
        dg["target"] = None
    t["hp"] = min(t["hp"], 0)
    dg_fx("burst", (t["x"], t["y"]), (t["x"], t["y"]), t["color"], 0.4, radius=0.7)
    if t.get("rival_hero") is not None:
        rival_hero_beaten(t["rival_hero"], "is cut down on the battlefield by your company")
        dg_log(f"{t['name']} falls! Their soldiers waver.")
    elif t.get("engine"):
        if t["engine"] in siege_engines:
            siege_engines.remove(t["engine"])
        dg_log(f"Your {t['kind'].lower()} is smashed to kindling!")
    elif not t.get("companion"):
        corpses = dg.setdefault("corpses", [])
        corpses.append((t["x"], t["y"], t["unit"], t["color"], t["side"] != "ally"))
        del corpses[:-90]
    if t.get("companion"):
        dg_log(f"{t['companion']} is wounded and carried from the field (they will recover).")
    if by_hero:
        note_deed("kills")
        dg["hero_kills"] += 1
        dg["kills"] += 1
        dg_log(f"You cut down a figure of {t['count']:.0f} {t['unit'].lower()}.")

def field_round():
    """Every figure on the field acts once, in a shuffled order."""
    dg["round"] += 1
    order = dg["allies"] + dg["monsters"]
    random.shuffle(order)
    for u in order:
        if dg["over"]:
            return
        if u in dg["allies"] or u in dg["monsters"]:
            field_unit_act(u)
    field_check_end()

def field_check_end():
    """A side breaks when its strength drops below ROUT_AT. If your soldiers break, they flee
    and your hero fights on alone. You lose when your soldiers are gone and your hero is down."""
    if dg["over"]:
        return
    if not dg["monsters"] or field_strength(dg["monsters"]) < ROUT_AT * dg["e_start"]:
        if dg["arena"]:
            arena_next_wave()
        else:
            routed = len(dg["monsters"])
            dg["fled_enemy"] = routed
            field_end(True, f"The enemy breaks and flees{f' ({routed} figures escape)' if routed else ''}!")
        return
    if dg["allies"] and not dg["arena"] and field_strength(dg["allies"]) < dg.get("ally_rout", ROUT_AT) * dg["a_start"]:
        dg["fled"].extend(dg["allies"])
        dg["allies"] = []
        dg_log("Your soldiers break and flee the field!" +
               ("" if dg["hero_down"] else " You fight on alone."))
    if not dg["allies"] and dg["hero_down"]:
        field_end(False, "Your army is beaten.")
    elif dg["round"] >= FIELD_ROUND_LIMIT:
        if dg["kind"] == "defend":
            field_end(True, "Night falls and the attack has stalled: the town holds.")
        else:
            field_end(False, "The day ends with no breakthrough; the defenders hold.")

def field_hero_down():
    dg["hp"] = 0
    dg["hero_down"] = True
    dg["shield"] = 0
    dg["auto_t"] = now()
    dg_log("You are struck down and carried from the field! Your soldiers fight on without you.")

def field_hero_auto():
    """Auto mode: heal when low, use the strongest ready attack, otherwise close in and fight."""
    before = dg["round"]
    def ready(aid):
        return dg["cooldowns"].get(aid, 0) == 0 and dg["mp"] >= ability_mp(aid)
    if "heal" in class_actives() and dg["hp"] < dg["max_hp"] * 0.4 and ready("heal"):
        dg_use_ability("heal")
        return
    # Strongest attack first: abilities with a cooldown or a mana cost, then the free one.
    attacks = sorted((a for a in class_actives() if ABILITIES[a]["target"] in ("ranged", "adjacent")),
                     key=lambda a: -(ABILITIES[a]["cd"] + ABILITIES[a]["mp"]))
    for aid in attacks:
        ab = ABILITIES[aid]
        rng = 4 if aid == "charge" else hero_range()
        if ready(aid) and dg_pick_target(adjacent=ab["target"] == "adjacent", rng=rng):
            dg_use_ability(aid)
            if dg["round"] != before or dg["over"]:
                return
    adj = dg_pick_target(adjacent=True)
    if adj:
        dg_try_move(adj["x"] - dg["px"], adj["y"] - dg["py"])
    elif dg["monsters"]:
        m = min(dg["monsters"], key=lambda o: abs(o["x"] - dg["px"]) + abs(o["y"] - dg["py"]))
        dx, dy = m["x"] - dg["px"], m["y"] - dg["py"]
        steps = [((dx > 0) - (dx < 0), 0), (0, (dy > 0) - (dy < 0))]
        if abs(dy) > abs(dx):
            steps.reverse()
        for sx, sy in steps:
            if (sx or sy) and dg["round"] == before:
                nx, ny = dg["px"] + sx, dg["py"] + sy
                if dg["grid"][ny][nx] and not dg_ally_at(nx, ny):
                    dg_try_move(sx, sy)
    if dg and dg["round"] == before and not dg["over"]:
        dg_wait()

def field_tick():
    """Called every frame: plays rounds on their own while auto is on or the hero is down."""
    if dg is None or not dg.get("battle") or dg["over"]:
        return
    if not (dg["auto"] or dg["hero_down"]):
        return
    if now() - dg["auto_t"] < FIELD_AUTO_STEP:
        return
    dg["auto_t"] = now()
    if dg["hero_down"]:
        dg_end_turn()
    else:
        field_hero_auto()

# ----- The arena -----
def can_arena():
    if city_pid != hero_pid:
        return False, "Your hero must be in this town to fight in its arena."
    if army_size() == 0:
        return False, "You need an army to enter the arena. Recruit volunteers first."
    if arena_used_turn == turn:
        return False, "Your soldiers have fought in the arena this turn. Come back next turn."
    return True, ""

ARENA_UNLOCKS = [(1, "Infantry"), (2, "Archers"), (3, "Cavalry"), (5, "Knights"), (7, "Mages")]

def arena_wave_force(wave):
    """Gladiators: more of them, better trained and more varied with every wave."""
    n = max(3, round(army_size() * (0.4 + 0.15 * wave)))
    units = [u for w, u in ARENA_UNLOCKS if wave >= w]
    lv = min(MAX_LEVEL, 1 + (wave - 1) // 2)
    force = {u: empty_levels() for u in UNIT_COST}
    weights = {"Infantry": 5, "Archers": 3, "Cavalry": 2, "Knights": 1, "Mages": 0.5}
    for _ in range(n):
        u = random.choices(units, [weights[x] for x in units])[0]
        force[u][lv - 1] += 1
    return force

def start_arena():
    global view_mode, arena_used_turn, message
    ok, why = can_arena()
    if not ok:
        message = why
        return
    arena_used_turn = turn
    field_new_state("arena", city_pid, arena=True)
    scale = field_scale(army_size())
    dg.update({"foe": "Gladiators", "scale": scale})
    field_start_side(field_tokens(army, scale, army_mult(), "ally", FACTION_COLORS[PLAYER]), False)
    field_add_companions()
    field_deploy(dg["allies"], [4, 3, 2, 5, 1])
    arena_spawn_wave()
    play_sound("drum")
    view_mode = "battle"
    dg_log(f"The crowd roars in the arena of {PROVINCE_NAMES[city_pid]}! Blunted blades: no soldier dies here. "
           "Survive wave after wave; when you finally fall, your soldiers gain experience for every wave won.")

def arena_spawn_wave():
    force = arena_wave_force(dg["wave"])
    scale = max(dg["scale"], math.ceil(force_size(force) / 20))  # at most ~20 gladiator figures
    tokens = field_tokens(force, scale, 1.0, "enemy", ARENA_COLOR, "Gladiator ")
    for t in tokens:  # stats are measured against your army's figure size, not the crowd cap
        f = math.sqrt(scale / dg["scale"]) * (dg["scale"] / scale) ** 0.45 if scale != dg["scale"] else 1
        t["hp"] = t["max_hp"] = max(1, round(t["max_hp"] * f))
        t["atk"] = max(1, round(t["atk"] * f))
    dg["round"] = 0
    field_start_side(tokens, True)
    field_deploy(dg["monsters"], [15, 14, 16, 13, 12, 17])

def arena_wave_xp(wave):
    return 8 + 4 * wave

def arena_next_wave():
    w = dg["wave"]
    dg["waves_won"] = w
    dg["xp_bank"] += arena_wave_xp(w)
    dg["hero_xp_bank"] += 6 * w
    for t in dg["monsters"]:  # beaten gladiators leave the sand
        dg_fx("burst", (t["x"], t["y"]), (t["x"], t["y"]), t["color"], 0.4, radius=0.6)
    dg["monsters"] = []
    for t in dg["allies"]:
        t["hp"] = min(t["max_hp"], t["hp"] + int((t["max_hp"] - t["hp"]) * ARENA_HEAL + 0.5))
    if not dg["hero_down"]:
        dg["hp"] = min(dg["max_hp"], dg["hp"] + int((dg["max_hp"] - dg["hp"]) * ARENA_HEAL + 0.5))
    dg["wave"] = w + 1
    arena_spawn_wave()
    dg_float(dg["px"], dg["py"] - 1, f"WAVE {w} WON", GOLD)
    play_sound("levelup", 0.7)
    dg_log(f"Wave {w} beaten! Your soldiers have earned {dg['xp_bank']} xp so far. "
           f"Wave {w + 1} enters the sand: {len(dg['monsters'])} gladiators.")

def arena_finish(why):
    w = dg["waves_won"]
    dg_log(f"{why} Your army survived {w} wave{'s' if w != 1 else ''}: soldiers gain {dg['xp_bank']} xp "
           f"and your hero {dg['hero_xp_bank']} xp. No soldier was lost. Click or press Enter to leave.")

def arena_payout(state):
    """Every soldier in your army trains with the experience banked (in rounds of up to 50)."""
    global message
    hero_record["arena_best"] = max(hero_record.get("arena_best", 0), state["waves_won"])
    xp, promoted = state["xp_bank"], 0
    while xp > 0:
        chunk = min(50, xp)
        promoted += sum(gain_experience(army[u], chunk) for u in UNIT_COST)
        xp -= chunk
    levels = gain_hero_xp(state["hero_xp_bank"])
    w = state["waves_won"]
    message = (f"Arena: {w} wave{'s' if w != 1 else ''} survived. Your soldiers gain {state['xp_bank']} xp "
               f"({promoted} promotions); your hero gains {state['hero_xp_bank']} xp."
               + (f" Now level {hero_level}!" if levels else ""))
    if w:
        pending_news.append(f"Crowds cheer a free company that survives {w} waves in the arena of "
                            f"{PROVINCE_NAMES[state['pid']]}.")

# ----- Input -----
def handle_battle_key(event):
    if dg is None:
        return
    if dg["over"]:
        if event.key in (pygame.K_RETURN, pygame.K_e, pygame.K_ESCAPE, pygame.K_SPACE):
            field_leave()
        return
    if event.key == pygame.K_ESCAPE:
        dg_log("Press SOUND THE RETREAT (or YIELD in the arena) to leave, or P to let the battle play out.")
        return
    if dg["hero_down"]:
        return
    if event.key == pygame.K_p:
        field_toggle_auto()
        return
    if dg["auto"]:
        return
    moves = {pygame.K_UP: (0, -1), pygame.K_w: (0, -1), pygame.K_DOWN: (0, 1), pygame.K_s: (0, 1),
             pygame.K_LEFT: (-1, 0), pygame.K_a: (-1, 0), pygame.K_RIGHT: (1, 0), pygame.K_d: (1, 0)}
    if event.key in moves:
        dg_try_move(*moves[event.key])
    elif event.key in (pygame.K_SPACE, pygame.K_e, pygame.K_RETURN):
        dg_wait()
    else:
        aid = ability_for_key(event)
        if aid:
            dg_use_ability(aid)

def battle_click(pos):
    if dg is None:
        return
    if dg["over"]:
        field_leave()
        return
    if dg["hero_down"] or dg["auto"]:
        return
    dungeon_click(pos)

# ----- Drawing -----
# ------------------------- Pixel-art sprites for the battle grid -------------------------
# Every soldier is a small hand-drawn pixel sprite (each letter is one pixel), drawn at a whole-number
# scale so it stays crisp and 8-bit. T/t/U are the side's colour (mid/dark/light), so one drawing
# serves every faction. Each sprite has two walking frames for its legs.
PIXEL_PALETTE = {
    "K": (22, 18, 24), "S": (230, 192, 152), "s": (188, 146, 110), "E": (34, 26, 28),
    "M": (214, 218, 228), "m": (150, 156, 172), "n": (96, 100, 116),
    "W": (150, 104, 58), "w": (98, 66, 38), "L": (128, 86, 52), "l": (86, 58, 36),
    "B": (58, 46, 42), "G": (240, 196, 84), "g": (176, 132, 46), "H": (104, 66, 38),
    "O": (225, 195, 255), "o": (160, 110, 235), "C": (232, 228, 214), "R": (206, 62, 52),
    "F": (146, 100, 62), "f": (104, 70, 44), "N": (58, 40, 30), "Y": (250, 236, 150),
}
SPRITES = {
    "Infantry": ([
        "..........M.",
        ".........mMm",
        "....KKK...W.",
        "...KMMMK..W.",
        "...KmMmmK.W.",
        "...KSSEK..W.",
        "....KSsK..W.",
        "...KtTTKKSW.",
        "..KtTTKUUUK.",
        "..KtTTKUGUK.",
        "..KtTTKUUUK.",
        "...KLlKKUK..",
        "...KttTK....",
    ], ["...KBK.KBK..", "...KBK.KBK..", "..KBBK.KBBK."],
       ["...KBKKBK...", "..KBK..KBK..", ".KBBK...KBBK"]),
    "Archers": ([
        "............",
        "....KKKK....",
        "...KTTTTK...",
        "..KTTSSEK.W.",
        "..KlTSSsKKwK",
        "..KlKSSK.W.K",
        "..KltTTKSW.K",
        "..KlUtTTKW.K",
        "..KltTTK.W.K",
        "...KtTTK.W.K",
        "...KLLLKKwK.",
        "...KtTtK.W..",
        "....KKK.....",
    ], ["...KBK.KBK..", "...KBK.KBK..", "..KBBK.KBBK."],
       ["...KBKKBK...", "..KBK..KBK..", ".KBBK...KBBK"]),
    "Knights": ([
        "....TT.....M",
        "...KTUK...KM",
        "..KMMMMK..KM",
        "..KMMMmnK.KM",
        "..KEEEEnK.KM",
        "..KMMMmnKKGg",
        "...KnmnKKSG.",
        "..KMMMKTTTK.",
        ".KmMMKTUGUTK",
        ".KmMMKTGGGTK",
        ".KmMnKTUGUTK",
        "..KnnKKTGTK.",
        "..KmmmKKTK..",
    ], ["..KnK.KnK...", "..KmK.KmK...", ".KnnK.KnnK.."],
       ["..KnKKnK....", ".KmK..KmK...", "KnnK...KnnK."]),
    "Mages": ([
        "....K.....O.",
        "...KTK...OoO",
        "...KTUK...O.",
        "..KTTTK...W.",
        "..KTTTTK..W.",
        ".KKKKKKKK.W.",
        "...KSESK..W.",
        "...KCSCK..W.",
        "..KTTCTTKSW.",
        "..KTTCTUK.W.",
        "..KtTGTTK.W.",
        "..KTTTTTK.W.",
        ".KTTTTTTTKW.",
    ], [".KtTTTTTtK..", "..KTTTTTK...", "..KBK.KBK..."],
       [".KtTTTTTtK..", "..KTTTTTK...", ".KBK...KBK.."]),
    "Engineers": ([
        "............",
        "....KKKK....",
        "...KLLLLK...",
        "..KLLLLLLK.K",
        "...KSSESK.KmK",
        "...KHSsK.KmmK",
        "...KtTTK.KmK.",
        "..KtTCCKSKW..",
        "..KtTCCK.KW..",
        "..KtTCCK.KW..",
        "...KLlLK..W..",
        "...KtTtK..w..",
        "....KKK......",
    ], ["...KBK.KBK..", "...KBK.KBK..", "..KBBK.KBBK."],
       ["...KBKKBK...", "..KBK..KBK..", ".KBBK...KBBK"]),
    "Cavalry": ([
        "...............M....",
        "........KKK....M....",
        ".......KMMMK...W....",
        ".......KmEmK...W....",
        ".......KSSsK...W....",
        "......KtTTTKKKSW....",
        "......KtTTTTK..W.KK.",
        "...KK.KtTTTTK..WKNFK",
        "..KNFKKUUUUUUKKKNFFEK",
        ".KN.KFUUTTTTUUFFFFFFK",
        "....KFUUTGTTUUFFFKKK.",
        "....KFFUUUUUUFFFFK...",
        "....KFFFFFFFFFFFFK...",
    ], ["....KfK..KfK.KfK.KfK", "....KfK..KfK.KfK.KfK", "....KBK..KBK.KBK.KBK"],
       ["...KfK....KfKKfK..KfK", "..KfK......KfK.KfK..K", "..KBK.....KBK...KBK.."]),
    "Champion": ([
        "....KKKK....",
        "...KGMMGK..M",
        "...KMMMmK..M",
        "...KSESsK..M",
        "....KSSK...M",
        "..KTKMMKTKGg",
        ".KTTKMGKKSG.",
        ".KTUKMMMK...",
        ".KTTKMMmK...",
        "..KTKmmmK...",
        "...KLGLK....",
        "...KmMmK....",
        "....KKK.....",
    ], ["...KnK.KnK..", "...KmK.KmK..", "..KnnK.KnnK."],
       ["...KnKKnK...", "..KmK..KmK..", ".KnnK...KnnK"]),
    "Healer": ([
        "....KKKK..Y.",
        "...KCCCCKYGY",
        "..KCSSECK.Y.",
        "..KCSSsCK.W.",
        "...KCSSK..W.",
        "..KCCTTCKSW.",
        "..KCTTTCK.W.",
        "..KCCGCCK.W.",
        "..KCCGCCK.W.",
        "..KCCCCCK.W.",
        ".KCCCCCCCKW.",
        ".KCCCCCCCK..",
        "..KKKKKKK...",
    ], ["...KBK.KBK..", "...KBK.KBK..", "..KBBK.KBBK."],
       ["...KBKKBK...", "..KBK..KBK..", ".KBBK...KBBK"]),
}
SPRITES["Standard-Bearer"] = SPRITES["Champion"]
SPRITES["Marksman"] = SPRITES["Archers"]
SPRITES["Battle-Mage"] = SPRITES["Mages"]
sprite_cache = {}

def sprite(name, team, scale, frame=0, flip=False, flash=False):
    """A sprite as a surface: team-coloured, scaled, optionally mirrored (to face left) or flashed white."""
    k = (name, team, scale, frame, flip, flash)
    if k in sprite_cache:
        return sprite_cache[k]
    body, legs_a, legs_b = SPRITES[name]
    rows = body + (legs_b if frame else legs_a)
    w = max(len(r) for r in rows)
    pal = dict(PIXEL_PALETTE)
    pal.update({"T": team, "t": shade(team, 0.62), "U": blend(team, (255, 255, 255), 0.4)})
    surf = pygame.Surface((w, len(rows)), pygame.SRCALPHA)
    for yy, row in enumerate(rows):
        for xx, ch in enumerate(row):
            if ch != ".":
                surf.set_at((xx, yy), (255, 255, 255) if flash else pal[ch])
    if flip:
        surf = pygame.transform.flip(surf, True, False)
    surf = pygame.transform.scale(surf, (w * scale, len(rows) * scale))
    sprite_cache[k] = surf
    return surf

# ----- Terrain tiles: pixel textures, made once per ground type and tile size -----
GROUND_STYLES = {
    "plains": {"base": (92, 150, 70), "dark": (74, 128, 56), "light": (118, 176, 86), "extra": [(240, 230, 120), (240, 240, 240)]},
    "forest": {"base": (64, 112, 56), "dark": (48, 90, 44), "light": (86, 136, 64), "extra": [(120, 84, 50), (150, 110, 60)]},
    "hills":  {"base": (126, 132, 92), "dark": (104, 110, 76), "light": (150, 154, 112), "extra": [(160, 156, 150), (110, 106, 100)]},
    "arena":  {"base": (210, 184, 134), "dark": (186, 160, 112), "light": (228, 206, 160), "extra": [(170, 150, 120), (150, 60, 50)]},
}
tile_cache = {}

def ground_tile(ground, ts, variant):
    k = (ground, ts, variant)
    if k in tile_cache:
        return tile_cache[k]
    st = GROUND_STYLES.get(ground, GROUND_STYLES["plains"])
    px = max(2, ts // 14)  # chunky "pixels"
    n = ts // px + 1
    rng = random.Random(variant * 7919 + len(ground))
    surf = pygame.Surface((ts, ts))
    surf.fill(st["base"])
    for yy in range(n):
        for xx in range(n):
            r = rng.random()
            col = st["dark"] if r < 0.07 else st["light"] if r < 0.11 else None
            if col:
                surf.fill(col, (xx * px, yy * px, px, px))
    for _ in range(3 if ground != "arena" else 1):  # tufts of grass, or pebbles on sand
        x0, y0 = rng.randrange(n) * px, rng.randrange(1, n) * px
        if ground == "arena":
            surf.fill(st["dark"], (x0, y0, px * 2, px))
        else:
            surf.fill(st["light"], (x0, y0 - px, px, px * 2))
            surf.fill(st["dark"], (x0 + px, y0, px, px))
    if rng.random() < 0.35:
        surf.fill(rng.choice(st["extra"]), (rng.randrange(1, n - 1) * px, rng.randrange(1, n - 1) * px, px, px))
    tile_cache[k] = surf
    return surf

PROP_SPRITES = {
    "tree": [
        ".....KKKK.....",
        "...KKggGgKK...",
        "..KgGGGgGGgK..",
        ".KgGGYGGGGGgK.",
        ".KgGGGGGGgGgK.",
        "KgGGGGgGGGGggK",
        "KggGGGGGGgGgK.",
        ".KggGgGGGggK..",
        "..KKggggggKK..",
        "....KKwWKK....",
        ".....KwWK.....",
        ".....KwWK.....",
        "....KwwWWK....",
    ],
    "rock": [
        "..............",
        "....KKKK......",
        "..KKmMMmKK....",
        ".KmMMMMMmnK...",
        ".KmMMMmmmnKK..",
        "KnmmMmmnnnmnK.",
        "KnnmmmnnnmmnK.",
        ".KnnnnnnnnnK..",
        "..KKKKKKKKK...",
    ],
    "bush": [
        "..............",
        "....KKK.KKK...",
        "..KKgGgKgGgK..",
        ".KgGGGGgGGGgK.",
        ".KgGYGgGGGgGK.",
        "KggGGGGGgGgggK",
        ".KKgggggggKKK.",
        "...KKKKKKK....",
    ],
    "wall": [
        ".K..K..K..K..K",
        "KWK.KWKKWK.KWK",
        "KWKKWWKKWKKWWK",
        "KWKKWwKKWKKWwK",
        "KwKKWwKKwKKWwK",
        "KLLLLLLLLLLLLK",
        "KWKKWwKKWKKWwK",
        "KwKKwwKKwKKwwK",
        "KwKKwwKKwKKwwK",
        "KLLLLLLLLLLLLK",
        "KwKKwwKKwKKwwK",
        "KwwKwwKKwwKwwK",
        "KKKKKKKKKKKKKK",
    ],
}
PROP_PALETTE = dict(PIXEL_PALETTE)
PROP_PALETTE.update({"G": (64, 128, 60), "g": (40, 92, 44), "Y": (110, 170, 80)})

def prop_sprite(kind, scale):
    k = ("prop", kind, scale)
    if k in sprite_cache:
        return sprite_cache[k]
    rows = PROP_SPRITES[kind]
    w = max(len(r) for r in rows)
    surf = pygame.Surface((w, len(rows)), pygame.SRCALPHA)
    for yy, row in enumerate(rows):
        for xx, ch in enumerate(row):
            if ch != ".":
                surf.set_at((xx, yy), PROP_PALETTE[ch])
    surf = pygame.transform.scale(surf, (w * scale, len(rows) * scale))
    sprite_cache[k] = surf
    return surf

def corpse_sprite(name, team, scale, flip):
    """A fallen soldier: the sprite laid on its side and darkened."""
    k = ("corpse", name, team, scale, flip)
    if k not in sprite_cache:
        s = sprite(name, team, scale, 0, flip).copy()
        s = pygame.transform.rotate(s, 90 if flip else -90)
        s.fill((120, 110, 110, 255), special_flags=pygame.BLEND_RGBA_MULT)
        sprite_cache[k] = s
    return sprite_cache[k]

SQUAD_SIZE = {"Infantry": 3, "Archers": 3, "Engineers": 2, "Mages": 2, "Knights": 2, "Cavalry": 1}
SQUAD_SPOTS = {1: [(0, 10)], 2: [(-9, 4), (9, 10)], 3: [(-11, 2), (11, 3), (0, 12)]}
HERO_SPRITE = {"Knight": "Knights", "Archer": "Archers", "Mage": "Mages"}
shadow_cache = {}

def sprite_scale(ts):
    return max(1, ts // 22)

def draw_shadow(surface, cx, cy, w):
    w = max(6, int(w))
    if w not in shadow_cache:
        s = pygame.Surface((w, max(3, w // 3)), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (0, 0, 0, 90), s.get_rect())
        shadow_cache[w] = s
    s = shadow_cache[w]
    surface.blit(s, (cx - s.get_width() / 2, cy - s.get_height() / 2))

def draw_field_prop(surface, kind, r, ts):
    sc = sprite_scale(ts) + 1
    img = prop_sprite(kind, sc)
    if kind != "wall":
        draw_shadow(surface, r.centerx, r.bottom - ts * 0.12, img.get_width() * 0.8)
    surface.blit(img, (r.centerx - img.get_width() / 2, r.bottom - img.get_height() - ts * 0.06))

def token_screen_pos(t, ts, ox, oy):
    tt = now()
    fx_, fy_ = t["x"], t["y"]
    moving = t["from"] is not None and tt - t["move_t"] < 0.2
    if moving:
        k = ease_in_out((tt - t["move_t"]) / 0.2)
        fx_ = t["from"][0] + (t["x"] - t["from"][0]) * k
        fy_ = t["from"][1] + (t["y"] - t["from"][1]) * k
    cx, cy = ox + fx_ * ts + ts / 2, oy + fy_ * ts + ts / 2
    lu = (tt - t["lunge_t"]) / 0.18
    if 0 <= lu < 1:
        kk = math.sin(math.pi * lu) * ts * 0.25
        n = math.hypot(*t["lunge"]) or 1
        cx += t["lunge"][0] / n * kk
        cy += t["lunge"][1] / n * kk
    return cx, cy, moving

def draw_field_token(surface, t, ts, ox, oy):
    """A squad of pixel soldiers: fewer of them stand as the figure loses health."""
    tt = now()
    cx, cy, moving = token_screen_pos(t, ts, ox, oy)
    hu = (tt - t["hit_t"]) / 0.24
    hit = 0 <= hu < 1
    if hit:
        cx += math.sin(hu * 40) * ts * 0.05
    sc = sprite_scale(ts)
    k = ts / 48
    u = t["unit"]
    flip = t["side"] != "ally"
    solo = t.get("companion") or t.get("engine") or t.get("rival_hero") is not None
    if solo:
        name, count = (u if u in SPRITES else "Champion"), 1
    else:
        name, count = u, SQUAD_SIZE.get(u, 2)
        count = max(1, math.ceil(count * max(0, t["hp"]) / t["max_hp"] - 1e-9))
    # side marker: a coloured base under the squad
    base = pygame.Rect(0, 0, ts * 0.86, ts * 0.3)
    base.center = (cx, cy + ts * 0.3)
    pygame.draw.ellipse(surface, shade(t["color"], 0.45), base)
    ring = GOLD if t.get("companion") else ((255, 90, 70) if t.get("rival_hero") is not None else t["color"])
    pygame.draw.ellipse(surface, ring, base, max(1, sc) + (1 if t.get("rival_hero") is not None else 0))
    spots = sorted(SQUAD_SPOTS[min(3, max(1, count if not solo else 1))], key=lambda p: p[1])
    for i, (dx, dy) in enumerate(spots):
        frame = int(tt * 8 + i) % 2 if moving else 0
        bob = 0 if moving else (sc if int(tt * 1.6 + i * 0.7 + t["x"]) % 2 else 0)
        flash = hit and int(hu * 8) % 2 == 0
        img = sprite(name, t["color"], sc + (1 if t.get("rival_hero") is not None else 0), frame, flip, flash)
        fx_, fy_ = cx + dx * k * (-1 if flip else 1), cy + dy * k
        draw_shadow(surface, fx_, fy_ + ts * 0.1, img.get_width() * 0.7)
        surface.blit(img, (fx_ - img.get_width() / 2, fy_ + ts * 0.1 - img.get_height() + bob))
    if t["stun"]:
        draw_centered("*", SMALL, (150, 210, 255), cx + ts * 0.3, cy - ts * 0.45)
    if t.get("poison"):
        pygame.draw.rect(surface, t["poison"][2], (cx - ts * 0.42, cy - ts * 0.5, 4, 4))
    if t.get("marked"):
        draw_centered("v", SMALL, (255, 140, 100), cx, cy - ts * 0.72)
    # pixel health bar
    bw, bh = int(ts * 0.7), max(3, sc + 1)
    bar = pygame.Rect(int(cx - bw / 2), int(cy - ts * 0.62), bw, bh)
    pygame.draw.rect(surface, (16, 12, 14), bar.inflate(2, 2))
    pygame.draw.rect(surface, (60, 26, 26), bar)
    fill = bar.copy()
    fill.w = int(bw * max(0, t["hp"]) / t["max_hp"])
    pygame.draw.rect(surface, (96, 210, 110) if t["side"] == "ally" else (226, 72, 60), fill)
    if solo:
        label = t.get("label") or t["companion"].split()[0]
        col = GOLD if t.get("companion") else ((255, 120, 100) if t.get("rival_hero") is not None else WHITE)
        draw_text(surface, label, TINY, col, (cx - TINY.size(label)[0] / 2, bar.y - 13))
    elif dg["scale"] > 1 or t["level"] > 1:
        tag = ((f"x{t['count']:.0f}" if dg["scale"] > 1 else "") + (f" L{t['level']}" if t["level"] > 1 else "")).strip()
        tw = TINY.size(tag)[0]
        plate = pygame.Rect(int(cx + ts * 0.46 - tw - 4), int(cy + ts * 0.32), tw + 4, 12)
        pygame.draw.rect(surface, (16, 14, 18), plate)
        draw_text(surface, tag, TINY, WHITE, (plate.x + 2, plate.y))

def draw_field_hero(surface, cx, cy, ts):
    """Your hero on the field: a larger pixel figure of your class that lunges, recoils or glows as it acts."""
    tt = now()
    sc = sprite_scale(ts) + 1
    anim = dg.get("hero_anim")
    u = (tt - anim["t"]) / 0.3 if anim else 9
    flip = dg["facing"][0] < 0
    tilt, oxp, oyp = 0, 0, 0
    if anim and u < 1:
        dx, dy = anim["to"][0] - dg["px"], anim["to"][1] - dg["py"]
        n = math.hypot(dx, dy) or 1
        if anim["kind"] in ("swing", "stab", "staff"):
            kk = math.sin(math.pi * u) * ts * 0.18
            oxp, oyp = dx / n * kk, dy / n * kk
            tilt = -math.sin(math.pi * u) * 18 * (-1 if flip else 1)
        elif anim["kind"] == "shoot":
            oxp = -dx / n * math.sin(math.pi * u) * ts * 0.06
        elif anim["kind"] == "cast":
            oyp = -math.sin(math.pi * u) * ts * 0.08
    img = sprite(HERO_SPRITE[hero_class], ARCHETYPES[hero_class]["color"], sc, 0, flip)
    if tilt:
        img = pygame.transform.rotate(img, tilt)
    feet = (cx + oxp, cy + ts * 0.34 + oyp)
    ring = pygame.Rect(0, 0, ts * 0.9, ts * 0.32)
    ring.center = (cx, cy + ts * 0.32)
    pygame.draw.ellipse(surface, (70, 56, 20), ring)
    pygame.draw.ellipse(surface, GOLD, ring, 2)
    draw_shadow(surface, feet[0], feet[1], img.get_width() * 0.6)
    surface.blit(img, (feet[0] - img.get_width() / 2, feet[1] - img.get_height()))
    if anim and u < 1 and anim["kind"] == "cast":  # a flare at the staff's tip
        tip = (feet[0] + (-1 if flip else 1) * img.get_width() * 0.36, feet[1] - img.get_height() * 0.92)
        glow = int(ts * 0.1 * (1 + math.sin(math.pi * u)))
        pygame.draw.circle(surface, (200, 170, 255), (int(tip[0]), int(tip[1])), glow + 3)
        pygame.draw.circle(surface, WHITE, (int(tip[0]), int(tip[1])), max(2, glow // 2))
    if dg["shield"] > 0 or dg.get("bastion"):
        rs = pygame.Surface((int(ts * 1.2), int(ts * 1.2)), pygame.SRCALPHA)
        col = (140, 180, 255) if dg["shield"] > 0 else (210, 215, 235)
        pygame.draw.circle(rs, (*col, 60), (rs.get_width() // 2, rs.get_height() // 2), int(ts * 0.55))
        pygame.draw.circle(rs, (*col, 170), (rs.get_width() // 2, rs.get_height() // 2), int(ts * 0.55), 2)
        surface.blit(rs, (cx - rs.get_width() / 2, cy - rs.get_height() / 2))
    if dg.get("rally"):
        draw_centered("!", SMALL, GOLD, cx + ts * 0.36, cy - ts * 0.5)

def draw_field_ground(surface, ts, ox, oy, arena):
    tt = now()
    for yy in range(DG_H):
        for xx in range(DG_W):
            r = pygame.Rect(ox + xx * ts, oy + yy * ts, ts, ts)
            if dg["grid"][yy][xx] or (xx, yy) in dg["props"]:
                surface.blit(ground_tile(dg["ground"], ts, (xx * 7 + yy * 13) % 6), r)
            elif arena:  # the stands: stone tiers packed with a cheering crowd
                surface.blit(ground_tile("hills", ts, (xx + yy) % 6), r)
                surface.fill((92, 86, 82), r)
                px = max(2, ts // 16)
                rng = random.Random(xx * 31 + yy)
                for row in range(3):
                    surface.fill((70, 64, 62), (r.x, r.y + (row + 1) * ts // 3 - px, ts, px))
                    for c in range(4):
                        hx = r.x + px + c * ts // 4 + rng.randrange(px)
                        cheer = px if int(tt * 3 + rng.random() * 4) % 2 and (dg.get("over") or rng.random() < 0.7) else 0
                        hy = r.y + row * ts // 3 + px - cheer
                        surface.fill(rng.choice([(200, 70, 60), (70, 110, 200), (220, 200, 90), (120, 170, 90)]),
                                     (hx, hy + px * 2, px * 2, px * 2))
                        surface.fill((230, 196, 160), (hx, hy, px * 2, px * 2))
            else:  # hedgerows ringing the field
                surface.blit(ground_tile("forest", ts, (xx + yy) % 6), r)
                img = prop_sprite("bush", sprite_scale(ts) + 1)
                surface.blit(img, (r.centerx - img.get_width() / 2, r.bottom - img.get_height()))
    for c in dg.get("corpses", []):  # the fallen stay where they fell
        x, y, unit, color, flip = c
        cx, cy = ox + x * ts + ts / 2, oy + y * ts + ts / 2
        sc = sprite_scale(ts)
        pygame.draw.ellipse(surface, (110, 24, 24), (cx - ts * 0.26, cy + ts * 0.12, ts * 0.52, ts * 0.18))
        img = corpse_sprite(unit if unit in SPRITES else "Infantry", color, sc, flip)
        surface.blit(img, (cx - img.get_width() / 2, cy + ts * 0.26 - img.get_height()))
    for (xx, yy), prop in sorted(dg["props"].items(), key=lambda kv: kv[0][1]):
        draw_field_prop(surface, prop, pygame.Rect(ox + xx * ts, oy + yy * ts, ts, ts), ts)
    walls = dg.get("wall_hp", {})
    if walls:
        top = max(walls.values()) if dg.get("wall_max") is None else dg["wall_max"]
        dg.setdefault("wall_max", top)
        for (xx, yy), hp in walls.items():
            if hp < dg["wall_max"]:
                bar = pygame.Rect(ox + xx * ts + ts * 0.15, oy + yy * ts + 2, ts * 0.7, 4)
                pygame.draw.rect(surface, (16, 12, 14), bar.inflate(2, 2))
                fill = bar.copy()
                fill.w = int(bar.w * hp / dg["wall_max"])
                pygame.draw.rect(surface, (220, 180, 90), fill)

def draw_battle_view(surface):
    view = pygame.Rect(0, 0, VIEW_W, SCREEN_H)
    old_clip = surface.get_clip()
    surface.set_clip(view)
    arena = dg["arena"]
    surface.fill((60, 46, 36) if arena else (26, 44, 28), view)
    ts, ox, oy = dungeon_geometry()
    draw_field_ground(surface, ts, ox, oy, arena)
    for t in sorted(dg["allies"] + dg["monsters"], key=lambda t: t["y"]):
        draw_field_token(surface, t, ts, ox, oy)
        if t is dg["target"]:
            r = pygame.Rect(0, 0, ts - 4, ts - 4)
            r.center = (ox + t["x"] * ts + ts // 2, oy + t["y"] * ts + ts // 2)
            for cx_, cy_, sx, sy in ((r.left, r.top, 1, 1), (r.right, r.top, -1, 1), (r.left, r.bottom, 1, -1),
                                     (r.right, r.bottom, -1, -1)):
                pygame.draw.line(surface, GOLD, (cx_, cy_), (cx_ + sx * ts * 0.22, cy_), 3)
                pygame.draw.line(surface, GOLD, (cx_, cy_), (cx_, cy_ + sy * ts * 0.22), 3)
    hx, hy = ox + dg["px"] * ts + ts // 2, oy + dg["py"] * ts + ts // 2
    if dg["hero_down"]:
        img = corpse_sprite(HERO_SPRITE[hero_class], ARCHETYPES[hero_class]["color"], sprite_scale(ts) + 1, False)
        surface.blit(img, (hx - img.get_width() / 2, hy + ts * 0.3 - img.get_height()))
        draw_centered("KO", TINY, DEFEAT_RED, hx, hy - ts * 0.3)
    else:
        draw_field_hero(surface, hx, hy, ts)
    draw_dg_effects(surface, ts, ox, oy)
    t = now()
    dg["floats"] = [f for f in dg["floats"] if t - f["t"] < 0.9]
    for f in dg["floats"]:
        u = (t - f["t"]) / 0.9
        draw_popup_text(surface, f["text"], SMALL, f["color"], ox + f["x"] * ts + ts // 2,
                        oy + f["y"] * ts + ts * 0.1 - 22 * u, int(255 * (1 - u)), plate=False)
    if arena:
        title = f"Arena of {PROVINCE_NAMES[dg['pid']]}  -  Wave {dg['wave']}"
        sub = f"Waves won: {dg['waves_won']}   Soldier xp banked: {dg['xp_bank']}"
    else:
        title = {"bandits": f"Battle: the {dg['foe']}", "assault": f"Assault on {PROVINCE_NAMES[dg['pid']]}",
                 "defend": f"Defence of {PROVINCE_NAMES[dg['pid']]}"}[dg["kind"]]
        sub = (f"1 figure = {dg['scale']} soldier{'s' if dg['scale'] != 1 else ''}   "
               f"Round {dg['round']}/{FIELD_ROUND_LIMIT}")
    draw_text(surface, title, TITLE, ARENA_COLOR if arena else GOLD, (24, 18))
    draw_text(surface, sub + "     Arrows/WASD: move & melee   Space: wait   P: auto   ability keys: see right",
              SMALL, MUTED, (24, 52))
    if dg["over"]:
        if arena:
            text, color = f"{dg['waves_won']} WAVE{'S' if dg['waves_won'] != 1 else ''} SURVIVED", GOLD
        else:
            text, color = ("VICTORY!", GOLD) if dg["won"] else ("DEFEAT", DEFEAT_RED)
            if dg["kind"] == "defend":
                text = "THE TOWN HOLDS!" if dg["won"] else "THE TOWN FALLS"
        draw_popup_text(surface, text, BIG, color, VIEW_W / 2, SCREEN_H / 2 - 20, 255)
        draw_popup_text(surface, "Click or press Enter to leave the field", SMALL, WHITE, VIEW_W / 2, SCREEN_H / 2 + 30, 255)
    elif dg["hero_down"]:
        draw_popup_text(surface, "You are down: the battle plays out without you", SMALL, WHITE, VIEW_W / 2, 92, 230)
    elif dg["auto"]:
        draw_popup_text(surface, "AUTO: press P to take control", SMALL, GOLD, VIEW_W / 2, 92, 230)
    surface.set_clip(old_clip)

def draw_strength_bar(x, y, w, label, tokens, start, color):
    frac = max(0.0, min(1.0, field_strength(tokens) / max(start, 1)))
    draw_text(screen, label, TINY, MUTED, (x, y))
    info = f"{len(tokens)} figures"
    draw_text(screen, info, TINY, WHITE, (x + w - TINY.size(info)[0], y))
    bar = pygame.Rect(x, y + 14, w, 10)
    pygame.draw.rect(screen, (38, 44, 54), bar, border_radius=3)
    fill = bar.copy()
    fill.w = int(bar.w * frac)
    if fill.w:
        pygame.draw.rect(screen, color, fill, border_radius=3)
    rx = bar.x + int(bar.w * ROUT_AT)
    pygame.draw.line(screen, WHITE, (rx, bar.y - 2), (rx, bar.bottom + 1), 1)
    return y + 30

def draw_battle_sidebar():
    x = VIEW_W + 18
    w = SIDEBAR_W - 36
    draw_sidebar_header(x)
    max_hp, atk, dfn = dg_hero_stats()
    y = 188
    draw_text(screen, "THE ARENA" if dg["arena"] else ("DEFENCE" if dg["kind"] == "defend" else "FIELD BATTLE"),
              TINY, MUTED, (x, y))
    y += 14
    title = (f"Wave {dg['wave']}" if dg["arena"] else
             dg["foe"] if dg["kind"] == "bandits" else PROVINCE_NAMES[dg["pid"]])
    if dg["kind"] == "defend":
        title = f"Hold {PROVINCE_NAMES[dg['pid']]}"
    draw_text(screen, title, FONT if FONT.size(title)[0] < w - 100 else SMALL, GOLD, (x, y))
    who = f"{hero_class} Lv{hero_level}"
    draw_text(screen, who, SMALL, ARCHETYPES[hero_class]["color"], (x + w - SMALL.size(who)[0], y + 3))
    y += 26
    for label, val, top, col, back in (("HP", max(0, dg["hp"]), dg["max_hp"], (200, 60, 60), (50, 24, 24)),
                                       ("MP", dg["mp"], dg["max_mp"], (80, 120, 230), (24, 30, 60))):
        if not top:
            continue
        bar = pygame.Rect(x, y, w, 14)
        pygame.draw.rect(screen, back, bar, border_radius=4)
        fill = bar.copy()
        fill.w = int(bar.w * val / top)
        if fill.w:
            pygame.draw.rect(screen, col, fill, border_radius=4)
        extra = f"  +{dg['shield']} shield" if label == "HP" and dg["shield"] else ""
        draw_centered("DOWN" if label == "HP" and dg["hero_down"] else f"{label} {val} / {top}{extra}",
                      TINY, WHITE, bar.centerx, bar.centery)
        y += 18
    y += 4
    y = draw_strength_bar(x, y, w, "YOUR ARMY", dg["allies"], dg["a_start"], FACTION_COLORS[PLAYER])
    y = draw_strength_bar(x, y, w, "GLADIATORS" if dg["arena"] else "THE ENEMY", dg["monsters"], dg["e_start"],
                          ARENA_COLOR if dg["arena"] else DEFEAT_RED)
    draw_text(screen, "ABILITIES", TINY, MUTED, (x, y))
    y += 14
    acting = not dg["over"] and not dg["hero_down"] and not dg["auto"]
    for i, aid in enumerate(class_actives()):
        ab = ABILITIES[aid]
        cd = dg["cooldowns"].get(aid, 0)
        cost = ability_mp(aid)
        rect = pygame.Rect(x + (i % 2) * 134, y + (i // 2) * 26, 130, 22)
        ui_button(f"[{ab['key']}] {ab['name']}", rect, (70, 70, 110) if ab["fx"] != "melee" else (80, 70, 60),
                  lambda a=aid: dg_use_ability(a), enabled=acting and cd == 0 and dg["mp"] >= cost)
        status = f"{cd}t" if cd else (f"{cost}mp" if cost else "")
        if status:
            draw_text(screen, status, TINY, (255, 200, 120), (rect.right - TINY.size(status)[0] - 3, rect.y - 1))
    y += ((len(class_actives()) + 1) // 2) * 26 + 6
    if dg["over"]:
        ui_button("RETURN TO TOWN" if dg["arena"] else "RETURN TO THE MAP", (x, y, w, 30), (64, 78, 96), field_leave)
    elif dg["kind"] == "defend":
        ui_button("TAKE CONTROL  (P)" if dg["auto"] else "AUTO-FIGHT  (P)", (x, y, w, 26), (60, 90, 130),
                  field_toggle_auto, enabled=not dg["hero_down"])
        y += 30
        ui_button("ABANDON THE TOWN", (x, y, w, 26), (120, 60, 60), field_retreat)
    else:
        ui_button("TAKE CONTROL  (P)" if dg["auto"] else "AUTO-FIGHT  (P)", (x, y, w, 26), (60, 90, 130),
                  field_toggle_auto, enabled=not dg["hero_down"])
        y += 30
        ui_button("YIELD  (keep the xp won)" if dg["arena"] else "SOUND THE RETREAT", (x, y, w, 26),
                  (120, 60, 60), field_retreat)
    msg_y = SCREEN_H - 112
    draw_text(screen, "LOG", TINY, MUTED, (x, msg_y))
    wrap_text(screen, message, SMALL, WHITE, pygame.Rect(x, msg_y + 16, w, 92))

def draw_battle_choice(x, y):
    """The page that opens before a battle: let it be simulated, or lead it on the field."""
    w = SIDEBAR_W - 36
    p = battle_preview(battle_kind)
    if p is None:
        draw_text(screen, "There is no one left to fight here.", SMALL, MUTED, (x, y))
        return
    rows = [("Your army", f"{p['mine']:,}", WHITE), (p["name"], f"{p['theirs']:,}", DEFEAT_RED)]
    if p["mult"] > 1.001:
        rows.append(("Their defences", f"+{round((p['mult'] - 1) * 100)}%", MUTED))
    m = p["matchup"]
    rows.append(("Matchup", f"{'+' if m >= 1 else '-'}{abs(round((m - 1) * 100))}%",
                 (110, 200, 120) if m > 1.02 else (DEFEAT_RED if m < 0.98 else WHITE)))
    rows.append(("Combined arms", f"+{round((p['arms'] - 1) * 100)}%", WHITE))
    ratio = p["my_power"] / max(p["their_power"], 1)
    odds = ("Overwhelming" if ratio > 2 else "Favourable" if ratio > 1.25 else "Even" if ratio > 0.8
            else "Risky" if ratio > 0.5 else "Grim")
    rows.append(("Odds", odds, (110, 200, 120) if ratio > 1.25 else (GOLD if ratio > 0.8 else DEFEAT_RED)))
    for label, value, color in rows:
        draw_text(screen, label, SMALL, MUTED, (x, y))
        draw_text(screen, value, SMALL, color, (x + w - SMALL.size(value)[0], y))
        y += 19
    if p["counter"]:
        draw_text(screen, f"Best counter to them: {p['counter']}", TINY, MUTED, (x, y + 2))
        y += 16
    y += 6
    ok = army_size() > 0 and hero_moves > 0
    ui_button("AUTO-RESOLVE", (x, y, w, 30), (140, 62, 52), lambda: hero_battle(battle_kind), enabled=ok)
    y += 33
    wrap_text(screen, "Quick: simulated from both armies' strength and make-up.", TINY, MUTED,
              pygame.Rect(x, y, w, 28))
    y += 30
    ui_button("LEAD THE BATTLE", (x, y, w, 30), (150, 112, 40), lambda: start_field_battle(battle_kind), enabled=ok)
    y += 33
    figs = f"{p['my_figs']} v {p['their_figs']} figures"
    scale = f", each = {p['scale']} soldiers" if p["scale"] > 1 else ""
    wrap_text(screen, f"Fight on a grid as your hero ({figs}{scale}). Your abilities, spells and gear all count.",
              TINY, MUTED, pygame.Rect(x, y, w, 42))

def enter_city(pid):
    global view_mode, city_pid, message
    if pid not in cities:
        cities[pid] = make_city(pid)
    view_mode = "city"
    city_pid = pid
    close_city_page()
    message = f"You ride through the gates of {PROVINCE_NAMES[pid]}."

def leave_city():
    global view_mode, message
    close_city_page()
    view_mode = "map"
    message = "You return to the realm map."

def click_city(pos):
    global message
    it = city_item_at(*pos)
    if it is None:
        return
    if it["kind"] == "plot":
        open_plot(it)
    elif it["kind"] == "tavern":
        open_tavern()
    elif it["kind"] == "dungeon":
        ok, why = can_delve()
        if ok:
            start_dungeon()
        else:
            message = why
    elif it["kind"] == "arena":
        ok, why = can_arena()
        if ok:
            start_arena()
        else:
            message = why
    else:
        message = f"{it['name']}: {it['desc']}."

def end_turn():
    """Finish the round (after the rivals have moved): income, levies, bandits, the Gazette."""
    global turn, gold, news, message, hero_moves, had_realm
    turn += 1
    owned = sum(1 for pid in range(30) if owner[pid] == player_faction)
    markets = realm_buildings("market")
    income = ADVENTURER_INCOME + owned * TAX_PER_PROVINCE + 25 * markets
    gold += income
    for f in ai_gold:
        ai_gold[f] += int((120 + 35 * len(owned_by(f)) + 25 * faction_buildings(f, "market"))
                          * DIFFICULTIES[difficulty]["ai_income"])
    if owned:
        events = [f"Turn {turn}: your {owned} town{'s' if owned != 1 else ''} pay {income} gold in taxes"
                  + (f" and trade ({markets} market{'s' if markets != 1 else ''})." if markets else ".")]
    else:
        events = [f"Turn {turn}: odd jobs and tournament prizes earn you {income} gold."]
    if had_realm and owned == 0:
        events.insert(0, "Your last town has fallen, but you live on. Raise another army!")
    elif owned == 30:
        events.insert(0, "All six realms now bow to a single crown: yours!")
    had_realm = owned > 0
    if pending_news:
        events.extend(pending_news)
    else:
        events.append("No major battle has been recorded this season.")
    pending_news.clear()

    rng = random.Random(turn*91)
    for pid in range(30):
        if rng.random() < 0.38:
            troop_type = rng.choice(["Infantry", "Archers", "Cavalry"])
            troops[pid][troop_type][0] += rng.randint(3, 16)  # new levies start at level 1
    if turn % 2 == 0:
        pid = rng.randrange(30)
        events.append(f"Rumors from {PROVINCE_NAMES[pid]} speak of restless border patrols.")
    if len(bandit_camps) < MAX_BANDIT_CAMPS and random.random() < 0.6:
        pid = spawn_bandits()
        if pid is not None:
            events.append(f"Travellers report {bandit_camps[pid]['name'].lower()} camped near {PROVINCE_NAMES[pid]}.")
    tick_gates(events)
    rival_heroes_new_turn(events)
    news = events
    hero_moves = max_moves()

    report = ""
    if player_turn_report["lost"]:
        report += " Lost: " + ", ".join(player_turn_report["lost"]) + "."
    if player_turn_report["held"]:
        n = player_turn_report["held"]
        report += f" Held off {n} attack{'s' if n != 1 else ''}."
    player_turn_report["lost"].clear()
    player_turn_report["held"] = 0
    message = f"Turn {turn} begins. +{income} gold, moves restored.{report}"
    hero_record["peak_towns"] = max(hero_record["peak_towns"], owned)
    hero_record["turns"] = turn
    record_turn_stats()
    gazette_archive.append(make_issue())
    del gazette_archive[:-GAZETTE_KEEP]
    save_game("auto")

def end_turn_and_show():
    """End Turn button / Tab: the rivals take their turns (animated), then the Gazette opens."""
    start_enemy_turn()


SPRITES.update({
    "Ram": ([
        "....KKKKKKKK....",
        "...KTTTTTTTTK...",
        "..KTtTtTtTtTTK..",
        ".KKKKKKKKKKKKKK.",
        ".KW..........WK.",
        ".KWKKKKKKKKKKWKK",
        ".KWwWWWWWWWWWmMK",
        ".KWKKKKKKKKKKWKK",
        ".KW..........WK.",
        "KKKKKKKKKKKKKKKK",
    ], [".KnmK......KnmK.", ".KmnK......KmnK.", "..KK........KK.."],
       [".KmnK......KmnK.", ".KnmK......KnmK.", "..KK........KK.."]),
    "Catapult": ([
        "............KK..",
        "...........KnnK.",
        "..........KWKK..",
        ".........KWK....",
        "........KWK.....",
        ".......KWK......",
        "..KK..KWK.......",
        "..KWKKWK........",
        ".KWWWWWWWWWWWK..",
        ".KWwKTTTKKKwWK..",
        "KKKKKKKKKKKKKKK.",
    ], [".KnmK......KnmK.", ".KmnK......KmnK.", "..KK........KK.."],
       [".KmnK......KmnK.", ".KnmK......KnmK.", "..KK........KK.."]),
})
PROP_SPRITES["rubble"] = [
    "..............",
    "..............",
    "..............",
    "......KK......",
    "....KKmmK..K..",
    "..KKmMmnKKwK..",
    ".KmmnnmKwWwK..",
    "KnnmnnKKwwKKK.",
    "KKKKKKKKKKKKKK",
]

# ------------------------- Rival heroes -------------------------
# Every rival faction has a named hero who grows stronger each turn, stands on its front line and
# leads its attacks: an army with its hero fights harder. Beat a hero (on the battle grid, or by
# routing their army) and they are carried off to recover for a few turns.
RIVAL_HERO_DEFS = {
    0: ("Lord Aldren Vale", "Knight"), 1: ("Thane Borra Ironfist", "Knight"), 2: ("Sylwen Greenwarden", "Archer"),
    3: ("Ashka the Cinder Queen", "Mage"), 4: ("Rhys Stormcaller", "Archer"), 5: ("Moira of the Pale Moon", "Mage"),
}
RIVAL_START_LEVEL = {"Easy": 4, "Normal": 10, "Hard": 18}
RIVAL_HERO_STATS = {"Knight": {"hp": 70, "atk": 14, "def": 4, "range": 1},
                    "Archer": {"hp": 44, "atk": 14, "def": 1, "range": 5},
                    "Mage": {"hp": 40, "atk": 16, "def": 1, "range": 3, "splash": True}}
RIVAL_DOWN_TURNS = 3
rival_heroes = {}  # faction -> {"name", "cls", "level", "pid", "down", "wins"}

def init_rival_heroes():
    rival_heroes.clear()
    for f in sorted(ai_personality):
        name, cls = RIVAL_HERO_DEFS[f]
        lands = owned_by(f)
        rival_heroes[f] = {"name": name, "cls": cls, "level": RIVAL_START_LEVEL.get(difficulty, 10),
                           "pid": lands[0] if lands else f * 5, "down": 0, "wins": 0}

def rival_hero_at(pid):
    """(faction, hero) if a rival hero stands in pid and that faction holds it, else (None, None)."""
    for f, h in rival_heroes.items():
        if h["pid"] == pid and not h["down"] and owner.get(pid) == f:
            return f, h
    return None, None

def rival_hero_mult(h):
    return 1.05 + 0.004 * h["level"] if h else 1.0

def rival_short(h):
    return h["name"].split()[-1] if h["name"].split()[0] in ("Lord", "Thane", "Captain") else h["name"].split()[0]

def rival_hero_beaten(f, how):
    h = rival_heroes.get(f)
    if not h or h["down"]:
        return
    h["down"] = RIVAL_DOWN_TURNS
    pending_news.append(f"{h['name']}, hero of the {FACTIONS[f][0]}, {how} and is carried from the field.")

def rival_hero_won(f, where):
    h = rival_heroes.get(f)
    if h and not h["down"]:
        h["wins"] += 1
        h["level"] = min(MAX_HERO_LEVEL, h["level"] + 2)
        if h["wins"] % 3 == 1:
            pending_news.append(f"{h['name']} leads the {FACTION_SHORT[f]} to victory at {where}.")

def rival_heroes_new_turn(events):
    """End of turn: heroes train (+1 level), the wounded recover, the homeless find a new hall."""
    for f, h in rival_heroes.items():
        lands = owned_by(f)
        if not lands:
            continue
        h["level"] = min(MAX_HERO_LEVEL, h["level"] + 1)
        if h["down"]:
            h["down"] -= 1
            if not h["down"]:
                h["pid"] = max(lands, key=total_troops)
                events.append(f"{h['name']} returns to lead the {FACTIONS[f][0]} (level {h['level']}).")
        elif owner[h["pid"]] != f:
            h["pid"] = max(lands, key=total_troops)

def rival_hero_to_front(f):
    """Before attacking, the hero rides to the strongest province on the border."""
    h = rival_heroes.get(f)
    if not h or h["down"]:
        return
    front = [p for p in owned_by(f) if foreign_neighbours(p)]
    if front:
        h["pid"] = max(front, key=total_troops)

def rival_hero_token(f, scale, side="enemy"):
    h = rival_heroes[f]
    st = RIVAL_HERO_STATS[h["cls"]]
    pl = 1 + (h["level"] - 1) / LEVEL_SCALE
    k = (1 + 0.1 * (pl - 1)) * scale ** 0.45
    hp = max(1, round(st["hp"] * k))
    return {"name": h["name"], "kind": h["cls"], "unit": {"Knight": "Knights", "Archer": "Archers", "Mage": "Mages"}[h["cls"]],
            "side": side, "count": 0, "level": h["level"], "x": 0, "y": 0, "hp": hp, "max_hp": hp,
            "atk": max(1, round(st["atk"] * k)), "def": st["def"] + int(pl) // 3, "range": st["range"], "speed": 1,
            "splash": st.get("splash", False), "large": h["cls"] == "Knight", "boss": True, "stun": 0, "gold": 0,
            "xp": 0, "hit_t": -9.0, "lunge_t": -9.0, "lunge": (0, 0), "color": FACTION_COLORS[f], "from": None,
            "move_t": -9.0, "rival_hero": f, "label": rival_short(h)}

def draw_rival_heroes(surface):
    s = max(0.8, zoom)
    for f, h in rival_heroes.items():
        if h["down"] or owner.get(h["pid"]) != f:
            continue
        x0, y0 = SEEDS[h["pid"]]
        cx, cy = map_to_screen(x0 - 1.3, y0 - 0.6)
        color = FACTION_COLORS[f]
        pygame.draw.ellipse(surface, (20, 20, 24), (cx - 9 * s, cy - 2 * s, 18 * s, 6 * s))
        img = sprite({"Knight": "Knights", "Archer": "Archers", "Mage": "Mages"}[h["cls"]], color, max(1, int(round(s * 1.4))))
        surface.blit(img, (cx - img.get_width() / 2, cy + 2 * s - img.get_height()))
        label = f"Lv{h['level']} {rival_short(h)}"
        txt = TINY.render(label, True, WHITE)
        plate = pygame.Rect(0, 0, txt.get_width() + 8, txt.get_height() + 2)
        plate.midbottom = (int(cx), int(cy - img.get_height() - 2))
        pygame.draw.rect(surface, (12, 14, 20), plate, border_radius=3)
        pygame.draw.rect(surface, color, plate, 1, border_radius=3)
        surface.blit(txt, (plate.x + 4, plate.y + 1))

# ------------------------- Siege engines -------------------------
# Engineers in your army can build rams and catapults (ARMY page). They travel with you. In an
# auto-resolved assault each adds strength and together they cancel Stone Walls; on the battle grid
# they batter breaches in the palisade. A failed assault loses them.
SIEGE_ENGINES = {
    "Ram":      {"cost": 150, "engineers": 10, "turns": 1, "auto": 0.10, "hp": 70, "atk": 3, "wall": 45,
                 "range": 1, "desc": "Smashes gates and palisades up close."},
    "Catapult": {"cost": 320, "engineers": 25, "turns": 2, "auto": 0.15, "hp": 36, "atk": 9, "wall": 30,
                 "range": 6, "splash": True, "desc": "Hurls stones over the field: breaks walls, crushes squads."},
}
MAX_ENGINES = 3
siege_engines = []  # [{"kind", "ready": turn it is finished}]

def engineers_free():
    """Engineers not already tending an engine."""
    return sum(army["Engineers"]) - sum(SIEGE_ENGINES[e["kind"]]["engineers"] for e in siege_engines)

def ready_engines():
    return [e for e in siege_engines if e["ready"] <= turn]

def build_engine(kind):
    global gold, message
    d = SIEGE_ENGINES[kind]
    if len(siege_engines) >= MAX_ENGINES:
        message = f"Your army can haul at most {MAX_ENGINES} siege engines."
    elif engineers_free() < d["engineers"]:
        message = f"A {kind.lower()} needs {d['engineers']} engineers to build and crew it ({max(0, engineers_free())} free)."
    elif gold < d["cost"]:
        message = f"A {kind.lower()} costs {d['cost']} gold."
    else:
        gold -= d["cost"]
        play_sound("coin")
        play_sound("hammer")
        siege_engines.append({"kind": kind, "ready": turn + d["turns"]})
        message = (f"Your engineers start building a {kind.lower()}: ready in {d['turns']} turn"
                   f"{'s' if d['turns'] != 1 else ''}. {d['desc']}")

def siege_auto_mult():
    return 1 + sum(SIEGE_ENGINES[e["kind"]]["auto"] for e in ready_engines())

def lose_engines(why):
    global message
    if ready_engines():
        n = len(ready_engines())
        siege_engines[:] = [e for e in siege_engines if e["ready"] > turn]
        message += f" {n} siege engine{'s are' if n != 1 else ' is'} {why}."

def draw_engine_section(x, y):
    w = SIDEBAR_W - 36
    draw_text(screen, f"SIEGE ENGINES  ({len(siege_engines)}/{MAX_ENGINES}, {max(0, engineers_free())} engineers free)",
              TINY, MUTED, (x, y))
    y += 15
    for i, (kind, d) in enumerate(SIEGE_ENGINES.items()):
        ui_button(f"{kind.upper()} {d['cost']}g", (x + i * (w // 2 + 2), y, w // 2 - 2, 24), (110, 84, 50),
                  lambda k=kind: build_engine(k),
                  enabled=len(siege_engines) < MAX_ENGINES and engineers_free() >= d["engineers"] and gold >= d["cost"])
    y += 28
    if siege_engines:
        parts = [f"{e['kind']} ({'ready' if e['ready'] <= turn else str(e['ready'] - turn) + 't'})" for e in siege_engines]
        draw_text(screen, ", ".join(parts), TINY, WHITE, (x, y))
    else:
        draw_text(screen, f"Rams need {SIEGE_ENGINES['Ram']['engineers']} engineers, catapults "
                          f"{SIEGE_ENGINES['Catapult']['engineers']}.", TINY, MUTED, (x, y))

def engine_tokens(scale):
    tokens = []
    f = scale ** 0.45
    for e in ready_engines():
        d = SIEGE_ENGINES[e["kind"]]
        hp = max(1, round(d["hp"] * f))
        tokens.append({"name": e["kind"], "kind": e["kind"], "unit": e["kind"], "side": "ally", "count": 0, "level": 1,
                       "x": 0, "y": 0, "hp": hp, "max_hp": hp, "atk": max(1, round(d["atk"] * f)), "def": 2,
                       "range": d["range"], "speed": 1, "splash": d.get("splash", False), "large": True, "boss": False,
                       "stun": 0, "gold": 0, "xp": 0, "hit_t": -9.0, "lunge_t": -9.0, "lunge": (0, 0),
                       "color": FACTION_COLORS[PLAYER], "from": None, "move_t": -9.0, "engine": e,
                       "wall": max(1, round(d["wall"] * f)), "label": e["kind"]})
    return tokens

def field_engine_act(u):
    """Engines go for the walls first; with no wall left the ram butts and the catapult shoots squads."""
    walls = list(dg.get("wall_hp", {}))
    if not walls:
        return False
    here = (u["x"], u["y"])
    target = min(walls, key=lambda c: math.hypot(c[0] - u["x"], c[1] - u["y"]))
    goal = {"x": target[0], "y": target[1]}
    if not field_in_range(u, here, target):
        path = field_path(u, goal)
        if path:
            u["from"], u["move_t"] = here, now()
            u["x"], u["y"] = path[0]
            dg_fx("dust", here, here, (176, 160, 128), 0.45)
    if field_in_range(u, (u["x"], u["y"]), target):
        if u["range"] > 1:
            dg_fx("bolt", (u["x"], u["y"]), target, (150, 140, 120), 0.35, size=0.2)
        else:
            u["lunge_t"], u["lunge"] = now(), (target[0] - u["x"], target[1] - u["y"])
        dg_fx("burst", target, target, (170, 140, 100), 0.35, radius=0.8)
        dg_fx("spark", target, target, (255, 220, 150), 0.25)
        dg["wall_hp"][target] -= u["wall"]
        play_sound("boom", 0.6)
        dg_float(target[0], target[1], f"-{u['wall']}", (230, 200, 150))
        if dg["wall_hp"][target] <= 0:
            del dg["wall_hp"][target]
            dg["grid"][target[1]][target[0]] = 1
            dg["props"][target] = "rubble"
            dg_log(f"Your {u['kind'].lower()} smashes a breach in the wall!")
    return True

# ------------------------- Rivals build too -------------------------
AI_BUILD_CHANCE = 0.35
AI_BUILD_COST = 1.6   # rivals pay this much more for a building (their gold runs on a different scale)

def faction_buildings(f, bid):
    return sum(1 for pid in cities if owner[pid] == f and built(pid, bid))

def ai_build(f):
    """A rival with gold to spare raises walls on its most threatened border, a market in its heartland,
    or barracks where it musters troops."""
    if random.random() > AI_BUILD_CHANCE:
        return
    lands = owned_by(f)
    border = sorted((p for p in lands if foreign_neighbours(p)), key=threat, reverse=True)
    inner = [p for p in lands if not foreign_neighbours(p)]
    options = []
    if border:
        options.append(("walls", border[0]))
        options.append(("barracks", max(lands, key=threat)))
    options.append(("market", random.choice(inner or lands)))
    random.shuffle(options)
    for bid, pid in options:
        cost = int(BUILDINGS[bid]["cost"] * AI_BUILD_COST)
        if ai_gold[f] < cost + 300 or built(pid, bid):
            continue
        if pid not in cities:
            cities[pid] = make_city(pid)
        plot = next((it for it in cities[pid]["items"] if it["kind"] == "plot"), None)
        if plot is None:
            continue
        ai_gold[f] -= cost
        plot.update({"kind": bid, "name": BUILDINGS[bid]["name"], "desc": BUILDINGS[bid]["desc"]})
        pending_news.append(f"The {FACTIONS[f][0]} raises {BUILDINGS[bid]['name'].lower()} in {PROVINCE_NAMES[pid]}.")
        add_anim("popup", POPUP_TIME, pid=pid, text=BUILDINGS[bid]["name"], color=blend(FACTION_COLORS[f], WHITE, 0.4))
        return

BUILDING_ICONS = {"walls": (160, 156, 146), "market": (214, 70, 60), "barracks": (150, 140, 124),
                  "forge": (255, 150, 60), "tower": (150, 110, 220), "shrine": (240, 196, 84)}

def draw_building_icons(surface):
    """Small pixel badges by each town for the buildings it has."""
    if zoom < 0.6:
        return
    px = max(2, int(2 * zoom))
    for pid, city in cities.items():
        kinds = [it["kind"] for it in city["items"] if it["kind"] in BUILDING_ICONS]
        if not kinds:
            continue
        x0, y0 = SEEDS[pid]
        cx, cy = map_to_screen(x0, y0 + 1.2)
        start = cx - len(kinds) * px * 2.5
        for i, k in enumerate(kinds):
            bx = start + i * px * 5
            pygame.draw.rect(surface, (16, 14, 18), (bx - 1, cy - 1, px * 4 + 2, px * 4 + 2))
            pygame.draw.rect(surface, BUILDING_ICONS[k], (bx, cy, px * 4, px * 4))
            if k == "walls":
                for j in (0, 2):
                    pygame.draw.rect(surface, (16, 14, 18), (bx + j * px + px // 2, cy, px, px))

# ------------------------- Saving and loading -------------------------
SAVE_DIR = os.environ.get("SIX_REALMS_SAVES", os.path.join(os.path.expanduser("~"), ".six_realms_saves"))
SAVE_SLOTS = ["auto", "quick", "1", "2", "3"]
SAVE_VERSION = 1
INT_KEYED = ("owner", "troops", "bandit_camps", "dungeon_gates", "ai_gold", "ai_personality", "rival_heroes",
             "attacked_from")
SAVE_VARS = ["turn", "gold", "renown", "owner", "troops", "selected_province", "news", "camera_x", "camera_y", "zoom",
             "hero_pid", "hero_level", "hero_xp", "hero_points", "hero_leadership", "hero_strategy", "hero_moves",
             "army", "had_realm", "dungeon_used_turn", "arena_used_turn", "hero_class", "companions", "bandit_camps",
             "dungeon_gates", "ai_gold", "ai_personality", "difficulty", "REALM_NAME", "rival_heroes",
             "siege_engines", "nation_history", "pending_news", "player_turn_report", "turn_stats", "last_turn_stats",
             "gazette_archive", "attacked_from", "hero_name", "hero_record"]

def store_write(name, text):
    """Write a named record (a save slot or the Hall). Files go through a temporary file first."""
    os.makedirs(SAVE_DIR, exist_ok=True)
    target = os.path.join(SAVE_DIR, name)
    tmp = target + ".tmp"
    with open(tmp, "w") as fh:
        fh.write(text)
    os.replace(tmp, target)

def store_read(name):
    """The record's text, or None if there is none."""
    try:
        with open(os.path.join(SAVE_DIR, name)) as fh:
            return fh.read()
    except OSError:
        return None

def store_delete(name):
    target = os.path.join(SAVE_DIR, name)
    if os.path.exists(target):
        os.remove(target)

def store_exists(name):
    return os.path.exists(os.path.join(SAVE_DIR, name))

def store_mtime(name):
    return os.path.getmtime(os.path.join(SAVE_DIR, name))

def slot_file(slot):
    return f"slot_{slot}.json"

def save_path(slot):
    return os.path.join(SAVE_DIR, f"slot_{slot}.json")

def save_game(slot):
    """Write the whole game to a JSON file. Returns True if it worked."""
    global message
    g = globals()
    data = {k: g[k] for k in SAVE_VARS}
    data["hero_gear"] = sorted(hero_gear)
    data["hero_abilities"] = dict(hero_abilities)
    data["UNIT_UNLOCK"] = dict(UNIT_UNLOCK)
    data["buildings"] = {str(pid): [[it["gx"], it["gy"], it["kind"], it["name"], it["desc"]] for it in c["items"]
                                    if it["kind"] in BUILDINGS] for pid, c in cities.items()}
    for k in INT_KEYED:
        data[k] = {str(key): val for key, val in data[k].items()}
    owned = sum(1 for p in range(30) if owner[p] == PLAYER)
    data["meta"] = {"version": SAVE_VERSION, "turn": turn, "level": hero_level, "class": hero_class, "towns": owned,
                    "name": hero_name,
                    "difficulty": difficulty, "time": time.strftime("%Y-%m-%d %H:%M")}
    try:
        store_write(slot_file(slot), json.dumps(data))
    except Exception as e:  # a full disk, or no permission
        message = f"Could not save: {e}"
        return False
    if slot != "auto":
        message = f"Game saved to slot {slot} (turn {turn})."
    return True

def save_meta(slot):
    try:
        text = store_read(slot_file(slot))
        return json.loads(text).get("meta") if text else None
    except (OSError, ValueError, AttributeError):
        return None

def latest_save():
    found = [(store_mtime(slot_file(s)), s) for s in SAVE_SLOTS if store_exists(slot_file(s))]
    return max(found)[1] if found else None

def load_game(slot):
    """Replace the current game with a saved one. Returns True if it worked."""
    global message, owner_version, view_mode, dg, panel, show_newspaper, ai_phase, defence_prompt
    global in_setup, in_intro, difficulty_applied, hero_abilities, hero_traveling, city_pid
    try:
        text = store_read(slot_file(slot))
        if text is None:
            raise ValueError("there is no save in that slot")
        data = json.loads(text)
    except (OSError, ValueError) as e:
        message = f"Could not load slot {slot}: {e}"
        return False
    g = globals()
    for k in INT_KEYED:
        if k in data:
            data[k] = {int(key): val for key, val in data[k].items()}
    for k in SAVE_VARS:
        if k in data:
            g[k] = data[k]
    hero_gear.clear()
    hero_gear.update(data.get("hero_gear", []))
    hero_abilities = TalentRanks(data.get("hero_abilities", {}))
    UNIT_UNLOCK.update(data.get("UNIT_UNLOCK", {}))
    for b in bandit_camps.values():  # armies come back as {unit: levels}
        b["army"] = {u: list(v) for u, v in b["army"].items()}
    cities.clear()
    for pid, items in data.get("buildings", {}).items():
        pid = int(pid)
        cities[pid] = make_city(pid)
        for gx, gy, kind, name, desc in items:
            it = next((i for i in cities[pid]["items"] if i["gx"] == gx and i["gy"] == gy), None)
            if it:
                it.update({"kind": kind, "name": name, "desc": desc})
    animations.clear()
    ai_queue.clear()
    ai_phase = False
    defence_prompt = None
    dg = None
    view_mode, panel, city_pid = "map", None, None
    hero_traveling = False
    show_newspaper = False
    in_setup = in_intro = False
    difficulty_applied = True
    globals()["game_started"] = True
    owner_version += 1
    INTRO_SLIDES[:] = build_intro_slides(REALM_NAME)
    message = f"Loaded slot {slot}: turn {turn}, {hero_class} level {hero_level}."
    return True

delete_armed = None  # the save slot whose DELETE was clicked once (a second click deletes it)
delete_armed_at = 0

def delete_save(slot):
    """Delete a save slot. The first click arms the button; the second deletes the file."""
    global delete_armed, message, delete_armed_at
    if slot not in SAVE_SLOTS:
        return
    if delete_armed != slot:
        delete_armed = slot
        delete_armed_at = pygame.time.get_ticks()
        message = f"Click CONFIRM to delete {slot_title(slot).lower()} for good."
        return
    if confirm_too_soon(delete_armed_at):
        return  # a double-click: stay armed and wait for a deliberate second click
    delete_armed = None
    try:
        store_delete(slot_file(slot))
        message = f"{slot_title(slot)} deleted."
    except OSError as e:
        message = f"Could not delete {slot_title(slot).lower()}: {e}"

def slot_title(slot):
    return {"auto": "Autosave", "quick": "Quicksave"}.get(slot, f"Slot {slot}")

def system_action(fn):
    """Any other button on the save page disarms a pending DELETE."""
    def run():
        global delete_armed
        delete_armed = None
        fn()
    return run

def draw_system_panel(x, y):
    w = SIDEBAR_W - 36
    wrap_text(screen, "Save your game or load a saved one. The game autosaves every turn. F5 quick-saves, "
                      "F9 quick-loads.", TINY, MUTED, pygame.Rect(x, y, w, 30))
    y += 34
    for slot in SAVE_SLOTS:
        meta = save_meta(slot)
        draw_text(screen, slot_title(slot), SMALL, GOLD, (x, y + 3))
        bx = x + w
        armed = delete_armed == slot
        bw = 66 if armed else 34
        bx -= bw
        ui_button("CONFIRM" if armed else "DEL", (bx, y, bw, 22), (170, 60, 50) if armed else (110, 60, 56),
                  lambda s=slot: delete_save(s), enabled=meta is not None)
        bx -= 50
        ui_button("LOAD", (bx, y, 46, 22), (92, 80, 136), system_action(lambda s=slot: load_game(s)),
                  enabled=meta is not None and not busy())
        if slot != "auto":
            bx -= 50
            ui_button("SAVE", (bx, y, 46, 22), (60, 90, 130), system_action(lambda s=slot: save_game(s)),
                      enabled=not busy() and view_mode == "map")
        info = (f"T{meta['turn']} {meta['class']} Lv{meta['level']} - {meta['towns']} towns - {meta['time'][5:]}"
                if meta else "empty")
        draw_text(screen, info, TINY, WHITE if meta else MUTED, (x, y + 25))
        y += 46
    ui_button(f"SOUND: {'ON' if sound_on else 'OFF'}  (F8)", (x, y, w, 26), (60, 90, 130) if sound_on else (64, 78, 96),
              system_action(toggle_sound))
    ui_button("SAVE & EXIT TO MENU", (x, y + 32, w, 26), (110, 84, 50), system_action(exit_to_menu),
              enabled=not busy() and view_mode == "map")

# ------------------------- The Gazette: statistics -------------------------
SEASONS = ["Spring", "Summer", "Autumn", "Winter"]
turn_stats = {"battles": 0, "dead": 0, "captures": 0}
last_turn_stats = {"battles": 0, "dead": 0, "captures": 0}
nation_history = []  # one {faction: score} per turn
gazette_archive = []  # every issue printed so far (a snapshot of what the page showed)
gazette_index = -1    # which issue is open (-1: the latest)
GAZETTE_KEEP = 60

def make_issue():
    """Freeze this turn's paper: the news plus every statistic it prints, so old issues can be reread."""
    you = nation_stats(PLAYER)
    you.update({"class": hero_class, "level": hero_level, "companions": len(companions), "gold": gold,
                "name": hero_name})
    return {"turn": turn, "news": list(news), "realm": REALM_NAME,
            "ranking": [[f, st] for f, st in nation_ranking()],
            "history": [dict(h) for h in nation_history[-12:]],
            "war": dict(last_turn_stats),
            "heroes_out": sum(1 for hh in rival_heroes.values() if not hh["down"]),
            "you": you,
            "gates": [[pid, gt["rank"], gt["trait"], gt["turns"]] for pid, gt in list(dungeon_gates.items())[:4]]}

def open_gazette(index=-1):
    global show_newspaper, gazette_index, message
    if not gazette_archive:
        message = "No Gazette has been printed yet: end a turn to read the first issue."
        return
    gazette_index = index if index >= 0 else len(gazette_archive) - 1
    show_newspaper = True
    play_sound("page")

def flip_gazette(step):
    global gazette_index
    if gazette_archive:
        before = gazette_index
        gazette_index = max(0, min(len(gazette_archive) - 1, gazette_index + step))
        if gazette_index != before:
            play_sound("page")

def gazette_nav_rects():
    w, h = min(1200, SCREEN_W - 40), min(780, SCREEN_H - 30)
    x, y = (SCREEN_W - w) // 2, (SCREEN_H - h) // 2
    return pygame.Rect(x + 26, y + h - 32, 150, 24), pygame.Rect(x + w - 176, y + h - 32, 150, 24)

def nation_stats(f):
    """Provinces, soldiers, hero level, buildings and a power score for a faction (PLAYER is you)."""
    lands = [p for p in range(30) if owner[p] == f]
    soldiers = sum(total_troops(p) for p in lands)
    if f == PLAYER:
        soldiers += army_size()
        hero = hero_level
    else:
        h = rival_heroes.get(f)
        hero = h["level"] if h else 0
    builds = sum(1 for p in lands if p in cities for it in cities[p]["items"] if it["kind"] in BUILDINGS)
    score = 10 * len(lands) + soldiers // 25 + 2 * hero + 3 * builds
    if not lands and f != PLAYER:
        score = 0
    return {"provinces": len(lands), "soldiers": soldiers, "hero": hero, "builds": builds, "score": score}

def nation_ranking():
    rows = [(f, nation_stats(f)) for f in list(ai_personality) + [PLAYER]]
    return sorted(rows, key=lambda r: -r[1]["score"])

def record_turn_stats():
    global last_turn_stats, turn_stats
    nation_history.append({str(f): s["score"] for f, s in nation_ranking()})
    del nation_history[:-30]
    last_turn_stats, turn_stats = dict(turn_stats), {"battles": 0, "dead": 0, "captures": 0}

# ------------------------- The Gazette: the newspaper page -------------------------
PAPER = (234, 222, 192)
PAPER_DARK = (214, 198, 160)
INK = (44, 34, 26)
INK_LIGHT = (110, 92, 70)
gazette_cache = {"key": None, "surface": None}
pixel_fonts = {}

def pixel_text(text, size, color, scale):
    """Text drawn small and blown up without smoothing: chunky 8-bit lettering."""
    k = (text, size, color, scale)
    if k not in pixel_fonts:
        if size not in pixel_fonts:
            pixel_fonts[size] = game_font(size, bold=True)
        img = pixel_fonts[size].render(text, False, color)
        pixel_fonts[k] = pygame.transform.scale(img, (img.get_width() * scale, img.get_height() * scale))
    return pixel_fonts[k]

NEWS_CATEGORIES = [  # (keywords, category, importance)
    (("has fallen", "is no more"), "fallen", 9), (("seizes",), "conquest", 6), (("repels", "held against"), "defence", 4),
    (("carried from the field",), "hero_down", 6), (("leads the",), "hero_win", 5), (("returns to lead",), "hero_back", 3),
    (("rising hero", "upstart hero"), "you", 5), (("clears the", "gate seals"), "dungeon", 3),
    (("dungeon gate",), "gate", 1), (("raises", "rises in"), "build", 2), (("arena",), "arena", 3),
    (("scatters", "bandit"), "bandits", 2), (("joins a rising", "companion"), "companion", 2),
    (("promotions",), "veterans", 1), (("Rumors",), "rumor", 0), (("pay", "tournament prizes"), "economy", -1),
]
HEADLINES = {
    "fallen": "{F} IS NO MORE!", "conquest": "{P} CHANGES HANDS!", "defence": "{P} STANDS FIRM",
    "hero_down": "HERO STRUCK DOWN!", "hero_win": "{H} TRIUMPHANT", "hero_back": "{H} RETURNS",
    "you": "A NEW POWER RISES", "dungeon": "GATE SEALED AT {P}", "gate": "STRANGE LIGHTS NEAR {P}",
    "build": "MASONS AT WORK IN {P}", "arena": "CROWDS ROAR IN {P}", "bandits": "OUTLAWS ON THE ROADS",
    "companion": "SWORDS FOR HIRE", "veterans": "VETERANS HONOURED", "rumor": "WHISPERS IN THE TAVERNS",
    "economy": "COFFERS FILL", "other": "NEWS FROM THE REALMS",
}
FLAVOUR = {
    "fallen": ["Refugees crowd the roads. The old banners are torn down and burned in the square.",
               "The last loyal knights ride for the hills; minstrels already sing of the fall."],
    "conquest": ["New banners fly from the battlements. Merchants wonder whose coin is good now.",
                 "The townsfolk wait behind shuttered windows to learn the price of their new masters."],
    "defence": ["The garrison cheered from the walls as the attackers withdrew in disorder.",
                "Crows circle the field outside the walls; the defenders count their dead and their luck."],
    "hero_down": ["The great champion was borne away on a shield, bloodied but breathing.",
                  "Healers have been summoned from three provinces; the camp is in uproar."],
    "hero_win": ["Their banner went wherever the fighting was thickest.", "Soldiers swear the hero never tires."],
    "you": ["Some call them a sellsword; others, the realm's last hope.",
            "Taverns from coast to coast trade tales of the free company."],
    "dungeon": ["Treasure-laden adventurers were seen leaving the depths.", "The townsfolk sleep easier tonight."],
    "build": ["Masons, carters and coin-counters have flocked to the town.", "Scaffolding rises above the rooftops."],
    "bandits": ["Travellers are advised to ride in company and keep their purses close.",
                "The roads are safer for now, say the carters."],
    "other": ["Our correspondents will report further as news arrives.", "Read all about it in the next edition."],
}

def classify_news(item):
    for words, cat, imp in NEWS_CATEGORIES:
        if any(w.lower() in item.lower() for w in words):
            mine = "your" in item.lower() or "free company" in item.lower() or "hero" in item.lower()
            return cat, imp + (2 if mine and cat in ("conquest", "defence") else 0)
    return "other", 1

def news_subject(item):
    p = next((n for n in sorted(PROVINCE_NAMES, key=len, reverse=True) if n in item), "")
    f = next((FACTIONS[i][0] for i in range(6) if FACTIONS[i][0] in item), "")
    h = next((h["name"] for h in rival_heroes.values() if h["name"] in item), "")
    return p, f, h

def headline_for(item):
    cat, _ = classify_news(item)
    p, f, h = news_subject(item)
    text = HEADLINES.get(cat, HEADLINES["other"])
    if ("{P}" in text and not p) or ("{F}" in text and not f) or ("{H}" in text and not h):
        text = HEADLINES["other"]
    short_f = f.replace("The ", "").upper()
    return text.format(P=p.upper(), F=short_f, H=h.upper())

def draw_illustration(cat, item, w, h, issue_turn=0):
    """A little sepia woodcut in pixel art for the lead story."""
    lw, lh = w // 3, h // 3
    s = pygame.Surface((lw, lh))
    rng = random.Random(issue_turn * 17 + len(item))
    s.fill((150, 190, 230))
    for i in range(6):  # clouds
        cx, cy = rng.randrange(lw), rng.randrange(lh // 3)
        pygame.draw.rect(s, (235, 240, 245), (cx, cy, rng.randrange(8, 18), 3))
    pygame.draw.rect(s, (96, 150, 70), (0, lh * 2 // 3, lw, lh))
    for i in range(40):
        s.set_at((rng.randrange(lw), rng.randrange(lh * 2 // 3, lh)), (70, 120, 52))
    _, f, _ = news_subject(item)
    fid = next((i for i in range(6) if FACTIONS[i][0] == f), PLAYER)
    color = FACTION_COLORS[fid]
    ground = lh * 2 // 3
    def castle(x, burning=False):
        stone = (150, 146, 136)
        pygame.draw.rect(s, stone, (x, ground - 22, 30, 22))
        for tx in (x - 4, x + 26):
            pygame.draw.rect(s, stone, (tx, ground - 30, 8, 30))
            for k in range(3):
                pygame.draw.rect(s, stone, (tx + k * 3, ground - 33, 2, 3))
        pygame.draw.rect(s, (60, 50, 44), (x + 11, ground - 10, 8, 10))
        pygame.draw.line(s, (60, 50, 44), (x + 15, ground - 22), (x + 15, ground - 36))
        pygame.draw.rect(s, color, (x + 16, ground - 36, 8, 5))
        if burning:
            for k in range(14):
                fx, fy = x + rng.randrange(-4, 34), ground - rng.randrange(18, 40)
                pygame.draw.rect(s, rng.choice([(240, 120, 40), (250, 200, 80), (200, 60, 30)]), (fx, fy, 2, 3))
            for k in range(6):
                pygame.draw.rect(s, (90, 90, 90), (x + rng.randrange(0, 30), ground - 44 - k * 3, 4, 3))
    if cat in ("conquest", "defence", "fallen", "other", "veterans"):
        castle(lw - 48, burning=cat == "fallen")
        s.blit(sprite("Knights", color, 1, 0, False), (lw // 2 - 26, ground - 12))
        s.blit(sprite("Infantry", (150, 60, 50), 1, 1, True), (lw // 2 - 12, ground - 11))
        s.blit(sprite("Infantry", color, 1, 0, False), (lw // 2 - 40, ground - 9))
        if cat == "defence":
            for k in range(4):
                pygame.draw.line(s, (60, 40, 30), (lw - 48 - k * 6, ground - 26 + k), (lw - 54 - k * 6, ground - 24 + k))
    elif cat in ("hero_down", "hero_win", "hero_back", "you"):
        img = sprite("Knights", color, 2, 0, False)
        s.blit(img, (lw // 2 - img.get_width() // 2, ground - img.get_height() + 6))
        pygame.draw.line(s, (90, 66, 44), (lw // 2 + 16, ground + 4), (lw // 2 + 16, ground - 34))
        pygame.draw.rect(s, color, (lw // 2 + 17, ground - 34, 12, 8))
    elif cat in ("dungeon", "gate"):
        pygame.draw.ellipse(s, (110, 104, 96), (lw // 2 - 30, ground - 26, 60, 44))
        pygame.draw.ellipse(s, (20, 14, 26), (lw // 2 - 16, ground - 14, 32, 26))
        pygame.draw.ellipse(s, (190, 120, 255), (lw // 2 - 18, ground - 16, 36, 30), 2)
        s.blit(sprite("Archers", color, 1, 0, False), (lw // 2 + 26, ground - 10))
    elif cat in ("build",):
        castle(lw // 2 - 50)
        for k in range(5):
            pygame.draw.line(s, (120, 86, 50), (lw // 2 + 10 + k * 6, ground), (lw // 2 + 10 + k * 6, ground - 26))
        for k in range(4):
            pygame.draw.line(s, (120, 86, 50), (lw // 2 + 10, ground - k * 7), (lw // 2 + 34, ground - k * 7))
        s.blit(sprite("Engineers", color, 1, 0, False), (lw // 2 + 40, ground - 10))
    else:
        for k in range(3):
            pygame.draw.polygon(s, (130, 92, 56), [(20 + k * 30, ground + 4), (32 + k * 30, ground - 14), (44 + k * 30, ground + 4)])
        s.blit(sprite("Infantry", (150, 60, 50), 1, 0, False), (lw // 2 + 20, ground - 9))
    s = pygame.transform.scale(s, (lw * 3, lh * 3))
    s = pygame.transform.grayscale(s)
    s.fill((255, 226, 176), special_flags=pygame.BLEND_RGB_MULT)
    return s

def paper_lines(surface, text, font, color, x, y, w, max_lines=99, gap=2):
    lines = wrap_lines(text, font, w)[:max_lines]
    for line in lines:
        surface.blit(font.render(line, True, color), (x, y))
        y += font.get_linesize() + gap
    return y

def rule(surface, x0, x1, y, double=False):
    pygame.draw.line(surface, INK, (x0, y), (x1, y), 2)
    if double:
        pygame.draw.line(surface, INK, (x0, y + 4), (x1, y + 4), 1)

def you_name_title(issue):
    name = issue.get("you", {}).get("name")
    return f"{name.upper()}'S COMPANY" if name else "YOUR FREE COMPANY"

def build_gazette(w, h, issue, number=1, total=1):
    turn = issue["turn"]
    paper = pygame.Surface((w, h))
    paper.fill(PAPER)
    rng = random.Random(turn)
    for _ in range(900):  # newsprint grain
        paper.set_at((rng.randrange(w), rng.randrange(h)), PAPER_DARK)
    pad = 26
    x0, x1 = pad, w - pad
    # Masthead
    rule(paper, x0, x1, 14, double=True)
    mast = pixel_text("THE SIX REALMS GAZETTE", 18, INK, 3)
    paper.blit(mast, ((w - mast.get_width()) // 2, 26))
    y = 26 + mast.get_height() + 4
    season = SEASONS[(turn - 1) % 4]
    line = f"No. {turn}    ~    {season} of the Year {1411 + (turn - 1) // 4}    ~    Land of {issue['realm']}    ~    One copper"
    img = SMALL.render(line, True, INK_LIGHT)
    paper.blit(img, ((w - img.get_width()) // 2, y))
    y += 22
    rule(paper, x0, x1, y, double=True)
    y += 14
    # Sort the news
    items = [(n, *classify_news(n)) for n in issue["news"]]
    economy = [n for n, c, _ in items if c == "economy"]
    stories = sorted([t for t in items if t[1] != "economy"], key=lambda t: -t[2])
    lead = stories[0] if stories else ("The realms enjoy an uneasy peace.", "other", 0)
    rest = stories[1:]
    left_w = int((x1 - x0) * 0.6)
    lx, rx = x0, x0 + left_w + 22
    rw = x1 - rx
    top = y
    # Lead story
    head = headline_for(lead[0])
    hscale = 2 if pixel_text(head, 16, INK, 2).get_width() <= left_w else 1
    himg = pixel_text(head, 16 if hscale == 2 else 20, INK, hscale)
    paper.blit(himg, (lx, y))
    y += himg.get_height() + 8
    ill_w, ill_h = 330, 186
    ill = draw_illustration(lead[1], lead[0], ill_w, ill_h, turn)
    pygame.draw.rect(paper, INK, (lx - 2, y - 2, ill_w + 4, ill_h + 4), 2)
    paper.blit(ill, (lx, y))
    cap = "Our artist's impression from the scene."
    paper.blit(TINY.render(cap, True, INK_LIGHT), (lx, y + ill_h + 4))
    body = f"{lead[0]} " + random.Random(turn).choice(FLAVOUR.get(lead[1], FLAVOUR["other"]))
    by = paper_lines(paper, body, SMALL, INK, lx + ill_w + 14, y, left_w - ill_w - 14, max_lines=11)
    y = max(y + ill_h + 22, by) + 6
    rule(paper, lx, lx + left_w, y)
    y += 10
    # Secondary stories, two columns
    col_w = (left_w - 18) // 2
    shown = 0
    cols_y = [y, y]
    for item, cat, _ in rest[:4]:
        c = shown % 2
        cx = lx + c * (col_w + 18)
        cy = cols_y[c]
        if cy > h - 120:
            continue
        sub = pixel_text(headline_for(item), 12, INK, 1)
        if sub.get_width() > col_w:
            sub = pygame.transform.smoothscale(sub, (col_w, sub.get_height()))
        paper.blit(sub, (cx, cy))
        cy = paper_lines(paper, item, TINY, INK, cx, cy + sub.get_height() + 4, col_w, max_lines=5) + 10
        cols_y[c] = cy
        shown += 1
    y = max(cols_y)
    # From the front: the remaining reports, one line each
    if rest[4:] and y < h - 90:
        rule(paper, lx, lx + left_w, y)
        paper.blit(pixel_text("IN BRIEF", 12, INK, 1), (lx, y + 6))
        y += 24
        for item, _, _ in rest[4:]:
            if y > h - 70:
                break
            y = paper_lines(paper, "- " + item, TINY, INK, lx, y, left_w, max_lines=2, gap=1) + 2
    # Column rule
    pygame.draw.line(paper, INK, (rx - 12, top), (rx - 12, h - 44), 1)
    # Right column: Balance of Power
    y = top
    paper.blit(pixel_text("BALANCE OF POWER", 14, INK, 1), (rx, y))
    y += 24
    heads = [("#", 0), ("Nation", 18), ("Prov", rw - 196), ("Soldiers", rw - 158), ("Hero", rw - 92), ("Score", rw - 52)]
    for t, ox in heads:
        paper.blit(TINY.render(t, True, INK_LIGHT), (rx + ox, y))
    y += 15
    hist_all = issue["history"]
    prev = hist_all[-2] if len(hist_all) >= 2 else {}
    prev_rank = {int(f): i for i, (f, _) in enumerate(sorted(prev.items(), key=lambda kv: -kv[1]))}
    for i, (f, st) in enumerate(issue["ranking"]):
        row_col = INK if st["provinces"] or f == PLAYER else INK_LIGHT
        if f == PLAYER:
            pygame.draw.rect(paper, PAPER_DARK, (rx - 4, y - 2, rw + 4, 18))
        paper.blit(TINY.render(str(i + 1), True, row_col), (rx, y))
        pygame.draw.rect(paper, FACTION_COLORS[f], (rx + 18, y + 2, 9, 9))
        pygame.draw.rect(paper, INK, (rx + 18, y + 2, 9, 9), 1)
        name = FACTION_SHORT[f] if f != PLAYER else "You"
        paper.blit(TINY.render(name, True, row_col), (rx + 32, y))
        paper.blit(TINY.render(str(st["provinces"]), True, row_col), (rx + rw - 192, y))
        paper.blit(TINY.render(short_count(st["soldiers"]), True, row_col), (rx + rw - 158, y))
        paper.blit(TINY.render(str(st["hero"]), True, row_col), (rx + rw - 88, y))
        paper.blit(TINY.render(str(st["score"]), True, row_col), (rx + rw - 52, y))
        if f in prev_rank:
            d = prev_rank[f] - i
            arrow, col = ("^", (40, 120, 50)) if d > 0 else (("v", (170, 50, 40)) if d < 0 else ("-", INK_LIGHT))
            paper.blit(TINY.render(arrow, True, col), (rx + rw - 12, y))
        if not st["provinces"] and f != PLAYER:
            pygame.draw.line(paper, INK, (rx + 30, y + 7), (rx + rw - 60, y + 7), 1)
        y += 18
    # Score chart: each nation's score over the last turns, in pixel steps
    y += 6
    paper.blit(TINY.render("Power over the last turns", True, INK_LIGHT), (rx, y))
    y += 14
    chart = pygame.Rect(rx, y, rw, 92)
    pygame.draw.rect(paper, PAPER_DARK, chart)
    pygame.draw.rect(paper, INK, chart, 1)
    hist = hist_all[-12:]
    if len(hist) >= 2:
        hi = max(max(hh.values()) for hh in hist)
        lo = min(min(hh.values()) for hh in hist)
        span = max(10, hi - lo)
        for f in list(ai_personality) + [PLAYER]:
            pts = [(chart.x + 4 + i * (chart.w - 8) / (len(hist) - 1),
                    chart.bottom - 4 - (chart.h - 8) * (hh.get(str(f), lo) - lo) / span) for i, hh in enumerate(hist)]
            pygame.draw.lines(paper, FACTION_COLORS[f], False, pts, 3 if f == PLAYER else 2)
    else:
        paper.blit(TINY.render("(the chart fills in as the turns pass)", True, INK_LIGHT), (chart.x + 8, chart.y + 38))
    y = chart.bottom + 12
    # The war in numbers
    rule(paper, rx, x1, y)
    y += 8
    paper.blit(pixel_text("THE WAR IN NUMBERS", 12, INK, 1), (rx, y))
    y += 20
    s = issue["war"]
    for label, val in (("Battles fought", s["battles"]), ("Soldiers fallen", f"{s['dead']:,}"),
                       ("Towns changing hands", s["captures"]), ("Rival heroes in the field", issue["heroes_out"])):
        paper.blit(TINY.render(label, True, INK), (rx, y))
        v = TINY.render(str(val), True, INK)
        paper.blit(v, (x1 - v.get_width(), y))
        y += 15
    # Your realm
    y += 6
    rule(paper, rx, x1, y)
    y += 8
    paper.blit(pixel_text(f"{you_name_title(issue)}", 12, INK, 1), (rx, y))
    y += 20
    if economy:
        y = paper_lines(paper, economy[0], TINY, INK, rx, y, rw, max_lines=3, gap=1) + 3
    you = issue["you"]
    for label, val in (("Towns held", you["provinces"]), ("Soldiers (army + garrisons)", f"{you['soldiers']:,}"),
                       ("Hero", f"{you['class']}, level {you['level']}"), ("Companions", you["companions"]),
                       ("Treasury", f"{you['gold']:,} gold")):
        paper.blit(TINY.render(label, True, INK), (rx, y))
        v = TINY.render(str(val), True, INK)
        paper.blit(v, (x1 - v.get_width(), y))
        y += 15
    # Notices: open dungeon gates
    if y < h - 90 and issue["gates"]:
        y += 6
        rule(paper, rx, x1, y)
        y += 8
        paper.blit(pixel_text("NOTICES", 12, INK, 1), (rx, y))
        y += 18
        for pid, rank, trait, left in issue["gates"]:
            if y > h - 60:
                break
            paper.blit(TINY.render(f"{rank}-rank {trait} gate at {PROVINCE_NAMES[pid]}"
                                   f" ({left} turn{'s' if left != 1 else ''})", True, INK), (rx, y))
            y += 14
    # Footer
    rule(paper, x0, x1, h - 36)
    foot = SMALL.render(f"Issue {number} of {total}   ~   Left/Right: older/newer issues   ~   N or Esc: close",
                        True, INK_LIGHT)
    paper.blit(foot, ((w - foot.get_width()) // 2, h - 28))
    return paper

def draw_newspaper():
    overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 170))
    screen.blit(overlay, (0, 0))
    w, h = min(1200, SCREEN_W - 40), min(780, SCREEN_H - 30)
    if not gazette_archive:
        return
    i = gazette_index if 0 <= gazette_index < len(gazette_archive) else len(gazette_archive) - 1
    issue = gazette_archive[i]
    key = (i, issue["turn"], len(gazette_archive), w, h)
    if gazette_cache["key"] != key:
        gazette_cache["key"], gazette_cache["surface"] = key, build_gazette(w, h, issue, i + 1, len(gazette_archive))
    x, y = (SCREEN_W - w) // 2, (SCREEN_H - h) // 2
    pygame.draw.rect(screen, (20, 16, 12), (x + 6, y + 6, w, h))  # shadow
    screen.blit(gazette_cache["surface"], (x, y))
    older, newer = gazette_nav_rects()
    for rect, label, ok in ((older, "< OLDER ISSUE", i > 0), (newer, "NEWER ISSUE >", i < len(gazette_archive) - 1)):
        if ok:
            pygame.draw.rect(screen, (60, 46, 34), rect, border_radius=3)
            img = SMALL.render(label, True, PAPER)
            screen.blit(img, (rect.centerx - img.get_width() // 2, rect.centery - img.get_height() // 2))

# ------------------------- Your hero's name, deeds and the Hall of Heroes -------------------------
HERO_NAMES = ["Aldric", "Brenna", "Cedric", "Daria", "Edmund", "Freya", "Gareth", "Helena", "Ivo", "Jorun",
              "Kestrel", "Lucan", "Mira", "Nolan", "Orla", "Percival", "Rowan", "Sigrid", "Tristan", "Wren"]
HERO_EPITHETS = ["the Bold", "the Wanderer", "Stormborn", "of the Vale", "Ironheart", "the Fair", "Ashbrand",
                 "the Swift", "Oakenshield", "the Grey"]
HERO_NAME_MAX = 20
hero_name = f"{random.choice(HERO_NAMES)} {random.choice(HERO_EPITHETS)}"
hero_record = {"battles_won": 0, "battles_lost": 0, "towns_taken": 0, "peak_towns": 0, "dungeons": 0,
               "kills": 0, "arena_best": 0, "turns": 0}
HALL_DIFFICULTY = {"Easy": 0.8, "Normal": 1.0, "Hard": 1.3}
show_hall = False
hall_highlight = None     # the entry just added (shown in gold)
retire_armed = False      # the RETIRE button needs a second click
retire_armed_at = 0
hall_retired = False      # True once this hero has retired: the adventure is over

def random_hero_name():
    return f"{random.choice(HERO_NAMES)} {random.choice(HERO_EPITHETS)}"

def short_hero_name():
    return hero_name.split()[0] if hero_name else "Hero"

def note_deed(key, amount=1):
    hero_record[key] = hero_record.get(key, 0) + amount

def skill_points_spent():
    return sum(hero_abilities.values()) + hero_leadership + hero_strategy

def legacy_score():
    """Total points for the Hall: level, conquests, victories, dungeons, the arena, renown, x difficulty."""
    r = hero_record
    raw = (hero_level * 10 + r["peak_towns"] * 40 + r["towns_taken"] * 15 + r["battles_won"] * 5
           + r["dungeons"] * 20 + r["arena_best"] * 5 + r["kills"] + renown + skill_points_spent() * 2)
    return int(raw * HALL_DIFFICULTY.get(difficulty, 1.0))

def hall_path():
    return os.path.join(SAVE_DIR, "hall_of_heroes.json")

HALL_FILE = "hall_of_heroes.json"

def load_hall():
    try:
        text = store_read(HALL_FILE)
        return json.loads(text) if text else []
    except (OSError, ValueError):
        return []

def hero_entry():
    owned = sum(1 for p in range(30) if owner[p] == PLAYER)
    return {"name": hero_name, "class": hero_class, "level": hero_level, "score": legacy_score(),
            "points": skill_points_spent(), "towns": owned, "peak_towns": max(owned, hero_record["peak_towns"]),
            "won": hero_record["battles_won"], "lost": hero_record["battles_lost"], "taken": hero_record["towns_taken"],
            "dungeons": hero_record["dungeons"], "kills": hero_record["kills"], "arena": hero_record["arena_best"],
            "renown": renown, "turns": turn, "difficulty": difficulty, "realm": REALM_NAME,
            "companions": [c["name"] for c in companions], "date": time.strftime("%Y-%m-%d")}

def retire_hero():
    """Enter the Hall of Heroes. The adventure ends (start a new one from the Hall)."""
    global show_hall, hall_highlight, retire_armed, hall_retired, message, retire_armed_at, hall_remove_armed
    if not retire_armed:
        retire_armed = True
        retire_armed_at = pygame.time.get_ticks()
        message = f"Retire {hero_name}? Click CONFIRM to end this adventure and enter the Hall of Heroes."
        return
    if confirm_too_soon(retire_armed_at):
        return  # a double-click: wait for a deliberate second click
    retire_armed = False
    hall_remove_armed = None
    entry = hero_entry()
    hall = load_hall() + [entry]
    try:
        write_hall(hall)
        for slot in ("auto", "quick"):  # a retired hero cannot be continued
            store_delete(slot_file(slot))
    except Exception as e:
        message = f"Could not write the Hall of Heroes: {e}"
        return
    hall_highlight = entry
    hall_retired = True
    play_sound("victory")
    show_hall = True
    message = f"{hero_name} retires to the Hall of Heroes with {entry['score']:,} points."

def open_hall():
    global show_hall, hall_highlight, hall_remove_armed
    hall_highlight = None
    hall_remove_armed = None
    show_hall = True

def close_hall():
    global show_hall, hall_remove_armed
    hall_remove_armed = None
    if hall_retired:
        return  # the adventure is over: start a new one or quit
    show_hall = False

def hall_to_menu():
    """After retiring: leave the Hall for the main menu (the retired hero's adventure is over)."""
    global show_hall, hall_retired, hall_highlight
    show_hall, hall_retired, hall_highlight = False, False, None
    globals()["in_menu"] = True
    globals()["menu_page"] = "main"
    globals()["menu_choice"] = 0

def new_adventure():
    """Start over by relaunching the game, straight to the new-game screens."""
    os.environ["SIX_REALMS_NEW"] = "1"  # the relaunched game goes straight to the new-game screens
    pygame.quit()
    os.execv(sys.executable, [sys.executable, os.path.abspath(sys.argv[0])] + sys.argv[1:])

def hall_buttons():
    w, h = min(1160, SCREEN_W - 60), min(740, SCREEN_H - 50)
    x, y = (SCREEN_W - w) // 2, (SCREEN_H - h) // 2
    if hall_retired:
        return {"new": pygame.Rect(x + w // 2 - 370, y + h - 52, 230, 36),
                "menu": pygame.Rect(x + w // 2 - 115, y + h - 52, 230, 36),
                "quit": pygame.Rect(x + w // 2 + 140, y + h - 52, 230, 36)}
    return {"close": pygame.Rect(x + w // 2 - 120, y + h - 52, 240, 36)}

CONFIRM_DELAY_MS = 400    # a confirming click must come at least this long after arming (no double-clicks)

def confirm_too_soon(armed_at):
    return pygame.time.get_ticks() - armed_at < CONFIRM_DELAY_MS

def write_hall(hall):
    """Write the Hall (through a temporary file on a computer, so a failed write can never wipe it)."""
    store_write(HALL_FILE, json.dumps(hall, indent=1))

hall_remove_armed_at = 0
hall_remove_rects = []    # [(rect, entry)] for the remove buttons drawn last frame
hall_remove_armed = None  # the entry whose remove button was clicked once

def remove_from_hall(entry):
    """First click arms; the second removes that one hero from the Hall file."""
    global hall_remove_armed, hall_highlight, message, hall_remove_armed_at
    if hall_remove_armed != entry:
        hall_remove_armed = entry
        hall_remove_armed_at = pygame.time.get_ticks()
        return
    if confirm_too_soon(hall_remove_armed_at):
        return  # a double-click: stay armed and wait for a deliberate second click
    hall_remove_armed = None
    hall = load_hall()
    if entry in hall:
        hall.remove(entry)  # removes exactly one matching record
        try:
            write_hall(hall)
            message = f"{entry['name']} is removed from the Hall of Heroes."
        except OSError as e:
            message = f"Could not update the Hall of Heroes: {e}"
    if hall_highlight == entry:
        hall_highlight = None

def hall_click(pos):
    global running, hall_remove_armed
    for rect, entry in hall_remove_rects:
        if rect.collidepoint(pos):
            remove_from_hall(entry)
            return
    hall_remove_armed = None  # clicking anywhere else cancels a pending removal
    for name, rect in hall_buttons().items():
        if rect.collidepoint(pos):
            if name == "close":
                close_hall()
            elif name == "new":
                new_adventure()
            elif name == "menu":
                hall_to_menu()
            else:
                running = False
            return

def draw_hall():
    """The Hall of Heroes: every retired hero, best first."""
    overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 200))
    screen.blit(overlay, (0, 0))
    w, h = min(1160, SCREEN_W - 60), min(740, SCREEN_H - 50)
    x, y = (SCREEN_W - w) // 2, (SCREEN_H - h) // 2
    hall_rect = pygame.Rect(x, y, w, h)
    pygame.draw.rect(screen, (26, 22, 30), hall_rect)
    # stone pillars on each side
    for px_ in (x + 8, x + w - 40):
        for k in range(0, h - 16, 16):
            pygame.draw.rect(screen, (70, 64, 76) if (k // 16) % 2 else (82, 76, 88), (px_, y + 8 + k, 32, 15))
    pygame.draw.rect(screen, GOLD, hall_rect, 3)
    title = pixel_text("HALL OF HEROES", 20, GOLD, 3)
    screen.blit(title, (x + (w - title.get_width()) // 2, y + 18))
    sub = SMALL.render("Legends of every adventure, ranked by their total points.  REMOVE (click twice) "
                       "deletes a hero.", True, MUTED)
    screen.blit(sub, (x + (w - sub.get_width()) // 2, y + 26 + title.get_height()))
    hall = sorted(load_hall(), key=lambda e: -e["score"])
    cols = [("#", 0), ("Hero", 28), ("Class", 230), ("Lv", 300), ("Points", 340), ("Skill pts", 410),
            ("Towns now/best", 490), ("Won/Lost", 600), ("Dungeons", 680), ("Kills", 760), ("Turns", 816), ("Difficulty", 870)]
    tx, ty = x + 60, y + 124
    for label, ox in cols:
        screen.blit(TINY.render(label, True, MUTED), (tx + ox, ty))
    ty += 18
    pygame.draw.line(screen, (90, 80, 70), (tx, ty), (x + w - 60, ty), 1)
    ty += 6
    if not hall:
        msg = "No hero has retired yet. Retire one from the HERO page to carve their name here."
        img = SMALL.render(msg, True, MUTED)
        screen.blit(img, (x + (w - img.get_width()) // 2, ty + 60))
    room = (h - 190) // 34
    hall_remove_rects.clear()
    for i, e in enumerate(hall[:room]):
        mine = hall_highlight is not None and e == hall_highlight
        color = GOLD if mine else (WHITE if i < 3 else MUTED)
        if mine:
            pygame.draw.rect(screen, (70, 56, 24), (tx - 6, ty - 3, w - 108, 32))
        medal = [(236, 190, 82), (200, 200, 210), (196, 128, 70)][i] if i < 3 else None
        if medal:
            pygame.draw.circle(screen, medal, (tx + 8, ty + 8), 7)
            screen.blit(TINY.render(str(i + 1), True, (30, 24, 20)), (tx + 5, ty + 2))
        else:
            screen.blit(TINY.render(str(i + 1), True, color), (tx + 4, ty + 2))
        img = sprite({"Knight": "Knights", "Archer": "Archers", "Mage": "Mages"}.get(e["class"], "Knights"),
                     ARCHETYPES.get(e["class"], ARCHETYPES["Knight"])["color"], 1)
        screen.blit(img, (tx + 28, ty - 2))
        screen.blit(SMALL.render(e["name"][:18], True, color), (tx + 46, ty))
        screen.blit(TINY.render(f"{e['realm']}, {e['date']}", True, MUTED), (tx + 46, ty + 16))
        vals = [(e["class"], 230), (str(e["level"]), 300), (f"{e['score']:,}", 340), (str(e["points"]), 410),
                (f"{e['towns']}/{e['peak_towns']}", 490), (f"{e['won']}/{e['lost']}", 600),
                (str(e["dungeons"]), 680), (f"{e['kills']:,}", 760), (str(e["turns"]), 816), (e["difficulty"], 870)]
        for val, ox in vals:
            screen.blit(SMALL.render(val, True, color), (tx + ox, ty))
        armed = hall_remove_armed == e
        rr = pygame.Rect(x + w - 128 - (24 if armed else 0), ty - 1, 72 + (24 if armed else 0), 22)
        draw_button(screen, "CONFIRM?" if armed else "REMOVE", rr, (170, 60, 50) if armed else (86, 56, 56))
        hall_remove_rects.append((rr, e))
        ty += 34
    if len(hall) > room:
        screen.blit(TINY.render(f"...and {len(hall) - room} more", True, MUTED), (tx, ty))
    if hall_highlight:
        e = hall_highlight
        rank = next((i + 1 for i, h_ in enumerate(hall) if h_ == e), len(hall))
        line = f"{e['name']} enters the Hall in place {rank} with {e['score']:,} points."
        img = FONT.render(line, True, GOLD)
        screen.blit(img, (x + (w - img.get_width()) // 2, y + h - 90))
    for name, rect in hall_buttons().items():
        label = {"close": "CLOSE  (Esc)", "new": "NEW ADVENTURE", "menu": "MAIN MENU", "quit": "QUIT"}[name]
        draw_button(screen, label, rect, (64, 111, 79) if name == "new" else (64, 78, 96))

def draw_retire_section(x, y):
    w = SIDEBAR_W - 36
    draw_text(screen, f"LEGACY: {legacy_score():,} points", TINY, GOLD, (x, y))
    deeds = (f"{hero_record['battles_won']} battles won, {hero_record['towns_taken']} towns taken, "
             f"{hero_record['dungeons']} dungeons cleared")
    wrap_text(screen, deeds, TINY, MUTED, pygame.Rect(x, y + 14, w, 28))
    y += 44
    ui_button("HALL OF HEROES", (x, y, w // 2 - 3, 26), (92, 80, 136), open_hall)
    ui_button("CONFIRM RETIRE" if retire_armed else "RETIRE HERO", (x + w // 2 + 3, y, w // 2 - 3, 26),
              (170, 70, 50) if retire_armed else (110, 70, 50), retire_hero, enabled=not busy())

# ----- Setup step 3: name your warrior -----
def name_rects():
    panel_rect, _, _, skip, start = setup_rects()
    box = pygame.Rect(panel_rect.x + 300, panel_rect.y + 200, panel_rect.w - 360, 56)
    dice = pygame.Rect(box.right - 170, box.bottom + 14, 170, 34)
    back = pygame.Rect(panel_rect.x + 30, panel_rect.bottom - 60, 120, 40)
    skip2 = pygame.Rect(panel_rect.x + 170, panel_rect.bottom - 60, 160, 40)
    hall = pygame.Rect(panel_rect.x + 350, panel_rect.bottom - 60, 180, 40)
    return panel_rect, box, dice, back, skip2, start, hall

def draw_name_step():
    panel_rect, box, dice, back, skip2, start, hall = name_rects()
    pygame.draw.rect(screen, PANEL, panel_rect, border_radius=12)
    pygame.draw.rect(screen, (197, 171, 112), panel_rect, 2, border_radius=12)
    x = panel_rect.x + 30
    cls = CLASS_ORDER[class_choice]
    color = ARCHETYPES[cls]["color"]
    draw_text(screen, "Name your warrior", TITLE, GOLD, (x, panel_rect.y + 26))
    pygame.draw.line(screen, (197, 171, 112), (x, panel_rect.y + 74), (panel_rect.right - 30, panel_rect.y + 74), 1)
    draw_text(screen, f"Every legend needs a name. Your {cls.lower()} will be known by it across the six realms,",
              SMALL, MUTED, (x, panel_rect.y + 92))
    draw_text(screen, "in the Gazette's headlines, and one day, perhaps, in the Hall of Heroes.",
              SMALL, MUTED, (x, panel_rect.y + 112))
    # portrait: the class sprite, large
    frame = pygame.Rect(x, panel_rect.y + 160, 230, 280)
    pygame.draw.rect(screen, (18, 24, 32), frame, border_radius=8)
    pygame.draw.rect(screen, color, frame, 2, border_radius=8)
    img = sprite({"Knight": "Knights", "Archer": "Archers", "Mage": "Mages"}[cls], color, 12,
                 int(pygame.time.get_ticks() / 500) % 2 if False else 0)
    screen.blit(img, (frame.centerx - img.get_width() // 2, frame.bottom - img.get_height() - 16))
    draw_text(screen, "Hero name:", SMALL, MUTED, (box.x, box.y - 24))
    pygame.draw.rect(screen, (14, 18, 26), box, border_radius=6)
    pygame.draw.rect(screen, GOLD, box, 2, border_radius=6)
    caret = "_" if (pygame.time.get_ticks() // 500) % 2 == 0 else " "
    draw_text(screen, hero_name + caret, TITLE, WHITE, (box.x + 16, box.y + 14))
    draw_text(screen, f"{len(hero_name)}/{HERO_NAME_MAX} letters.  Type to change it; Backspace deletes.",
              TINY, MUTED, (box.x, box.bottom + 10))
    draw_button(screen, "RANDOM NAME", dice, (92, 80, 136))
    preview = f"\"{hero_name or 'Nameless'}, {cls} of the Free Company\""
    draw_text(screen, preview, FONT, color, (box.x, dice.bottom + 30))
    hall_n = len(load_hall())
    if hall_n:
        draw_text(screen, f"{hall_n} hero{'es' if hall_n != 1 else ''} rest in the Hall of Heroes.", SMALL, MUTED,
                  (box.x, dice.bottom + 64))
    draw_text(screen, "Enter: begin and read the intro.   Esc: back.", SMALL, MUTED, (x, frame.bottom + 22))
    draw_button(screen, "< BACK", back, (64, 78, 96))
    draw_button(screen, "SKIP INTRO", skip2, (64, 78, 96))
    draw_button(screen, "HALL OF HEROES", hall, (92, 80, 136))
    draw_button(screen, "BEGIN: READ THE INTRO", start, (64, 111, 79))

def handle_name_event(event):
    global hero_name, setup_step
    if event.type == pygame.KEYDOWN:
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            finish_setup(read_intro=True)
        elif event.key == pygame.K_ESCAPE:
            setup_step = 1
        elif event.key == pygame.K_BACKSPACE:
            hero_name = hero_name[:-1]
        elif event.unicode and event.unicode.isprintable() and len(hero_name) < HERO_NAME_MAX:
            if event.unicode.isalnum() or event.unicode in " '-.":
                hero_name += event.unicode
    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        _, box, dice, back, skip2, start, hall = name_rects()
        if dice.collidepoint(event.pos):
            hero_name = random_hero_name()
        elif back.collidepoint(event.pos):
            setup_step = 1
        elif skip2.collidepoint(event.pos):
            finish_setup(read_intro=False)
        elif start.collidepoint(event.pos):
            finish_setup(read_intro=True)
        elif hall.collidepoint(event.pos):
            open_hall()

# ------------------------- Main menu -------------------------
# The first screen: an animated pixel-art battle, with Continue, New Game, Load Game (your save
# slots), the Hall of Heroes and Quit. The art is drawn at a low resolution and blown up 4x so every
# pixel shows.
in_menu = os.environ.get("SIX_REALMS_NEW") != "1"  # a relaunch skips the menu
game_started = False      # True once a game is running in this window (a new game then needs a relaunch)
menu_page = "main"        # "main" or "load"
menu_choice = 0
menu_message = ""
MENU_W, MENU_H = 320, 205
menu_static = {"surface": None}
DRAGON = [
    "..............KK......",
    "............KKwwK.....",
    "...........KwwwK......",
    "KK........KwwwK....K..",
    ".KwK....KKwwwwKK..KwK.",
    "..KwwKKKwwwwwwwwKKwwK.",
    "...KwwwwwwwwwwwwwwwwRK",
    "....KKwwwwwwwwwwwKKKK.",
    "......KKKwwK.KwwK.....",
    ".........KK...KK......",
]
DRAGON_UP = [
    "...KK....KK...........",
    "...KwK..KwwK..........",
    "....KwKKwwwK..........",
    ".....KwwwwK.......KK..",
    "......KwwwwKK....KwK..",
    "...KKKwwwwwwwKKKKwwK..",
    "..KwwwwwwwwwwwwwwwwRK.",
    "...KKwwwwwwwwwwwKKKK..",
    ".....KKKwwK.KwwK......",
    "........KK...KK.......",
]

BAYER4 = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]

def _pix_rows(surf, rows, x, y, pal):
    for yy, row in enumerate(rows):
        for xx, ch in enumerate(row):
            if ch != ".":
                surf.set_at((x + xx, y + yy), pal[ch])

def build_menu_static():
    """Sky, sun, mountains, castles and the field: everything that does not move."""
    s = pygame.Surface((MENU_W, MENU_H))
    rng = random.Random(1412)
    bands = [(28, 18, 52), (48, 26, 72), (78, 34, 84), (120, 44, 84), (168, 66, 72), (214, 104, 62), (240, 150, 70),
             (250, 196, 102)]
    horizon = 118
    for y in range(horizon):
        k = y / horizon * (len(bands) - 1)
        i = int(k)
        c = bands[min(i, len(bands) - 1)]
        c2 = bands[min(i + 1, len(bands) - 1)]
        for x in range(MENU_W):  # ordered (Bayer) dither between bands
            s.set_at((x, y), c2 if (k - i) > (BAYER4[y % 4][x % 4] + 0.5) / 16 else c)
    for _ in range(40):
        s.set_at((rng.randrange(MENU_W), rng.randrange(36)), (230, 220, 255))
    # the setting sun, striped by haze
    sx, sy = 168, 104
    for r in range(26, 0, -1):
        col = blend((255, 120, 60), (255, 236, 150), 1 - r / 26)
        pygame.draw.circle(s, col, (sx, sy), r)
    for k in range(4):
        pygame.draw.line(s, (214, 104, 62), (sx - 30, sy - 4 + k * 5), (sx + 30, sy - 4 + k * 5), 1)
    # clouds
    for cx, cy, w in ((40, 30, 40), (230, 22, 54), (120, 50, 34), (280, 60, 30)):
        pygame.draw.rect(s, (110, 58, 96), (cx, cy, w, 3))
        pygame.draw.rect(s, (140, 74, 104), (cx + 4, cy - 2, w - 10, 2))
    # mountains, two layers
    for layer, (col, base, peaks) in enumerate((((70, 40, 86), 112, 11), ((44, 28, 62), 122, 8))):
        pts = [(0, MENU_H)]
        x = -10
        while x < MENU_W + 20:
            pts.append((x, base - rng.randrange(18, 46 - layer * 12)))
            x += rng.randrange(16, 34)
            pts.append((x, base - rng.randrange(0, 12)))
            x += rng.randrange(8, 18)
        pts.append((MENU_W, MENU_H))
        pygame.draw.polygon(s, col, pts)
        for p in pts[1:-1]:
            if p[1] < base - 30 and layer == 0:
                pygame.draw.polygon(s, (200, 180, 220), [(p[0] - 3, p[1] + 5), p, (p[0] + 3, p[1] + 5)])
    # rolling ground
    for y in range(horizon, MENU_H):
        t = (y - horizon) / (MENU_H - horizon)
        c = blend((86, 96, 52), (40, 58, 30), t)
        pygame.draw.line(s, c, (0, y), (MENU_W, y))
    for _ in range(500):
        x, y = rng.randrange(MENU_W), rng.randrange(horizon, MENU_H)
        s.set_at((x, y), blend((110, 120, 62), (30, 46, 24), (y - horizon) / (MENU_H - horizon)))
    # castles on the hills at both ends
    def castle(x, base, color, burning=False):
        stone = (98, 86, 108)
        dark = (70, 60, 82)
        pygame.draw.polygon(s, (60, 70, 40), [(x - 26, base + 10), (x - 10, base - 4), (x + 50, base - 4), (x + 70, base + 10)])
        pygame.draw.rect(s, stone, (x, base - 24, 44, 22))
        for tx in (x - 6, x + 18, x + 42):
            pygame.draw.rect(s, stone, (tx, base - 36, 10, 34))
            pygame.draw.rect(s, dark, (tx, base - 36, 10, 2))
            for k in range(3):
                pygame.draw.rect(s, stone, (tx + k * 4, base - 39, 2, 3))
            pygame.draw.rect(s, (255, 200, 110), (tx + 4, base - 28, 2, 3))
        pygame.draw.rect(s, (30, 22, 30), (x + 18, base - 12, 8, 10))
        pygame.draw.line(s, (40, 30, 30), (x + 23, base - 36), (x + 23, base - 50))
        pygame.draw.rect(s, color, (x + 24, base - 50, 9, 5))
    castle(12, 118, (70, 200, 190))
    castle(262, 116, (206, 62, 52))
    return s

def draw_menu_scene():
    """The battle, animated: soldiers, charges, volleys, a fireball, a dragon, flames and smoke."""
    if menu_static["surface"] is None:
        menu_static["surface"] = build_menu_static()
    s = menu_static["surface"].copy()
    t = pygame.time.get_ticks() / 1000.0
    # smoke and fire on the red castle
    for k in range(7):
        u = (t * 0.35 + k / 7) % 1
        x = 290 + math.sin(u * 6 + k) * 4 + u * 10
        y = 82 - u * 60
        r = 2 + int(u * 6)
        pygame.draw.circle(s, blend((70, 60, 70), (140, 110, 120), u), (int(x), int(y)), r)
    for k in range(10):
        fx = 282 + (k * 7) % 24
        fy = 84 - int(abs(math.sin(t * 9 + k * 1.7)) * 7)
        s.set_at((fx, fy), (255, 210, 90) if k % 2 else (240, 110, 40))
        s.set_at((fx, fy + 1), (240, 110, 40))
    # the dragon, wings beating, crossing the sky
    dx = int((t * 18) % (MENU_W + 80)) - 40
    dy = 40 + int(math.sin(t * 1.3) * 6)
    _pix_rows(s, DRAGON if int(t * 4) % 2 else DRAGON_UP, dx, dy,
              {"K": (20, 10, 24), "w": (60, 28, 52), "R": (255, 140, 60)})
    if int(t * 2) % 5 == 0:  # a breath of fire
        for k in range(10):
            s.set_at((dx + 22 + k, dy + 6 + (k % 3) - 1), (255, 180 - k * 10, 60))
    # the two armies
    left, right = (70, 200, 190), (206, 62, 52)
    mid = 160
    rows = [(132, 0.0), (146, 0.4), (162, 0.8), (180, 1.2)]
    for ry, ph in rows:
        for i in range(7):
            # soldiers surge toward the centre and back
            push = int(math.sin(t * 2 + ph + i * 0.6) * 2)
            lx = mid - 18 - i * 15 + push + (ry % 7)
            rx = mid + 6 + i * 15 - push - (ry % 5)
            kind_l = ["Infantry", "Knights", "Infantry", "Archers", "Infantry", "Archers", "Mages"][(i + ry) % 7]
            kind_r = ["Infantry", "Infantry", "Knights", "Infantry", "Archers", "Engineers", "Infantry"][(i + ry) % 7]
            frame = int(t * 6 + i) % 2
            s.blit(sprite(kind_l, left, 1, frame, False), (lx, ry - 15))
            s.blit(sprite(kind_r, right, 1, frame, True), (rx, ry - 15))
    # cavalry charging in from the left
    cav_x = int((t * 30) % 120) + 20
    for k in range(3):
        s.blit(sprite("Cavalry", left, 1, int(t * 8 + k) % 2, False), (cav_x - k * 24, 186 - (k % 2) * 6))
    # clash sparks along the front
    for k in range(6):
        if int(t * 10 + k * 3) % 4 == 0:
            px, py = mid - 2 + (k % 3) * 3, 120 + k * 11
            for d in ((0, -2), (0, 2), (-2, 0), (2, 0)):
                s.set_at((px + d[0], py + d[1]), (255, 240, 170))
            s.set_at((px, py), WHITE)
    # arrow volleys arcing from both sides
    for k in range(8):
        u = (t * 0.6 + k / 8) % 1
        side = 1 if k % 2 else -1
        x0 = mid - side * 90
        x = x0 + side * u * 150
        y = 120 - math.sin(u * math.pi) * 60 + k * 3
        x2 = x - side * 3
        y2 = y + (math.cos(u * math.pi) * 3)
        pygame.draw.line(s, (40, 30, 26), (int(x), int(y)), (int(x2), int(y2)))
    # a fireball from the mages
    u = (t * 0.45) % 1
    fx = 60 + u * 190
    fy = 120 - math.sin(u * math.pi) * 70
    pygame.draw.circle(s, (255, 120, 40), (int(fx), int(fy)), 3)
    pygame.draw.circle(s, (255, 230, 140), (int(fx), int(fy)), 1)
    for k in range(1, 5):
        s.set_at((int(fx - k * 3), int(fy + k)), (255, 160 - k * 20, 60))
    if u > 0.95:
        pygame.draw.circle(s, (255, 200, 90), (250, 130), int((u - 0.95) * 200))
    # your hero on a crag in the foreground, banner streaming
    pygame.draw.polygon(s, (24, 20, 26), [(0, MENU_H), (0, 168), (18, 158), (40, 162), (56, 176), (70, MENU_H)])
    hero = sprite(HERO_SPRITE.get(hero_class, "Knights"), ARCHETYPES[hero_class]["color"], 2)
    s.blit(hero, (22, 158 - hero.get_height() + 2))
    pole_x = 48
    pygame.draw.line(s, (40, 30, 26), (pole_x, 158), (pole_x, 120))
    for k in range(12):
        wave = int(math.sin(t * 6 - k * 0.6) * 1.5)
        pygame.draw.line(s, (70, 200, 190), (pole_x + 1 + k, 121 + wave), (pole_x + 1 + k, 127 + wave))
    return pygame.transform.scale(s, (MENU_W * 4, MENU_H * 4))

def menu_items():
    last = latest_save()
    items = []
    if last:
        meta = save_meta(last) or {}
        who = meta.get("name") or meta.get("class", "")
        items.append(("continue", f"CONTINUE  -  {who}, turn {meta.get('turn', '?')}"))
    items += [("new", "NEW GAME"), ("load", "LOAD GAME"), ("hall", "HALL OF HEROES")]
    items.append(("quit", "QUIT"))
    return items

def menu_rects():
    items = menu_items()
    w, h = 380, 40
    x = (SCREEN_W - w) // 2
    y0 = 212  # in the open sky, so the battle below stays in view
    return [(key, label, pygame.Rect(x, y0 + i * (h + 8), w, h)) for i, (key, label) in enumerate(items)]

def load_page_rects():
    w = 720
    x = (SCREEN_W - w) // 2
    y0 = 252
    rows = []
    for i, slot in enumerate(SAVE_SLOTS):
        r = pygame.Rect(x, y0 + i * 70, w, 62)
        rows.append((slot, r, pygame.Rect(r.right - 210, r.y + 16, 96, 30), pygame.Rect(r.right - 106, r.y + 16, 96, 30)))
    back = pygame.Rect((SCREEN_W - 200) // 2, y0 + len(SAVE_SLOTS) * 70 + 14, 200, 40)
    return rows, back

def menu_do(key):
    global in_menu, menu_page, running, menu_message, delete_armed
    if key == "continue":
        last = latest_save()
        if last and load_game(last):
            in_menu = False
    elif key == "new":
        if game_started:
            new_adventure()       # a fresh world needs a fresh start
        in_menu = False           # on to the new-game screens
    elif key == "load":
        menu_page = "load"
        delete_armed = None
        menu_message = ""
    elif key == "hall":
        open_hall()
    elif key == "quit":
        running = False

def menu_load(slot):
    global in_menu, menu_message
    if save_meta(slot) and load_game(slot):
        in_menu = False
    else:
        menu_message = message

def menu_delete(slot):
    global menu_message
    delete_save(slot)
    menu_message = message

def handle_menu_event(event):
    global menu_choice, menu_page, delete_armed
    if menu_page == "load":
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            menu_page = "main"
            delete_armed = None
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            rows, back = load_page_rects()
            for slot, r, load_r, del_r in rows:
                if load_r.collidepoint(event.pos):
                    delete_armed = None
                    menu_load(slot)
                    return
                if del_r.collidepoint(event.pos) and save_meta(slot):
                    menu_delete(slot)
                    return
            delete_armed = None
            if back.collidepoint(event.pos):
                menu_page = "main"
        return
    items = menu_rects()
    if event.type == pygame.KEYDOWN:
        if event.key in (pygame.K_UP, pygame.K_w):
            menu_choice = (menu_choice - 1) % len(items)
        elif event.key in (pygame.K_DOWN, pygame.K_s):
            menu_choice = (menu_choice + 1) % len(items)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            menu_do(items[menu_choice % len(items)][0])
        elif event.key == pygame.K_ESCAPE:
            menu_do("new")        # Esc skips ahead to the new-game screens (Esc there quick-starts)
    elif event.type == pygame.MOUSEMOTION:
        for i, (_, _, r) in enumerate(items):
            if r.collidepoint(event.pos):
                menu_choice = i
    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        for key, _, r in items:
            if r.collidepoint(event.pos):
                menu_do(key)

def draw_menu():
    screen.fill((10, 8, 16))
    art = draw_menu_scene()
    screen.blit(art, ((SCREEN_W - art.get_width()) // 2, (SCREEN_H - art.get_height()) // 2))
    # title
    title = pixel_text("SIX REALMS", 26, GOLD, 4)
    shadow = pixel_text("SIX REALMS", 26, (30, 14, 20), 4)
    tx = (SCREEN_W - title.get_width()) // 2
    screen.blit(shadow, (tx + 6, 46))
    screen.blit(title, (tx, 40))
    sub = pixel_text(f"THE LAND OF {REALM_NAME.upper()}", 12, (255, 236, 200), 2)
    screen.blit(pixel_text(f"THE LAND OF {REALM_NAME.upper()}", 12, (30, 14, 20), 2),
                ((SCREEN_W - sub.get_width()) // 2 + 3, 50 + title.get_height() + 3))
    screen.blit(sub, ((SCREEN_W - sub.get_width()) // 2, 50 + title.get_height()))
    shade_ = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    if menu_page == "load":
        shade_.fill((0, 0, 0, 150))
        screen.blit(shade_, (0, 0))
        rows, back = load_page_rects()
        head = pixel_text("YOUR SAVED GAMES", 14, GOLD, 2)
        screen.blit(head, ((SCREEN_W - head.get_width()) // 2, rows[0][1].y - 46))
        for slot, r, load_r, del_r in rows:
            meta = save_meta(slot)
            pygame.draw.rect(screen, (22, 18, 30), r)
            pygame.draw.rect(screen, (197, 171, 112) if meta else (70, 64, 80), r, 2)
            draw_text(screen, slot_title(slot), FONT, GOLD if meta else MUTED, (r.x + 16, r.y + 5))
            if meta:
                who = f"{meta['name']}, " if meta.get("name") else ""
                draw_text(screen, f"{who}{meta['class']} level {meta['level']}", SMALL, WHITE, (r.x + 16, r.y + 28))
                draw_text(screen, f"turn {meta['turn']}  -  {meta['towns']} towns  -  {meta['difficulty']}  -  "
                                  f"saved {meta['time']}", TINY, MUTED, (r.x + 16, r.y + 46))
                draw_button(screen, "LOAD", load_r, (64, 111, 79))
                armed = delete_armed == slot
                draw_button(screen, "CONFIRM" if armed else "DELETE", del_r, (170, 60, 50) if armed else (110, 60, 56))
            else:
                draw_text(screen, "empty", SMALL, MUTED, (r.x + 16, r.y + 34))
        draw_button(screen, "BACK  (Esc)", back, (64, 78, 96))
        if menu_message:
            img = SMALL.render(menu_message, True, (255, 220, 160))
            screen.blit(img, ((SCREEN_W - img.get_width()) // 2, back.bottom + 14))
        return
    items = menu_rects()
    panel = pygame.Rect(items[0][2].x - 24, items[0][2].y - 20, items[0][2].w + 48,
                        items[-1][2].bottom - items[0][2].y + 40)
    box = pygame.Surface(panel.size, pygame.SRCALPHA)
    box.fill((10, 8, 16, 185))
    screen.blit(box, panel.topleft)
    pygame.draw.rect(screen, (197, 171, 112), panel, 2)
    for i, (key, label, r) in enumerate(items):
        sel = i == menu_choice % len(items)
        col = (150, 112, 40) if sel else (40, 34, 52)
        pygame.draw.rect(screen, col, r)
        pygame.draw.rect(screen, GOLD if sel else (110, 96, 120), r, 2)
        img = pixel_text(label, 12, WHITE if sel else (220, 210, 230), 2) if len(label) < 22 else SMALL.render(label, True, WHITE)
        screen.blit(img, (r.centerx - img.get_width() // 2, r.centery - img.get_height() // 2))
        if sel:
            arrow = pixel_text(">", 12, GOLD, 2)
            screen.blit(arrow, (r.x - 26, r.centery - arrow.get_height() // 2))
    hint = SMALL.render("Up/Down and Enter, or click.   Esc: new game.", True, (220, 210, 230))
    screen.blit(hint, ((SCREEN_W - hint.get_width()) // 2, panel.bottom + 12))

def back_to_menu():
    """From the first new-game screen: changed your mind? Back to the main menu."""
    global in_menu, menu_page, menu_choice, menu_message, setup_step
    setup_step = 0
    in_menu, menu_page, menu_choice, menu_message = True, "main", 0, ""

def exit_to_menu():
    """Save to the autosave slot and go back to the main menu (CONTINUE picks up right here)."""
    global in_menu, menu_page, menu_choice, panel, show_newspaper, message, menu_message
    if busy() or view_mode != "map":
        message = "Finish what is happening (and return to the map) before leaving."
        return
    if not save_game("auto"):
        return
    panel = None
    show_newspaper = False
    menu_page, menu_choice, menu_message = "main", 0, f"Saved. CONTINUE returns to {hero_name}."
    in_menu = True

# ------------------------- Computer factions -------------------------
# Every rival faction is run by the computer with a temperament. Each enemy turn
# a faction: recruits with its gold, may reinforce its most threatened border,
# then attacks up to max_attacks times if the odds look good enough.
PLAYER_SEND = 0.5        # share of a province's army the player sends into battle
ENGINEER_RATIO = 50      # 1 engineer per this many attacking soldiers cancels terrain defence
AI_ANIM_SPEED = 1.7      # enemy turns play this much faster (x4 more while Space is held)
AI_COST_MULT = 5         # rivals pay this much per soldier (their armies are at WORLD_TROOP_SCALE)
TEMPERAMENT_COLORS = {"aggressive": (232, 96, 84), "balanced": (230, 190, 80), "passive": (110, 200, 120)}
PERSONALITIES = {
    # spend: share of gold spent each turn; send: share of a province's army sent to attack;
    # attack_ratio: how much stronger (expected) it must be before attacking;
    # player_bias: >1 means it sees you as a juicier target than other rivals.
    "aggressive": {"spend": 0.9, "send": 0.7, "attack_ratio": 1.05, "attack_chance": 0.95, "max_attacks": 2,
                   "move_chance": 0.7, "player_bias": 1.2,
                   "mix": {"Infantry": 0.35, "Cavalry": 0.3, "Knights": 0.25, "Archers": 0.1}},
    "balanced":   {"spend": 0.7, "send": 0.6, "attack_ratio": 1.25, "attack_chance": 0.75, "max_attacks": 1,
                   "move_chance": 0.6, "player_bias": 1.0,
                   "mix": {"Infantry": 0.35, "Archers": 0.25, "Cavalry": 0.2, "Knights": 0.1, "Mages": 0.1}},
    "passive":    {"spend": 0.6, "send": 0.5, "attack_ratio": 1.8, "attack_chance": 0.4, "max_attacks": 1,
                   "move_chance": 0.85, "player_bias": 0.85,
                   "mix": {"Infantry": 0.4, "Archers": 0.45, "Engineers": 0.15}},
}

# Difficulty (chosen on the new-game screen). Rival settings are applied on top of PERSONALITIES.
#   gold: your starting gold      ai_gold: each rival's starting gold
#   ai_income: rivals' income vs yours      rival_army: size of rival starting armies
#   ratio_bonus: added to every rival's attack_ratio (higher = they wait for better odds)
#   bias_mult: multiplies player_bias (higher = they come for you more)
DIFFICULTIES = {
    "Easy":   {"gold": 1500, "ai_gold": 700, "ai_income": 0.75, "rival_army": 0.85,
               "ratio_bonus": 0.25, "bias_mult": 0.8,
               "temperaments": ["aggressive", "balanced", "balanced", "balanced", "passive", "passive"]},
    "Normal": {"gold": 950, "ai_gold": 950, "ai_income": 1.0, "rival_army": 1.0,
               "ratio_bonus": 0.0, "bias_mult": 1.0,
               "temperaments": ["aggressive", "aggressive", "balanced", "balanced", "passive", "passive"]},
    "Hard":   {"gold": 700, "ai_gold": 1300, "ai_income": 1.3, "rival_army": 1.25,
               "ratio_bonus": -0.1, "bias_mult": 1.25,
               "temperaments": ["aggressive", "aggressive", "aggressive", "balanced", "balanced", "passive"]},
}
difficulty = "Normal"
difficulty_applied = False

_temperaments = list(DIFFICULTIES[difficulty]["temperaments"])
random.shuffle(_temperaments)
ai_personality = {f: _temperaments.pop() for f in range(len(FACTIONS)) if f != player_faction}
ai_gold = {f: DIFFICULTIES[difficulty]["ai_gold"] for f in ai_personality}

FACTION_REGIONS = ["northwest", "northeast", "west", "east", "southwest", "southeast"]

def set_player_faction(f):
    """Choose your homeland: the hero starts in faction f's lands. All six factions stay rivals."""
    start_adventure(f * 5 + 2)

def apply_difficulty(name):
    """Set up a new game at this difficulty. Runs once, from the new-game screen."""
    global difficulty, difficulty_applied, gold
    if difficulty_applied:
        return
    difficulty_applied = True
    difficulty = name
    d = DIFFICULTIES[name]
    gold = d["gold"]
    temps = list(d["temperaments"])
    random.shuffle(temps)
    for f in sorted(ai_personality):
        ai_personality[f] = temps.pop()
        ai_gold[f] = d["ai_gold"]
    if d["rival_army"] != 1.0:
        for p in range(30):
            if owner[p] != player_faction:
                for u in UNIT_COST:
                    troops[p][u] = [int(c * d["rival_army"]) for c in troops[p][u]]
    INTRO_SLIDES[:] = build_intro_slides(REALM_NAME)  # the Rivals slide reflects the new temperaments
ai_phase = False    # True while the rivals take their turns
ai_queue = []       # pending enemy actions; each is fn(done) and calls done() when finished
player_turn_report = {"lost": [], "held": 0}

def owned_by(f):
    return [p for p in range(30) if owner[p] == f]

def foreign_neighbours(pid):
    return [p for p in NEIGHBOURS[pid] if owner[p] != owner[pid]]

def threat(pid):
    """Enemy strength next door relative to this province's own."""
    enemy = sum(army_power(troops[p]) for p in foreign_neighbours(pid))
    return enemy / max(army_power(troops[pid]), 1)

def start_enemy_turn():
    global ai_phase, message
    if busy():
        return
    if view_mode == "city":
        leave_city()
    ai_phase = True
    ai_queue.clear()
    for f in sorted(ai_personality):
        if ai_enabled and owned_by(f):
            ai_queue.append(lambda done, f=f: ai_take_turn(f, done))
    message = "The rival realms are on the move. Hold Space to speed up."
    run_next_ai_action()

def run_next_ai_action():
    global ai_phase, show_newspaper, skip_turns
    if ai_queue:
        ai_queue.pop(0)(run_next_ai_action)
        return
    ai_phase = False
    end_turn()
    if skip_turns > 1:  # cheat "turns <n>": go straight into the next turn
        skip_turns -= 1
        start_enemy_turn()
        return
    skip_turns = 0
    open_gazette()  # the newest issue

def ai_take_turn(f, done):
    global message
    temper = ai_personality[f]
    p = PERSONALITIES[temper]
    message = f"Enemy turn: the {FACTIONS[f][0]} ({temper}) makes its move. Hold Space to speed up."
    rival_hero_to_front(f)
    ai_recruit(f, p)
    ai_build(f)
    actions = []
    if random.random() < p["move_chance"]:
        actions.append(lambda d: ai_reinforce(f, d))
    for _ in range(p["max_attacks"]):
        actions.append(lambda d: ai_attack(f, p, d))
    ai_queue[0:0] = actions  # run this faction's actions next, in order
    add_anim("wait", 0.5, blocking=True, on_done=done)

def ai_recruit(f, p):
    provinces = owned_by(f)
    if not provinces:
        return
    target = max(provinces, key=threat)
    budget = ai_gold[f] * p["spend"]
    recruited = 0
    for unit, share in p["mix"].items():
        n = int(budget * share // (UNIT_COST[unit] * AI_COST_MULT))
        if n > 0:
            troops[target][unit][1 if built(target, "barracks") else 0] += n
            ai_gold[f] -= n * UNIT_COST[unit] * AI_COST_MULT
            recruited += n
    if recruited:
        add_anim("popup", POPUP_TIME, pid=target, text=f"+{recruited:,}",
                 color=blend(FACTION_COLORS[f], WHITE, 0.35))

def ai_reinforce(f, done):
    """Move troops toward the most threatened border province."""
    best = None
    for src in owned_by(f):
        if total_troops(src) < 40:
            continue
        for dst in NEIGHBOURS[src]:
            if owner[dst] != f or not foreign_neighbours(dst):
                continue
            if foreign_neighbours(src):
                # Border to border: only if the destination is in much more danger.
                if threat(dst) < 1.5 * threat(src) + 0.2:
                    continue
                share, score = 1 / 3, total_troops(src) * threat(dst) * 0.5
            else:
                share, score = 1 / 2, total_troops(src) * (1 + threat(dst))
            if best is None or score > best[0]:
                best = (score, src, dst, share)
    if best is None:
        done()
        return
    _, src, dst, share = best
    moved_total = 0
    for u in UNIT_COST:
        moved = split_off(troops[src][u], int(sum(troops[src][u]) * share))
        add_levels(troops[dst][u], moved)
        moved_total += sum(moved)
    color = FACTION_COLORS[f]

    def arrived():
        add_anim("popup", POPUP_TIME, pid=dst, text=f"+{moved_total:,}", color=blend(color, WHITE, 0.35))
        done()

    start_march(src, dst, color, column_size(moved_total), on_done=arrived)

def ai_attack(f, p, done):
    """Attack the neighbour with the best expected odds, if they meet this temperament's bar."""
    global message
    best = None
    for src in owned_by(f):
        if total_troops(src) < 60:
            continue
        sent_est = {u: [c * p["send"] for c in troops[src][u]] for u in UNIT_COST}
        power = army_power(sent_est) * rival_hero_mult(rival_hero_at(src)[1])
        for dst in foreign_neighbours(src):
            ratio = power / max(army_power(troops[dst]) * defence_multiplier(dst, sent_est), 1)
            ratio *= composition_mult(sent_est, troops[dst]) / composition_mult(troops[dst], sent_est)
            if owner[dst] == player_faction:
                ratio *= p["player_bias"] * DIFFICULTIES[difficulty]["bias_mult"]
            if best is None or ratio > best[0]:
                best = (ratio, src, dst)
    if (best is None or best[0] < p["attack_ratio"] + DIFFICULTIES[difficulty]["ratio_bonus"]
            or random.random() > p["attack_chance"]):
        done()
        return
    _, src, dst = best
    message = f"The {FACTIONS[f][0]} marches on {PROVINCE_NAMES[dst]}!"
    launch_attack(src, dst, p["send"], after=done)

# ------------------------- Cheat console (for playtesting) -------------------------
# Press ` (backtick) or F1 to open. Set CHEATS_ENABLED = False to remove it.
CHEATS_ENABLED = True
console_open = False
console_text = ""
console_log = ["Cheat console. Type 'help' for commands. ` or Esc closes."]
console_history = []
console_hist_pos = 0
cheat_speed = 1.0    # multiplies all animation speed
ai_enabled = True    # False: rivals skip their turns
skip_turns = 0       # turns still to play automatically ("turns <n>")
CONSOLE_LINES = 24

CHEAT_HELP = [
    "gold [n]                 add gold (default 10,000)",
    "troops [n] [unit|all]    add level-1 troops to the selected province",
    "level [1-10]             set every soldier in the selected province to that level",
    "wipe                     remove all troops from the selected province",
    "take [province|all]      make a province yours (default: the selected one)",
    "give <faction>           hand the selected province to a rival",
    "temper <faction> <aggressive|balanced|passive>",
    "ai on|off                let rivals act on their turns, or skip them",
    "turns <n>                play n turns quickly, then open the Gazette",
    "speed <x>                animation speed multiplier (1 = normal)",
    "xp <n>                   give your hero experience",
    "army [n] [unit|all]      add level-1 soldiers to your army (ignores command)",
    "moves                    restore your hero's moves",
    "bandits [n]              put a bandit camp in the selected province",
    "delve                    allow another dungeon delve this turn",
    "class <knight|mage|archer>   switch class (resets abilities and gear)",
    "gate [rank] [trait]      open a dungeon gate in the selected province",
    "points [n]               give skill points",
    "gear all                 own every gear item for your class",
    "rout | arena             win the current battle / allow the arena again this turn",
    "hire <role> | build <b>  add a companion / raise a building on a plot here",
    "clear                    clear this log",
]

def console_print(line):
    console_log.append(line)
    del console_log[:-CONSOLE_LINES]

def find_province(name):
    name = name.strip().lower()
    exact = [p for p in range(30) if PROVINCE_NAMES[p].lower() == name]
    if exact:
        return exact[0]
    starts = [p for p in range(30) if PROVINCE_NAMES[p].lower().startswith(name)]
    return starts[0] if len(starts) == 1 else None

def find_faction(name):
    name = name.strip().lower()
    for f, (full, _, _) in enumerate(FACTIONS):
        if name and (FACTION_SHORT[f].lower().startswith(name) or full.lower() == name):
            return f
    return None

def run_cheat(command):
    global gold, owner_version, cheat_speed, ai_enabled, skip_turns, console_log
    parts = command.strip().lower().split()
    if not parts:
        return
    cmd, args = parts[0], parts[1:]
    pid = selected_province
    here = PROVINCE_NAMES[pid]
    try:
        if cmd == "help":
            for line in CHEAT_HELP:
                console_print(line)
        elif cmd == "clear":
            console_log.clear()
        elif cmd == "gold":
            n = int(args[0]) if args else 10000
            gold += n
            console_print(f"+{n:,} gold (now {gold:,}).")
        elif cmd == "troops":
            n = int(args[0]) if args else 1000
            which = args[1] if len(args) > 1 else "infantry"
            units = list(UNIT_COST) if which == "all" else [u for u in UNIT_COST if u.lower().startswith(which)]
            if not units:
                console_print(f"Unknown unit '{which}'. Units: {', '.join(UNIT_COST).lower()}, all.")
                return
            for u in units[:1] if which != "all" else units:
                troops[pid][u][0] += n
            console_print(f"Added {n:,} {'of each unit' if which == 'all' else units[0].lower()} to {here}.")
        elif cmd == "level":
            lvl = max(1, min(MAX_LEVEL, int(args[0]) if args else MAX_LEVEL))
            for u in UNIT_COST:
                total = sum(troops[pid][u])
                troops[pid][u] = empty_levels()
                troops[pid][u][lvl - 1] = total
            console_print(f"Every soldier in {here} is now level {lvl}.")
        elif cmd == "wipe":
            for u in UNIT_COST:
                troops[pid][u] = empty_levels()
            console_print(f"{here} has no troops left.")
        elif cmd == "take":
            if args and args[0] == "all":
                for p in range(30):
                    owner[p] = player_faction
                owner_version += 1
                console_print("All 30 provinces are yours.")
                return
            target = find_province(" ".join(args)) if args else pid
            if target is None:
                console_print(f"No province matches '{' '.join(args)}'.")
                return
            owner[target] = player_faction
            owner_version += 1
            console_print(f"{PROVINCE_NAMES[target]} is now yours.")
        elif cmd == "give":
            f = find_faction(" ".join(args))
            if f is None:
                console_print("Give to which faction? e.g. give ironhold")
                return
            owner[pid] = f
            owner_version += 1
            console_print(f"{here} now belongs to the {FACTIONS[f][0]}.")
        elif cmd == "temper":
            f = find_faction(args[0]) if args else None
            temper = args[1] if len(args) > 1 else ""
            if f is None or f not in ai_personality or temper not in PERSONALITIES:
                console_print("Usage: temper <rival> <aggressive|balanced|passive>")
                return
            ai_personality[f] = temper
            console_print(f"The {FACTIONS[f][0]} is now {temper}.")
        elif cmd == "ai":
            if not args or args[0] not in ("on", "off"):
                console_print(f"Rivals are {'on' if ai_enabled else 'off'}. Use: ai on | ai off")
                return
            ai_enabled = args[0] == "on"
            console_print("Rivals will act on their turns." if ai_enabled else "Rivals will skip their turns.")
        elif cmd == "turns":
            n = max(1, min(100, int(args[0]) if args else 1))
            if busy():
                console_print("Wait for the current battle or enemy turn to finish.")
                return
            skip_turns = n
            console_print(f"Playing {n} turn{'s' if n != 1 else ''}...")
            start_enemy_turn()
        elif cmd == "xp":
            n = int(args[0]) if args else 500
            gained = gain_hero_xp(n)
            console_print(f"+{n} xp. Hero level {hero_level}" + (f" (+{gained})." if gained else "."))
        elif cmd == "army":
            n = int(args[0]) if args else 100
            which = args[1] if len(args) > 1 else "infantry"
            units = list(UNIT_COST) if which == "all" else [u for u in UNIT_COST if u.lower().startswith(which)][:1]
            if not units:
                console_print(f"Unknown unit '{which}'.")
                return
            for u in units:
                army[u][0] += n
            console_print(f"Your army is now {army_size()} strong.")
        elif cmd == "moves":
            global hero_moves
            hero_moves = max_moves()
            console_print("Moves restored.")
        elif cmd == "bandits":
            n = int(args[0]) if args else 30
            spawn_bandits(pid, n)
            console_print(f"{n} bandits now camp in {here}.")
        elif cmd == "class":
            name = (args[0] if args else "").title()
            if name not in ARCHETYPES:
                console_print("Usage: class knight | mage | archer")
                return
            set_archetype(name)
            console_print(f"You are now a {name}.")
        elif cmd == "gate":
            rank = args[0].upper() if args and args[0].upper() in DUNGEON_RANKS else None
            trait = args[1].title() if len(args) > 1 and args[1].title() in DUNGEON_TRAITS else None
            spawn_gate(pid, rank, trait)
            console_print(f"A {gate_label(pid)} gate opens beneath {here}.")
        elif cmd == "points":
            global hero_points
            n = int(args[0]) if args else 5
            hero_points += n
            console_print(f"+{n} skill points ({hero_points} unspent).")
        elif cmd == "gear":
            for gid, gd in GEAR.items():
                if gd["class"] == hero_class:
                    hero_gear.add(gid)
            console_print(f"You own every {hero_class.lower()} gear item.")
        elif cmd == "rout":
            if dg is None or not dg.get("battle") or dg["over"]:
                console_print("You are not in a battle.")
                return
            for t in list(dg["monsters"]):
                t["hp"] = 0
            dg["monsters"] = []
            field_check_end()
            console_print("The enemy breaks!")
        elif cmd == "hire":
            role = next((r for r in COMPANION_ROLES if r.lower().startswith(args[0])), None) if args else None
            if role is None:
                console_print("Roles: " + ", ".join(r.lower() for r in COMPANION_ROLES))
                return
            if has_companion(role) or len(companions) >= COMPANION_MAX:
                console_print("You already have that role, or 3 companions.")
                return
            companions.append({"name": f"{random.choice(COMPANION_FIRST)} {COMPANION_ROLES[role]['epithets'][0]}",
                               "role": role})
            console_print(f"{companions[-1]['name']} the {role} joins you.")
        elif cmd == "build":
            bid = next((b for b in BUILDINGS if b.startswith(args[0])), None) if args else None
            if bid is None:
                console_print("Buildings: " + ", ".join(BUILDINGS))
                return
            if pid not in cities:
                cities[pid] = make_city(pid)
            plot = next((it for it in cities[pid]["items"] if it["kind"] == "plot"), None)
            if plot is None or built(pid, bid):
                console_print(f"No free plot in {here}, or it already has one.")
                return
            plot.update({"kind": bid, "name": BUILDINGS[bid]["name"], "desc": BUILDINGS[bid]["desc"]})
            console_print(f"A {BUILDINGS[bid]['name']} stands in {here}.")
        elif cmd == "arena":
            global arena_used_turn
            arena_used_turn = 0
            console_print("You may fight in the arena again this turn.")
        elif cmd == "delve":
            global dungeon_used_turn
            dungeon_used_turn = 0
            console_print("You may delve again this turn.")
        elif cmd == "speed":
            cheat_speed = max(0.1, min(50.0, float(args[0]) if args else 1.0))
            console_print(f"Animation speed x{cheat_speed:g}.")
        else:
            console_print(f"Unknown command '{cmd}'. Type 'help'.")
    except ValueError:
        console_print("That needs a number, e.g. 'gold 5000'.")

def handle_console_key(event):
    global console_open, console_text, console_hist_pos
    if not console_open:
        console_open = True
        console_text = ""
        console_hist_pos = len(console_history)
        return
    if event.key in (pygame.K_BACKQUOTE, pygame.K_F1, pygame.K_ESCAPE):
        console_open = False
    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
        if console_text.strip():
            console_print("> " + console_text)
            console_history.append(console_text)
            run_cheat(console_text)
        console_text = ""
        console_hist_pos = len(console_history)
    elif event.key == pygame.K_BACKSPACE:
        console_text = console_text[:-1]
    elif event.key == pygame.K_UP and console_history:
        console_hist_pos = max(0, console_hist_pos - 1)
        console_text = console_history[console_hist_pos]
    elif event.key == pygame.K_DOWN and console_history:
        console_hist_pos = min(len(console_history), console_hist_pos + 1)
        console_text = console_history[console_hist_pos] if console_hist_pos < len(console_history) else ""
    elif event.unicode and event.unicode.isprintable() and len(console_text) < 60:
        console_text += event.unicode

def draw_console():
    line_h = 15
    h = CONSOLE_LINES * line_h + 52
    rect = pygame.Rect(12, SCREEN_H - h - 12, VIEW_W - 24, h)
    back = pygame.Surface(rect.size, pygame.SRCALPHA)
    back.fill((6, 10, 16, 225))
    screen.blit(back, rect.topleft)
    pygame.draw.rect(screen, (120, 200, 140), rect, 1, border_radius=4)
    draw_text(screen, "CHEAT CONSOLE  (playtesting)", TINY, (120, 200, 140), (rect.x + 10, rect.y + 6))
    y = rect.y + 22
    for line in console_log[-CONSOLE_LINES:]:
        draw_text(screen, line, SMALL, WHITE if line.startswith(">") else MUTED, (rect.x + 10, y))
        y += line_h
    caret = "_" if (pygame.time.get_ticks() // 500) % 2 == 0 else " "
    draw_text(screen, "> " + console_text + caret, SMALL, (150, 235, 160), (rect.x + 10, rect.bottom - 22))

# ------------------------- Intro -------------------------
REALM_NAMES = ["Aldermere", "Thornvale", "Ravenspire", "Eldoria", "Mirewend", "Sunderhall", "Varrowmark"]
REALM_NAME = random.choice(REALM_NAMES)

def build_intro_slides(realm):
    """The guide: short slides of quick points. Each slide is (title, lines); "" adds a small gap."""
    home = PROVINCE_NAMES[hero_pid]
    near = next((p for p in sorted(NEIGHBOURS[hero_pid]) if p in bandit_camps), None)
    first_fight = (f"Bandits camp nearby in {PROVINCE_NAMES[near]}: a good first fight."
                   if near is not None else "Bandit camps (tents on the map) make good first fights.")
    keys = "  ".join(f"[{ABILITIES[a]['key']}] {ABILITIES[a]['name']}" for a in class_actives())
    return [
        (f"Welcome to the Land of {realm}",
         ["Six realms. Six rival factions. One empty throne.",
          f"You are a lone adventurer from {home}, with a sword, a horse and a little gold.",
          "",
          f"Difficulty: {difficulty}",
          "",
          "Right / Space: next     Left: back     Esc: close     H: reopen this guide"]),
        ("Your Goal",
         ["1.  Earn gold and experience in dungeons and against bandits.",
          "2.  Recruit an army that travels with you.",
          "3.  Assault a town to make it yours, then garrison it.",
          "4.  Collect taxes, build, and keep conquering.",
          "",
          "Unite all six realms, or just carve out your own corner."]),
        (f"Your Class: {hero_class}",
         [ARCHETYPES[hero_class]["tagline"],
          "",
          f"Every level (up to {MAX_HERO_LEVEL}) gives a skill point. Spend them on the HERO page:",
          "  Leadership (lead more soldiers), Strategy (stronger army), or talent trees.",
          ("Buy spell tomes and staves in HERO > SPELLBOOK." if hero_class == "Mage"
           else "Buy armour and weapons in HERO > ARMOURY."),
          f"Your keys: {keys}"]),
        ("Fighting",
         [f"Travel to a neighbouring province ({MOVES_PER_TURN} moves a turn). Each battle uses a move.",
          "Attack bandits or ASSAULT a town, then choose:",
          "  AUTO-RESOLVE  quick result      LEAD THE BATTLE  fight it yourself on a grid",
          "",
          "Dungeon gates (E easiest to S deadliest) open in towns: VISIT CITY to delve.",
          "The ARENA in each city trains your soldiers with no losses."]),
        ("Troop Types",
         [f"{unit:<10} {UNIT_COST[unit]:>3}g   {UNIT_ROLES[unit]}" for unit in UNIT_COST] +
         ["",
          "Counters: spears beat horses, horses beat archers and mages,",
          "arrows and spells beat infantry, engineers beat knights. Mix your army!"]),
        ("Your Realm",
         ["Towns you own pay taxes. LEVY GARRISON to defend them.",
          "VISIT CITY: build on empty plots, hire companions at the tavern.",
          "Engineers can build rams and catapults (ARMY page) for sieges.",
          "",
          "If a rival attacks the town you stand in, you can lead the defence.",
          "The Gazette reports each turn's news and ranks every nation."]),
        ("Your Rivals",
         [f"  {FACTIONS[f][0]:<24}{ai_personality.get(f, 'you')}" for f in range(6)] +
         ["",
          "Each rival has a hero who grows stronger every turn and leads its attacks.",
          "They leave a wanderer alone, but will march on towns you hold."]),
        ("Controls",
         ["Click: select and press buttons     Drag / wheel: move and zoom the map",
          "Tab: end the turn                   Space (hold): speed up rivals' turns",
          "Esc: close a page or leave a city   G: the Gazette    SAVE: save and load",
          "Dungeons and battles: arrows/WASD move, ability keys attack, Space waits"]),
        ("Your First Turn",
         [f"{hero_name}, you stand in {home} with {gold:,} gold and no army.",
          "",
          "VISIT CITY to delve the dungeon, or RECRUIT VOLUNTEERS to hire soldiers.",
          first_fight,
          "",
          "Press Tab to end your turn. Press Enter to begin!"]),
    ]

set_archetype(hero_class)
start_adventure(hero_pid)
init_rival_heroes()
INTRO_SLIDES = build_intro_slides(REALM_NAME)
in_intro = True
intro_slide = 0

def intro_rects():
    panel_rect = pygame.Rect(120, 80, SCREEN_W-240, SCREEN_H-160)
    back = pygame.Rect(panel_rect.x+30, panel_rect.bottom-64, 140, 40)
    nxt = pygame.Rect(panel_rect.right-170, panel_rect.bottom-64, 140, 40)
    return panel_rect, back, nxt

def wrap_lines(text, font, width):
    if font.size(text)[0] <= width:
        return [text]
    lines, line = [], ""
    for word in text.split(" "):
        test = (line + " " + word) if line else word
        if font.size(test)[0] > width and line:
            lines.append(line)
            line = word
        else:
            line = test
    if line:
        lines.append(line)
    return lines

intro_review = False  # True when the guide was reopened during a game

def intro_dot_centers():
    panel_rect, _, _ = intro_rects()
    total = len(INTRO_SLIDES)
    gap = 20
    start_x = panel_rect.centerx - (total - 1) * gap // 2
    return [(start_x + i * gap, panel_rect.bottom - 50) for i in range(total)]

def intro_close_rect():
    panel_rect, _, _ = intro_rects()
    return pygame.Rect(panel_rect.right - 150, panel_rect.y + 24, 120, 30)

def draw_intro():
    screen.fill((10, 18, 30))
    panel_rect, back, nxt = intro_rects()
    pygame.draw.rect(screen, PANEL, panel_rect, border_radius=12)
    pygame.draw.rect(screen, (197, 171, 112), panel_rect, 2, border_radius=12)

    title, lines = INTRO_SLIDES[intro_slide]
    draw_text(screen, title, TITLE, GOLD, (panel_rect.x+30, panel_rect.y+26))
    if intro_review:
        draw_button(screen, "CLOSE  (Esc)", intro_close_rect(), (64, 78, 96))
    pygame.draw.line(screen, (197, 171, 112), (panel_rect.x+30, panel_rect.y+74), (panel_rect.right-30, panel_rect.y+74), 1)

    y = panel_rect.y + 92
    width = panel_rect.width - 60
    for line in lines:
        if line == "":
            y += 14
            continue
        for part in wrap_lines(line, FONT, width):
            draw_text(screen, part, FONT, WHITE, (panel_rect.x+30, y))
            y += 28

    # Progress dots: click one to jump to that slide
    mouse = pygame.mouse.get_pos()
    for i, (dx, dy) in enumerate(intro_dot_centers()):
        hover = math.hypot(mouse[0] - dx, mouse[1] - dy) <= 9
        color = GOLD if i == intro_slide else ((150, 160, 175) if hover else (80, 88, 100))
        pygame.draw.circle(screen, color, (dx, dy), 6 if (hover or i == intro_slide) else 5)
    total = len(INTRO_SLIDES)
    draw_text(screen, f"{intro_slide+1} of {total}", SMALL, MUTED, (panel_rect.centerx-30, panel_rect.bottom-26))

    if intro_slide > 0:
        draw_button(screen, "< BACK", back, (64, 78, 96))
    last = intro_slide == total - 1
    if last:
        draw_button(screen, "BACK TO GAME" if intro_review else "BEGIN", nxt, (64, 111, 79))
    else:
        draw_button(screen, "NEXT >", nxt, (60, 90, 130))

def intro_advance():
    global intro_slide
    if intro_slide == len(INTRO_SLIDES) - 1:
        end_intro()
    else:
        intro_slide += 1

def intro_back():
    global intro_slide
    intro_slide = max(0, intro_slide - 1)

def end_intro():
    global in_intro, intro_review
    in_intro = False
    intro_review = False

def open_guide():
    """Reopen the intro slides from the game (GUIDE button or H). Closing returns to the game."""
    global in_intro, intro_review, intro_slide
    in_intro = True
    intro_review = True
    intro_slide = 0

def handle_intro_event(event):
    global intro_slide
    if event.type == pygame.KEYDOWN:
        if event.key in (pygame.K_RIGHT, pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER):
            intro_advance()
        elif event.key == pygame.K_LEFT:
            intro_back()
        elif event.key in (pygame.K_ESCAPE, pygame.K_h):
            end_intro()
    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        _, back, nxt = intro_rects()
        if intro_review and intro_close_rect().collidepoint(event.pos):
            end_intro()
        elif nxt.collidepoint(event.pos):
            intro_advance()
        elif back.collidepoint(event.pos) and intro_slide > 0:
            intro_back()
        else:
            for i, (dx, dy) in enumerate(intro_dot_centers()):
                if math.hypot(event.pos[0] - dx, event.pos[1] - dy) <= 9:
                    intro_slide = i
                    break

# ------------------------- New game setup (difficulty) -------------------------
in_setup = True
DIFFICULTY_ORDER = ["Easy", "Normal", "Hard"]
DIFFICULTY_COLORS = {"Easy": (110, 200, 120), "Normal": GOLD, "Hard": (232, 96, 84)}
setup_choice = DIFFICULTY_ORDER.index("Normal")
faction_choice = 0  # homeland

def difficulty_lines(name):
    """Plain-language summary of a difficulty, built from the DIFFICULTIES numbers."""
    d = DIFFICULTIES[name]
    lines = [f"You start with {d['gold']:,} gold"]
    a = d["rival_army"]
    lines.append("Rival armies at full strength" if a == 1 else
                 f"Rival armies {abs(round((a - 1) * 100))}% {'larger' if a > 1 else 'smaller'}")
    inc = d["ai_income"]
    lines.append("Rivals earn the same gold as you" if inc == 1 else
                 f"Rivals earn {abs(round((inc - 1) * 100))}% {'more' if inc > 1 else 'less'} gold")
    rb = d["ratio_bonus"]
    lines.append("Rivals attack at their usual odds" if rb == 0 else
                 ("Rivals wait for better odds" if rb > 0 else "Rivals attack at slimmer odds"))
    bm = d["bias_mult"]
    lines.append("Rivals pick targets as usual" if bm == 1 else
                 ("Rivals are less eager to fight you" if bm < 1 else "Rivals come for you more often"))
    t = d["temperaments"]
    lines.append(f"{t.count('aggressive')} aggressive, {t.count('balanced')} balanced, {t.count('passive')} passive")
    return lines

setup_step = 0     # 0: homeland + difficulty, 1: class
class_choice = 0

def setup_rects():
    panel_rect = pygame.Rect(120, 50, SCREEN_W - 240, SCREEN_H - 100)
    gap = 20
    cw = (panel_rect.w - 60 - 2 * gap) // 3
    factions = [pygame.Rect(panel_rect.x + 30 + (i % 3) * (cw + gap), panel_rect.y + 146 + (i // 3) * 42, cw, 36)
                for i in range(len(FACTION_REGIONS))]
    cards = [pygame.Rect(panel_rect.x + 30 + i * (cw + gap), panel_rect.y + 270, cw, 222) for i in range(3)]
    skip = pygame.Rect(panel_rect.x + 30, panel_rect.bottom - 60, 180, 40)
    start = pygame.Rect(panel_rect.right - 290, panel_rect.bottom - 60, 260, 40)
    return panel_rect, factions, cards, skip, start

def class_rects():
    panel_rect, _, _, skip, start = setup_rects()
    gap = 20
    cw = (panel_rect.w - 60 - 2 * gap) // 3
    cards = [pygame.Rect(panel_rect.x + 30 + i * (cw + gap), panel_rect.y + 130, cw, 400) for i in range(3)]
    back = pygame.Rect(panel_rect.x + 30, panel_rect.bottom - 60, 120, 40)
    skip2 = pygame.Rect(panel_rect.x + 170, panel_rect.bottom - 60, 160, 40)
    return panel_rect, cards, back, skip2, start

def class_lines(name):
    a = ARCHETYPES[name]
    start = ABILITIES[a["start"]]["name"]
    kit = [ABILITIES[k]["name"] for k in a["kit"]]
    units, bonus = a["army"]
    early = [u for u, lv in a["unlocks"].items() if lv <= 2]
    return [a["tagline"], "",
            f"Health {a['hp'][0]}  (+{a['hp'][1]} per level)",
            f"Defence {a['def'][0]}  " + (f"(+{a['def'][1]:g} per level)" if a['def'][1] >= 1
                                          else f"(+1 per {round(1 / a['def'][1])} levels)"),
            "Fights in melee only" if a["range"] <= 1 else f"Range {a['range']} tiles",
            f"Mana {a['mp'][0]}  (+{a['mp'][1]} per level)" if a["mp"][0] else "No mana",
            "",
            "Starts with: " + ", ".join(kit + [start]),
            f"Gear: {a['armour']}",
            f"Army: {' & '.join(u.lower() for u in units)} +{round(bonus * 100)}%",
            f"Early troops: {', '.join(u.lower() for u in early)}",
            f"Best dungeons: {a['favours']}"]

def draw_setup():
    screen.fill((10, 18, 30))
    if setup_step == 2:
        draw_name_step()
        return
    if setup_step == 1:
        draw_class_step()
        return
    panel_rect, faction_rects, cards, skip, start = setup_rects()
    pygame.draw.rect(screen, PANEL, panel_rect, border_radius=12)
    pygame.draw.rect(screen, (197, 171, 112), panel_rect, 2, border_radius=12)
    x = panel_rect.x + 30
    draw_text(screen, f"Welcome to the Land of {REALM_NAME}", TITLE, GOLD, (x, panel_rect.y + 26))
    pygame.draw.line(screen, (197, 171, 112), (x, panel_rect.y + 74), (panel_rect.right - 30, panel_rect.y + 74), 1)
    draw_text(screen, "Six realms. Six rival factions. One crown.", FONT, WHITE, (x, panel_rect.y + 90))
    mouse = pygame.mouse.get_pos()
    draw_text(screen, "Choose your homeland (where your adventure begins):", SMALL, MUTED, (x, panel_rect.y + 124))
    for f, rect in enumerate(faction_rects):
        name, color, _ = FACTIONS[f]
        selected = f == faction_choice
        hover = rect.collidepoint(mouse)
        pygame.draw.rect(screen, blend(PANEL2, color, 0.22 if selected else (0.08 if hover else 0.0)), rect, border_radius=6)
        pygame.draw.rect(screen, color if selected else (70, 80, 94), rect, 3 if selected else 1, border_radius=6)
        pygame.draw.rect(screen, color, (rect.x + 12, rect.centery - 7, 14, 14), border_radius=3)
        draw_text(screen, name, SMALL, WHITE if selected else MUTED, (rect.x + 34, rect.centery - 8))
        region = FACTION_REGIONS[f]
        draw_text(screen, region, TINY, color if selected else MUTED,
                  (rect.right - 12 - TINY.size(region)[0], rect.centery - 6))
    draw_text(screen, "Choose your difficulty:", SMALL, MUTED, (x, panel_rect.y + 248))
    for i, (name, card) in enumerate(zip(DIFFICULTY_ORDER, cards)):
        color = DIFFICULTY_COLORS[name]
        selected = i == setup_choice
        hover = card.collidepoint(mouse)
        bg = blend(PANEL2, color, 0.14 if selected else (0.06 if hover else 0.0))
        pygame.draw.rect(screen, bg, card, border_radius=8)
        pygame.draw.rect(screen, color if selected else (70, 80, 94), card, 3 if selected else 1, border_radius=8)
        draw_text(screen, f"{i + 1}  {name.upper()}", TITLE, color, (card.x + 16, card.y + 14))
        if selected:
            draw_text(screen, "SELECTED", TINY, color, (card.right - 70, card.y + 22))
        yy = card.y + 54
        for line in difficulty_lines(name):
            for part in wrap_lines(line, SMALL, card.w - 32):
                draw_text(screen, part, SMALL, WHITE if selected else MUTED, (card.x + 16, yy))
                yy += 20
            yy += 4
    hint_y = cards[0].bottom + 18
    draw_text(screen, "Click to choose (Up/Down: homeland, Left/Right or 1-3: difficulty).   Enter: next.   "
                      "Esc: quick start.   Backspace: menu.", SMALL, MUTED, (x, hint_y))
    draw_text(screen, "You can reopen the intro at any time with the GUIDE button or H.", SMALL, MUTED, (x, hint_y + 22))
    draw_button(screen, "NEXT: CHOOSE YOUR CLASS", start, (60, 90, 130))
    draw_button(screen, "< BACK TO MENU", skip.inflate(60, 0).move(30, 0), (64, 78, 96))

def draw_class_step():
    panel_rect, cards, back, skip2, start = class_rects()
    pygame.draw.rect(screen, PANEL, panel_rect, border_radius=12)
    pygame.draw.rect(screen, (197, 171, 112), panel_rect, 2, border_radius=12)
    x = panel_rect.x + 30
    draw_text(screen, "Choose your class", TITLE, GOLD, (x, panel_rect.y + 26))
    pygame.draw.line(screen, (197, 171, 112), (x, panel_rect.y + 74), (panel_rect.right - 30, panel_rect.y + 74), 1)
    draw_text(screen, "Your class shapes how you fight in dungeons, what troops follow you early, and your gear.",
              SMALL, MUTED, (x, panel_rect.y + 92))
    mouse = pygame.mouse.get_pos()
    for i, (name, card) in enumerate(zip(CLASS_ORDER, cards)):
        color = ARCHETYPES[name]["color"]
        selected = i == class_choice
        hover = card.collidepoint(mouse)
        pygame.draw.rect(screen, blend(PANEL2, color, 0.16 if selected else (0.06 if hover else 0.0)), card, border_radius=8)
        pygame.draw.rect(screen, color if selected else (70, 80, 94), card, 3 if selected else 1, border_radius=8)
        draw_text(screen, f"{i + 1}  {name.upper()}", TITLE, color, (card.x + 16, card.y + 14))
        if selected:
            draw_text(screen, "SELECTED", TINY, color, (card.right - 70, card.y + 22))
        yy = card.y + 54
        for line in class_lines(name):
            if not line:
                yy += 8
                continue
            for part in wrap_lines(line, SMALL, card.w - 32):
                draw_text(screen, part, SMALL, WHITE if selected else MUTED, (card.x + 16, yy))
                yy += 19
            yy += 2
    draw_text(screen, "Left / Right or 1-3: choose.   Enter: name your warrior.   Esc: quick start.   Backspace: back.",
              SMALL, MUTED, (x, cards[0].bottom + 16))
    draw_button(screen, "< BACK", back, (64, 78, 96))
    draw_button(screen, "SKIP INTRO", skip2, (64, 78, 96))
    draw_button(screen, "NEXT: NAME YOUR WARRIOR", start, (64, 111, 79))

def finish_setup(read_intro):
    global in_setup, in_intro, intro_slide, intro_review, hero_name, game_started
    hero_name = " ".join(hero_name.split()) or random_hero_name()
    game_started = True
    set_archetype(CLASS_ORDER[class_choice])
    set_player_faction(faction_choice)
    apply_difficulty(DIFFICULTY_ORDER[setup_choice])
    init_rival_heroes()
    in_setup = False
    in_intro = read_intro
    intro_review = False
    intro_slide = 0

def handle_setup_event(event):
    global setup_choice, faction_choice, setup_step, class_choice
    if setup_step == 2:
        handle_name_event(event)
        return
    if setup_step == 1:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_LEFT:
                class_choice = (class_choice - 1) % len(CLASS_ORDER)
            elif event.key == pygame.K_RIGHT:
                class_choice = (class_choice + 1) % len(CLASS_ORDER)
            elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                class_choice = event.key - pygame.K_1
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                setup_step = 2  # name your warrior
            elif event.key == pygame.K_ESCAPE:
                finish_setup(read_intro=False)
            elif event.key == pygame.K_BACKSPACE:
                setup_step = 0
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            _, cards, back, skip2, start = class_rects()
            for i, card in enumerate(cards):
                if card.collidepoint(event.pos):
                    class_choice = i
            if back.collidepoint(event.pos):
                setup_step = 0
            elif skip2.collidepoint(event.pos):
                finish_setup(read_intro=False)
            elif start.collidepoint(event.pos):
                setup_step = 2
        return
    if event.type == pygame.KEYDOWN:
        if event.key == pygame.K_UP:
            faction_choice = (faction_choice - 1) % len(FACTION_REGIONS)
        elif event.key == pygame.K_DOWN:
            faction_choice = (faction_choice + 1) % len(FACTION_REGIONS)
        elif event.key == pygame.K_LEFT:
            setup_choice = (setup_choice - 1) % len(DIFFICULTY_ORDER)
        elif event.key == pygame.K_RIGHT:
            setup_choice = (setup_choice + 1) % len(DIFFICULTY_ORDER)
        elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
            setup_choice = event.key - pygame.K_1
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            setup_step = 1
        elif event.key == pygame.K_ESCAPE:
            finish_setup(read_intro=False)  # quick start: default class, no intro
        elif event.key == pygame.K_BACKSPACE:
            back_to_menu()
    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        _, faction_rects, cards, skip, start = setup_rects()
        for f, rect in enumerate(faction_rects):
            if rect.collidepoint(event.pos):
                faction_choice = f
        for i, card in enumerate(cards):
            if card.collidepoint(event.pos):
                setup_choice = i
        if start.collidepoint(event.pos):
            setup_step = 1
        elif skip.inflate(60, 0).move(30, 0).collidepoint(event.pos):
            back_to_menu()

def apply_resize(event):
    global SCREEN_W, SCREEN_H, VIEW_W, screen, MAP_ORIGIN_X
    SCREEN_W, SCREEN_H = max(900, event.w), max(600, event.h)
    VIEW_W = SCREEN_W - SIDEBAR_W
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H), 0 if sys.platform == "emscripten" else pygame.RESIZABLE)
    MAP_ORIGIN_X = VIEW_W // 2

# ------------------------- Main loop -------------------------
show_newspaper = False
running = True

async def main():
    """The game loop."""
    global camera_x, camera_y, cell, drag_moved, drag_start, dt, event, map_dragging, message, newer, older
    global panel, running, show_newspaper, x, y, zoom
    web = sys.platform == "emscripten"
    while running:
        if web:
            await asyncio.sleep(0.016)
        sound_build_step()
        dt = clock.tick(0 if web else 60) / 1000.0

        if in_menu:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.VIDEORESIZE:
                    apply_resize(event)
                elif show_hall:
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        hall_click(event.pos)
                    elif event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_RETURN):
                        close_hall()
                else:
                    handle_menu_event(event)
            if in_menu and running:
                draw_menu()
                if show_hall:
                    draw_hall()
                pygame.display.flip()
                continue

        if in_setup:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.VIDEORESIZE:
                    apply_resize(event)
                elif show_hall:
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        hall_click(event.pos)
                    elif event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_RETURN):
                        close_hall()
                else:
                    handle_setup_event(event)
            if in_setup:
                draw_setup()
                if show_hall:
                    draw_hall()
                pygame.display.flip()
                continue

        if in_intro:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.VIDEORESIZE:
                    apply_resize(event)
                else:
                    handle_intro_event(event)
            draw_intro()
            pygame.display.flip()
            continue

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.VIDEORESIZE:
                apply_resize(event)

            elif show_hall:  # the Hall of Heroes covers the screen
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    hall_click(event.pos)
                elif event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_RETURN):
                    close_hall()

            elif event.type == pygame.MOUSEBUTTONDOWN:
                if show_newspaper:
                    older, newer = gazette_nav_rects()
                    if event.button == 1 and older.collidepoint(event.pos):
                        flip_gazette(-1)
                    elif event.button == 1 and newer.collidepoint(event.pos):
                        flip_gazette(1)
                    else:
                        show_newspaper = False
                elif event.button == 1:
                    if defence_prompt:
                        click_ui(event.pos)
                    elif event.pos[0] >= VIEW_W:
                        if busy() and view_mode != "battle":
                            message = busy_message()
                        else:
                            click_ui(event.pos)
                    elif view_mode == "dungeon":
                        dungeon_click(event.pos)
                    elif view_mode == "battle":
                        battle_click(event.pos)
                    elif view_mode == "city":
                        click_city(event.pos)
                    else:
                        map_dragging = True
                        drag_start = event.pos
                        drag_moved = False
                elif event.button in (4, 5):
                    if event.pos[0] >= VIEW_W:
                        # Scrolling over the sidebar turns the level wheel.
                        if unit_detail_open():
                            cycle_garrison_level(1 if event.button == 5 else -1)
                    elif view_mode == "map":
                        zoom = min(1.8, zoom*1.12) if event.button == 4 else max(0.45, zoom/1.12)

            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 1 and map_dragging:
                    map_dragging = False
                    # Only a click (not a drag) selects a province.
                    if not drag_moved:
                        cell = land_cell_at(event.pos[0], event.pos[1])
                        if cell:
                            x, y = cell
                            select_province(province_grid[y][x])

            elif event.type == pygame.MOUSEMOTION:
                if map_dragging:
                    camera_x += event.rel[0]
                    camera_y += event.rel[1]
                    if drag_start and abs(event.pos[0]-drag_start[0]) + abs(event.pos[1]-drag_start[1]) >= 6:
                        drag_moved = True

            elif event.type == pygame.KEYDOWN and CHEATS_ENABLED and (
                    console_open or event.key in (pygame.K_BACKQUOTE, pygame.K_F1)):
                handle_console_key(event)

            elif event.type == pygame.KEYDOWN and view_mode == "dungeon" and not show_newspaper:
                handle_dungeon_key(event)

            elif event.type == pygame.KEYDOWN and view_mode == "battle" and not show_newspaper:
                handle_battle_key(event)

            elif event.type == pygame.KEYDOWN and defence_prompt:
                pass  # choose with the buttons

            elif event.type == pygame.KEYDOWN:
                if show_newspaper:
                    if event.key in (pygame.K_LEFT, pygame.K_a):
                        flip_gazette(-1)
                    elif event.key in (pygame.K_RIGHT, pygame.K_d):
                        flip_gazette(1)
                    elif event.key in (pygame.K_n, pygame.K_g, pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE, pygame.K_TAB):
                        show_newspaper = False
                elif event.key == pygame.K_g and view_mode in ("map", "city") and not busy():
                    open_gazette()
                elif event.key == pygame.K_h:
                    open_guide()
                elif event.key == pygame.K_F8:
                    toggle_sound()
                elif event.key == pygame.K_F5:
                    if busy() or view_mode != "map":
                        message = "You can save on the map when nothing is moving."
                    else:
                        save_game("quick")
                elif event.key == pygame.K_F9:
                    if busy():
                        message = busy_message()
                    elif store_exists(slot_file("quick")):
                        load_game("quick")
                    else:
                        message = "No quicksave yet (F5 saves)."
                elif event.key == pygame.K_TAB and view_mode not in ("battle", "dungeon"):
                    if busy():
                        message = busy_message()
                    else:
                        end_turn_and_show()
                elif event.key in (pygame.K_LEFT, pygame.K_RIGHT) and unit_detail_open():
                    cycle_garrison_level(1 if event.key == pygame.K_RIGHT else -1)
                elif event.key == pygame.K_ESCAPE:
                    if view_mode == "city":
                        leave_city()
                    elif garrison_unit is not None:
                        close_unit()
                    else:
                        panel = None

        advance_animations(dt)
        field_tick()

        # Draw the current view and its sidebar; buttons register themselves as they draw.
        ui_buttons.clear()
        if view_mode == "dungeon":
            draw_dungeon_view(screen)
            draw_dungeon_sidebar()
        elif view_mode == "battle":
            draw_battle_view(screen)
            draw_battle_sidebar()
        elif view_mode == "city":
            draw_city(screen)
            draw_city_sidebar()
        else:
            draw_map(screen)
            draw_map_sidebar()
            if defence_prompt:
                ui_buttons.clear()  # only the prompt's two choices can be clicked
                draw_defence_prompt(screen)
        if show_newspaper:
            draw_newspaper()
        if show_hall:
            draw_hall()
        if console_open:
            draw_console()

        pygame.display.flip()

    pygame.quit()



if __name__ == "__main__":
    asyncio.run(main())
