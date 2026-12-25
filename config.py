"""Конфигурация игры: окно, цвета, пути к файлам, перечисления и параметры сложности.

Все «магические числа» геймплея собраны в словаре CONFIG (п. 26), чтобы баланс
можно было менять в одном месте.
"""
from __future__ import annotations

import os
import sys
from enum import Enum, auto
from typing import Any, Dict, List, Tuple

Color = Tuple[int, int, int]

# --- Окно ---
WIDTH, HEIGHT = 800, 600
FPS = 60
FPS_LIMITS = (30, 60, 75, 90, 120, 144, 165, 180, 240, 360, 0)
HUD_HEIGHT = 90          # высота верхней панели интерфейса
FLOOR_H = 15
GROUND_Y = HEIGHT - FLOOR_H   # нижняя граница: враг, пересёкший её, наносит урон

# --- Файлы (поддержка запуска из исходников и из бинарника PyInstaller) ---
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = BASE_DIR
HIGH_SCORE_FILE = "high_score.txt"  # старый формат рекорда, переносится в records.json
RECORDS_FILE = os.path.join(BASE_DIR, "records.json")
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")
PROGRESS_FILE = os.path.join(BASE_DIR, "progress.json")
SAVE_FILE = os.path.join(BASE_DIR, "savegame.json")
LOG_FILE = os.path.join(BASE_DIR, "game.log")
SOUNDS_DIR = os.path.join(RESOURCE_DIR, "sounds")
EXPORT_CSV_FILE = os.path.join(BASE_DIR, "stats_export.csv")
EXPORT_TXT_FILE = os.path.join(BASE_DIR, "last_game.txt")
HISTORY_CSV_FILE = os.path.join(BASE_DIR, "history_export.csv")


def words_file(lang: str) -> str:
    """Путь к пользовательскому словарю для языка (п. 51)."""
    return os.path.join(BASE_DIR, f"words_{lang}.txt")


def dataset_file(lang: str) -> str:
    """Путь к встроенному датасету на 10 000 слов для языка."""
    return os.path.join(RESOURCE_DIR, "datasets", f"{lang}.txt")


# --- Цвета ---
DARK_BG = (15, 15, 25)
PANEL_BG = (25, 25, 40)
TEXT_COLOR = (240, 240, 240)
MUTED_TEXT = (150, 150, 175)
MATCH_COLOR = (50, 255, 100)
ENEMY_COLOR = (255, 70, 70)
BONUS_COLOR = (255, 215, 0)
UI_COLOR = (100, 200, 255)
BUTTON_COLOR = (50, 150, 250)
BUTTON_HOVER = (70, 180, 255)
BUTTON_ACTIVE = (40, 200, 120)
TESTER_COLOR = (200, 100, 255)  # Фиолетовый для тестерского режима
LOCKED_COLOR = (60, 60, 80)

# Цвета типов врагов (п. 23)
TANK_COLOR = (255, 150, 50)
SPRINTER_COLOR = (80, 220, 255)
SHIELD_COLOR = (130, 140, 255)
REGEN_COLOR = (255, 110, 200)
BOSS_COLOR = (255, 50, 110)
TRAP_COLOR = (180, 40, 220)
ENEMY_COLORS: Dict[str, Color] = {
    "normal": ENEMY_COLOR,
    "tank": TANK_COLOR,
    "sprinter": SPRINTER_COLOR,
    "shield": SHIELD_COLOR,
    "regen": REGEN_COLOR,
    "boss": BOSS_COLOR,
    "bonus": BONUS_COLOR,
    "trap": TRAP_COLOR,
}

# Цвета игроков в кооперативе (п. 50)
PLAYER_COLORS: Tuple[Color, Color] = ((90, 255, 160), (255, 170, 60))

# Фон меняется с каждой волной (п. 13)
WAVE_BACKGROUNDS: List[Color] = [
    (15, 15, 25), (12, 24, 32), (28, 14, 32), (12, 28, 20), (32, 22, 12), (10, 12, 36), (30, 12, 18),
]


# --- Темы оформления ---
THEMES: Dict[str, Dict[str, Any]] = {
    "classic": {"bg": (0, 0, 0), "bg_bottom": (0, 0, 0), "accent": (255, 255, 255)},
    "midnight": {"bg": (6, 12, 28), "bg_bottom": (16, 28, 56), "accent": (140, 200, 255)},
    "ember": {"bg": (26, 8, 10), "bg_bottom": (52, 18, 12), "accent": (255, 165, 120)},
    "forest": {"bg": (6, 20, 14), "bg_bottom": (16, 42, 28), "accent": (140, 240, 180)},
    "violet": {"bg": (18, 8, 32), "bg_bottom": (40, 18, 62), "accent": (215, 160, 255)},
    "paper": {"bg": (28, 24, 20), "bg_bottom": (48, 40, 32), "accent": (245, 230, 200)},
}
THEME_ORDER: List[str] = list(THEMES)

# --- Перечисления (п. 28) ---
class GameState(Enum):
    """Экраны игры."""
    MENU = auto()
    PLAYING = auto()
    PAUSED = auto()
    COLLAPSE = auto()
    GAMEOVER = auto()
    LEADERBOARD = auto()
    ACHIEVEMENTS = auto()
    SETTINGS = auto()
    THEMES = auto()
    STATISTICS = auto()
    CONTROLS = auto()
    UPGRADES = auto()
    CAMPAIGN = auto()


class GameMode(Enum):
    """Игровые режимы. Значения — строки, чтобы их можно было хранить в JSON."""
    CLASSIC = "classic"
    ACCURACY = "accuracy"    # п. 10
    ENDLESS = "endless"      # п. 54 (тренировка без монет и рекордов)
    BLIND = "blind"          # п. 57
    HARDCORE = "hardcore"    # п. 58
    CAMPAIGN = "campaign"    # п. 53


MODE_ORDER: List[GameMode] = list(GameMode)
# Режимы, для которых имеет смысл вести таблицу рекордов
RECORD_MODES: List[GameMode] = [GameMode.CLASSIC, GameMode.ACCURACY, GameMode.BLIND, GameMode.HARDCORE]
MODE_ICONS: Dict[GameMode, str] = {
    GameMode.CLASSIC: "🎯",
    GameMode.ACCURACY: "🔍",
    GameMode.ENDLESS: "♾",
    GameMode.BLIND: "🙈",
    GameMode.HARDCORE: "💀",
    GameMode.CAMPAIGN: "🗺",
}

DIFFICULTIES: List[str] = ["easy", "medium", "hard"]
BONUS_ICONS: Dict[str, str] = {"slow": "❄", "nuke": "☢", "heal": "💊", "pause": "⏸"}

# --- Параметры геймплея (п. 26) ---
# Время — в секундах, скорость — в пикселях за кадр при 60 FPS
# (значения совпадают с оригиналом: 90 кадров = 1.5 с и т. д.)
CONFIG: Dict[str, Any] = {
    "difficulty": {
        "easy": {"spawn_delay": 110 / 60, "speed": (0.8, 1.5), "banks": ["easy", "medium"],
                 "damage": 15, "bonus_speed": 2.0, "boss_hp": 2, "boss_speed": 0.35, "max_word_len": 5},
        "medium": {"spawn_delay": 90 / 60, "speed": (1.2, 2.3), "banks": ["easy", "medium", "hard"],
                   "damage": 15, "bonus_speed": 2.0, "boss_hp": 3, "boss_speed": 0.42, "max_word_len": 8},
        "hard": {"spawn_delay": 65 / 60, "speed": (2.0, 3.8), "banks": ["medium", "hard"],
                 "damage": 25, "bonus_speed": 3.0, "boss_hp": 4, "boss_speed": 0.5, "max_word_len": 15},
        "tester": {"spawn_delay": 100 / 60, "speed": (1.0, 1.0), "banks": ["easy", "medium", "hard"],
                   "damage": 0, "bonus_speed": 2.0, "boss_hp": 2, "boss_speed": 0.35, "max_word_len": 10},
    },
    # Веса появления типов врагов
    "enemy_weights": {
        "easy": {"normal": 75, "sprinter": 8, "tank": 6, "shield": 3, "regen": 3, "trap": 5},
        "medium": {"normal": 58, "sprinter": 12, "tank": 10, "shield": 7, "regen": 7, "trap": 6},
        "hard": {"normal": 44, "sprinter": 18, "tank": 13, "shield": 10, "regen": 9, "trap": 6},
        "tester": {"normal": 35, "sprinter": 15, "tank": 15, "shield": 15, "regen": 15, "trap": 5},
    },
    "enemy_types": {
        "normal": {"score": 10},
        "sprinter": {"score": 15, "speed_mult": 2.0},                               # п. 3
        "tank": {"score": 20, "speed_mult": 0.7, "lives": 2, "damage_mult": 1.5},   # п. 2
        "shield": {"score": 20, "speed_mult": 0.8},                                 # п. 4
        "regen": {"score": 15, "regen_time": 4.0},                                  # п. 5
        "boss": {"score": 100, "damage": 50},                                       # п. 12
        "bonus": {"score": 50},
        "trap": {"score": 0, "damage": 20},
    },
    "bonus_delay": 450 / 60,
    "bonus_weights": {"slow": 3, "nuke": 2, "heal": 3, "pause": 2},
    "slow": {"duration": 5.0, "factor": 0.4},       # п. 6
    "heal": 25,                                       # п. 8
    "spawn_pause": 3.0,                               # п. 9
    "nuke_points": 5,                                 # п. 7: очки за каждого врага, сбитого «Ядеркой»
    "max_health": 100,
    "combo": {"step": 10, "max_mult": 5},             # п. 1: каждые 10 верных букв подряд — +1 к множителю
    "height_bonus": {"zone": 0.5, "max_points": 10},  # п. 15: бонус в верхней половине экрана
    "wave": {"kills": 10, "boss_every": 3, "speed_growth": 0.04, "max_speed_mult": 1.6},  # п. 13
    "spawn_accel": {"interval": 20.0, "factor": 0.96, "min_ratio": 0.5},                # п. 14
    "survival": {"interval": 30.0, "factor": 0.85, "speed_step": 0.1, "min_ratio": 0.35},  # п. 11
    "accuracy_mode": {"duration": 120.0, "mistake_penalty": 5, "miss_penalty": 10},       # п. 10
    "boss_spawn_slowdown": 1.8,                       # пока жив босс, обычные враги появляются реже
    "blind": {"visible_time": 1.0, "fade_time": 0.8, "boss_alpha": 90},                  # п. 57
    "coins_per_points": 10,                           # п. 56: 1 монета за каждые 10 очков
    "particles_per_kill": 15,
    "shake": {"duration": 0.35, "power": 9},          # п. 19
}

# --- Прокачка (п. 56): каждая покупка дороже предыдущей на 50% ---
UPGRADES: Dict[str, Dict[str, Any]] = {
    "max_hp": {"icon": "🛡", "max_level": 5, "cost": 40, "cost_mult": 1.5},       # +20 HP за уровень
    "score_mult": {"icon": "✨", "max_level": 3, "cost": 80, "cost_mult": 1.5},   # +10% очков
    "slow_time": {"icon": "❄", "max_level": 3, "cost": 50, "cost_mult": 1.5},     # +1 с замедления
    "bonus_rate": {"icon": "🎁", "max_level": 3, "cost": 60, "cost_mult": 1.5},   # бонусы на 15% чаще
    "combo_guard": {"icon": "🔥", "max_level": 2, "cost": 100, "cost_mult": 1.5},  # прощённые ошибки за волну
}

# --- Достижения (п. 39): (id, иконка) ---
ACHIEVEMENTS: List[Tuple[str, str]] = [
    ("first_blood", "💥"),
    ("sniper", "🎯"),
    ("speedster", "⚡"),
    ("combo_master", "🔥"),
    ("perfectionist", "💎"),
    ("boss_slayer", "👹"),
    ("nuker", "☢"),
    ("hardcore_hero", "💀"),
    ("campaign_hero", "🏆"),
]

# --- Кампания (п. 53): цель уровня — убить kills врагов (и босса, если boss=True) ---
CAMPAIGN_LEVELS: List[Dict[str, Any]] = [
    {"kills": 10, "difficulty": "easy", "boss": False, "weights": {"normal": 1}},
    {"kills": 12, "difficulty": "easy", "boss": False, "weights": {"normal": 5, "sprinter": 1}},
    {"kills": 14, "difficulty": "easy", "boss": True, "weights": {"normal": 5, "sprinter": 1, "tank": 1}},
    {"kills": 15, "difficulty": "medium", "boss": False, "weights": {"normal": 5, "sprinter": 1, "tank": 1}},
    {"kills": 16, "difficulty": "medium", "boss": False,
     "weights": {"normal": 5, "sprinter": 1, "tank": 1, "shield": 1}},
    {"kills": 18, "difficulty": "medium", "boss": True,
     "weights": {"normal": 4, "sprinter": 1, "tank": 1, "shield": 1, "regen": 1}},
    {"kills": 20, "difficulty": "medium", "boss": False,
     "weights": {"normal": 3, "sprinter": 2, "tank": 1, "shield": 1, "regen": 1}},
    {"kills": 20, "difficulty": "hard", "boss": False,
     "weights": {"normal": 4, "sprinter": 1, "tank": 1, "shield": 1, "regen": 1}},
    {"kills": 22, "difficulty": "hard", "boss": True,
     "weights": {"normal": 3, "sprinter": 2, "tank": 2, "shield": 1, "regen": 1}},
    {"kills": 25, "difficulty": "hard", "boss": True,
     "weights": {"normal": 2, "sprinter": 2, "tank": 2, "shield": 2, "regen": 2}},
]
