# -*- coding: utf-8 -*-
import os

from flask import Flask
from flask_login import current_user
from sqlalchemy import inspect, text

from config import Config
from .extensions import bcrypt, csrf, db, login_manager, migrate, socketio
from .services.music_service import get_player_playlist


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    bcrypt.init_app(app)
    socketio.init_app(app)

    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'warning'

    from .models import chat, feed, social, user  # noqa: F401
    from .routes.auth import auth_bp
    from .routes.chats import chats_bp
    from .routes.feed import feed_bp
    from .routes.friends import friends_bp
    from .routes.main import main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(friends_bp, url_prefix='/friends')
    app.register_blueprint(chats_bp, url_prefix='/chats')
    app.register_blueprint(feed_bp, url_prefix='/feed')

    @app.context_processor
    def inject_audio_playlist():
        if not current_user.is_authenticated:
            return {
                'max_audio_playlist': [],
                'apple_music_config': {
                    'enabled': False,
                    'developerToken': '',
                    'storefront': app.config.get('APPLE_MUSIC_STOREFRONT', 'us'),
                    'appName': app.config.get('APPLE_MUSIC_APP_NAME', 'Tayno'),
                    'appBuild': app.config.get('APPLE_MUSIC_APP_BUILD', '1.0'),
                },
            }
        return {
            'max_audio_playlist': get_player_playlist(),
            'apple_music_config': {
                'enabled': bool(app.config.get('APPLE_MUSIC_DEVELOPER_TOKEN')),
                'developerToken': app.config.get('APPLE_MUSIC_DEVELOPER_TOKEN', ''),
                'storefront': app.config.get('APPLE_MUSIC_STOREFRONT', 'us'),
                'appName': app.config.get('APPLE_MUSIC_APP_NAME', 'Tayno'),
                'appBuild': app.config.get('APPLE_MUSIC_APP_BUILD', '1.0'),
            },
        }

    # Development convenience: ensure DB tables exist on first run.
    with app.app_context():
        db.create_all()
        # Lightweight auto-upgrade for SQLite: add columns introduced after first run.
        try:
            inspector = inspect(db.engine)
            if 'comment' in inspector.get_table_names():
                columns = {col['name'] for col in inspector.get_columns('comment')}
                if 'parent_id' not in columns and db.engine.dialect.name == 'sqlite':
                    db.session.execute(text('ALTER TABLE comment ADD COLUMN parent_id INTEGER'))
                    db.session.commit()
            if 'chat' in inspector.get_table_names():
                columns = {col['name'] for col in inspector.get_columns('chat')}
                if 'description' not in columns and db.engine.dialect.name == 'sqlite':
                    db.session.execute(text("ALTER TABLE chat ADD COLUMN description TEXT DEFAULT ''"))
                    db.session.commit()
            if 'story' in inspector.get_table_names():
                columns = {col['name'] for col in inspector.get_columns('story')}
                if 'original_story_id' not in columns and db.engine.dialect.name == 'sqlite':
                    db.session.execute(text('ALTER TABLE story ADD COLUMN original_story_id INTEGER'))
                    db.session.commit()
                if 'media_type' not in columns and db.engine.dialect.name == 'sqlite':
                    db.session.execute(text("ALTER TABLE story ADD COLUMN media_type TEXT DEFAULT 'image'"))
                    db.session.commit()
                if db.engine.dialect.name == 'sqlite':
                    db.session.execute(
                        text(
                            "CREATE UNIQUE INDEX IF NOT EXISTS ux_story_repost_per_user "
                            "ON story (author_id, original_story_id) WHERE original_story_id IS NOT NULL"
                        )
                    )
                    db.session.commit()
            if 'post' in inspector.get_table_names():
                columns = {col['name'] for col in inspector.get_columns('post')}
                if 'group_id' not in columns and db.engine.dialect.name == 'sqlite':
                    db.session.execute(text('ALTER TABLE post ADD COLUMN group_id INTEGER'))
                    db.session.commit()
        except Exception:
            db.session.rollback()

    return app


from .extensions import socketio  # noqa: E402,F401
