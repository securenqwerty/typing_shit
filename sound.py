"""Звуки интерфейса и игры из sounds/foley. Музыка загружается отдельно."""
from __future__ import annotations

import logging
import os
from typing import Dict, Optional

import pygame

from config import SOUNDS_DIR

log = logging.getLogger("typing_shooter")


class SoundManager:
    SOUND_NAMES = ("click", "ui", "error", "explosion", "hit", "bonus", "achievement", "shield", "wave",
                   "gameover", "rewind", "victory", "back", "scroll", "click2", "click3")

    def __init__(self, music_volume: int = 5, sfx_volume: int = 7) -> None:
        self.enabled = False
        self.sounds: Dict[str, pygame.mixer.Sound] = {}
        self.music: Optional[pygame.mixer.Sound] = None
        self.music_channel: Optional[pygame.mixer.Channel] = None
        self.music_volume = music_volume / 10
        self.sfx_volume = sfx_volume / 10
        self.key_index = 0
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(48000, -16, 2, 512)
            pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(1)          # канал 0 — только для музыки
            self.music_channel = pygame.mixer.Channel(0)
            self._load_all()
            self.enabled = True
        except pygame.error as exc:
            log.warning("Звук отключён: %s", exc)

    # ---------------------------------------------------------------- публичные методы
    def play(self, name: str) -> None:
        if not self.enabled or self.sfx_volume <= 0:
            return
        if name == "click":
            keys = ("click", "click2", "click3")
            name = keys[self.key_index]
            self.key_index = (self.key_index+1) % len(keys)
        sound = self.sounds.get(name)
        if sound is not None:
            sound.set_volume(self.sfx_volume)
            sound.play()

    def stop_effect(self, name: str) -> None:
        if self.enabled and name in self.sounds:
            self.sounds[name].fadeout(70)

    def start_music(self) -> None:
        if self.enabled and self.music is not None and self.music_channel is not None:
            self.music_channel.play(self.music, loops=-1)
            self.music_channel.set_volume(self.music_volume * 0.45)

    def set_volumes(self, music_volume: int, sfx_volume: int) -> None:
        self.music_volume = music_volume / 10
        self.sfx_volume = sfx_volume / 10
        if self.music_channel is not None:
            self.music_channel.set_volume(self.music_volume * 0.45)

    def _load_all(self) -> None:
        for name in self.SOUND_NAMES:
            sound = self._load_file(os.path.join("foley", name))
            if sound is not None:
                self.sounds[name] = sound
            else:
                log.warning("Нет эффекта %s", name)
        self.music = self._load_file("music")

    def _load_file(self, name: str) -> Optional[pygame.mixer.Sound]:
        for ext in (".wav", ".ogg"):
            path = os.path.join(SOUNDS_DIR, name + ext)
            if os.path.exists(path):
                try:
                    return pygame.mixer.Sound(path)
                except pygame.error as exc:
                    log.warning("Не удалось загрузить %s: %s", path, exc)
        return None
