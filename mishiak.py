"""Typing Action Shooter — клавиатурный шутер на Pygame.

Запуск: python mishiak.py (все .py-файлы должны лежать в одной папке).
    config.py    — размеры, цвета, перечисления, CONFIG со сложностью и балансом (п. 26, 28)
    texts.py     — тексты интерфейса на русском и английском (п. 52)
    words.py     — словари, словарь из файла, генератор по слогам (п. 51)
    enemy.py     — враги всех типов
    particles.py — частицы, всплывающий текст, фон меню
    ui.py        — шрифты, индикаторы, подсказки
    menu.py      — главное меню и переходы
    sound.py     — эффекты и музыка (п. 16)
    storage.py   — рекорды, прогресс, настройки, сохранение партии, экспорт, логи
"""
from __future__ import annotations

import datetime
import math
import os
import random
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

import storage
import texts
from config import (ACHIEVEMENTS, BONUS_COLOR, BOSS_COLOR, CAMPAIGN_LEVELS,
                    CONFIG, DIFFICULTIES, ENEMY_COLOR, FPS_LIMITS, GROUND_Y, HEIGHT, HUD_HEIGHT,
                    MATCH_COLOR, MODE_ORDER, RECORD_MODES, REGEN_COLOR,
                    SHIELD_COLOR, TANK_COLOR, TESTER_COLOR, TEXT_COLOR, THEME_ORDER, THEMES,
                    UI_COLOR, UPGRADES, WIDTH, Color, GameMode, GameState, words_file)
from enemy import Enemy
from menu import Menu, WHITE
from optics import Perspective, ease_out_cubic
from graphics import Compositor, prefer_discrete
from scene import Camera, Floor, FALL_TIME, REPAIR_TIME, MENU_APPROACH, GREY, smooth
from particles import BackgroundRain, FloatingText, Particle
from sound import SoundManager
from storage import log
from texts import t
from ui import (FONTS, draw_overlay, draw_text, field_text, field_point,
                wrap_text, line, pixel_scale, pixels)
from words import WordProvider, keyboard_half

Rect = Tuple[int, int, int, int]

# Поля партии, которые попадают в файл сохранения (п. 49)
SAVE_FIELDS = ("difficulty", "level", "daily_date", "scores", "combos", "max_combo", "health", "max_health",
               "mistakes", "total_keystrokes", "correct_keystrokes", "productive_chars", "kills", "missed",
               "play_time", "real_time", "wave", "wave_kills", "boss_active", "bosses_killed", "survival_step", "spawn_timer",
               "bonus_timer", "slow_timer", "spawn_pause_timer", "combo_guard_charges")


def weighted_choice(rng: random.Random, weights: Dict[str, float]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def key_label(key: str) -> str:
    """Как показывать клавишу в статистике."""
    return t("space_key") if key == " " else key.upper()


def format_time(seconds: float) -> str:
    seconds = int(seconds)
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}"


class Game:
    """Главный класс игры (п. 27): цикл, состояния, игровая логика и экраны.

    Раньше всё жило в одной функции main(); теперь каждое действие — отдельный метод.
    Интерфейс остался «немедленным», как в оригинале: кнопка рисуется и проверяет клик в одном вызове.
    """

    def __init__(self) -> None:
        storage.setup_logging()
        prefer_discrete()
        self.gpu = None
        self.use_gl = os.getenv("TYPING_RENDERER") != "cpu" and os.getenv("SDL_VIDEODRIVER") != "dummy"
        pygame.mixer.pre_init(48000, -16, 2, 512)
        pygame.init()
        pygame.key.set_repeat(0, 0)  # отключаем автоповтор клавиш
        self.settings = storage.load_settings()
        self.set_display(True)  # Оконный режим действует только до выхода из игры.
        pygame.display.set_caption("Typing Action Shooter")
        self.clock = pygame.time.Clock()
        # Кадр рисуется на canvas и уже потом копируется на экран со сдвигом — так работает тряска (п. 19)
        FONTS.load()
        self.rain = BackgroundRain(self.screen.get_size())

        # Сохранённые данные игрока
        texts.set_lang(self.settings["language"])
        self.progress = storage.load_progress()
        self.records = storage.load_records()
        self.sound = SoundManager(self.settings["music_volume"], self.settings["sfx_volume"])
        self.sound.start_music()

        # Состояние интерфейса
        self.state = GameState.MENU
        self.running = True
        self.click = False
        self.mouse_pos: Tuple[int, int] = (0, 0)
        self.tooltip: Optional[str] = None       # подсказка под курсором (п. 48)
        self.toasts: List[List[Any]] = []        # уведомления: [текст, оставшееся время]
        self.menu = Menu()
        self.view = Perspective()
        self.lb_mode_index = 0
        self.lb_diff_index = 0
        self.last_stats: Dict[str, Any] = {}
        self.has_save = storage.has_saved_game()

        # Выбор в меню (восстанавливается из настроек)
        self.selected_difficulty = self.settings["selected_difficulty"]
        self.is_tester_mode = False
        self.selected_mode = GameMode(self.settings["selected_mode"])

        # Вертикальный переход камеры: 0.0 — главное меню сверху, 1.0 — игровое поле снизу
        self.camera_pan = 0.0
        self.pan_active = False
        self.pan_from = 0.0
        self.pan_to = 0.0
        self.pan_elapsed = 0.0
        self.pan_duration = 0.65
        self.pan_menu_snapshot: Optional[pygame.Surface] = None
        self.pan_last_travel = 0.0

        # Фоновая поверхность для темы / кастомного фона
        self.bg_surface: Optional[pygame.Surface] = None
        self.rebuild_background()

        self.screen_drawers: Dict[GameState, Callable[[pygame.Surface], None]] = {
            GameState.PAUSED: self.draw_pause,
            GameState.MENU: lambda surf: self.menu.draw(self, surf),
            GameState.GAMEOVER: self.draw_gameover,
            GameState.LEADERBOARD: self.draw_leaderboard,
            GameState.ACHIEVEMENTS: self.draw_achievements,
            GameState.SETTINGS: self.draw_settings,
            GameState.THEMES: self.draw_themes,
            GameState.STATISTICS: self.draw_statistics,
            GameState.CONTROLS: self.draw_controls,
            GameState.UPGRADES: self.draw_upgrades,
            GameState.CAMPAIGN: self.draw_campaign,
        }
        self.reset_session(GameMode.CLASSIC, "medium", False)
        log.info("Игра запущена")

    # ================================================================ партия
    def reset_session(self, mode: GameMode, difficulty: str, tester: bool) -> None:
        """Сбрасывает все параметры партии."""
        self.rain.travel = 0.
        self.floor = Floor(self.screen.get_size())
        self.camera = Camera(self.floor)
        self.mode = mode
        self.chosen_difficulty = difficulty   # то, что выбрал игрок (режим может переопределить)
        self.difficulty = difficulty
        self.tester = tester
        self.level = 0
        self.level_cfg: Optional[Dict[str, Any]] = None
        self.daily_date = ""

        self.scores = [0, 0]                  # [игрок 1, игрок 2] — второй нужен только в коопе
        self.combos = [0, 0]
        self.targets: List[Optional[Enemy]] = [None, None]
        self.input_tail = ["", ""]
        self.max_combo = 0
        self.max_health = CONFIG["max_health"]
        self.health = self.max_health

        self.enemies: List[Enemy] = []
        self.particles: List[Particle] = []
        self.floating: List[FloatingText] = []

        # Статистика (п. 33, 38)
        self.mistakes: Dict[str, int] = {}
        self.total_keystrokes = 0     # все буквы (верные + ошибки) — для точности
        self.correct_keystrokes = 0
        self.productive_chars = 0     # буквы, оставшиеся в словах (с учётом BACKSPACE) — для WPM
        self.kills = 0
        self.missed = 0
        self.real_time = self.play_time = 0.0

        # Волны и спавн (п. 13, 14)
        self.wave = 1
        self.wave_kills = 0
        self.boss_active = False
        self.bosses_killed = 0
        self.survival_step = 0
        self.spawn_timer = 0.0
        self.bonus_timer = 0.0

        # Эффекты бонусов и экрана
        self.slow_timer = 0.0
        self.spawn_pause_timer = 0.0
        self.shake_timer = 0.0
        self.shake_power = 0.0
        self.flash = 0.0
        self.error_flash = 0.0
        self.banner: Optional[List[Any]] = None   # [текст, оставшееся время, цвет]

        self.combo_guard_charges = 0
        self.new_achievements: List[str] = []
        self.victory = False

        # Свой генератор случайных чисел — для «Вызова дня» его засевают датой (п. 55)
        self.rng = random.Random()
        self.aux_rng = random.Random()    # для того, что не должно влиять на последовательность врагов
        self.words = WordProvider(texts.LANG, self.settings["word_source"], self.rng)

    def start_game(self, mode: GameMode, difficulty: str, tester: bool, level: int = 0) -> None:
        """Начинает новую партию в выбранном режиме."""
        self.reset_session(mode, difficulty, tester)
        if mode == GameMode.CAMPAIGN:
            self.level = max(1, min(level or 1, len(CAMPAIGN_LEVELS)))
            self.level_cfg = CAMPAIGN_LEVELS[self.level - 1]
            self.difficulty = self.level_cfg["difficulty"]
        self.max_health = CONFIG["max_health"] + 20 * self.upgrade_level("max_hp")
        self.health = self.max_health
        self.combo_guard_charges = self.upgrade_level("combo_guard")
        self.change_state(GameState.PLAYING)
        if self.level:
            self.show_banner(t("level_n", n=self.level), UI_COLOR)
        self.sound.play("wave")
        log.info("Новая партия: режим=%s, сложность=%s, тестер=%s, уровень=%s",
                 mode.value, self.difficulty, tester, self.level)

    def restart(self) -> None:
        """«Играть снова» или «Следующий уровень» после победы в кампании."""
        if self.floor.pieces and not self.victory:
            self.sound.play("rewind")
            self.floor.return_pose = self.view.yaw, self.view.pitch, self.view.play
            self.floor.rewinding = True
            self.floor.time = FALL_TIME
            self.state = GameState.COLLAPSE
            self.menu.hover.clear()
            self.menu.previous = None
            self.click = False
            return
        level = self.level
        if self.mode == GameMode.CAMPAIGN and self.victory and level < len(CAMPAIGN_LEVELS):
            level += 1
        self.start_game(self.mode, self.chosen_difficulty, self.tester, level)

    def on_play_clicked(self) -> None:
        if self.selected_mode == GameMode.CAMPAIGN:
            self.change_state(GameState.CAMPAIGN)
        else:
            self.start_game(self.selected_mode, self.selected_difficulty, self.is_tester_mode)

    # ---------------------------------------------------------------- свойства
    @property
    def diff_key(self) -> str:
        return "tester" if self.tester else self.difficulty

    @property
    def diff_cfg(self) -> Dict[str, Any]:
        return CONFIG["difficulty"][self.diff_key]

    @property
    def has_hp(self) -> bool:
        """В «Точности» и «Бесконечном» HP не тратится."""
        return self.mode not in (GameMode.ACCURACY, GameMode.ENDLESS)

    @property
    def is_coop(self) -> bool:
        return False

    @property
    def total_score(self) -> int:
        return sum(self.scores)

    def upgrade_level(self, uid: str) -> int:
        """Уровень улучшения (п. 56)."""
        return int(self.progress["upgrades"].get(uid, 0))

    def upgrade_cost(self, uid: str) -> int:
        cfg = UPGRADES[uid]
        level = int(self.progress["upgrades"].get(uid, 0))
        return int(cfg["cost"] * (cfg.get("cost_mult", 1.5) ** level) + 0.5)

    def combo_mult(self, player: int) -> int:
        cfg = CONFIG["combo"]
        return min(cfg["max_mult"], 1 + self.combos[player] // cfg["step"])

    # ================================================================ главный цикл
    def run(self) -> None:
        previous = time.perf_counter()
        while self.running:
            limit = self.settings["fps_limit"]
            if limit:
                remaining = previous + 1/limit - time.perf_counter()
                if remaining > 0:
                    time.sleep(remaining)
            now = time.perf_counter()
            dt = min(now-previous, .05)
            previous = now
            self.clock.tick()
            self.mouse_pos = self.canvas_pos(pygame.mouse.get_pos())
            self.click = False
            self.tooltip = None
            self.handle_events()
            self.update(dt)
            self.draw()
        storage.save_settings(self.settings)
        log.info("Игра закрыта")
        pygame.quit()

    def set_display(self, fullscreen: bool) -> None:
        size = (0,0) if fullscreen else (WIDTH, HEIGHT)
        flags = pygame.FULLSCREEN if fullscreen else 0
        if self.gpu:
            self.gpu.close()
            self.gpu = None
        if self.use_gl:
            try:
                import OpenGL
                pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
                pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
                pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
                window = pygame.display.set_mode(size, flags | pygame.OPENGL | pygame.DOUBLEBUF)
                self.gpu = Compositor(window.get_size())
                self.screen = pygame.Surface(window.get_size(), depth=32)
                log.info("OpenGL: %s", self.gpu.name)
            except Exception as exc:
                log.warning("OpenGL недоступен, используется Pygame: %s", exc)
                self.use_gl = False
        if not self.gpu:
            try:
                self.screen = pygame.display.set_mode(size, flags)
            except pygame.error as exc:
                log.warning("Не удалось переключить экран: %s", exc)
                self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
                fullscreen = False
        self.settings["fullscreen"] = fullscreen
        self.viewport = pygame.Rect(0, 0, WIDTH, HEIGHT).fit(self.screen.get_rect())
        self.canvas = pygame.Surface(self.viewport.size)
        self.field = pygame.Surface(self.screen.get_size())
        self.field_exiting = False
        if hasattr(self, "floor"):
            self.floor.resize(self.screen.get_size())
        if hasattr(self, "rain"):
            self.rain = BackgroundRain(self.screen.get_size())
        if hasattr(self, "bg_surface"):
            self.rebuild_background()

    def rebuild_background(self) -> None:
        """Готовит фоновую поверхность с запасом по краям для параллакса камеры."""
        sw, sh = self.screen.get_size()
        margin = max(24, round(max(sw, sh) * 0.06))
        w, h = sw + margin * 2, sh + margin * 2
        self._bg_margin = margin
        custom = self.settings.get("custom_bg", "")
        dim = max(0, min(10, int(self.settings.get("bg_dim", 5))))
        if custom and os.path.isfile(custom):
            try:
                img = pygame.image.load(custom).convert()
                iw, ih = img.get_size()
                if iw > 0 and ih > 0:
                    scale = max(w / iw, h / ih)
                    nw, nh = max(1, round(iw * scale)), max(1, round(ih * scale))
                    scaled = pygame.transform.smoothscale(img, (nw, nh))
                    surf = pygame.Surface((w, h))
                    surf.blit(scaled, ((w - nw) // 2, (h - nh) // 2))
                    if dim > 0:
                        shade = pygame.Surface((w, h), pygame.SRCALPHA)
                        shade.fill((0, 0, 0, round(dim * 23.5)))
                        surf.blit(shade, (0, 0))
                    self.bg_surface = surf
                    return
            except (pygame.error, OSError) as exc:
                log.warning("Не удалось загрузить кастомный фон %s: %s", custom, exc)
        theme = THEMES.get(self.settings.get("theme", "classic"), THEMES["classic"])
        top = theme["bg"]
        bottom = theme["bg_bottom"]
        if top == (0, 0, 0) and bottom == (0, 0, 0):
            self.bg_surface = None
            return
        surf = pygame.Surface((w, h))
        for y in range(h):
            u = y / max(1, h - 1)
            r = round(top[0] + (bottom[0] - top[0]) * u)
            g = round(top[1] + (bottom[1] - top[1]) * u)
            b = round(top[2] + (bottom[2] - top[2]) * u)
            pygame.draw.line(surf, (r, g, b), (0, y), (w, y))
        self.bg_surface = surf

    def pick_custom_bg(self) -> None:
        """Открывает системный диалог выбора изображения для фона (Windows / Linux)."""
        import shutil
        import subprocess
        import sys
        start_dir = os.path.expanduser("~")
        if self.settings.get("custom_bg"):
            cur_dir = os.path.dirname(self.settings["custom_bg"])
            if os.path.isdir(cur_dir):
                start_dir = cur_dir
        path = ""
        opened = False
        if sys.platform != "win32":
            # 1. kdialog (KDE)
            kdialog = shutil.which("kdialog")
            if kdialog and not opened:
                try:
                    opened = True
                    res = subprocess.run(
                        [kdialog, "--title", t("custom_bg"), "--getopenfilename", start_dir,
                         "*.png *.jpg *.jpeg *.bmp *.webp *.gif"],
                        capture_output=True, text=True, check=False,
                    )
                    if res.returncode == 0:
                        path = res.stdout.strip()
                except OSError as exc:
                    log.warning("kdialog недоступен: %s", exc)
                    opened = False
            # 2. zenity (GTK / GNOME)
            zenity = shutil.which("zenity")
            if zenity and not opened:
                try:
                    opened = True
                    res = subprocess.run(
                        [zenity, "--file-selection", f"--title={t('custom_bg')}",
                         f"--filename={start_dir}/",
                         "--file-filter=Images | *.png *.jpg *.jpeg *.bmp *.webp *.gif *.PNG *.JPG *.JPEG *.BMP *.WEBP *.GIF"],
                        capture_output=True, text=True, check=False,
                    )
                    if res.returncode == 0:
                        path = res.stdout.strip()
                except OSError as exc:
                    log.warning("zenity недоступен: %s", exc)
                    opened = False
        # 3. Нативный диалог через tkinter (основной на Windows, запасной на Linux)
        if not opened:
            try:
                import tkinter as tk
                from tkinter import filedialog
                root = tk.Tk()
                root.withdraw()
                try:
                    root.attributes("-topmost", True)
                except Exception:
                    pass
                path = filedialog.askopenfilename(
                    title=t("custom_bg"),
                    initialdir=start_dir,
                    filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp *.gif"), ("All files", "*.*")],
                )
                root.destroy()
                opened = True
            except Exception as exc:
                log.warning("Диалог выбора файла недоступен: %s", exc)
        if not opened:
            self.toast(t("toast_bg_no_dialog"))
            return
        if not path:
            return
        try:
            pygame.image.load(path)
        except (pygame.error, OSError):
            self.toast(t("toast_bg_error"))
            return
        self.change_setting("custom_bg", path)
        self.toast(t("toast_bg_set"))

    def start_camera_pan(self, target: float, snapshot: Optional[pygame.Surface] = None) -> None:
        """Плавно переводит камеру между главным меню (0.0) и игровым полем (1.0)."""
        self.pan_from = self.camera_pan
        self.pan_to = target
        self.pan_elapsed = 0.0
        self.pan_active = abs(self.pan_to - self.pan_from) > 0.001
        self.pan_menu_snapshot = snapshot
        self.pan_last_travel = self.camera_pan * HEIGHT

    def pan_ease(self, u: float) -> float:
        u = max(0.0, min(1.0, u))
        return 4 * u * u * u if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2

    def canvas_pos(self, pos):
        return self.view.unproject(self.viewport,pos)

    def parent_state(self):
        return {GameState.CONTROLS: GameState.SETTINGS,
                GameState.THEMES: GameState.SETTINGS,
                GameState.STATISTICS: GameState.LEADERBOARD}.get(self.state, GameState.MENU)

    def change_state(self, state: GameState) -> None:
        old = self.state
        back = state == self.parent_state() or (old == GameState.PAUSED and state == GameState.PLAYING)
        upper = (GameState.MENU, GameState.CAMPAIGN)
        arena = (GameState.PLAYING, GameState.PAUSED, GameState.GAMEOVER, GameState.COLLAPSE)
        enter_game = old in upper and state == GameState.PLAYING
        exit_to_menu = old in arena and state == GameState.MENU
        self.field_exiting = exit_to_menu or old == GameState.PLAYING
        if enter_game:
            self.start_camera_pan(1.0, self.canvas.copy())
            self.menu.transition(self.canvas, old, state, back)
            self.menu.previous = None
        elif exit_to_menu:
            self.start_camera_pan(0.0, None)
            self.menu.transition(self.canvas, old, state, back)
            self.menu.previous = None
        else:
            self.menu.transition(self.canvas, old, state, back)
        self.state = state
        self.click = False
        if state == GameState.MENU:
            self.has_save = storage.has_saved_game()

    # ================================================================ ввод
    def handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                # 49: при закрытии окна посреди партии она сохраняется автоматически
                if self.state in (GameState.PLAYING, GameState.PAUSED):
                    self.save_game()
                self.running = False
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    self.mouse_pos = self.canvas_pos(event.pos)
                    self.click = True
            elif event.type == pygame.MOUSEWHEEL and self.menu.open and event.y:
                self.menu.turn(self, -event.y)
            elif event.type == pygame.KEYDOWN:
                if getattr(event, "repeat", False):
                    continue
                self.handle_key(event)

    def handle_key(self, event: pygame.event.Event) -> None:
        state = self.state
        if event.key == pygame.K_F11:
            self.change_setting("fullscreen", not self.settings["fullscreen"])
        elif state == GameState.COLLAPSE:
            if event.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE):
                self.sound.stop_effect("rewind" if self.floor.rewinding else "gameover")
                self.floor.time = -REPAIR_TIME if self.floor.rewinding else FALL_TIME
        elif state == GameState.PLAYING:
            self.handle_playing_key(event)
        elif state == GameState.PAUSED:
            if event.key == pygame.K_ESCAPE:
                self.sound.play("back")
                self.change_state(GameState.PLAYING)
        elif state == GameState.MENU:
            self.handle_menu_key(event)
        elif state == GameState.GAMEOVER and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.restart()
        elif event.key == pygame.K_ESCAPE:
            self.sound.play("back")
            self.change_state(self.parent_state())

    def handle_menu_key(self, event: pygame.event.Event) -> None:
        """Горячие клавиши меню (п. 43)."""
        key = event.key
        if self.menu.open:
            if key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER):
                self.sound.play("back")
                self.menu.toggle()
                return
            if key in (pygame.K_UP, pygame.K_DOWN):
                self.menu.turn(self, 1 if key == pygame.K_DOWN else -1)
                return
        difficulty_keys = {pygame.K_1: "easy", pygame.K_KP1: "easy", pygame.K_2: "medium",
                           pygame.K_KP2: "medium", pygame.K_3: "hard", pygame.K_KP3: "hard"}
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.on_play_clicked()
        elif key in difficulty_keys:
            self.selected_difficulty = difficulty_keys[key]
            self.settings["selected_difficulty"] = self.selected_difficulty
            storage.save_settings(self.settings)
            self.is_tester_mode = False
            self.sound.play("ui")
        elif key in (pygame.K_LEFT, pygame.K_RIGHT):
            step = 1 if key == pygame.K_RIGHT else -1
            if self.menu.open and self.menu.picker == "mode":
                self.menu.turn(self, step)
                return
            self.selected_mode = MODE_ORDER[(MODE_ORDER.index(self.selected_mode) + step) % len(MODE_ORDER)]
            self.settings["selected_mode"] = self.selected_mode.value
            storage.save_settings(self.settings)
            if self.menu.open:
                self.menu.toggle()
            self.sound.play("ui")
        elif key == pygame.K_F2:
            self.is_tester_mode = not self.is_tester_mode
            self.sound.play("ui")
        elif key == pygame.K_F5 and self.has_save:
            self.load_game()

    def handle_playing_key(self, event: pygame.event.Event) -> None:
        key = event.key
        coop = self.is_coop
        if key == pygame.K_ESCAPE:
            # 42: ESC теперь ставит паузу, а сброс цели переехал на TAB / ENTER
            self.change_state(GameState.PAUSED)
            self.sound.play("ui")
        elif key == pygame.K_TAB:
            # Сброс цели / стирание букв
            self.release_target(0)
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.release_target(1 if coop else 0)
        elif key == pygame.K_BACKSPACE:
            self.backspace(1 if coop else 0)
        elif event.unicode and event.unicode.isprintable():
            self.handle_char(event.unicode.lower())

    def handle_char(self, char: str) -> None:
        if self.state != GameState.PLAYING:
            return
        player = self.route_player(char)
        if player is None:
            return
        expected = self.type_char(player, char)
        if expected is not None:
            self.register_mistake(player, expected)

    def route_player(self, char: str) -> Optional[int]:
        """В кооперативе игрок определяется по половине клавиатуры (п. 50)."""
        if not self.is_coop:
            return 0
        return keyboard_half(char, self.words.lang)

    def type_char(self, player: int, char: str) -> Optional[str]:
        """Сопоставляем конец реального ввода с префиксами доступных слов."""
        current = self.targets[player]
        available = [e for e in self.enemies if e.targeted_by in (None, player)
                     and e.owner in (None,player)]
        if not available:
            self.input_tail[player] = ""
            return None
        limit = max(len(e.input_text) for e in available)
        tail = (self.input_tail[player]+char)[-limit:]
        expected = current.next_char() if current else ""
        matches = []
        for e in available:
            # После опечатки разрешаем продолжать начатое слово.
            continued = e is current and expected == char
            size = len(e.typed_text)+1 if continued else 0
            target_text = e.input_text
            for n in range(min(len(target_text),len(tail)),size,-1):
                if tail.endswith(target_text[:n]):
                    size = n
                    break
            if not size:
                continue
            remaining = (self.floor.landing(e)-e.y-e.text_size()[1])/max(.001,e.speed)
            # Полное совпадение приоритетно, затем правильное продолжение
            # и самый длинный префикс. При равенстве важнее близость удара.
            matches.append(((size == len(target_text),continued,size,-remaining),e,size))
        if not matches:
            self.input_tail[player] = tail
            return (expected or char) if current else None

        _,target,size = max(matches,key=lambda m:m[0])
        if target is not current or size != len(target.typed_text)+1:
            # Новый старт, включая повтор того же слова. Очки прежней
            # попытки откатываются до восстановления совпавшего префикса.
            self.release_target(player)
            target.targeted_by = player
            self.targets[player] = target
            for prior in target.input_text[:size-1]:
                self.advance(player,target,prior,replayed=True)
        self.input_tail[player] = tail
        self.advance(player,target,char)
        return None

    def advance(self, player: int, enemy: Enemy, char: str, replayed=False) -> None:
        """Верная буква: комбо, очки, звук; если слово введено — урон врагу."""
        old_mult = self.combo_mult(player)
        self.combos[player] += 1
        self.max_combo = max(self.max_combo, self.combos[player])
        points = self.award(player, 1)
        enemy.add_char(char, points)
        self.productive_chars += 1
        if not replayed:
            self.correct_keystrokes += 1
            self.total_keystrokes += 1
            self.sound.play("click")
        new_mult = self.combo_mult(player)
        if new_mult > old_mult:
            self.add_float(enemy, t("float_combo", mult=new_mult), BONUS_COLOR)
            if new_mult >= CONFIG["combo"]["max_mult"]:
                self.unlock("combo_master")
        if self.combos[player] >= 50:
            self.unlock("sniper")

        if enemy.typed_text == enemy.input_text:
            self.input_tail[player] = ""
            self.complete_word(player, enemy)

    def award(self, player: int, base: int) -> int:
        """Начисляет очки с учётом множителя комбо (п. 1) и улучшения «Множитель» (п. 56)."""
        mult = self.combo_mult(player) * (1 + 0.1 * self.upgrade_level("score_mult"))
        points = max(1, int(round(base * mult)))
        self.scores[player] += points
        if self.mode == GameMode.HARDCORE and self.total_score >= 200:
            self.unlock("hardcore_hero")
        return points

    def register_mistake(self, player: int, key: str) -> None:
        """Ошибка ввода: статистика, сброс комбо (п. 1), штрафы режимов (п. 10, 58)."""
        self.total_keystrokes += 1
        self.mistakes[key] = self.mistakes.get(key, 0) + 1
        self.sound.play("error")
        self.error_flash = 0.85
        if self.combos[player] > 0:
            if self.combo_guard_charges > 0:  # улучшение «Страховка»
                self.combo_guard_charges -= 1
                self.toast(t("toast_combo_saved"))
            else:
                self.combos[player] = 0
        if self.mode == GameMode.ACCURACY:
            penalty = CONFIG["accuracy_mode"]["mistake_penalty"]
            self.scores[player] = max(0, self.scores[player] - penalty)
            self.add_float_at(WIDTH / 2, GROUND_Y - 30, f"-{penalty}", ENEMY_COLOR)
        elif self.mode == GameMode.HARDCORE and not self.tester:
            self.end_game()

    def rollback_points(self, player: int, points: List[int]) -> None:
        """Откат очков за стёртые буквы (п. 36) — иначе очки можно было «фармить», печатая и стирая."""
        if not points:
            return
        total = sum(points)
        self.scores[player] = max(0, self.scores[player] - total)
        self.combos[player] = max(0, self.combos[player] - len(points))
        self.productive_chars = max(0, self.productive_chars - len(points))

    def backspace(self, player: int) -> None:
        enemy = self.targets[player]
        if enemy is None or not enemy.typed_text:
            return
        self.rollback_points(player, [enemy.pop_char()])
        self.input_tail[player] = enemy.typed_text
        if not enemy.typed_text:
            self.release_target(player)

    def release_target(self, player: int) -> None:
        """Сброс цели: набранные буквы стираются, очки за них откатываются."""
        self.input_tail[player] = ""
        enemy = self.targets[player]
        if enemy is None:
            return
        self.rollback_points(player, enemy.reset_typed())
        enemy.targeted_by = None
        self.targets[player] = None

    # ---------------------------------------------------------------- уничтожение врагов
    def complete_word(self, player: int, enemy: Enemy) -> None:
        """Слово введено целиком. Танк, щит и босс переживают первое попадание."""
        if enemy.kind == "trap":
            self.remove_enemy(enemy)
            self.combos[player] = 0
            dmg = CONFIG["enemy_types"]["trap"]["damage"]
            label = "TRAP"
            if not self.tester:
                if self.has_hp:
                    self.floor.hit(enemy.center()[0], enemy.word, enemy.speed*60)
                    self.health -= dmg
                    label = f"TRAP -{dmg} HP"
                elif self.mode == GameMode.ACCURACY:
                    penalty = CONFIG["accuracy_mode"]["mistake_penalty"]
                    self.scores[player] = max(0, self.scores[player] - penalty)
                    label = f"TRAP -{penalty}"
            self.error_flash = 1.0
            self.shake(0.25, 8)
            self.add_float(enemy, label, (255, 80, 255))
            self.sound.play("hit")
            return
        if enemy.kind == "tank" and enemy.lives > 1:
            # 2: «Танк» — то же слово нужно ввести ещё раз
            enemy.lives -= 1
            enemy.restart_word()
            self.spawn_particles(enemy, 6)
            self.add_float(enemy, t("float_again"), TANK_COLOR)
            self.sound.play("shield")
            return
        if enemy.kind == "shield" and enemy.shielded:
            # 4: «Щит» — ключ введён, щит снят, теперь видно настоящее слово
            enemy.break_shield()
            self.spawn_particles(enemy, 6, SHIELD_COLOR)
            self.add_float(enemy, t("float_shield_broken"), SHIELD_COLOR)
            self.sound.play("shield")
            return
        if enemy.kind == "boss" and enemy.lives > 1:
            # 12: у босса несколько фраз-жизней
            enemy.lives -= 1
            enemy.next_boss_word()
            self.spawn_particles(enemy, 20, BOSS_COLOR)
            self.add_float(enemy, t("float_boss_hit", lives=enemy.lives), BOSS_COLOR)
            self.shake(0.2, 5)
            self.sound.play("explosion")
            return
        self.kill_enemy(enemy, player)

    def height_bonus(self, enemy: Enemy) -> int:
        """Бонус за уничтожение врага высоко на экране (п. 15)."""
        cfg = CONFIG["height_bonus"]
        zone = HEIGHT * cfg["zone"]
        if enemy.y >= zone:
            return 0
        ratio = (zone - max(enemy.y, HUD_HEIGHT)) / (zone - HUD_HEIGHT)
        return int(round(cfg["max_points"] * min(1.0, ratio)))

    def kill_enemy(self, enemy: Enemy, player: int, by_nuke: bool = False) -> None:
        self.spawn_particles(enemy)
        self.remove_enemy(enemy)
        if by_nuke:
            self.award(player, CONFIG["nuke_points"])
        else:
            bonus = self.height_bonus(enemy)
            points = self.award(player, CONFIG["enemy_types"][enemy.kind]["score"] + bonus)
            label = f"+{points}" + (f" {t('float_high')}" if bonus >= 5 else "")
            self.add_float(enemy, label, BONUS_COLOR if bonus >= 5 else MATCH_COLOR)
            self.sound.play("explosion")

        if enemy.is_bonus:
            if not by_nuke and enemy.bonus_type:
                self.apply_bonus(enemy.bonus_type, player)
            return

        self.kills += 1
        self.wave_kills += 1
        self.unlock("first_blood")
        if enemy.kind == "boss":
            self.boss_active = False
            self.bosses_killed += 1
            self.unlock("boss_slayer")
            self.shake(0.4, 10)
            self.flash = 0.8
            self.next_wave()

    def apply_bonus(self, bonus_type: str, player: int) -> None:
        """Эффект бонусного слова (п. 6–9) и вспышка экрана (п. 22)."""
        self.flash = 1.0
        self.sound.play("bonus")
        if bonus_type == "slow":
            self.slow_timer = CONFIG["slow"]["duration"] + self.upgrade_level("slow_time")
        elif bonus_type == "nuke":
            self.nuke(player)
        elif bonus_type == "heal":
            self.health = min(self.max_health, self.health + CONFIG["heal"])
            if self.health == self.max_health:
                self.floor.hits.clear()
            else:
                self.floor.hits = self.floor.hits[:-1]
        elif bonus_type == "pause":
            self.spawn_pause_timer = CONFIG["spawn_pause"]
        self.show_banner(t(f"bonus_{bonus_type}"), BONUS_COLOR, 1.4)

    def nuke(self, player: int) -> None:
        """«Ядерка» (п. 7): уничтожает всех врагов, боссу снимает одну жизнь.

        Это то, что в оригинале на самом деле делала строка `enemies = [e for e in enemies if e == target_enemy]`
        (см. пояснение к п. 32 в описании изменений).
        """
        self.unlock("nuker")
        for enemy in self.enemies[:]:
            if enemy.kind == "boss" and enemy.lives > 1:
                enemy.lives -= 1
                enemy.next_boss_word()
                self.spawn_particles(enemy, 20, BOSS_COLOR)
            else:
                self.kill_enemy(enemy, player, by_nuke=True)
        self.shake(0.3, 7)

    def remove_enemy(self, enemy: Enemy) -> None:
        if enemy in self.enemies:
            self.enemies.remove(enemy)
        for player in (0, 1):
            if self.targets[player] is enemy:
                self.input_tail[player] = ""
                self.targets[player] = None
        enemy.targeted_by = None

    def enemy_damage(self, enemy: Enemy) -> int:
        if enemy.kind == "boss":
            return CONFIG["enemy_types"]["boss"]["damage"]
        mult = CONFIG["enemy_types"][enemy.kind].get("damage_mult", 1.0)
        return int(round(self.diff_cfg["damage"] * mult))

    def enemy_escaped(self, enemy: Enemy, speed=None) -> None:
        """Слово коснулось пола или завала."""
        self.remove_enemy(enemy)
        if enemy.kind == "trap":
            return
        self.missed += 1
        label_y = self.floor.landing(enemy)-enemy.text_size()[1]-14
        if self.tester or not self.has_hp:
            self.floor.land_without_damage(enemy.center()[0], enemy.word, enemy.speed*60 if speed is None else speed)
        if enemy.kind == "boss":
            self.boss_active = False
            self.next_wave()
        if self.tester:
            self.health = self.max_health  # тестерский режим — бессмертие, как в оригинале
            return
        impact_x = enemy.center()[0]
        if self.mode == GameMode.ACCURACY:
            penalty = CONFIG["accuracy_mode"]["miss_penalty"]
            player = enemy.owner or 0
            self.scores[player] = max(0, self.scores[player] - penalty)
            self.add_float_at(impact_x, label_y, f"-{penalty}", ENEMY_COLOR)
            return
        if self.mode == GameMode.ENDLESS:
            return
        damage = self.enemy_damage(enemy)
        self.floor.hit(impact_x, enemy.word, enemy.speed*60 if speed is None else speed)
        self.health -= damage
        self.add_float_at(impact_x, label_y, f"-{damage} HP", ENEMY_COLOR)
        self.shake(CONFIG["shake"]["duration"], CONFIG["shake"]["power"])
        self.sound.play("hit")

    # ---------------------------------------------------------------- спавн
    def current_spawn_delay(self) -> float:
        """Сложность растёт со временем (п. 14)."""
        delay = self.diff_cfg["spawn_delay"]
        if not self.tester:
            cfg = CONFIG["spawn_accel"]
            delay *= max(cfg["min_ratio"], cfg["factor"] ** int(self.play_time // cfg["interval"]))
        if self.boss_active:
            delay *= CONFIG["boss_spawn_slowdown"]
        return delay

    def current_bonus_delay(self) -> float:
        return CONFIG["bonus_delay"] / (1 + 0.15 * self.upgrade_level("bonus_rate"))

    def speed_mult(self) -> float:
        """Множитель скорости новых врагов: растёт с волнами."""
        if self.tester:
            return 1.0
        cfg = CONFIG["wave"]
        return min(cfg["max_speed_mult"], 1 + cfg["speed_growth"] * (self.wave - 1))

    def occupied(self) -> set[str]:
        # Резервируем также будущие фазы щита и босса.
        letters = set()
        for enemy in self.enemies:
            letters.add(enemy.word[0].casefold())
            if enemy.shielded:
                letters.add(enemy.main_word[0].casefold())
            for phrase in enemy.boss_words[-enemy.lives:]:
                letters.add(phrase[0].casefold())
        return letters

    def restore_enemies(self, saved):
        # Старые партии могли содержать дубликаты. Сначала сохраняем босса.
        self.enemies = []
        for enemy in sorted(saved, key=lambda e: e.kind != "boss"):
            blocked = self.occupied()

            def repair(word, **kind):
                if word[0].casefold() not in blocked:
                    return word
                return self.words.choose(enemy.bank, blocked, enemy.owner, self.aux_rng,
                                         max_len=self.diff_cfg.get("max_word_len"), **kind)

            if enemy.kind == "boss":
                self.enemies.append(enemy)
                continue
            word = repair(enemy.word, shield=enemy.shielded, bonus=enemy.bonus_type)
            if enemy.shielded:
                enemy.main_word = repair(enemy.main_word)
                if not enemy.main_word:
                    continue
            if word:
                if word != enemy.word:
                    enemy.set_word(word)
                self.enemies.append(enemy)

    def spawn_enemy(self) -> None:
        """Спавн врагов: тип зависит от сложности или уровня кампании."""
        cfg = self.diff_cfg
        weights = self.level_cfg["weights"] if self.level_cfg else CONFIG["enemy_weights"][self.diff_key]
        kind = weighted_choice(self.rng, weights)
        type_cfg = CONFIG["enemy_types"][kind]
        bank = "easy" if kind == "sprinter" else self.rng.choice(cfg["banks"])
        owner = self.rng.randint(0, 1) if self.is_coop else None
        speed = self.rng.uniform(*cfg["speed"]) * self.speed_mult() * type_cfg.get("speed_mult", 1.0)
        blocked = self.occupied()
        word = self.words.choose(bank, blocked, owner, max_len=self.diff_cfg.get("max_word_len"))
        if not word:
            return
        enemy = Enemy(word, speed, kind=kind, owner=owner, rng=self.rng)
        enemy.bank = bank
        if kind == "tank":
            enemy.lives = type_cfg["lives"]
        elif kind == "shield":
            key = self.words.choose("easy", blocked, owner, shield=True)
            if not key:
                return
            enemy.set_shield(key)
        elif kind == "regen":
            enemy.regen_time = type_cfg["regen_time"]
        self.place_enemy(enemy)
        self.enemies.append(enemy)

    def place_enemy(self, enemy: Enemy) -> None:
        """Сдвигает новое слово по горизонтали, чтобы оно не наложилось на только что появившиеся."""
        w, h = enemy.text_size()
        enemy.x = float(self.aux_rng.randint(10, max(10, WIDTH - 10 - w)))
        for _ in range(8):
            area = pygame.Rect(int(enemy.x) - 12, int(enemy.y) - 12, w + 24, h + 70)
            if not any(area.colliderect(pygame.Rect(int(e.x), int(e.y), *e.text_size())) for e in self.enemies):
                return
            # aux_rng — чтобы не сбить последовательность врагов «Вызова дня»
            enemy.x = float(self.aux_rng.randint(15, max(15, WIDTH - 15 - w)))

    def spawn_bonus(self) -> None:
        """Спавн бонусного слова со случайным эффектом (п. 6–9)."""
        weights = dict(CONFIG["bonus_weights"])
        if not self.has_hp or self.tester:
            weights.pop("heal")  # лечение бесполезно там, где HP не тратится
        bonus_type = weighted_choice(self.rng, weights)
        owner = self.rng.randint(0, 1) if self.is_coop else None
        word = self.words.choose("medium", self.occupied(), owner, bonus=bonus_type)
        if not word:
            return
        bonus = Enemy(word, self.diff_cfg["bonus_speed"], is_bonus=True, bonus_type=bonus_type, owner=owner,
                      rng=self.rng)
        self.place_enemy(bonus)
        self.enemies.append(bonus)

    def spawn_boss(self) -> None:
        """Босс (п. 12): длинные фразы, каждая — одна жизнь."""
        cfg = self.diff_cfg
        blocked = self.occupied()
        phrases = [self.words.choose("hard", blocked, boss=True) for _ in range(cfg["boss_hp"])]
        if not all(phrases):
            return
        boss = Enemy(phrases[0], cfg["boss_speed"] * self.speed_mult(), kind="boss", rng=self.rng)
        boss.set_boss_words(phrases)
        self.enemies.append(boss)
        self.boss_active = True
        self.show_banner(t("banner_boss"), BOSS_COLOR)
        self.sound.play("wave")

    def wave_needs_boss(self) -> bool:
        if self.mode == GameMode.CAMPAIGN:
            return False
        return self.wave % CONFIG["wave"]["boss_every"] == 0

    def next_wave(self) -> None:
        """Новая волна: меняется фон (п. 13), восстанавливается «Страховка»."""
        self.wave += 1
        self.wave_kills = 0
        self.combo_guard_charges = self.upgrade_level("combo_guard")
        self.show_banner(t("banner_wave", n=self.wave), UI_COLOR)
        self.sound.play("wave")

    def check_progress(self) -> None:
        """Конец волны, появление босса, победа в уровне кампании."""
        if self.state != GameState.PLAYING:
            return
        if self.level_cfg and self.kills >= self.level_cfg["kills"]:
            if self.level_cfg["boss"] and self.bosses_killed == 0:
                if not self.boss_active:
                    self.spawn_boss()
            else:
                self.end_game(victory=True)
                return
        if self.wave_kills >= CONFIG["wave"]["kills"] and not self.boss_active:
            if self.wave_needs_boss():
                self.spawn_boss()
            else:
                self.next_wave()

    # ================================================================ обновление
    def update(self, dt: float) -> None:
        world_dt = dt
        travel = None
        reverse = False
        if self.state == GameState.PLAYING:
            self.real_time += dt
            time_scale = .5 if any(e and e.typed_text for e in self.targets) else 1.
            world_dt *= time_scale
            self.update_playing(world_dt, time_scale)
            self.update_effects(world_dt)
            if self.state == GameState.PLAYING:
                self.camera.update(self, dt)
        elif self.state == GameState.COLLAPSE:
            reverse = self.floor.rewinding
            before = self.floor.world_time
            self.floor.time += -dt if reverse else dt
            world_dt = abs(self.floor.world_time-before)
            travel = self.floor.travel
            if self.floor.time >= FALL_TIME:
                self.floor.time = FALL_TIME
                self.camera.zoom = 1.
                self.state = GameState.GAMEOVER
                self.click = False
            elif self.floor.time <= -REPAIR_TIME:
                self.start_game(self.mode, self.chosen_difficulty, self.tester, self.level)
                self.menu.previous = None
                world_dt = dt
                reverse = False
        elif self.state == GameState.GAMEOVER:
            world_dt = 0.
        self.menu.update(dt)
        if self.pan_active:
            self.pan_elapsed += dt
            u = min(1.0, self.pan_elapsed / self.pan_duration)
            self.camera_pan = self.pan_from + (self.pan_to - self.pan_from) * self.pan_ease(u)
            if u >= 1.0:
                self.camera_pan = self.pan_to
                self.pan_active = False
                self.pan_menu_snapshot = None
                if self.pan_to == 0.0:
                    self.field_exiting = False
        playing = self.state in (GameState.PLAYING, GameState.COLLAPSE)
        focus = (WIDTH/2, HEIGHT/2) if playing else self.mouse_pos
        falling = self.state == GameState.COLLAPSE
        if falling:
            self.camera.zoom = 1+(self.floor.start_zoom-1)*self.floor.initial_pose
            self.floor.pose_camera(self.view, dt, self.mouse_pos)
            travel = self.floor.travel
        else:
            if self.pan_active:
                # Во время вертикального перелёта камеры удерживаем плоскость без рывков от мыши,
                # чтобы при завершении перехода перспектива не «прыгала».
                view_focus = (WIDTH/2, HEIGHT/2)
                view_playing = self.pan_to > 0.5
                self.view.update(dt, view_focus, view_playing)
                travel = self.camera_pan * HEIGHT * 0.65
            else:
                self.view.update(dt, focus, playing)
        strength = 1 - .45*self.menu.focus if self.state == GameState.MENU else .33
        if self.state == GameState.PLAYING:
            strength = .26
        self.rain.update(world_dt, travel, strength, reverse)
        for toast in self.toasts:
            toast[1] -= dt
        self.toasts = [toast for toast in self.toasts if toast[1] > 0]

    def update_playing(self, dt: float, time_scale=1.) -> None:
        self.play_time += dt
        self.slow_timer = max(0.0, self.slow_timer - dt)
        self.spawn_pause_timer = max(0.0, self.spawn_pause_timer - dt)

        # 10: «Точность» ограничена по времени
        if self.mode == GameMode.ACCURACY and self.play_time >= CONFIG["accuracy_mode"]["duration"]:
            self.end_game()
            return

        # Спавн врагов и бонусов (9: бонус «Пауза спавна» останавливает таймеры)
        if self.spawn_pause_timer <= 0:
            self.spawn_timer += dt
            self.bonus_timer += dt
            if self.spawn_timer >= self.current_spawn_delay():
                self.spawn_enemy()
                self.spawn_timer = 0.0
            if self.bonus_timer >= self.current_bonus_delay():
                self.spawn_bonus()
                self.bonus_timer = 0.0

        # Обновление врагов (6: бонус «Замедление»)
        speed_factor = CONFIG["slow"]["factor"] if self.slow_timer > 0 else 1.0
        self.floor.update(dt)
        contacts = []
        for enemy in self.enemies[:]:
            enemy.update(dt, speed_factor)
            if enemy.needs_new_word():
                # 5: «Регенератор» меняет слово, если его долго не трогали
                word = self.words.choose(enemy.bank, self.occupied(), enemy.owner, self.aux_rng,
                                         max_len=self.diff_cfg.get("max_word_len"))
                enemy.idle_timer = 0
                if word:
                    enemy.set_word(word)
                    self.add_float(enemy, t("float_new_word"), REGEN_COLOR)
            landing = self.floor.landing(enemy)
            if enemy.y + enemy.text_size()[1] >= landing:
                speed = 60*enemy.speed*speed_factor
                overshoot = enemy.y+enemy.text_size()[1]-landing
                contacts.append((overshoot/max(speed,.001),enemy,speed*time_scale))
        # При совпадении в одном кадре первым обрабатывается более ранний удар.
        for _,enemy,speed in sorted(contacts,key=lambda hit: -hit[0]):
            self.enemy_escaped(enemy,speed)
            if self.has_hp and self.health <= 0:
                self.health = 0
                self.end_game()
                return

        self.check_progress()

        if self.has_hp and not self.tester and self.health <= 0 and self.state == GameState.PLAYING:
            self.health = 0
            self.end_game()

    def update_effects(self, dt: float) -> None:
        # Обновление частиц и всплывающих надписей
        for particle in self.particles:
            particle.update(dt)
        self.particles = [p for p in self.particles if p.lifetime > 0]
        for text in self.floating:
            text.update(dt)
        self.floating = [f for f in self.floating if f.lifetime > 0]
        self.shake_timer = max(0.0, self.shake_timer - dt)
        self.flash = max(0.0, self.flash - dt * 2.5)
        self.error_flash = max(0.0, self.error_flash - dt * 4.5)
        if self.banner:
            self.banner[1] -= dt
            if self.banner[1] <= 0:
                self.banner = None
    # ---------------------------------------------------------------- эффекты
    def shake(self, duration: float, power: float) -> None:
        """Тряска экрана (п. 19); отключается в настройках."""
        if not self.settings["shake"]:
            return
        self.shake_power = power if self.shake_timer <= 0 else max(self.shake_power, power)
        self.shake_timer = max(self.shake_timer, duration)

    def shake_offset(self) -> Tuple[int, int]:
        if self.shake_timer <= 0 or self.state != GameState.PLAYING:
            return (0, 0)
        power = self.shake_power * min(1.0, self.shake_timer / CONFIG["shake"]["duration"])
        return (int(random.uniform(-power, power)), int(random.uniform(-power, power)))

    def spawn_particles(self, enemy: Enemy, count: Optional[int] = None, color: Optional[Color] = None) -> None:
        """Спавн частиц на месте уничтожения (можно отключить в настройках, п. 40)."""
        if not self.settings["particles"]:
            return
        cx, cy = enemy.center()
        palette = [GREY, WHITE]
        for _ in range(count or CONFIG["particles_per_kill"]):
            self.particles.append(Particle(cx, cy, random.choice(palette)))

    def add_float(self, enemy: Enemy, text: str, color: Color) -> None:
        cx, cy = enemy.center()
        self.add_float_at(cx, max(HUD_HEIGHT + 4, cy - 30), text, color)  # не прятать под панелью

    def add_float_at(self, x: float, y: float, text: str, color: Color) -> None:
        self.floating.append(FloatingText(x, y, text, WHITE))

    def show_banner(self, text: str, color: Color, duration: float = 1.8) -> None:
        self.banner = [text, duration, color]

    def toast(self, text: str, duration: float = 3.0) -> None:
        self.toasts.append([text, duration])
        self.toasts = self.toasts[-4:]

    def unlock(self, aid: str) -> None:
        """Открывает достижение (п. 39). В тестерском режиме достижения не выдаются."""
        if self.tester or aid in self.progress["achievements"]:
            return
        self.progress["achievements"][aid] = datetime.date.today().isoformat()
        self.new_achievements.append(aid)
        self.toast(f"{t('toast_achievement')}: {t('ach_' + aid)}", 4.0)
        self.sound.play("achievement")
        storage.save_progress(self.progress)
        log.info("Достижение: %s", aid)

    # ================================================================ конец партии
    def end_game(self, victory: bool = False) -> None:
        """Конец партии: статистика (п. 38), рекорды (п. 37), достижения (п. 39), монеты (п. 56)."""
        if self.state not in (GameState.PLAYING, GameState.PAUSED):
            return
        # Недонабранный чит-код: отложенные ошибки идут только в статистику
        self.victory = victory
        stats = self.collect_stats()
        if not self.tester:
            self.save_results(stats)
        self.last_stats = stats
        storage.delete_game_state()
        self.has_save = False
        self.sound.play("victory" if victory else "gameover")
        if not victory:
            self.floor.break_apart(self)
            self.menu.previous = self.menu.heading = self.menu.flight = None
            self.menu.departing.clear()
            self.menu.hover.clear()
            self.state = GameState.COLLAPSE
            self.toasts.clear()
        else:
            self.change_state(GameState.GAMEOVER)
        log.info("Партия окончена: счёт=%s, точность=%.1f%%, WPM=%.1f", stats["score"], stats["accuracy"], stats["wpm"])

    def collect_stats(self) -> Dict[str, Any]:
        total = self.total_keystrokes
        accuracy = 100.0 * self.correct_keystrokes / total if total else 100.0  # 33: total_chars пригодился
        minutes = max(self.real_time, 1.0) / 60.0
        wpm = (self.productive_chars / 5.0) / minutes  # стандартное слово = 5 символов
        worst = max(self.mistakes, key=self.mistakes.get) if self.mistakes else ""
        return {
            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "mode": self.mode.value,
            "difficulty": self.difficulty,
            "difficulty_key": self.diff_key,
            "level": self.level,
            "score": self.total_score,
            "scores": list(self.scores),
            "accuracy": round(accuracy, 1),
            "wpm": round(wpm, 1),
            "max_combo": self.max_combo,
            "worst_key": worst,
            "worst_count": self.mistakes.get(worst, 0),
            "kills": self.kills,
            "missed": self.missed,
            "wave": self.wave,
            "time": round(self.real_time, 1),
            "victory": self.victory,
            "tester": self.tester,
            "coins": 0,
            "best": 0,
            "new_record": False,
            "achievements": [],
            "upgrades": any(self.progress["upgrades"].values()),
        }

    def save_results(self, stats: Dict[str, Any]) -> None:
        """Сохраняет рекорд (где он имеет смысл), историю, монеты и прогресс."""
        has_records = self.mode in RECORD_MODES
        if has_records:
            best_before = storage.best_score(self.records, stats["mode"], stats["difficulty"])
            stats["new_record"] = stats["score"] > best_before
            stats["best"] = max(best_before, stats["score"])
            record_keys = ("score", "mode", "difficulty", "level", "wpm", "accuracy", "max_combo", "date",
                           "upgrades")
            self.records = storage.add_record(self.records, {key: stats[key] for key in record_keys})
            if stats["score"] > storage.load_high_score():
                storage.save_high_score(stats["score"])

        progress = self.progress
        totals = progress["stats"]
        totals["games"] += 1
        totals["kills"] += self.kills
        totals["chars"] += self.productive_chars
        totals["play_time"] += self.play_time
        totals["best_wpm"] = max(totals["best_wpm"], stats["wpm"])
        if has_records:
            totals["best_score"] = max(totals["best_score"], stats["score"])
        # В «Бесконечном» режиме монеты не начисляются (без фарма).
        stats["coins"] = 0 if self.mode == GameMode.ENDLESS else stats["score"] // CONFIG["coins_per_points"]
        progress["coins"] += stats["coins"]

        if self.mode == GameMode.CAMPAIGN:
            best = progress["campaign_best"]
            best[str(self.level)] = max(best.get(str(self.level), 0), stats["score"])
            stats["best"] = best[str(self.level)]
            if self.victory:
                progress["campaign_unlocked"] = max(progress["campaign_unlocked"],
                                                   min(self.level + 1, len(CAMPAIGN_LEVELS)))
                if self.level == len(CAMPAIGN_LEVELS):
                    self.unlock("campaign_hero")
        if stats["wpm"] >= 40 and self.play_time >= 60:
            self.unlock("speedster")
        if self.total_keystrokes >= 100 and self.correct_keystrokes == self.total_keystrokes:
            self.unlock("perfectionist")

        progress["history"].append({key: stats[key] for key in storage.STATS_FIELDS})
        stats["achievements"] = list(self.new_achievements)
        storage.save_progress(progress)

    def stats_lines(self, s: Dict[str, Any]) -> List[Tuple[str, str, Color]]:
        """Строки итогов партии (экран «Конец игры» и экспорт в TXT)."""
        score_text = str(s["score"])
        lines: List[Tuple[str, str, Color]] = [(t("stat_score"), score_text, TEXT_COLOR)]
        if s["tester"]:
            lines.append((t("stat_best"), t("stat_tester"), TESTER_COLOR))
        elif s["mode"] == GameMode.ENDLESS.value:
            pass
        else:
            best_text = str(s["best"]) + (f"  {t('stat_new_record')}" if s["new_record"] else "")
            lines.append((t("stat_best"), best_text, BONUS_COLOR))
        accuracy_color = MATCH_COLOR if s["accuracy"] >= 95 else (BONUS_COLOR if s["accuracy"] >= 85 else ENEMY_COLOR)
        lines.append((t("stat_accuracy"), f"{s['accuracy']:.1f}%", accuracy_color))
        lines.append((t("stat_wpm"), f"{s['wpm']:.0f}", UI_COLOR))
        lines.append((t("stat_max_combo"), str(s["max_combo"]), TEXT_COLOR))
        if s["worst_key"]:
            lines.append((t("stat_worst"), f"'{key_label(s['worst_key'])}' ({s['worst_count']})", ENEMY_COLOR))
        else:
            lines.append((t("stat_worst"), t("stat_none"), MATCH_COLOR))
        lines.append((t("stat_kills"), t("stat_kills_value", kills=s["kills"], wave=s["wave"], missed=s["missed"]),
                      TEXT_COLOR))
        lines.append((t("stat_time"), format_time(s["time"]), TEXT_COLOR))
        lines.append((t("stat_coins"), f"+{s['coins']}", BONUS_COLOR))
        return lines

    def export_last_game(self) -> None:
        """Экспорт итогов в stats_export.csv и last_game.txt (п. 60)."""
        s = self.last_stats
        if not s:
            return
        path = storage.export_game_csv(s)
        lines = [f"Typing Action Shooter — {s['date']}",
                 f"{t('mode_' + s['mode'])} · {t('diff_' + s['difficulty_key'])}", ""]
        lines += [f"{label}: {value}" for label, value, _ in self.stats_lines(s)]
        storage.export_game_txt(lines)
        if path:
            self.toast(t("toast_exported", file=os.path.basename(path)))
        else:
            self.toast(t("toast_export_failed"))

    # ================================================================ сохранение партии (п. 49)
    def save_game(self) -> None:
        for player in (0, 1):
            self.release_target(player)
        data: Dict[str, Any] = {name: getattr(self, name) for name in SAVE_FIELDS}
        rng_state = self.rng.getstate()
        data.update({
            "version": 2,
            "floor_hits": self.floor.hits,
            "floor_loose": self.floor.loose,
            "floor_bodies": self.floor.snapshot(),
            "mode": self.mode.value,
            "chosen_difficulty": self.chosen_difficulty,
            "tester": self.tester,
            "lang": self.words.lang,
            "word_source": self.words.source,
            "rng_state": [rng_state[0], list(rng_state[1]), rng_state[2]],
            "enemies": [enemy.to_dict() for enemy in self.enemies],
        })
        if storage.save_game_state(data):
            self.has_save = True
            self.toast(t("toast_saved"))
            log.info("Партия сохранена")
        else:
            self.toast(t("toast_save_failed"))

    def load_game(self) -> None:
        data = storage.load_game_state()
        try:
            if data is None:
                raise ValueError("файл сохранения не найден")
            mode = GameMode(data["mode"])
            self.reset_session(mode, str(data["chosen_difficulty"]), bool(data["tester"]))
            for name in SAVE_FIELDS:
                if name in data:
                    setattr(self, name, data[name])
            self.real_time = data.get("real_time", self.play_time)
            self.scores = [int(v) for v in self.scores]
            self.combos = [int(v) for v in self.combos]
            rng_state = data["rng_state"]
            self.rng.setstate((rng_state[0], tuple(rng_state[1]), rng_state[2]))
            self.words = WordProvider(data.get("lang", texts.LANG), data.get("word_source", "builtin"), self.rng)
            self.restore_enemies(Enemy.from_dict(item) for item in data["enemies"])
            self.floor.hits = [(int(x),str(word)) for x,word in data.get("floor_hits", [])[-24:]]
            self.floor.loose = [(int(x),str(word)) for x,word in data.get("floor_loose", [])[-12:]]
            self.floor.restore(data.get("floor_bodies"))
            if mode == GameMode.CAMPAIGN:
                self.level_cfg = CAMPAIGN_LEVELS[int(self.level) - 1]
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            log.warning("Не удалось загрузить сохранение: %s", exc)
            self.toast(t("toast_load_failed"))
            storage.delete_game_state()
            self.has_save = False
            self.reset_session(GameMode.CLASSIC, "medium", False)
            return
        self.change_state(GameState.PAUSED)
        log.info("Сохранение загружено")

    # ================================================================ отрисовка
    def draw(self) -> None:
        surf = self.canvas
        state = self.state
        self.menu.begin_frame(state, self.floor.time)
        self.tooltip = None
        surf.fill(0)
        # Поле рисуется в физических размерах экрана, перспектива применяется к меню.
        if state == GameState.PLAYING:
            self.draw_playing(self.field)
        if state == GameState.COLLAPSE:
            progress = ease_out_cubic((self.floor.time-MENU_APPROACH)/(FALL_TIME-MENU_APPROACH))
            if progress:
                page = pygame.Surface(surf.get_size())
                self.draw_gameover(page)
                page.fill((round(255*smooth(progress*2)),)*3,special_flags=pygame.BLEND_RGB_MULT)
                surf.blit(page,(0,round((1-progress)*surf.get_height())),special_flags=pygame.BLEND_RGB_ADD)
        drawer = self.screen_drawers.get(state)
        if drawer:
            drawer(surf)

        if self.state != state:
            # Кнопки обрабатываются при отрисовке. Сохраняем весь исходный экран.
            if self.pan_active:
                if self.state == GameState.PLAYING:
                    self.pan_menu_snapshot = surf.copy()
                self.menu.previous = None
                self.menu.heading = None
                self.menu.departing.clear()
            elif self.state != GameState.COLLAPSE:
                self.menu.capture(surf)
            return
        else:
            self.draw_toasts(self.field if state == GameState.PLAYING else surf)
            if self.tooltip:
                hint_y = {GameState.CAMPAIGN: 382, GameState.PAUSED: 464,
                          GameState.SETTINGS: 482}.get(state, 580)
                for i, hint in enumerate(wrap_text(self.tooltip, FONTS.small, 705)):
                    draw_text(surf, hint, FONTS.small, GREY, (400, hint_y+21*i), center=True)
        overlay = self.menu.moving_text(surf)
        rect, view = self.viewport, self.view
        if state in (GameState.COLLAPSE, GameState.GAMEOVER) and self.floor.pieces:
            # Сначала собираем сцену в физических пикселях, затем поворачиваем целиком.
            self.field.fill(0)
            self.floor.draw_base(self.field, view, rect, (0,0), 1-.77*self.floor.stillness,self.camera)
            self.floor.draw_fall(self.field,self.camera)
            self.menu.composite(surf, overlay)
            self.field.blit(surf, rect.topleft, special_flags=pygame.BLEND_RGB_ADD)
            surf, overlay = self.field, None
            rect = self.screen.get_rect()
            view = self.view.on_screen(self.viewport, rect, smooth(self.floor.world_time/.48))
        elif not self.gpu:
            self.menu.composite(surf, overlay)
        if not self.gpu:
            if state != GameState.PLAYING or self.menu.previous is not None:
                surf = view.warp(surf)
        offset = self.shake_offset() if state == GameState.PLAYING else (0, 0)
        if self.bg_surface is not None:
            margin = getattr(self, "_bg_margin", 0)
            bx = -margin + max(-margin, min(margin, round(-math.sin(self.view.yaw) * margin * 3.0)))
            by = -margin + max(-margin, min(margin, round(math.sin(self.view.pitch) * margin * 3.0)))
            self.screen.blit(self.bg_surface, (bx, by))
        else:
            self.screen.fill(0)
        in_arena = state in (GameState.PLAYING, GameState.COLLAPSE)
        rain_cam = self.camera if in_arena else None
        self.rain.draw(self.screen, self.view, offset, sharp=state == GameState.PLAYING,
                       camera=rain_cam, layer="all" if in_arena else "back")
        front_rain = None
        if not in_arena:
            front_buf = getattr(self, "_front_rain", None)
            if front_buf is None or front_buf.get_size() != self.screen.get_size():
                front_buf = pygame.Surface(self.screen.get_size())
                self._front_rain = front_buf
            front_buf.fill(0)
            self.rain.draw(front_buf, self.view, offset, sharp=False, camera=None, layer="front")
            front_rain = front_buf
        panning = self.pan_active
        screen_h = self.screen.get_height()
        field_y = round((1.0 - self.camera_pan) * screen_h) if panning else 0
        menu_y = round(-self.camera_pan * screen_h) if panning else 0
        if state == GameState.PLAYING or (self.field_exiting and (self.menu.previous is not None or panning)):
            if panning:
                opacity = 1.0
                pan_offset = (offset[0], offset[1] + field_y * HEIGHT / max(1, screen_h))
            else:
                opacity = self.menu.blend if state == GameState.PLAYING else 1-self.menu.blend
                pan_offset = offset
            self.floor.draw_base(self.screen,self.view,self.viewport,pan_offset,opacity,self.camera)
            if opacity < 1:
                layer = self.field.copy()
                layer.fill((round(255*opacity),)*3,special_flags=pygame.BLEND_RGB_MULT)
            else:
                layer = self.field
            self.screen.blit(layer,(field_point(self.screen,*offset)[0], field_point(self.screen,*offset)[1] + field_y),
                             special_flags=pygame.BLEND_RGB_ADD)
            if state == GameState.PLAYING:
                if panning:
                    hud_layer = pygame.Surface(self.screen.get_size())
                    self.draw_hud(hud_layer, 1.0)
                    self.screen.blit(hud_layer, (0, field_y), special_flags=pygame.BLEND_RGB_ADD)
                else:
                    self.draw_hud(self.screen,opacity)
        if panning:
            self.menu.previous = None
            if state == GameState.PLAYING and self.pan_menu_snapshot is not None:
                self.screen.blit(self.pan_menu_snapshot, (rect.x, rect.y + menu_y), special_flags=pygame.BLEND_RGB_ADD)
                surf.fill(0)
                overlay = None
            elif state == GameState.MENU:
                self.screen.blit(surf, (rect.x, rect.y + menu_y), special_flags=pygame.BLEND_RGB_ADD)
                surf.fill(0)
                overlay = None
        if self.settings["show_fps"]:
            field_text(self.screen, f"{round(self.clock.get_fps())} FPS", FONTS.tiny, GREY,
                       (10,56 if state == GameState.PLAYING else 4))
        if self.gpu:
            try:
                self.gpu.present(self.screen, surf, rect, self.menu, view, overlay, front=front_rain)
            except Exception:
                log.exception("Сбой OpenGL, переключение на Pygame")
                self.use_gl = False
                self.gpu = None
                self.set_display(self.settings["fullscreen"])
                return
        else:
            if not panning:
                self.screen.set_clip(rect)
                self.screen.blit(surf,rect,special_flags=pygame.BLEND_RGB_ADD)
                self.screen.set_clip(None)
            if front_rain is not None:
                self.screen.blit(front_rain, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        pygame.display.flip()

    def button(self, surf: pygame.Surface, text: str, rect: Rect, selected: bool = False,
               tooltip: Optional[str] = None, enabled: bool = True) -> bool:
        if tooltip and self.state != GameState.COLLAPSE and pygame.Rect(rect).collidepoint(self.mouse_pos):
            self.tooltip = tooltip
        opacity = 1 if selected else .86 if enabled else .35
        return self.menu.button(self, surf, text, rect, enabled=enabled, opacity=opacity)

    def back_button(self, surf: pygame.Surface, y: int = 530) -> None:
        if self.button(surf, t("back"), (WIDTH // 2 - 120, y, 240, 44)):
            self.change_state(self.parent_state())

    def draw_title(self, surf: pygame.Surface, text: str, y: int = 50) -> None:
        self.menu.draw_heading(surf, self.state, text, y)

    def draw_toasts(self, surf: pygame.Surface) -> None:
        y = HUD_HEIGHT + 8 if self.state in (GameState.PLAYING, GameState.PAUSED) else 4
        for text, timer in (self.toasts if self.state == GameState.PLAYING else self.toasts[-1:]):
            field_text(surf, text, FONTS.small_bold, WHITE, (WIDTH//2, y+14), center=True,
                      alpha=int(255 * min(1, timer/.4)))
            y += 30

    # ---------------------------------------------------------------- игровой экран
    def draw_playing(self, surf: pygame.Surface) -> None:
        surf.fill(0)
        self.floor.draw(surf, self)
        for e in sorted(self.enemies, key=lambda e: e.targeted_by is not None):
            self.camera.word(surf, e, self.mode == GameMode.BLIND)
        for particle in self.particles:
            particle.draw(surf,self.camera)
        for label in self.floating:
            label.draw(surf,self.camera)
        if self.error_flash or self.flash:
            draw_overlay(surf, WHITE, round(24*max(self.error_flash,self.flash)))

    def draw_hud(self, surf, opacity=1.):
        def hud(text,font,color,pos,center=False,right=False,alpha=255):
            field_text(surf,text,font,color,pos,center,right,round(alpha*opacity))

        if self.is_coop:
            score = "   ".join(f"P{i+1}   {n}   ×{self.combo_mult(i)}" for i,n in enumerate(self.scores))
        else:
            score = t("hud_score", score=self.total_score)
        hud(score, self.menu.link, WHITE, (10,5))
        if not self.is_coop:
            hud(t("hud_combo",combo=self.combos[0],mult=self.combo_mult(0)), FONTS.small, GREY,(10,32))
        progress = (t("hud_level", n=self.level,kills=self.kills,need=self.level_cfg["kills"])
                    if self.level_cfg else t("hud_wave",n=self.wave))
        hud(t("mode_"+self.mode.value), self.menu.link, WHITE, (400,19),center=True)
        hud(progress, FONTS.small,GREY,(400,41),center=True)
        if self.tester:
            status = t("hud_immortal")
        elif self.mode == GameMode.ACCURACY:
            status = t("hud_time",sec=math.ceil(CONFIG["accuracy_mode"]["duration"]-self.play_time))
        elif self.has_hp:
            status = f"{max(0,self.health)} / {self.max_health} HP"
        else:
            status = t("hud_no_hp")
        hud(status,self.menu.link,WHITE,(790,5),right=True)
        effects = []
        if self.slow_timer:
            effects.append(f"×{CONFIG['slow']['factor']}   {self.slow_timer:.1f}")
        if self.spawn_pause_timer:
            effects.append(f"II   {self.spawn_pause_timer:.1f}")
        if self.combo_guard_charges:
            effects.append(f"{t('upg_combo_guard')} ×{self.combo_guard_charges}")
        if not effects and self.mistakes:
            key = max(self.mistakes,key=self.mistakes.get)
            effects.append(t("hud_worst",key=key_label(key),n=self.mistakes[key]))
        hud("    ".join(effects),FONTS.small,GREY,(790,32),right=True)
        if self.banner:
            text,timer,_ = self.banner
            hud(text,self.menu.link,WHITE,(400,63),center=True,alpha=round(255*min(1,timer*3)))
        elif any(self.targets):
            for i,e in enumerate(self.targets):
                if e:
                    value = e.typed_text if self.mode == GameMode.BLIND else e.word
                    hud(value,FONTS.ui,WHITE,(200+i*400 if self.is_coop else 400,63),center=True)
        else:
            hud(t("hint_playing"), FONTS.tiny,GREY,(400,63),center=True)

    # ---------------------------------------------------------------- пауза (п. 42)
    def draw_pause(self, surf: pygame.Surface) -> None:
        cx = WIDTH // 2
        self.menu.text(surf, t("pause_title"), FONTS.title, WHITE, (cx, 185), center=True)
        if self.button(surf, t("pause_resume"), (cx - 140, 230, 280, 46)):
            self.change_state(GameState.PLAYING)
        if self.button(surf, t("pause_save_exit"), (cx - 140, 286, 280, 46), tooltip=t("tip_save_exit")):
            self.save_game()
            self.change_state(GameState.MENU)
        if self.button(surf, t("pause_finish"), (cx - 140, 342, 280, 46), tooltip=t("tip_finish")):
            self.end_game()
        self.menu.text(surf, t("pause_hint"), FONTS.small, (170, 170, 170), (cx, 420), center=True)

    # ---------------------------------------------------------------- кампания (п. 53)
    def level_description(self, n: int) -> str:
        cfg = CAMPAIGN_LEVELS[n - 1]
        types = ", ".join(t(f"enemy_{kind}") for kind in cfg["weights"])
        text = t("level_desc", kills=cfg["kills"], diff=t(f"diff_{cfg['difficulty']}"), types=types)
        if cfg["boss"]:
            text += "\n" + t("level_boss")
        return text

    def draw_campaign(self, surf: pygame.Surface) -> None:
        cx = WIDTH // 2
        self.menu.text(surf, t("campaign_title"), FONTS.title, WHITE, (cx, 50), center=True)
        self.menu.text(surf, t("campaign_hint"), FONTS.small, (170, 170, 170), (cx, 92), center=True)
        unlocked = int(self.progress["campaign_unlocked"])
        best = self.progress["campaign_best"]
        for i, cfg in enumerate(CAMPAIGN_LEVELS):
            n = i + 1
            rect = (68 + (i % 5) * 136, 130 + (i // 5) * 120, 120, 96)
            locked = n > unlocked and not self.is_tester_mode  # в тестерском режиме открыто всё
            done = n < unlocked or (n == len(CAMPAIGN_LEVELS) and "campaign_hero" in self.progress["achievements"])
            tip = self.level_description(n)
            if str(n) in best:
                tip += "\n" + t("level_best", score=best[str(n)])
            if locked:
                tip += "\n" + t("level_locked")
            if self.button(surf, t("level_short", n=n), rect,
                           selected=done, enabled=not locked, tooltip=tip):
                self.start_game(GameMode.CAMPAIGN, cfg["difficulty"], self.is_tester_mode, n)
            center = pygame.Rect(rect).center
            self.menu.text(surf, t(f"diff_{cfg['difficulty']}"), FONTS.tiny, (170, 170, 170) if locked else WHITE,
                      (center[0], rect[1]+rect[3]-16), center=True)
        self.back_button(surf)

    # ---------------------------------------------------------------- конец игры (п. 38)
    def draw_gameover(self, surf: pygame.Surface) -> None:
        s = self.last_stats
        cx = WIDTH // 2
        victory = bool(s.get("victory"))
        if victory and s.get("mode") == GameMode.CAMPAIGN.value:
            title = t("gameover_level_done", n=s.get("level", 0))
        else:
            title = t("gameover_victory") if victory else t("gameover_title")
        self.menu.text(surf, title, FONTS.title, WHITE, (cx, 72), center=True)
        subtitle = f"{t('mode_' + s.get('mode', 'classic'))} · {t('diff_' + s.get('difficulty_key', 'medium'))}"
        self.menu.text(surf, subtitle, FONTS.small, (170, 170, 170), (cx, 108), center=True)

        y = 132
        if s:
            for label, value, color in self.stats_lines(s):
                self.menu.text(surf, label, FONTS.ui, WHITE, (cx - 230, y))
                self.menu.text(surf, value, FONTS.ui, WHITE, (cx + 230, y), right=True)
                y += 29

        # Новые достижения за партию
        new = s.get("achievements", [])
        if new:
            label_rect = self.menu.text(surf, t("stat_achievements"), FONTS.small_bold, WHITE, (cx - 230, y + 8))
            x = label_rect.right + 10
            self.menu.text(surf, str(len(new)), FONTS.small_bold, WHITE, (x, y + 8))

        if self.mistakes:
            top_m = sorted(self.mistakes.items(), key=lambda item: item[1], reverse=True)[:5]
            bx = cx - 190
            self.menu.text(surf, t("mistake_keys"), FONTS.small_bold, WHITE, (bx, 456))
            bx += 126
            for key, count in top_m:
                self.menu.text(surf, f"{key_label(key)}:{count}", FONTS.tiny, WHITE, (bx + 22, 463), center=True)
                bx += 50

        campaign_next = victory and s.get("mode") == GameMode.CAMPAIGN.value and s.get("level", 0) < len(
            CAMPAIGN_LEVELS)
        if self.button(surf, t("gameover_next") if campaign_next else t("gameover_again"), (cx - 255, 506, 165, 46)):
            self.restart()
        export_rect = (cx - 82, 506, 165, 46)
        if self.state == GameState.GAMEOVER and pygame.Rect(export_rect).collidepoint(self.mouse_pos):
            self.menu.text(surf, t("tip_export"), FONTS.small, GREY, (cx, 577), center=True)
        if self.button(surf, t("gameover_export"), export_rect):
            self.export_last_game()
        if self.button(surf, t("gameover_menu"), (cx + 91, 506, 165, 46)):
            self.change_state(GameState.MENU)

    # ---------------------------------------------------------------- рекорды (п. 37, 59)
    def arrow_selector(self, surf: pygame.Surface, x: int, y: int, label: str, value: str) -> int:
        """«Метка: < значение >». Возвращает -1, 0 или +1."""
        self.menu.text(surf, label, FONTS.small, (170, 170, 170), (x, y + 8))
        step = 0
        if self.button(surf, "<", (x + 105, y, 32, 32)):
            step = -1
        self.menu.text(surf, value, FONTS.small_bold, WHITE, (x + 105 + 32 + 82, y + 16), center=True)
        if self.button(surf, ">", (x + 105 + 32 + 164, y, 32, 32)):
            step = 1
        return step

    def draw_leaderboard(self, surf: pygame.Surface) -> None:
        cx = WIDTH // 2
        self.draw_title(surf, t("lb_title"))
        mode_options: List[Optional[str]] = [None] + [m.value for m in RECORD_MODES]
        diff_options: List[Optional[str]] = [None] + DIFFICULTIES
        mode_value = mode_options[self.lb_mode_index % len(mode_options)]
        diff_value = diff_options[self.lb_diff_index % len(diff_options)]
        self.lb_mode_index += self.arrow_selector(surf, 50, 92, t("lb_mode"),
                                                  t("lb_all") if mode_value is None else t(f"mode_{mode_value}"))
        self.lb_diff_index += self.arrow_selector(surf, 418, 92, t("lb_diff"),
                                                  t("lb_all") if diff_value is None else t(f"diff_{diff_value}"))

        cols = [(38, "#"), (90, t("lb_col_score")), (205, t("lb_col_mode")),
                (395, t("lb_col_diff")), (532, t("lb_col_wpm")), (602, t("lb_col_acc")), (675, t("lb_col_date"))]
        header_y = 145
        for x, title in cols:
            self.menu.text(surf, title, FONTS.small_bold, WHITE, (x, header_y))
        _, visibility = self.menu.entrance((cx, header_y+24))
        line(surf, (round(60*visibility),)*3, (40, header_y + 24), (WIDTH - 40, header_y + 24), 1)

        rows = storage.top_records(self.records, mode_value, diff_value, 10)
        if not rows:
            self.menu.text(surf, t("lb_empty"), FONTS.ui, (170, 170, 170), (cx, 300), center=True)
        for i, record in enumerate(rows):
            y = header_y + 34 + i * 30
            mode_name = t(f"mode_{record.get('mode', 'classic')}")
            if record.get("mode") == GameMode.CAMPAIGN.value and record.get("level"):
                mode_name += f" {record['level']}"
            diff = record.get("difficulty", "-")
            values = [str(i + 1), str(record.get("score", 0)), mode_name,
                      t(f"diff_{diff}") if diff in DIFFICULTIES else "—", f"{float(record.get('wpm', 0)):.0f}",
                      f"{float(record.get('accuracy', 0)):.0f}%", str(record.get("date", "-"))[:10]]
            for (x, _), value in zip(cols, values):
                self.menu.text(surf, value, FONTS.small, WHITE, (x, y))
        if self.button(surf, t("statistics"), (160, 520, 240, 44)):
            self.change_state(GameState.STATISTICS)
        if self.button(surf, t("back"), (400, 520, 240, 44)):
            self.change_state(GameState.MENU)

    # ---------------------------------------------------------------- достижения (п. 39)
    def draw_achievements(self, surf: pygame.Surface) -> None:
        cx = WIDTH // 2
        self.draw_title(surf, t("ach_title"))
        unlocked = self.progress["achievements"]
        count = sum(1 for aid, _ in ACHIEVEMENTS if aid in unlocked)
        self.menu.text(surf, t("ach_progress", n=count, total=len(ACHIEVEMENTS)), FONTS.small, (170, 170, 170), (cx, 88),
                  center=True)
        for i, (aid, _) in enumerate(ACHIEVEMENTS):
            x, y = 30 + (i % 2) * 375, 108 + (i // 2) * 58
            got = aid in unlocked
            self.menu.text(surf, t(f"ach_{aid}"), FONTS.small_bold, WHITE if got else (170, 170, 170), (x + 48, y + 6))
            for j, line in enumerate(wrap_text(t(f"ach_{aid}_desc"), FONTS.tiny, 300)[:2]):
                self.menu.text(surf, line, FONTS.tiny, (170, 170, 170), (x + 48, y + 25 + j * 13))
            if got:
                self.menu.text(surf, str(unlocked[aid]), FONTS.tiny, WHITE, (x + 357, y + 6), right=True)
        self.back_button(surf, 520)

    # ---------------------------------------------------------------- прокачка (п. 56)
    def buy_upgrade(self, uid: str) -> None:
        level = int(self.progress["upgrades"].get(uid, 0))
        cost = self.upgrade_cost(uid)
        if level >= UPGRADES[uid]["max_level"] or self.progress["coins"] < cost:
            return
        self.progress["coins"] -= cost
        self.progress["upgrades"][uid] = level + 1
        storage.save_progress(self.progress)
        self.toast(t("toast_bought", name=t(f"upg_{uid}")))
        self.sound.play("bonus")

    def draw_upgrades(self, surf: pygame.Surface) -> None:
        cx = WIDTH // 2
        self.draw_title(surf, t("upg_title"))
        self.menu.text(surf, t("upg_coins", coins=self.progress["coins"]), FONTS.ui, WHITE, (cx, 92), center=True)
        self.menu.text(surf, t("upg_note"), FONTS.tiny, (170, 170, 170), (cx, 116), center=True)
        for i, (uid, cfg) in enumerate(UPGRADES.items()):
            y = 138 + i * 74
            self.menu.text(surf, t(f"upg_{uid}"), FONTS.small_bold, WHITE, (120, y + 10))
            self.menu.text(surf, t(f"upg_{uid}_desc"), FONTS.tiny, (170, 170, 170), (120, y + 36))
            level = int(self.progress["upgrades"].get(uid, 0))
            self.menu.text(surf, f"{level}/{cfg['max_level']}", FONTS.small, WHITE, (510, y+32), center=True)
            maxed = level >= cfg["max_level"]
            cost = self.upgrade_cost(uid)
            if self.button(surf, t("upg_max") if maxed else str(cost), (WIDTH - 200, y + 12, 120, 40), enabled=not maxed and self.progress["coins"] >= cost,
                           tooltip=None if maxed else t("tip_buy", cost=cost)):
                self.buy_upgrade(uid)
        self.back_button(surf, 520)

    # ---------------------------------------------------------------- настройки (п. 40, 51, 52)
    def change_setting(self, key: str, value: Any) -> None:
        self.settings[key] = value
        if key in ("music_volume", "sfx_volume"):
            self.sound.set_volumes(self.settings["music_volume"], self.settings["sfx_volume"])
        elif key == "fullscreen":
            self.set_display(value)
        elif key == "language":
            texts.set_lang(value)
        elif key in ("theme", "custom_bg", "bg_dim"):
            self.rebuild_background()
        storage.save_settings(self.settings)

    def draw_settings(self, surf: pygame.Surface) -> None:
        self.draw_title(surf, t("set_title"))
        s = self.settings
        rows = (("music_volume", "set_music"), ("sfx_volume", "set_sfx"),
                ("language", "set_language"), ("particles", "set_particles"),
                ("shake", "set_shake"), ("fps_limit", "fps_limit"),
                ("fullscreen", "fullscreen"), ("show_fps", "show_fps"),
                ("word_source", "set_words"), ("tester", "menu_tester"))
        for i, (key, label) in enumerate(rows):
            y = 80 + i * 40
            self.menu.text(surf, t(label), self.menu.link, WHITE, (85,y+6))
            if key == "fps_limit" or key.endswith("_volume"):
                value = s[key]
                limits = FPS_LIMITS if key == "fps_limit" else range(11)
                index = limits.index(value)
                for step, symbol in ((-1, "−"), (1, "+")):
                    if self.button(surf, symbol, (510+step*90,y,48,36), enabled=0 <= index+step < len(limits)):
                        self.change_setting(key, limits[index+step])
                value = s[key]
                caption = (str(value) if value else t("fps_unlimited")) if key == "fps_limit" else f"{value*10}%"
                self.menu.text(surf, caption, self.menu.link, WHITE, (534,y+18), center=True)
            elif key in ("language", "word_source"):
                choices = (("ru", "Русский"), ("en", "English"), ("kk", "Қазақша")) if key == "language" else [
                    (code, t("src_"+code)) for code in ("builtin", "file", "syllables")]
                width = 390 // len(choices)
                for j, (code, title) in enumerate(choices):
                    rect = (339+j*width, y, width, 36)
                    if key == "word_source" and pygame.Rect(rect).collidepoint(self.mouse_pos):
                        self.tooltip = t("tip_src_"+code) + "\n" + t("src_hint", file=os.path.basename(words_file(texts.LANG)))
                    if self.menu.button(self, surf, title, rect, self.menu.link,
                                        opacity=1 if s[key] == code else .52):
                        self.change_setting(key, code)
            else:
                value = self.is_tester_mode if key == "tester" else s[key]
                if self.button(surf, t("on") if value else t("off"), (449,y,170,36)):
                    if key == "tester":
                        self.is_tester_mode = not value
                    else:
                        self.change_setting(key, not value)
        if not self.tooltip:
            self.menu.text(surf, t("set_note"), self.menu.small, (170, 170, 170), (400, 499), center=True)
        if self.button(surf, t("controls"), (100, 520, 200, 44)):
            self.change_state(GameState.CONTROLS)
        if self.button(surf, t("themes_btn"), (300, 520, 200, 44)):
            self.change_state(GameState.THEMES)
        if self.button(surf, t("back"), (500, 520, 200, 44)):
            self.change_state(GameState.MENU)

    def draw_themes(self, surf: pygame.Surface) -> None:
        cx = WIDTH // 2
        self.draw_title(surf, t("themes_title"))
        current_theme = self.settings.get("theme", "classic")
        # Сетка тем 3x2
        card_w, card_h = 200, 56
        gap_x, gap_y = 24, 18
        start_x = cx - (3 * card_w + 2 * gap_x) // 2
        start_y = 115
        for i, code in enumerate(THEME_ORDER):
            col, row = i % 3, i // 3
            x = start_x + col * (card_w + gap_x)
            y = start_y + row * (card_h + gap_y)
            theme = THEMES[code]
            selected = current_theme == code and not self.settings.get("custom_bg")
            k = pixel_scale(surf)
            swatch = pygame.Rect(pixels(k, x + 16, y + card_h - 14, card_w - 32, 6))
            pygame.draw.rect(surf, theme["accent"], swatch, border_radius=max(1, round(3 * k)))
            if self.button(surf, t("theme_" + code), (x, y, card_w, card_h - 10), selected=selected):
                self.change_setting("custom_bg", "")
                self.change_setting("theme", code)
        # Кастомный фон
        y = 290
        self.menu.text(surf, t("custom_bg"), self.menu.link, WHITE, (100, y + 6))
        custom = self.settings.get("custom_bg", "")
        fname = os.path.basename(custom) if custom else t("custom_bg_none")
        if len(fname) > 26:
            fname = fname[:23] + "..."
        self.menu.text(surf, fname, FONTS.small, (170, 170, 170), (cx + 150, y + 10), center=True)
        if self.button(surf, t("custom_bg_pick"), (cx - 210, y + 48, 200, 42), tooltip=t("tip_custom_bg")):
            self.pick_custom_bg()
        if self.button(surf, t("custom_bg_clear"), (cx + 10, y + 48, 200, 42), enabled=bool(custom)):
            self.change_setting("custom_bg", "")
            self.toast(t("toast_bg_cleared"))
        # Затемнение кастомного фона
        dim_y = 408
        dim = int(self.settings.get("bg_dim", 5))
        self.menu.text(surf, t("bg_dim"), self.menu.link, WHITE, (100, dim_y + 6))
        for step, symbol in ((-1, "−"), (1, "+")):
            if self.button(surf, symbol, (510 + step * 90, dim_y, 48, 36), enabled=0 <= dim + step <= 10):
                self.change_setting("bg_dim", dim + step)
        self.menu.text(surf, f"{dim * 10}%", self.menu.link, WHITE, (534, dim_y + 18), center=True)
        self.back_button(surf, 520)

    def draw_controls(self, surf):
        self.draw_title(surf, t("controls"))
        for i, (title, key) in enumerate((("main","menu"), ("playing","game"), ("coop","coop"))):
            y = 110 + i*125
            self.menu.text(surf, t(title), self.menu.label, WHITE, (400,y), center=True)
            content = t("hotkeys_"+key).split(": ",1)[-1]
            for j, line in enumerate(wrap_text(content, self.menu.link, 660)):
                self.menu.text(surf, line, self.menu.link, (170, 170, 170), (400,y+36+j*25), center=True)
        self.menu.text(surf, "F11 — "+t("fullscreen")+" · "+t("wheel"), self.menu.small, WHITE, (400,478), center=True)
        self.back_button(surf)

    def draw_statistics(self, surf):
        cx = WIDTH // 2
        self.draw_title(surf, t("statistics"))
        totals = self.progress["stats"]
        unlocked = sum(1 for aid, _ in ACHIEVEMENTS if aid in self.progress["achievements"])
        items = [
            (t("stats_games"), str(totals["games"])),
            (t("stats_kills"), str(totals["kills"])),
            (t("stats_chars"), str(totals["chars"])),
            (t("stats_best_score"), str(totals["best_score"])),
            (t("stats_best_wpm"), f"{float(totals['best_wpm']):.0f}"),
            (t("stats_time"), format_time(float(totals["play_time"]))),
            (t("stats_achievements"), f"{unlocked}/{len(ACHIEVEMENTS)}"),
            (t("stats_campaign"), f"{int(self.progress['campaign_unlocked'])}/{len(CAMPAIGN_LEVELS)}"),
            (t("stats_coins"), str(self.progress["coins"])),
        ]
        for i, (label, value) in enumerate(items):
            y = 118 + i * 39
            self.menu.text(surf, label, FONTS.small, (170, 170, 170), (cx - 240, y))
            self.menu.text(surf, value, FONTS.small_bold, WHITE, (cx + 240, y), right=True)

        if self.button(surf, t("stats_export"), (cx - 250, 500, 240, 44), tooltip=t("tip_stats_export")):
            path = storage.export_history_csv(self.progress["history"])
            self.toast(t("toast_exported", file=os.path.basename(path)) if path else t("toast_export_failed"))
        if self.button(surf, t("back"), (cx + 10, 500, 240, 44)):
            self.change_state(GameState.LEADERBOARD)


def main() -> None:
    game = Game()
    try:
        game.run()
    except Exception:
        log.exception("Критическая ошибка")  # 29: падение попадёт в game.log
        raise


if __name__ == "__main__":
    main()
