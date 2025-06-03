# Пример документооборота

Это каталог содержит простое Flask-приложение для демонстрации минимальной системы документооборота. Документы сохраняются в базе данных SQLite (`documents.db`) и каждая правка фиксируется в таблице версий.

## Использование

1. Установите зависимости
   ```bash
   pip install -r requirements.txt
   ```
2. Создайте файл `.env`, указав `SECRET_KEY` (можно взять из `.env.example`).

3. Запустите приложение
   ```bash
   python app.py
   ```

   Или через Docker:
   ```bash
   docker build -t docflow .
   docker run -p 5000:5000 docflow
   ```
4. Доступные эндпойнты
   - `GET /` — HTML страница со списком документов и формой входа
   - `GET /documents/new` — форма создания документа (нужен вход)
   - `GET /documents/<id>/edit` — форма редактирования (нужен вход)
   - `POST /documents/<id>/delete` — удалить документ через веб (нужен вход)
   - `POST /login` — вход пользователя (JSON или форма)
   - `GET /logout` — выход
   - `POST /users` — добавить пользователя
   - `DELETE /users/<id>` — удалить пользователя
   - `GET /documents` — список документов (JSON)
   - `GET /documents/<id>` — получить документ
   - `POST /documents` — создать документ (`id` и `content`)
   - `PUT /documents/<id>` — обновить содержимое
   - `DELETE /documents/<id>` — удалить документ
   - `POST /documents/<id>/status` — изменить статус (`draft`, `approved`, `archived`)
   - `GET /documents/<id>/versions` — история изменений

Файл базы данных `documents.db` создаётся автоматически рядом с приложением. В каталоге `templates` находятся HTML-шаблоны для веб‑интерфейса.
