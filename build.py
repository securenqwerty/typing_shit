#!/usr/bin/env python3
"""Скрипт сборки бинарников Typing Action Shooter под Linux и Windows (PyInstaller).

Использование:
    python build.py            # собрать один файл (onefile) под текущую ОС
    python build.py --onedir   # собрать папку с бинарником и зависимостями
    python build.py --dry-run  # показать команду сборки без запуска
    python build.py --clean    # очистить build/ и dist/ перед сборкой
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

APP_NAME = "TypingActionShooter"
ENTRY_POINT = "mishiak.py"
RESOURCE_DIRS = ("fonts", "sounds", "datasets")
HIDDEN_IMPORTS = (
    "OpenGL",
    "OpenGL.GL",
    "OpenGL.GL.shaders",
    "PIL.Image",
    "PIL.ImageFilter",
    "numpy",
)


def detect_platform() -> str:
    """Возвращает нормализованное имя целевой ОС: 'windows', 'linux' или 'macos'."""
    system = platform.system().lower()
    if system == "windows" or sys.platform == "win32":
        return "windows"
    if system == "linux" or sys.platform.startswith("linux"):
        return "linux"
    if system == "darwin" or sys.platform == "darwin":
        return "macos"
    return system


def check_pyinstaller() -> bool:
    try:
        import PyInstaller  # noqa: F401
        return True
    except ImportError:
        return False


def build_command(root: Path, target_os: str, onedir: bool = False, clean: bool = True) -> list[str]:
    """Формирует команду PyInstaller с учётом ОС."""
    sep = ";" if target_os == "windows" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--name", APP_NAME,
        "--noconfirm",
        "--onedir" if onedir else "--onefile",
    ]
    if clean:
        cmd.append("--clean")

    # Без консольного окна на Windows (и на Linux не мешает GUI)
    if target_os == "windows":
        cmd.append("--noconsole")
    else:
        cmd.append("--windowed")

    # Иконка, если лежит рядом со скриптом
    icon_name = "icon.ico" if target_os == "windows" else "icon.png"
    icon_path = root / icon_name
    if icon_path.is_file():
        cmd.extend(["--icon", str(icon_path)])

    # Встраиваем ресурсы: шрифты, звуки и датасеты на 10k слов
    for folder in RESOURCE_DIRS:
        src = root / folder
        if not src.is_dir():
            print(f"[!] Предупреждение: папка ресурсов не найдена: {src}", file=sys.stderr)
            continue
        cmd.extend(["--add-data", f"{src}{sep}{folder}"])

    for mod in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", mod])

    if target_os == "windows":
        cmd.extend(["--hidden-import", "tkinter", "--hidden-import", "tkinter.filedialog"])

    cmd.append(str(root / ENTRY_POINT))
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(description="Сборка бинарника игры под Linux / Windows")
    parser.add_argument("--onedir", action="store_true", help="Собрать в папку вместо одного файла")
    parser.add_argument("--no-clean", action="store_true", help="Не очищать кэш PyInstaller")
    parser.add_argument("--dry-run", action="store_true", help="Только вывести команду сборки")
    parser.add_argument("--clean-only", action="store_true", help="Удалить build/, dist/ и *.spec и выйти")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    target_os = detect_platform()
    arch = platform.machine()

    print(f"Определена ОС: {target_os} ({arch}), Python {platform.python_version()}")

    if args.clean_only:
        for name in ("build", "dist", f"{APP_NAME}.spec"):
            p = root / name
            if p.is_dir():
                shutil.rmtree(p)
                print(f"Удалено: {p}")
            elif p.is_file():
                p.unlink()
                print(f"Удалено: {p}")
        return 0

    entry = root / ENTRY_POINT
    if not entry.is_file():
        print(f"Ошибка: точка входа не найдена: {entry}", file=sys.stderr)
        return 1

    cmd = build_command(root, target_os, onedir=args.onedir, clean=not args.no_clean)
    print("Команда сборки:")
    print(" ".join(cmd))

    if args.dry_run:
        return 0

    if not check_pyinstaller():
        print(
            "\nPyInstaller не установлен. Установите зависимости:\n"
            f"  {sys.executable} -m pip install -r requirements.txt pyinstaller",
            file=sys.stderr,
        )
        return 2

    if target_os not in ("linux", "windows", "macos"):
        print(f"Предупреждение: неопознанная ОС '{target_os}', пробую стандартную сборку.", file=sys.stderr)

    print(f"\nНачинаю сборку под {target_os}...")
    result = subprocess.run(cmd, cwd=str(root))
    if result.returncode != 0:
        print(f"\nСборка завершилась с ошибкой (код {result.returncode}).", file=sys.stderr)
        return result.returncode

    if target_os == "windows":
        output = root / "dist" / (APP_NAME if args.onedir else f"{APP_NAME}.exe")
        if args.onedir:
            output = output / f"{APP_NAME}.exe"
    else:
        output = root / "dist" / APP_NAME
        if args.onedir:
            output = output / APP_NAME

    print(f"\nГотово! Бинарник: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
