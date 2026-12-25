"""Работа с файлами: логирование (п. 29), настройки (п. 40), прогресс (п. 41), рекорды (п. 37, 59),
сохранение партии (п. 49) и экспорт статистики (п. 60)."""
from __future__ import annotations

import copy
import csv
import json
import logging
import os
from typing import Any, Dict, List, Optional

from config import (BASE_DIR, DIFFICULTIES, FPS, FPS_LIMITS, EXPORT_CSV_FILE, EXPORT_TXT_FILE, HIGH_SCORE_FILE,
                    HISTORY_CSV_FILE, LOG_FILE, PROGRESS_FILE, RECORDS_FILE, SAVE_FILE, SETTINGS_FILE, THEMES, GameMode)

log = logging.getLogger("typing_shooter")

MAX_RECORDS = 300
MAX_HISTORY = 500

DEFAULT_SETTINGS: Dict[str, Any] = {
    "music_volume": 5,        # 0..10
    "sfx_volume": 7,          # 0..10
    "language": "ru",         # ru / en / kk
    "fps_limit": FPS,
    "show_fps": False,
    "particles": True,
    "shake": True,
    "fullscreen": True,
    "word_source": "builtin",  # builtin / file / syllables
    "theme": "classic",
    "custom_bg": "",
    "bg_dim": 5,               # 0..10 (затемнение кастомного фона)
    "selected_mode": "classic",
    "selected_difficulty": "medium",
}

DEFAULT_PROGRESS: Dict[str, Any] = {

    "coins": 0,
    "upgrades": {},
    "achievements": {},        # id -> дата получения
    "campaign_unlocked": 1,
    "campaign_best": {},       # номер уровня -> лучший счёт
    "daily": {},               # дата -> лучший счёт в «Вызове дня»
    "stats": {"games": 0, "kills": 0, "chars": 0, "play_time": 0.0, "best_wpm": 0.0, "best_score": 0},
    "history": [],             # последние партии (для экспорта)
}

STATS_FIELDS = ["date", "mode", "difficulty", "level", "score", "accuracy", "wpm", "max_combo",
                "kills", "missed", "wave", "time", "worst_key"]


def setup_logging() -> None:
    """Логи пишутся в game.log, предупреждения дополнительно выводятся в консоль."""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(fmt)
    log.addHandler(console)
    try:
        file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        file_handler.setFormatter(fmt)
        log.addHandler(file_handler)
    except OSError as exc:
        log.warning("Не удалось открыть файл логов %s: %s", LOG_FILE, exc)


# ---------------------------------------------------------------- JSON
def load_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return copy.deepcopy(default)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as exc:  # json.JSONDecodeError — подкласс ValueError
        log.warning("Не удалось прочитать %s: %s", path, exc)
        return copy.deepcopy(default)


def save_json(path: str, data: Any) -> bool:
    """Пишет во временный файл и подменяет — чтобы не испортить данные при сбое."""
    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        return True
    except (OSError, TypeError, ValueError) as exc:
        log.error("Не удалось сохранить %s: %s", path, exc)
        return False


def _merge(defaults: Dict[str, Any], data: Any) -> Dict[str, Any]:
    """Дополняет загруженные данные значениями по умолчанию (на случай старых файлов)."""
    result = copy.deepcopy(defaults)
    if not isinstance(data, dict):
        return result
    for key, value in data.items():
        if isinstance(result.get(key), dict) and isinstance(value, dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


# ---------------------------------------------------------------- старый рекорд
def load_high_score() -> int:
    """Рекорд из high_score.txt (старый формат, оставлен для совместимости)."""
    for path in (HIGH_SCORE_FILE, os.path.join(BASE_DIR, HIGH_SCORE_FILE)):
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return int(f.read().strip())
            except (OSError, ValueError) as exc:
                log.warning("Не удалось прочитать %s: %s", path, exc)
    return 0


def save_high_score(score: int) -> None:
    try:
        with open(os.path.join(BASE_DIR, HIGH_SCORE_FILE), "w", encoding="utf-8") as f:
            f.write(str(score))
    except OSError as exc:
        log.error("Не удалось сохранить рекорд: %s", exc)


# ---------------------------------------------------------------- настройки и прогресс
def load_settings() -> Dict[str, Any]:
    settings = _merge(DEFAULT_SETTINGS, load_json(SETTINGS_FILE, DEFAULT_SETTINGS))
    if type(settings["fps_limit"]) is not int or settings["fps_limit"] not in FPS_LIMITS:
        settings["fps_limit"] = FPS
    if not isinstance(settings["show_fps"], bool):
        settings["show_fps"] = False
    if settings["language"] not in ("ru", "en", "kk"):
        settings["language"] = "ru"
    if settings["word_source"] not in ("builtin", "file", "syllables"):
        settings["word_source"] = "builtin"
    if settings["theme"] not in THEMES:
        settings["theme"] = "classic"
    if not isinstance(settings["custom_bg"], str):
        settings["custom_bg"] = ""
    valid_modes = {m.value for m in GameMode}
    if settings["selected_mode"] not in valid_modes:
        settings["selected_mode"] = "classic"
    if settings["selected_difficulty"] not in DIFFICULTIES:
        settings["selected_difficulty"] = "medium"
    for key in ("music_volume", "sfx_volume", "bg_dim"):
        try:
            settings[key] = max(0, min(10, int(settings[key])))
        except (TypeError, ValueError):
            settings[key] = DEFAULT_SETTINGS[key]
    return settings


def save_settings(settings: Dict[str, Any]) -> None:
    save_json(SETTINGS_FILE, settings)


def load_progress() -> Dict[str, Any]:
    legacy = os.path.join(BASE_DIR, "profile.json")
    migrate = not os.path.exists(PROGRESS_FILE) and os.path.exists(legacy)
    data = load_json(legacy if migrate else PROGRESS_FILE, None)
    progress = _merge(DEFAULT_PROGRESS, data)
    progress.pop("name", None)
    progress.pop("avatar", None)
    for row in progress["history"]:
        row.pop("name", None)
    if migrate and isinstance(data, dict):
        save_progress(progress)
    return progress


def save_progress(progress: Dict[str, Any]) -> None:
    progress["history"] = progress["history"][-MAX_HISTORY:]
    save_json(PROGRESS_FILE, progress)


# ---------------------------------------------------------------- таблица рекордов
def load_records() -> List[Dict[str, Any]]:
    data = load_json(RECORDS_FILE, [])
    if not isinstance(data, list):
        log.warning("Файл рекордов повреждён, начинаем с пустой таблицы")
        data = []
    records = [r for r in data if isinstance(r, dict) and isinstance(r.get("score"), int)]
    for record in records:
        record.pop("name", None)
    # Перенос рекорда из старого high_score.txt
    if not records:
        legacy = load_high_score()
        if legacy > 0:
            records.append({"score": legacy, "mode": "classic", "difficulty": "-",
                            "level": 0, "wpm": 0, "accuracy": 0, "max_combo": 0, "date": "-"})
            save_json(RECORDS_FILE, records)
    records.sort(key=lambda r: r["score"], reverse=True)
    return records


def add_record(records: List[Dict[str, Any]], record: Dict[str, Any]) -> List[Dict[str, Any]]:
    records = sorted(records + [record], key=lambda r: r["score"], reverse=True)[:MAX_RECORDS]
    save_json(RECORDS_FILE, records)
    return records


def top_records(records: List[Dict[str, Any]], mode: Optional[str] = None, difficulty: Optional[str] = None,
                limit: int = 10) -> List[Dict[str, Any]]:
    """Топ-N с фильтром по режиму и сложности (список уже отсортирован по очкам)."""
    result = [r for r in records
              if (mode is None or r.get("mode") == mode) and (difficulty is None or r.get("difficulty") == difficulty)]
    return result[:limit]


def best_score(records: List[Dict[str, Any]], mode: Optional[str] = None, difficulty: Optional[str] = None) -> int:
    top = top_records(records, mode, difficulty, 1)
    return int(top[0]["score"]) if top else 0


# ---------------------------------------------------------------- сохранённая партия
def has_saved_game() -> bool:
    return os.path.exists(SAVE_FILE)


def save_game_state(data: Dict[str, Any]) -> bool:
    return save_json(SAVE_FILE, data)


def load_game_state() -> Optional[Dict[str, Any]]:
    if not has_saved_game():
        return None
    data = load_json(SAVE_FILE, None)
    return data if isinstance(data, dict) else None


def delete_game_state() -> None:
    if not has_saved_game():
        return
    try:
        os.remove(SAVE_FILE)
    except OSError as exc:
        log.warning("Не удалось удалить сохранение: %s", exc)


# ---------------------------------------------------------------- экспорт
def export_game_csv(stats: Dict[str, Any]) -> Optional[str]:
    """Дописывает строку с итогами партии в stats_export.csv (разделитель «;» — для Excel)."""
    is_new = not os.path.exists(EXPORT_CSV_FILE) or not os.path.getsize(EXPORT_CSV_FILE)
    try:
        fields = STATS_FIELDS
        if not is_new:
            with open(EXPORT_CSV_FILE, encoding="utf-8-sig", newline="") as existing:
                fields = next(csv.reader(existing, delimiter=";"), STATS_FIELDS)
        # BOM пишем только в новый файл, чтобы Excel правильно показал кириллицу
        with open(EXPORT_CSV_FILE, "a", encoding="utf-8-sig" if is_new else "utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", delimiter=";")
            if is_new:
                writer.writeheader()
            writer.writerow(stats)
        return EXPORT_CSV_FILE
    except OSError as exc:
        log.error("Ошибка экспорта CSV: %s", exc)
        return None


def export_game_txt(lines: List[str]) -> Optional[str]:
    try:
        with open(EXPORT_TXT_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return EXPORT_TXT_FILE
    except OSError as exc:
        log.error("Ошибка экспорта TXT: %s", exc)
        return None


def export_history_csv(history: List[Dict[str, Any]]) -> Optional[str]:
    try:
        with open(HISTORY_CSV_FILE, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=STATS_FIELDS, extrasaction="ignore", delimiter=";")
            writer.writeheader()
            writer.writerows(history)
        return HISTORY_CSV_FILE
    except OSError as exc:
        log.error("Ошибка экспорта истории: %s", exc)
        return None
