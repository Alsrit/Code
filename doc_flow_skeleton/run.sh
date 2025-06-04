#!/bin/sh
# Быстрый запуск приложения. Если файл .env отсутствует, копируем пример.
set -e
[ -f .env ] || cp .env.example .env
python -m pip install -r requirements.txt
python app.py
