# Tayno VPS Deploy

Ниже минимальный рабочий деплой под Ubuntu VPS для текущего Tayno:

- `Nginx`
- `systemd`
- `Gunicorn + eventlet`
- `PostgreSQL`

## 1. Пакеты на сервере

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx postgresql postgresql-contrib
```

## 2. Пользователь и директория приложения

```bash
sudo useradd --system --create-home --home-dir /srv/tayno --shell /bin/bash tayno
sudo mkdir -p /srv/tayno
sudo chown -R $USER:$USER /srv/tayno
```

Скопируй проект в `/srv/tayno`, затем:

```bash
cd /srv/tayno
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-prod.txt
```

## 3. PostgreSQL

```bash
sudo -u postgres psql
```

Внутри `psql`:

```sql
CREATE DATABASE tayno_db;
CREATE USER tayno WITH PASSWORD 'change-me-db-password';
GRANT ALL PRIVILEGES ON DATABASE tayno_db TO tayno;
\q
```

## 4. Production .env

Скопируй пример:

```bash
cp deploy/.env.production.example .env
```

Обязательно замени:

- `SECRET_KEY`
- пароль в `DATABASE_URL`
- SMTP-параметры
- домен в `MAIL_DEFAULT_SENDER`

Важно: в текущем проекте пользовательские файлы отдаются через `/static/uploads/...`, поэтому `UPLOAD_FOLDER` должен указывать именно на реальную директорию `app/static/uploads`.

Создай нужные папки:

```bash
mkdir -p /srv/tayno/app/static/uploads
mkdir -p /srv/tayno/instance
```

## 5. Первый запуск

Проверка, что приложение вообще поднимается:

```bash
source /srv/tayno/.venv/bin/activate
cd /srv/tayno
python run.py
```

Если база пустая и тебе нужен тестовый контент, можно отдельно выполнить:

```bash
python scripts/seed.py
```

Для настоящего production это обычно не делают, если не нужен тестовый админ и демо-данные.

## 6. Gunicorn команда

Для этого проекта:

```bash
/srv/tayno/.venv/bin/gunicorn --worker-class eventlet -w 1 --bind 127.0.0.1:8000 run:app
```

`-w 1` здесь намеренно: текущий стек использует `Flask-SocketIO` + `eventlet`.

## 7. systemd service

Скопируй unit:

```bash
sudo cp deploy/systemd/tayno.service /etc/systemd/system/tayno.service
```

Если нужно, открой и поправь:

- `User=`
- `Group=`
- `WorkingDirectory=`
- `EnvironmentFile=`
- `ExecStart=`

Потом:

```bash
sudo chown -R tayno:www-data /srv/tayno
sudo systemctl daemon-reload
sudo systemctl enable tayno
sudo systemctl start tayno
sudo systemctl status tayno
```

Логи:

```bash
sudo journalctl -u tayno -f
```

## 8. Nginx

Скопируй конфиг:

```bash
sudo cp deploy/nginx/tayno.conf /etc/nginx/sites-available/tayno
sudo ln -s /etc/nginx/sites-available/tayno /etc/nginx/sites-enabled/tayno
```

Потом поправь в конфиге:

- `server_name tayno.example.com`
- путь `/srv/tayno`

Проверка и запуск:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

## 9. HTTPS

После того как домен уже смотрит на VPS:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d tayno.example.com -d www.tayno.example.com
```

## 10. Что проверить после деплоя

- открывается главная страница
- работают логин и регистрация
- грузятся аватары и вложения
- работают WebSocket-сообщения без постоянных reconnect
- открывается музыка
- письма на сброс пароля реально уходят

## 11. Что я советую не оставлять как есть

- не оставлять `SQLite` на проде
- не хранить `SECRET_KEY` по умолчанию
- не запускать `scripts/seed.py`, если не нужны демо-данные
- не открывать Gunicorn наружу; наружу должен смотреть только `Nginx`
