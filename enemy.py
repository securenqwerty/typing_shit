"""Враги-слова: обычный, «Танк» (п. 2), «Спринтер» (п. 3), «Щит» (п. 4), «Регенератор» (п. 5),
«Босс» (п. 12) и бонусы (п. 6–9). Покачивание (п. 17), пульсация буквы (п. 18), цвета типов (п. 23)."""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

import pygame

from config import CONFIG, WIDTH
from ui import FONTS

# Поля, которые попадают в файл сохранения (п. 49)
_SAVED_FIELDS = ("word", "x", "y", "speed", "kind", "bonus_type", "owner", "color_seed", "bob_phase", "age",
                 "lives", "shielded", "main_word", "boss_words", "regen_time", "idle_timer", "bank")


class Enemy:
    """Падающее слово. kind: normal / tank / sprinter / shield / regen / boss / bonus."""

    def __init__(self, word: str, speed: float, is_bonus: bool = False, kind: Optional[str] = None,
                 bonus_type: Optional[str] = None, owner: Optional[int] = None,
                 rng: Optional[random.Random] = None) -> None:
        rnd: Any = rng if rng is not None else random
        self.kind: str = kind or ("bonus" if is_bonus else "normal")
        self.bonus_type = bonus_type
        self.owner = owner                     # чей это враг в кооперативе (None — любой игрок)
        self.word = word                       # слово, которое нужно ввести сейчас
        self.typed_text = ""
        self.char_points: List[int] = []       # очки за каждую введённую букву — для отката (п. 36)
        self.speed = speed
        self.x = float(rnd.randint(100, WIDTH - 200))
        self.y = -60.0 if self.kind == "boss" else -40.0
        # Уникальный сдвиг фазы цвета для «дискотеки»
        self.color_seed = rnd.uniform(0.0, 100.0)
        self.bob_phase = rnd.uniform(0.0, math.tau)   # фаза покачивания (п. 17)
        self.age = 0.0
        self.pulse = 0.0                        # 1.0 сразу после верной буквы, затем гаснет (п. 18)
        self.lives = 1                          # «Танк» и «Босс» живут дольше
        self.shielded = False                   # «Щит»: пока True, word — это слово-ключ
        self.main_word = ""
        self.boss_words: List[str] = []
        self.regen_time = 0.0                   # «Регенератор»: через сколько секунд сменится слово
        self.idle_timer = 0.0
        self.targeted_by: Optional[int] = None  # номер игрока, который сейчас печатает этого врага
        self.bank = "medium"                    # из какого словаря взято слово
        self.fit_on_screen()

    @property
    def is_bonus(self) -> bool:
        return self.kind == "bonus"

    @property
    def input_text(self) -> str:
        """Текст, который нужно ввести игроку (для бонусов — только спецсимволы)."""
        if self.is_bonus:
            specials = "".join(ch for ch in self.word if not ch.isalnum())
            if specials:
                return specials
        return self.word

    @property
    def font(self) -> pygame.font.Font:
        return FONTS.boss if self.kind == "boss" else FONTS.main

    def text_size(self) -> Tuple[int, int]:
        return self.font.size(self.word)

    def fit_on_screen(self) -> None:
        """Сдвигает слово так, чтобы оно не вылезало за правый край (босс — по центру)."""
        w, _ = self.text_size()
        if self.kind == "boss":
            self.x = (WIDTH - w) / 2
        elif self.x + w > WIDTH - 15:
            self.x = max(15.0, WIDTH - 15 - w)

    def center(self) -> Tuple[float, float]:
        w, h = self.text_size()
        return self.x + w / 2, self.y + h / 2

    def update(self, dt: float, speed_factor: float = 1.0) -> None:
        self.age += dt
        self.y += self.speed * speed_factor * dt * 60
        self.pulse = max(0.0, self.pulse - dt * 6)
        if self.kind == "regen" and self.targeted_by is None:
            self.idle_timer += dt

    # ---------------------------------------------------------------- ввод
    def next_char(self) -> str:
        index = len(self.typed_text)
        target = self.input_text
        return target[index] if index < len(target) else ""

    def add_char(self, char: str, points: int) -> None:
        self.typed_text += char
        self.char_points.append(points)
        self.pulse = 1.0
        self.idle_timer = 0.0

    def pop_char(self) -> int:
        """BACKSPACE: убирает последнюю букву и возвращает очки, начисленные за неё."""
        self.typed_text = self.typed_text[:-1]
        return self.char_points.pop() if self.char_points else 0

    def reset_typed(self) -> List[int]:
        """Сбрасывает набранное и возвращает очки за эти буквы (их нужно откатить)."""
        points = self.char_points
        self.typed_text = ""
        self.char_points = []
        return points

    def restart_word(self) -> None:
        """Слово начинается заново, а очки за уже введённые буквы остаются у игрока."""
        self.typed_text = ""
        self.char_points = []
        self.idle_timer = 0.0

    def set_word(self, word: str) -> None:
        self.word = word
        self.restart_word()
        self.fit_on_screen()

    # ---------------------------------------------------------------- особые типы
    def needs_new_word(self) -> bool:
        """«Регенератор»: слово пора сменить, если его долго не трогали."""
        return self.kind == "regen" and self.targeted_by is None and self.idle_timer >= self.regen_time

    def set_shield(self, key: str) -> None:
        self.shielded = True
        self.main_word = self.word
        self.set_word(key)

    def break_shield(self) -> None:
        self.shielded = False
        self.set_word(self.main_word)

    def set_boss_words(self, words: List[str]) -> None:
        self.boss_words = list(words)
        self.lives = len(words)
        self.set_word(words[0])

    def next_boss_word(self) -> None:
        """Вызывается после потери жизни: босс показывает следующую фразу."""
        index = len(self.boss_words) - self.lives
        self.set_word(self.boss_words[max(0, min(index, len(self.boss_words) - 1))])

    # ---------------------------------------------------------------- отрисовка
    def blind_alpha(self) -> int:
        """Прозрачность в режиме «Слепой» (п. 57): слово видно ~1 секунду, потом исчезает."""
        cfg = CONFIG["blind"]
        if self.age < cfg["visible_time"]:
            alpha = 255
        else:
            fade = (self.age - cfg["visible_time"]) / cfg["fade_time"]
            alpha = int(255 * max(0.0, 1.0 - fade))
        if self.kind == "boss":
            alpha = max(alpha, cfg["boss_alpha"])
        return alpha

    # ---------------------------------------------------------------- сохранение (п. 49)
    def to_dict(self) -> Dict[str, Any]:
        return {name: getattr(self, name) for name in _SAVED_FIELDS}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Enemy":
        enemy = cls(str(data["word"]), float(data["speed"]), kind=data.get("kind", "normal"))
        for name in _SAVED_FIELDS:
            if name in data:
                setattr(enemy, name, data[name])
        return enemy
