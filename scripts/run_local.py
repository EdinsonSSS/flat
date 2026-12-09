#!/usr/bin/env python3
"""Локальный запуск сбора (домашний IP — без блокировок) + push в git.
Запуск: python scripts/run_local.py [--push] [--pages 2]
Авито/Яндекс на этапе 7 (нужен движок с Playwright); сейчас собираются облачные источники.
"""
import subprocess, sys, argparse, os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="сделать git push данных")
    ap.add_argument("--pages", type=int, default=2)
    a = ap.parse_args()

    r = subprocess.run([sys.executable, os.path.join(BASE, "scripts", "scraper.py"),
                        "--pages", str(a.pages)])
    if r.returncode != 0:
        sys.exit(1)
    if a.push:
        for cmd in (["git", "add", "data/"],
                    ["git", "commit", "-m", "данные: локальный сбор [skip ci]"],
                    ["git", "push"]):
            subprocess.run(cmd, cwd=BASE)


if __name__ == "__main__":
    main()
