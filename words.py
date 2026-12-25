"""Слова для врагов: встроенные словари RU/EN, словарь из файла, генератор по слогам (п. 51, 52)
и слова «из половины клавиатуры» для кооператива (п. 50)."""
from __future__ import annotations

import logging
import os
import random
from typing import Dict, List, Optional

from config import dataset_file, words_file

log = logging.getLogger("typing_shooter")

# Словари слов
WORD_BANKS: Dict[str, Dict[str, List[str]]] = {
    "ru": {
        "easy": ["фыв", "вап", "про", "олд", "роза", "вода", "факт", "пара", "кот", "лес", "дым", "мир", "шар"],
        "medium": ["экшен", "паника", "атака", "лазер", "скрипт", "курок", "заряд", "ракета", "броня", "радар",
                   "плазма", "отряд"],
        "hard": ["выстрел", "скорость", "перезарядка", "уничтожение", "комбинация", "траектория",
                 "прицеливание", "катапульта", "истребитель"],
    },
    "en": {
        "easy": ["asdf", "jkl", "fire", "ammo", "gun", "hit", "run", "zap", "aim", "fox", "sky", "bolt"],
        "medium": ["laser", "rocket", "attack", "shield", "trigger", "charge", "plasma", "radar", "squad",
                   "armor"],
        "hard": ["explosion", "velocity", "reloading", "destruction", "combination", "trajectory",
                 "battleship", "interceptor"],
    },
    "kk": {
        "easy": ["күн", "ай", "жер", "су", "от", "жол", "тау", "дос", "ой", "қол", "бас", "көз"],
        "medium": ["аспан", "дауыл", "жарық", "қорған", "батыр", "жылдам", "қару", "отан", "теңіз", "жұлдыз"],
        "hard": ["жылдамдық", "қорғаныс", "бағыттауыш", "ғарышкер", "шабуылдау", "жеңімпаз", "саяхатшы"],
    },
}

# Бонусные слова по типу бонуса (п. 6–9). Отображаются полностью, но для активации вводятся только спецсимволы.
BONUS_WORDS: Dict[str, List[str]] = {
    "nuke": ["@nuke#", "$boom!", "#fire#", "*mega*"],
    "slow": ["*ice*", "~frost~", "{slow}"],
    "heal": ["+heal+", "<3hp>", "[med]"],
    "pause": ["b!ng0$", "#stop#", "(wait)"],
}

# Слова-ключи для врага «Щит» (п. 4)
SHIELD_KEYS: Dict[str, List[str]] = {
    "ru": ["щит", "ключ", "код", "замок", "пароль"],
    "en": ["key", "lock", "code", "gate", "pass"],
    "kk": ["кілт", "код", "құлып", "белгі", "түйме"],
}

# Длинные фразы для босса (п. 12)
BOSS_PHRASES: Dict[str, List[str]] = {
    "ru": ["космический захватчик", "перезарядка орудия", "лазерная пушка", "главный компьютер",
           "финальная битва", "энергетический щит", "тяжелый крейсер", "черная дыра"],
    "en": ["mothership core", "laser cannon overload", "final battle", "energy shield online",
           "heavy cruiser", "black hole engine", "plasma storm"],
    "kk": ["ғарыш кемесі", "соңғы шайқас", "энергия қалқаны", "бас компьютер",
           "лазер зеңбірегі", "қара құрдым", "жылдам қозғалыс"],
}

# Слоги для генератора слов (п. 51)
SYLLABLES: Dict[str, List[str]] = {
    "ru": ["ка", "ро", "ла", "ми", "то", "на", "ве", "ко", "ру", "по", "ти", "да", "зе", "бы", "мо", "ны",
           "ре", "са", "гу", "лы"],
    "en": ["ka", "ro", "la", "mi", "to", "ne", "ve", "co", "ru", "po", "ti", "da", "ze", "by", "mo", "ny",
           "re", "sa", "gu", "li"],
    "kk": ["қа", "ба", "та", "са", "на", "ма", "ла", "ра", "ке", "бе", "те", "се", "кө", "бө", "жо", "то",
           "да", "жа", "ға", "өз"],
}

# Кооператив: клавиши левой и правой половины клавиатуры (для определения игрока)
KEYBOARD_KEYS: Dict[str, tuple] = {
    "ru": ("ёйцукефывапячсми", "нгшщзхърлоджэтьбю"),
    "en": ("qwertasdfgzxcvb", "yuiophjklnm"),
    "kk": ("ёйцукефывапячсмиәөұ", "нгшщзхърлоджэтьбюғқңүһі"),
}
# ...и буквы, из которых собираются слова для каждой половины: (гласные, согласные)
HALF_LETTERS: Dict[str, List[tuple]] = {
    "ru": [("уеаяи", "цкфвпчсм"), ("ооэю", "нгшзрлджтб")],
    "en": [("eaa", "wrtsdfgcvb"), ("uio", "phjklnm")],
    "kk": [("аеиуәөұ", "йцкфвпчсм"), ("оэюіү", "нгшзрлджтбғқңһ")],
}

SYLLABLE_COUNT = {"easy": 2, "medium": 3, "hard": 4}


def keyboard_half(char: str, lang: str) -> Optional[int]:
    """0 — левая половина клавиатуры (игрок 1), 1 — правая (игрок 2), None — ни та, ни другая."""
    order = [lang] + [other for other in KEYBOARD_KEYS if other != lang]
    for code in order:
        left, right = KEYBOARD_KEYS[code]
        if char in left:
            return 0
        if char in right:
            return 1
    return None


def load_word_file(path: str) -> Optional[Dict[str, List[str]]]:
    """Читает словарь пользователя: одно слово в строке, строки с # — комментарии.
    Слова раскладываются по сложности в зависимости от длины."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = [line.strip().lower() for line in f]
    except (OSError, UnicodeDecodeError) as exc:
        log.warning("Не удалось прочитать словарь %s: %s", path, exc)
        return None
    words = [w for w in lines if w and not w.startswith("#")]
    banks: Dict[str, List[str]] = {"easy": [], "medium": [], "hard": []}
    for word in words:
        if len(word) <= 5:
            banks["easy"].append(word)
        elif len(word) <= 8:
            banks["medium"].append(word)
        else:
            banks["hard"].append(word)
    if not words:
        log.warning("Словарь %s пуст — используются встроенные слова", path)
        return None
    # Если какой-то группы не хватает — подставляем все слова файла
    for key in banks:
        if not banks[key]:
            banks[key] = list(words)
    return banks


def ensure_word_file(path: str, banks: Dict[str, List[str]]) -> None:
    """Создаёт шаблон словаря из встроенных слов, чтобы его было удобно редактировать."""
    if os.path.exists(path):
        return
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Свой словарь: одно слово в строке. Длина <= 4 — лёгкие, 5-6 — средние, 7+ — сложные.\n")
            for bank in ("easy", "medium", "hard"):
                f.write("\n".join(banks[bank]) + "\n")
        log.info("Создан шаблон словаря %s", path)
    except OSError as exc:
        log.warning("Не удалось создать словарь %s: %s", path, exc)


class WordProvider:
    """Выдаёт слова для врагов с учётом языка и источника слов (builtin / file / syllables)."""

    def __init__(self, lang: str, source: str = "builtin", rng: Optional[random.Random] = None) -> None:
        self.lang = lang if lang in WORD_BANKS else "ru"
        self.source = source
        self.rng = rng if rng is not None else random.Random()
        self.banks = self._load_banks()

    def _load_banks(self) -> Dict[str, List[str]]:
        builtin = {key: list(words) for key, words in WORD_BANKS[self.lang].items()}
        if self.source == "file":
            path = words_file(self.lang)
            loaded = load_word_file(path)
            if loaded:
                return loaded
            ensure_word_file(path, builtin)
        elif self.source == "builtin":
            ds_path = dataset_file(self.lang)
            loaded = load_word_file(ds_path)
            if loaded:
                return loaded
        return builtin

    def choose(self, bank: str, blocked: set[str], owner: Optional[int] = None,
               rng: Optional[random.Random] = None, *, bonus=None, shield=False, boss=False,
               max_len: Optional[int] = None) -> Optional[str]:
        """Фильтруем начало до выбора, даже если словарь состоит из одной буквы."""
        rng = rng or self.rng

        def first(options, strict_max=False):
            available = [w for w in options if w and w[0].casefold() not in blocked]
            if max_len is not None and available:
                shorter = [w for w in available if len(w) <= max_len]
                if shorter:
                    available = shorter
                elif strict_max:
                    return None
            return rng.choice(available) if available else None

        count = SYLLABLE_COUNT.get(bank, 3)
        if owner is not None:
            vowels, consonants = HALF_LETTERS[self.lang][owner]
            initial = first(consonants)
            if not initial:
                return None
            word = initial + rng.choice(vowels)
            word += "".join(rng.choice(consonants) + rng.choice(vowels) for _ in range(count - 1))
            word += rng.choice(consonants) if bank == "hard" else ""
            return word[:max_len] if max_len is not None else word
        if bonus:
            return first(BONUS_WORDS[bonus])
        if shield:
            return first(SHIELD_KEYS[self.lang])
        if self.source == "syllables":
            parts = SYLLABLES[self.lang]
            start = first(parts)
            if not start:
                return None
            def tail(n):
                return "".join(rng.choice(parts) for _ in range(n))
            if boss:
                return start + tail(3) + " " + tail(4)
            word = start + tail(count - 1)
            return word[:max_len] if max_len is not None else word
        if boss:
            return first(BOSS_PHRASES[self.lang])
        # Если в выбранном банке нет слов короче max_len (например, банк "medium" на лёгкой сложности),
        # берём слова подходящей длины из всех банков словаря.
        choice = first(self.banks[bank], strict_max=True)
        if choice is not None:
            return choice
        if max_len is not None:
            all_words = [w for words in self.banks.values() for w in words]
            return first(all_words, strict_max=True)
        return first(self.banks[bank])
