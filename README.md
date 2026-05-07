# Tayno

Tayno - full-stack веб-приложение в стиле VK Messenger с современным glassmorphism-интерфейсом.

## Что реализовано

- Регистрация, логин, выход.
- Редактирование профиля: имя, статус, био, аватар.
- Сброс пароля по email (в dev-режиме письмо печатается в консоль).
- Друзья: отправка/принятие/отклонение заявок, удаление из друзей.
- Онлайн-статус и `last_seen`.
- Личные чаты и групповые чаты (до 500 участников).
- Realtime через WebSocket (Flask-SocketIO):
  - новые сообщения,
  - индикатор набора,
  - read receipts,
  - уведомления о событиях.
- История сообщений, редактирование/удаление, закрепление сообщений.
- Вложения (изображения/файлы) с валидацией расширений.
- Базовая новостная лента (посты, лайки, комментарии, репосты).
- Поиск: пользователи, группы, сообщения.
- Отдельная вкладка музыки и общий плеер.
- Настройки: приватность, тема (light/dark), уведомления.
- Адаптивная верстка под desktop/mobile.

## Технологии

- Backend: Python, Flask, SQLAlchemy, Flask-Login, Flask-WTF, Flask-SocketIO.
- Frontend: HTML, CSS (glassmorphism), JavaScript.
- DB по умолчанию: SQLite, легко переключается на PostgreSQL через `DATABASE_URL`.

## Структура

- `app/models` - SQLAlchemy-модели.
- `app/routes` - Flask Blueprints.
- `app/services` - бизнес-сервисы (email, chat).
- `app/utils` - утилиты (валидация и загрузка файлов).
- `app/static` - CSS/JS/uploads.
- `app/templates` - Jinja2-шаблоны.
- `scripts/seed.py` - первичное заполнение БД.

## Запуск локально

1. Создать и активировать виртуальное окружение:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
```

2. Установить зависимости:

```powershell
pip install -r requirements.txt
```

3. Создать `.env` на основе `.env.example`:

```powershell
copy .env.example .env
```

4. Инициализировать и заполнить БД:

```powershell
python scripts\seed.py
```

5. Запустить приложение:

```powershell
python run.py
```

Открыть: `http://localhost:5000`.

## Музыка Apple Music

В `.env`:

```env
MUSIC_PROVIDER=applemusic
APPLE_MUSIC_DEVELOPER_TOKEN=your_developer_token
APPLE_MUSIC_STOREFRONT=us
APPLE_MUSIC_APP_NAME=Tayno
APPLE_MUSIC_APP_BUILD=1.0
```

Tayno использует каталог Apple Music для поиска и preview-воспроизведения прямо в браузере. `APPLE_MUSIC_DEVELOPER_TOKEN` нужен только для режима полного стриминга через MusicKit; без него каталог и preview все равно работают. Если Apple Music временно недоступен, приложение автоматически показывает локальную библиотеку из `app/static/audio`.

Тестовый админ:
- Email: `admin@tayno.local`
- Пароль: `Admin12345`

## Безопасность

- Пароли хешируются через `Flask-Bcrypt`.
- CSRF-защита включена (`Flask-WTF CSRFProtect`).
- SQL-инъекции предотвращаются ORM-запросами SQLAlchemy.
- Валидация загрузок: whitelist расширений + `secure_filename`.

## Переключение на PostgreSQL

В `.env`:

```env
DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/tayno_db
```

И установить драйвер:

```powershell
pip install psycopg2-binary
```

## Production заметки

- Сменить `SECRET_KEY` на случайный длинный ключ.
- Настроить реальный SMTP-провайдер в `app/services/email_service.py`.
- Для сервера использовать Gunicorn + eventlet:

```powershell
gunicorn -k eventlet -w 1 run:app
```

(На Windows чаще используют Waitress или запуск в Linux-контейнере.)

Готовый набор под Linux VPS лежит в `deploy/`:

- `deploy/DEPLOY_VPS.md`
- `deploy/systemd/tayno.service`
- `deploy/nginx/tayno.conf`
- `deploy/.env.production.example`
- `requirements-prod.txt`
