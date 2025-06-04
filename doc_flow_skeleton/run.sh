#!/bin/sh
# Быстрый запуск приложения. Если файл .env отсутствует, создаём его
# и генерируем случайный SECRET_KEY.
set -e
if [ ! -f .env ]; then
  cp .env.example .env
  if ! grep -q '^SECRET_KEY=' .env || [ -z "$(grep '^SECRET_KEY=' .env | cut -d= -f2)" ]; then
    key=$(python - <<'EOF'
import secrets
print(secrets.token_hex(16))
EOF
)
    sed -i "s/^SECRET_KEY=.*/SECRET_KEY=$key/" .env
  fi
fi
python -m pip install -r requirements.txt
python app.py
