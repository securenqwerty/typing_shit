"""Шрифты, эффекты, индикаторы и подсказки."""
from __future__ import annotations

from functools import lru_cache
from weakref import WeakKeyDictionary
import logging
import os
from typing import Dict, List, Optional, Tuple

import pygame

from config import RESOURCE_DIR, WIDTH, HEIGHT, Color

log = logging.getLogger("typing_shooter")
Rect = Tuple[int, int, int, int]

# Моноширинные шрифты с кириллицей: на части Linux «consolas» подменяется на VeraMono без кириллицы
FONT_CANDIDATES = ["consolas", "dejavusansmono", "liberationmono", "notosansmono", "couriernew"]
_MISSING_CHAR = "\U0010FFFD"  # заведомо отсутствующий символ — шрифт нарисует вместо него «квадратик»


class Fonts:
    """Шрифты создаются после pygame.init(), поэтому загружаются отдельным методом."""

    main: pygame.font.Font
    ui: pygame.font.Font
    title: pygame.font.Font
    button: pygame.font.Font
    small: pygame.font.Font
    small_bold: pygame.font.Font
    tiny: pygame.font.Font
    boss: pygame.font.Font

    def pick_font(self, candidates=FONT_CANDIDATES) -> Optional[str]:
        to_bytes = getattr(pygame.image, "tobytes", None) or pygame.image.tostring
        for name in candidates:
            path = pygame.font.match_font(name)
            if not path:
                continue
            try:
                font = pygame.font.Font(path, 24)
                probe = font.render("П", True, (255, 255, 255))
                missing = font.render(_MISSING_CHAR, True, (255, 255, 255))
            except (pygame.error, OSError):
                continue
            if to_bytes(probe, "RGBA") != to_bytes(missing, "RGBA"):
                return path
        return None

    @lru_cache(maxsize=128)
    def font(self, size: int) -> pygame.font.Font:
        font = pygame.font.Font(self._font_path, size)
        self.sizes[font] = size
        return font

    def load(self) -> None:
        self.font.cache_clear()
        self.sizes = WeakKeyDictionary()
        lettering.cache_clear()
        self._font_path = os.path.join(RESOURCE_DIR, "fonts", "Angmar-Regular-Exfontf592.ttf")
        try:
            self.font(24)
        except (OSError, pygame.error):
            log.warning("Angmar недоступен, используется системный шрифт")
            self._font_path = self.pick_font()
        self.main = self.font(38)
        self.ui = self.font(24)
        self.title = self.font(54)
        self.button = self.font(26)
        self.small = self.font(20)
        self.small_bold = self.font(21)
        self.tiny = self.font(16)
        self.boss = self.font(44)
FONTS = Fonts()


def pixel_scale(surface):
    return surface.get_width() / WIDTH


def pixels(scale, *values):
    return tuple(round(scale * v) for v in values)


def line(surface, color, start, end, width=1):
    k = pixel_scale(surface)
    pygame.draw.line(surface, color, pixels(k, *start), pixels(k, *end), max(1, round(k * width)))


def rectangle(surface, color, rect, width=0, border_radius=0):
    k = pixel_scale(surface)
    pygame.draw.rect(surface, color, pixels(k, *rect), round(width*k), border_radius=round(border_radius*k))


@lru_cache(maxsize=192)
def lettering(text, point_size, color):
    """Сглаживание глифов в двойном разрешении, без растягивания готового кадра."""
    image = FONTS.font(point_size).render(text, True, color)
    return pygame.transform.smoothscale(image, (max(1, round(image.get_width()/2)), max(1, round(image.get_height()/2))))


def raster_text(text, font, color, scale):
    return lettering(text, max(2, round(2 * FONTS.sizes[font] * scale)), tuple(color))


def field_scale(surface):
    """Расположение на всём экране, одинаковый масштаб шрифта по обеим осям."""
    return min(surface.get_width()/WIDTH, surface.get_height()/HEIGHT)


def field_point(surface, x, y):
    return round(x*surface.get_width()/WIDTH), round(y*surface.get_height()/HEIGHT)


def field_text(surface, text, font, color, pos, center=False, right=False, alpha=255, zoom=1.):
    if not text:
        return
    image = raster_text(text, font, color, field_scale(surface)*zoom)
    image.set_alpha(alpha)
    anchor = "center" if center else "topright" if right else "topleft"
    surface.blit(image, image.get_rect(**{anchor: field_point(surface,*pos)}))


def draw_text(surface: pygame.Surface, text: str, font: pygame.font.Font, color: Color, pos: Tuple[float, float],
              center: bool = False, right: bool = False, alpha: Optional[int] = None) -> pygame.Rect:
    """Выводит текст; pos — левый верхний угол, центр (center=True) или правый верхний угол (right=True)."""
    if not text:
        return pygame.Rect(int(pos[0]), int(pos[1]), 0, font.get_height())
    k = pixel_scale(surface)
    surf = raster_text(text, font, color, k)
    surf.set_alpha(255 if alpha is None else max(0, alpha))
    anchor = "center" if center else "topright" if right else "topleft"
    target = surf.get_rect(**{anchor: pixels(k, *pos)})
    surface.blit(surf, target)
    rect = pygame.Rect(pixels(1/k, *target))
    return rect


_overlay_cache: Dict[Tuple[int, int], pygame.Surface] = {}


def draw_overlay(surface: pygame.Surface, color: Color, alpha: int) -> None:
    """Полупрозрачная заливка всего экрана (вспышка, затемнение, тонировка)."""
    size = surface.get_size()
    overlay = _overlay_cache.get(size)
    if overlay is None:
        overlay = pygame.Surface(size, pygame.SRCALPHA)
        _overlay_cache[size] = overlay
    overlay.fill((*color, max(0, min(255, alpha))))
    surface.blit(overlay, (0, 0))


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> List[str]:
    lines: List[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            candidate = word if not line else f"{line} {word}"
            if font.size(candidate)[0] <= max_width:
                line = candidate
            else:
                if line:
                    lines.append(line)
                line = word
        lines.append(line)
    return lines


