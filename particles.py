"""Визуальные эффекты: частицы взрыва со шлейфом (п. 20, 35), всплывающий текст,
«дождь» из букв на фоне меню (п. 24)."""
from __future__ import annotations

import math
import random

import pygame

from config import HEIGHT, WIDTH, Color
from ui import FONTS, field_text, field_point, field_scale
from optics import defocus

RAIN_CHARS = "абвгдежзиклмнопрстуфхцчшщыэюяәғқңөұүһіabcdefghijklmnopqrstuvwxyz"


class Particle:
    """Класс для эффектов взрыва при уничтожении слов."""

    def __init__(self, x: float, y: float, color: Color) -> None:
        self.x = x
        self.y = y
        self.vx = random.uniform(-4, 4)
        self.vy = random.uniform(-4, 4)
        # Время жизни в секундах, а не в кадрах — теперь не зависит от FPS (п. 35)
        self.max_lifetime = random.uniform(0.25, 0.5)
        self.lifetime = self.max_lifetime
        self.color = color

    def update(self, dt: float) -> None:
        self.x += self.vx * dt * 60
        self.y += self.vy * dt * 60
        self.lifetime -= dt

    def draw(self, surface: pygame.Surface, camera) -> None:
        if self.lifetime > 0:
            # Шлейф: линия от «хвоста» к частице, тускнеет к концу жизни (п. 20)
            k = self.lifetime / self.max_lifetime
            tail = 2 + 4 * k
            color = tuple(int(c * (0.35 + 0.65 * k)) for c in self.color)
            start = (int(self.x - self.vx * tail), int(self.y - self.vy * tail))
            pygame.draw.line(surface,color,field_point(surface,*camera.point(*start)),
                             field_point(surface,*camera.point(self.x,self.y)),round(2*field_scale(surface)*camera.zoom))


class FloatingText:
    """Всплывающая надпись («+15», «×3») — поднимается и тает."""

    def __init__(self, x: float, y: float, text: str, color: Color, lifetime: float = 0.9) -> None:
        self.x = x
        self.y = y
        self.text = text
        self.color = color
        self.max_lifetime = lifetime
        self.lifetime = lifetime

    def update(self, dt: float) -> None:
        self.y -= 40 * dt
        self.lifetime -= dt

    def draw(self, surface: pygame.Surface, camera) -> None:
        if self.lifetime <= 0:
            return
        field_text(surface, self.text, FONTS.small_bold, self.color, camera.point(self.x,self.y), center=True, zoom=camera.zoom,
                  alpha=round(255 * min(1, self.lifetime / self.max_lifetime * 1.5)))


class _Drop:
    """Положение в пространстве камеры. Плоскость фокуса проходит через z=1."""

    def __init__(self, rng, width, height, z, scatter):
        self.z = z
        scale = min(width/WIDTH, height/HEIGHT)
        self.x = rng.uniform(-.64, .64) * width * z
        self.y = rng.uniform(-.64, .64) * height * z if scatter else -.64*height*z - 70*scale
        self.speed = rng.uniform(46, 77)
        self.phase = rng.uniform(0, math.tau)
        self.brightness = rng.uniform(44, 86) / max(1, z**.56)
        size = max(9, round(34 * scale / z))
        glyph = FONTS.font(size).render(rng.choice(RAIN_CHARS), True, (255, 255, 255))
        glyph = pygame.transform.rotozoom(glyph, rng.uniform(-26, 26), 1)
        self.sharp = glyph
        # Диаметр кружка нерезкости растёт с отклонением обратной глубины от фокуса.
        radius = round(3.4 * abs(1/z - 1) * scale)
        pad = 3 * radius + 2
        self.sprite = pygame.Surface((glyph.get_width()+2*pad, glyph.get_height()+2*pad), pygame.SRCALPHA)
        self.sprite.fill((255,255,255,0))
        self.sprite.blit(glyph, (pad, pad))
        if radius:
            self.sprite = defocus(self.sprite, radius)


class BackgroundRain:
    """Проекция падающих букв с параллаксом. Размытие рассчитывается при создании буквы."""

    def __init__(self, size):
        self.rng = random.Random()
        self.scale = min(size[0]/WIDTH, size[1]/HEIGHT)
        width = size[0]/self.scale
        self.size = size
        self.time = 0.
        self.travel = 0.
        self.strength = 1.
        self.drops = []
        for count, near, far in ((8, .25, .58), (26, .70, 1.42), (45, 1.5, 3.7)):
            for _ in range(round(count*width/WIDTH)):
                self.drops.append(self._spawn(self.rng.uniform(near, far), True))

    def _spawn(self, z, scatter):
        return _Drop(self.rng, *self.size, z, scatter)

    def update(self, dt, travel=None, strength=1., reverse=False):
        self.strength += (strength-self.strength)*(1-math.exp(-8*dt))
        fall = 0 if travel is None else travel-self.travel
        if travel is not None:
            self.travel = travel
        if reverse:
            dt = -dt
        self.time += dt
        for i, drop in enumerate(self.drops):
            drop.y += (drop.speed * dt - fall) * self.scale
            edge = self.size[1]*drop.z*.64 + 70*self.scale
            if abs(drop.y) > edge:
                if travel is not None:
                    drop.y = (drop.y+edge) % (2*edge) - edge
                else:
                    self.drops[i] = self._spawn(drop.z, False)

    def draw(self, surface, view, offset, sharp=False, camera=None, layer="all"):
        w, h = self.size
        for d in self.drops:
            if layer == "back" and d.z < 1.0:
                continue
            if layer == "front" and d.z >= 1.0:
                continue
            drift = 12*math.sin(.38*self.time + d.phase) + 6*math.sin(.15*self.time)
            x, y, zoom = view.project(WIDTH/2 + (d.x/self.scale+drift)/d.z,
                                      HEIGHT/2 + (d.y/self.scale)/d.z, d.z)
            x = w/2 + (x-WIDTH/2+offset[0])*self.scale
            y = h/2 + (y-HEIGHT/2+offset[1])*self.scale
            if camera and camera.zoom != 1:
                u,v = camera.point(x*WIDTH/w, y*HEIGHT/h)
                x,y = u*w/WIDTH, v*h/HEIGHT
                zoom *= camera.zoom
            # Свободное пространство за центральным рядом кнопок (только для дальнего слоя).
            if layer == "front":
                alpha = self.strength * d.brightness * 0.85
            else:
                distance = abs(y-h/2) / self.scale
                clear = min(1, max((distance-30)/90, (abs(x-w/2)/self.scale-338)/85, 0))
                alpha = self.strength * d.brightness * (.16 + .84 * clear)
            image = d.sharp if sharp else d.sprite
            if abs(zoom-1) > .01:
                image = pygame.transform.smoothscale_by(image, zoom)
            image.set_alpha(round(alpha))
            surface.blit(image, image.get_rect(center=(round(x),round(y))))
