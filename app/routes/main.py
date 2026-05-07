import json
import os
from datetime import datetime

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import and_
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.forms import AdminEditUserNameForm, CommentForm, PostForm, SettingsForm
from app.models.chat import Chat, ChatMember, Message, MessageRead
from app.models.feed import Comment, CommentLike, Post
from app.models.social import FriendRequest, Friendship, Notification
from app.services.music_service import (
    MusicProviderError,
    get_music_catalog,
    get_profile_music_fallback,
    resolve_music_stream,
)
from app.models.user import User
from app.utils.helpers import ALLOWED_IMAGE_EXTENSIONS, allowed_file, save_upload

main_bp = Blueprint('main', __name__)

INFO_PAGES = {
    'about': {
        'title': 'О Tayno',
        'eyebrow': 'Tayno © 2026',
        'body': 'Tayno — это мессенджер и социальное пространство с чатами, лентой, сообществами, медиа и персональными профилями. Здесь можно переписываться, делиться музыкой, публиковать посты, собирать группы и вести свою медиа-страницу в одном интерфейсе.',
    },
    'terms': {
        'title': 'Условия использования',
        'eyebrow': 'Правила сервиса',
        'body': 'Используя Tayno, пользователь соглашается не публиковать вредоносный, противоправный или спам-контент, не выдавать себя за других людей и не нарушать приватность собеседников. Администрация сервиса может ограничить доступ к аккаунту при злоупотреблениях, массовом спаме и попытках обойти безопасность платформы.',
    },
    'privacy': {
        'title': 'Конфиденциальность',
        'eyebrow': 'Обработка данных',
        'body': 'Tayno хранит данные профиля, сообщений и пользовательских настроек только для работы основных функций сервиса: авторизации, ленты, чатов, сообществ и медиа. Пользователь сам управляет наполнением профиля, а публичность страницы определяется настройками аккаунта.',
    },
    'developers': {
        'title': 'Разработчикам',
        'eyebrow': 'Интеграции и развитие',
        'body': 'Tayno развивается как единый full-stack продукт с акцентом на живой интерфейс, работу сообществ, сообщения в реальном времени и встроенные медиа-сценарии. Эта страница может использоваться как отправная точка для внутренней документации, API-описаний, гайдов по UI и регламентов релиза.',
    },
    'english': {
        'title': 'English',
        'eyebrow': 'About Tayno',
        'body': 'Tayno is a messenger and social app with chats, communities, media sharing and personal profiles. This page acts as a working English entry point for the product until full localization is added across the entire interface.',
    },
}


def enrich_chat_for_view(chat):
    if chat.is_group:
        chat.display_title = chat.title or f'Группа #{chat.id}'
        chat.display_subtitle = 'Группа'
        chat.display_avatar = chat.avatar or 'default-avatar.svg'
        chat.display_profile_url = url_for('main.group_profile', group_id=chat.id)
        return chat

    other_member = next((m for m in chat.members if m.user_id != current_user.id), None)
    other_user = other_member.user if other_member else None
    if other_user:
        chat.display_title = other_user.full_name
        chat.display_subtitle = 'в сети' if other_user.is_online else f"заходил(а) {other_user.last_seen.strftime('%d.%m.%Y %H:%M')}"
        chat.display_avatar = other_user.avatar or 'default-avatar.svg'
        chat.display_profile_url = url_for('main.user_profile', user_id=other_user.id)
    else:
        # Legacy/broken private chat without second participant: hide from UI.
        return None
    return chat


def format_chat_message_preview(message):
    if not message:
        return 'Нет сообщений'
    if message.is_deleted:
        return 'Сообщение удалено'

    body = (message.body or '').strip()
    if body.startswith('[TRACK]') and body.endswith('[/TRACK]'):
        return 'Музыкальный трек'
    if body:
        compact = ' '.join(body.split())
        return f'{compact[:77]}...' if len(compact) > 80 else compact
    if message.attachment_type == 'image':
        return 'Фотография'
    if message.attachment:
        return 'Вложение'
    return 'Сообщение'


def format_chat_activity_time(value):
    if not value:
        return ''
    now = datetime.utcnow()
    if value.date() == now.date():
        return value.strftime('%H:%M')
    return value.strftime('%d.%m')


def normalize_repost_body(body):
    compact = ' '.join((body or '').split()).strip()
    prefix = 'репост:'
    while compact.casefold().startswith(prefix):
        compact = compact.split(':', 1)[1].strip() if ':' in compact else ''
    return compact


def build_post_preview(body):
    compact = ' '.join((body or '').split()).strip()
    normalized = normalize_repost_body(compact)
    if compact and compact != normalized:
        return f'Репост: {normalized}' if normalized else 'Репост'
    return normalized


def load_chats_for_view(user_id):
    last_message_sq = (
        db.session.query(
            Message.chat_id.label('chat_id'),
            db.func.max(Message.created_at).label('last_message_at'),
        )
        .group_by(Message.chat_id)
        .subquery()
    )

    chats = (
        Chat.query.options(joinedload(Chat.members).joinedload(ChatMember.user))
        .join(ChatMember)
        .filter(ChatMember.user_id == user_id)
        .outerjoin(last_message_sq, last_message_sq.c.chat_id == Chat.id)
        .order_by(db.func.coalesce(last_message_sq.c.last_message_at, Chat.created_at).desc())
        .all()
    )
    chats = [row for row in (enrich_chat_for_view(chat) for chat in chats) if row is not None]

    chat_ids = [chat.id for chat in chats]
    if not chat_ids:
        return chats

    latest_messages = {}
    message_rows = (
        Message.query.options(joinedload(Message.author))
        .filter(Message.chat_id.in_(chat_ids))
        .order_by(Message.chat_id.asc(), Message.created_at.desc())
        .all()
    )
    for row in message_rows:
        latest_messages.setdefault(row.chat_id, row)

    unread_rows = (
        db.session.query(Message.chat_id, db.func.count(Message.id))
        .outerjoin(
            MessageRead,
            and_(MessageRead.message_id == Message.id, MessageRead.user_id == user_id),
        )
        .filter(
            Message.chat_id.in_(chat_ids),
            Message.user_id != user_id,
            Message.is_deleted.is_(False),
            MessageRead.id.is_(None),
        )
        .group_by(Message.chat_id)
        .all()
    )
    unread_map = {chat_id: count for chat_id, count in unread_rows}

    for chat in chats:
        chat.last_message = latest_messages.get(chat.id)
        chat.last_message_preview = format_chat_message_preview(chat.last_message)
        last_activity = chat.last_message.created_at if chat.last_message else chat.created_at
        chat.display_last_message_time = format_chat_activity_time(last_activity)
        chat.unread_count = unread_map.get(chat.id, 0)

    return chats


def build_group_invite_url(group):
    if not group or not group.invite_code:
        return ''
    return url_for('chats.join_by_invite', invite_code=group.invite_code, _external=True)


def load_group_membership_set(user_id, groups):
    group_ids = [group.id for group in groups if group]
    if not group_ids:
        return set()
    rows = (
        ChatMember.query
        .filter(ChatMember.user_id == user_id, ChatMember.chat_id.in_(group_ids))
        .all()
    )
    return {row.chat_id for row in rows}


def load_user_groups_for_profile(user_id, limit=8):
    return (
        Chat.query.options(joinedload(Chat.members))
        .join(ChatMember)
        .filter(ChatMember.user_id == user_id, Chat.is_group.is_(True))
        .order_by(Chat.created_at.desc())
        .limit(limit)
        .all()
    )


def parse_track_payload(body):
    if not isinstance(body, str):
        return None
    if not body.startswith('[TRACK]') or not body.endswith('[/TRACK]'):
        return None

    try:
        payload = json.loads(body[7:-8])
    except Exception:
        return None

    if not isinstance(payload, dict):
        return None
    if not payload.get('title') or not payload.get('src'):
        return None
    return payload


def build_audio_library():
    audio_dir = os.path.join(current_app.static_folder, 'audio')
    covers_dir = os.path.join(audio_dir, 'covers')
    tracks = []
    if not os.path.isdir(audio_dir):
        return tracks

    for filename in sorted(os.listdir(audio_dir)):
        if not filename.lower().endswith('.mp3'):
            continue
        title = os.path.splitext(filename)[0].replace('_', ' ')
        base_name = os.path.splitext(filename)[0]
        cover_url = ''
        for ext in ('jpg', 'jpeg', 'png', 'webp'):
            candidate = f'{base_name}.{ext}'
            if os.path.isfile(os.path.join(covers_dir, candidate)):
                cover_url = url_for('static', filename=f'audio/covers/{candidate}')
                break
        tracks.append(
            {
                'title': title,
                'src': url_for('static', filename=f'audio/{filename}'),
                'cover': cover_url,
                'duration': '',
                'kind': 'Локальный трек Tayno',
            }
        )
    return tracks


def load_archived_post_ids(user):
    if not user:
        return set()
    raw = (user.settings or {}).get('archived_post_ids') or []
    archived_ids = set()
    for value in raw:
        try:
            archived_ids.add(int(value))
        except (TypeError, ValueError):
            continue
    return archived_ids


def build_profile_media(user, is_own_profile):
    photos = []
    seen_photo_src = set()

    def push_photo(src, title, meta):
        if not src or src in seen_photo_src:
            return
        seen_photo_src.add(src)
        photos.append({'src': src, 'title': title, 'meta': meta})

    avatar_name = user.avatar or 'default-avatar.svg'
    push_photo(
        url_for('static', filename=f'uploads/{avatar_name}'),
        'Аватар профиля',
        'Основное фото профиля',
    )

    cover_name = (user.settings or {}).get('profile_cover') if user.settings else None
    if cover_name:
        push_photo(
            url_for('static', filename=f'uploads/{cover_name}'),
            'Обложка профиля',
            'Обложка страницы',
        )

    photo_posts = (
        Post.query
        .filter(Post.author_id == user.id, Post.image.isnot(None))
        .order_by(Post.created_at.desc())
        .limit(24)
        .all()
    )
    for post in photo_posts:
        push_photo(
            url_for('static', filename=f'uploads/{post.image}'),
            post.body[:80] if post.body else 'Фото из поста',
            post.created_at.strftime('%d.%m.%Y %H:%M'),
        )

    image_messages = (
        Message.query
        .filter_by(user_id=user.id, attachment_type='image', is_deleted=False)
        .order_by(Message.created_at.desc())
        .limit(24)
        .all()
    )
    for message in image_messages:
        if not message.attachment:
            continue
        push_photo(
            url_for('static', filename=f'uploads/{message.attachment}'),
            message.body[:80] if message.body else 'Фото из диалога',
            message.created_at.strftime('%d.%m.%Y %H:%M'),
        )

    videos = []
    video_exts = {'mp4', 'mov', 'avi', 'webm', 'm4v'}
    file_messages = (
        Message.query
        .filter_by(user_id=user.id, attachment_type='file', is_deleted=False)
        .order_by(Message.created_at.desc())
        .limit(24)
        .all()
    )
    for message in file_messages:
        if not message.attachment or '.' not in message.attachment:
            continue
        ext = message.attachment.rsplit('.', 1)[1].lower()
        if ext not in video_exts:
            continue
        videos.append(
            {
                'src': url_for('static', filename=f'uploads/{message.attachment}'),
                'title': message.body[:80] if message.body else f'Видео ({ext.upper()})',
                'meta': message.created_at.strftime('%d.%m.%Y %H:%M'),
            }
        )

    music = []
    seen_track_src = set()
    track_messages = (
        Message.query
        .filter_by(user_id=user.id, attachment_type='track', is_deleted=False)
        .order_by(Message.created_at.desc())
        .limit(30)
        .all()
    )
    for message in track_messages:
        payload = parse_track_payload(message.body)
        if not payload:
            continue
        src = payload.get('src')
        if not src or src in seen_track_src:
            continue
        seen_track_src.add(src)
        music.append(
            {
                'title': payload.get('title') or 'Трек',
                'src': src,
                'cover': payload.get('cover') or '',
                'duration': payload.get('duration') or '',
                'kind': f"Поделился {message.created_at.strftime('%d.%m.%Y')}",
            }
        )

    if is_own_profile and not music:
        music = get_profile_music_fallback()

    return {
        'music': music,
        'photos': photos,
        'videos': videos,
    }


def load_profile_posts(profile_user, viewer, post_view, is_own_profile, focus_post_id=None):
    archived_post_ids = load_archived_post_ids(profile_user) if is_own_profile else set()
    posts = (
        Post.query
        .filter_by(author_id=profile_user.id, group_id=None)
        .order_by(Post.created_at.desc())
        .limit(80)
        .all()
    )

    if focus_post_id and all(post.id != focus_post_id for post in posts):
        focused_post = (
            Post.query
            .filter_by(id=focus_post_id, author_id=profile_user.id, group_id=None)
            .first()
        )
        if focused_post:
            posts = [focused_post, *posts]

    if is_own_profile:
        visible_posts = [post for post in posts if post.id not in archived_post_ids]
        archived_posts = [post for post in posts if post.id in archived_post_ids]
    else:
        visible_posts = posts
        archived_posts = []

    if post_view == 'mine':
        filtered = [
            post for post in visible_posts
            if not (post.body or '').strip().startswith('Репост:')
        ]
    elif post_view == 'archive' and is_own_profile:
        filtered = archived_posts
    else:
        filtered = visible_posts

    return filtered, archived_post_ids


@main_bp.route('/')
@login_required
def index():
    friend_ids = db.session.query(Friendship.friend_id).filter_by(user_id=current_user.id).subquery()
    friends = User.query.filter(User.id.in_(friend_ids)).order_by(User.is_online.desc(), User.username.asc()).all()

    pending_requests = FriendRequest.query.filter_by(receiver_id=current_user.id).all()
    notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(20)
        .all()
    )

    chats = load_chats_for_view(current_user.id)
    return render_template(
        'main/messenger.html',
        friends=friends,
        pending_requests=pending_requests,
        notifications=notifications,
        chats=chats,
    )


@main_bp.route('/messages')
@login_required
def messages():
    return index()


@main_bp.route('/music')
@login_required
def music():
    query = (request.args.get('q') or '').strip()
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except (TypeError, ValueError):
        page = 1

    music_state = get_music_catalog(query=query, page=page, limit=30)
    return render_template(
        'main/music.html',
        music_state=music_state,
        music_tracks=music_state.get('tracks', []),
        music_query=query,
        music_page=page,
    )


@main_bp.route('/music/stream/<int:track_id>')
@login_required
def music_stream(track_id):
    try:
        stream_url = resolve_music_stream(track_id)
    except MusicProviderError:
        abort(503)
    return redirect(stream_url)


@main_bp.route('/profile/view')
@login_required
def profile():
    media_view = (request.args.get('media') or 'music').strip().lower()
    post_view = (request.args.get('posts') or 'all').strip().lower()
    focus_post_id = request.args.get('focus_post', type=int)
    if media_view not in {'music', 'photos', 'videos'}:
        media_view = 'music'
    if post_view not in {'all', 'mine', 'archive'}:
        post_view = 'all'

    friend_ids = db.session.query(Friendship.friend_id).filter_by(user_id=current_user.id).subquery()
    friends = User.query.filter(User.id.in_(friend_ids)).order_by(User.is_online.desc(), User.username.asc()).all()
    posts, archived_post_ids = load_profile_posts(current_user, current_user, post_view, True, focus_post_id=focus_post_id)
    media = build_profile_media(current_user, True)
    subscriptions_groups = load_user_groups_for_profile(current_user.id)
    liked_comment_ids = {
        row[0] for row in db.session.query(CommentLike.comment_id).filter_by(user_id=current_user.id).all()
    }
    return render_template(
        'main/profile_view.html',
        profile_user=current_user,
        friends=friends,
        posts=posts,
        is_own_profile=True,
        subscriptions_groups=subscriptions_groups,
        liked_comment_ids=liked_comment_ids,
        media_view=media_view,
        post_view=post_view,
        profile_media=media,
        archived_post_ids=archived_post_ids,
    )


@main_bp.route('/profile/cover', methods=['POST'])
@login_required
def upload_profile_cover():
    uploaded_cover = request.files.get('cover')
    if not uploaded_cover or not uploaded_cover.filename:
        flash('Файл обложки не выбран.', 'warning')
        return redirect(url_for('main.profile'))

    if not allowed_file(uploaded_cover.filename, ALLOWED_IMAGE_EXTENSIONS):
        flash('Недопустимый формат обложки. Используйте JPG/PNG/WEBP/GIF.', 'danger')
        return redirect(url_for('main.profile'))

    cover_name = save_upload(uploaded_cover, current_app.config['UPLOAD_FOLDER'])
    settings = dict(current_user.settings or {})
    settings['profile_cover'] = cover_name
    current_user.settings = settings
    db.session.commit()

    flash('Обложка профиля обновлена.', 'success')
    return redirect(url_for('main.profile'))


@main_bp.route('/profile/post', methods=['POST'])
@login_required
def create_profile_post():
    body = (request.form.get('body') or '').strip()
    image_file = request.files.get('image')
    image_name = None

    if image_file and image_file.filename:
        if not allowed_file(image_file.filename, ALLOWED_IMAGE_EXTENSIONS):
            flash('Неверный формат изображения.', 'danger')
            return redirect(url_for('main.profile'))
        image_name = save_upload(image_file, current_app.config['UPLOAD_FOLDER'])

    if not body and not image_name:
        flash('Пост не может быть пустым.', 'warning')
        return redirect(url_for('main.profile'))

    post = Post(author_id=current_user.id, body=body or '', image=image_name)
    db.session.add(post)
    db.session.commit()
    flash('Пост опубликован.', 'success')
    return redirect(url_for('main.profile'))


@main_bp.route('/profile/post/<int:post_id>/archive', methods=['POST'])
@login_required
def archive_profile_post(post_id):
    post = Post.query.get_or_404(post_id)
    if post.author_id != current_user.id:
        flash('Нельзя архивировать чужой пост.', 'danger')
        return redirect(request.referrer or url_for('main.profile'))

    settings = dict(current_user.settings or {})
    archived_ids = load_archived_post_ids(current_user)
    archived_ids.add(post.id)
    settings['archived_post_ids'] = sorted(archived_ids)
    current_user.settings = settings
    db.session.commit()
    flash('Пост отправлен в архив.', 'info')
    return redirect(request.referrer or url_for('main.profile', posts='archive'))


@main_bp.route('/profile/post/<int:post_id>/restore', methods=['POST'])
@login_required
def restore_profile_post(post_id):
    post = Post.query.get_or_404(post_id)
    if post.author_id != current_user.id:
        flash('Нельзя восстановить чужой пост.', 'danger')
        return redirect(request.referrer or url_for('main.profile'))

    settings = dict(current_user.settings or {})
    archived_ids = load_archived_post_ids(current_user)
    archived_ids.discard(post.id)
    settings['archived_post_ids'] = sorted(archived_ids)
    current_user.settings = settings
    db.session.commit()
    flash('Пост возвращен в профиль.', 'success')
    return redirect(request.referrer or url_for('main.profile'))


@main_bp.route('/profile/<int:user_id>')
@login_required
def user_profile(user_id):
    user = User.query.get_or_404(user_id)
    media_view = (request.args.get('media') or 'music').strip().lower()
    post_view = (request.args.get('posts') or 'all').strip().lower()
    focus_post_id = request.args.get('focus_post', type=int)
    if media_view not in {'music', 'photos', 'videos'}:
        media_view = 'music'
    if post_view not in {'all', 'mine'}:
        post_view = 'all'
    friend_ids = db.session.query(Friendship.friend_id).filter_by(user_id=user.id).subquery()
    friends = User.query.filter(User.id.in_(friend_ids)).order_by(User.is_online.desc(), User.username.asc()).all()
    posts, archived_post_ids = load_profile_posts(user, current_user, post_view, False, focus_post_id=focus_post_id)
    media = build_profile_media(user, False)
    subscriptions_groups = load_user_groups_for_profile(user.id)
    liked_comment_ids = {
        row[0] for row in db.session.query(CommentLike.comment_id).filter_by(user_id=current_user.id).all()
    }
    return render_template(
        'main/profile_view.html',
        profile_user=user,
        friends=friends,
        posts=posts,
        is_own_profile=(user.id == current_user.id),
        subscriptions_groups=subscriptions_groups,
        liked_comment_ids=liked_comment_ids,
        media_view=media_view,
        post_view=post_view,
        profile_media=media,
        archived_post_ids=archived_post_ids,
    )


@main_bp.route('/group/<int:group_id>', methods=['GET', 'POST'])
@login_required
def group_profile(group_id):
    group = (
        Chat.query.options(joinedload(Chat.members).joinedload(ChatMember.user))
        .filter_by(id=group_id, is_group=True)
        .first_or_404()
    )
    membership = ChatMember.query.filter_by(chat_id=group.id, user_id=current_user.id).first()
    can_publish_posts = bool(membership and membership.role in ['owner', 'admin'])
    post_form = PostForm()

    if can_publish_posts and post_form.validate_on_submit():
        image_name = None
        if post_form.image.data and post_form.image.data.filename:
            if not allowed_file(post_form.image.data.filename, ALLOWED_IMAGE_EXTENSIONS):
                flash('Неверный формат изображения.', 'danger')
                return redirect(url_for('main.group_profile', group_id=group.id))
            image_name = save_upload(post_form.image.data, current_app.config['UPLOAD_FOLDER'])

        post = Post(
            author_id=current_user.id,
            group_id=group.id,
            body=post_form.body.data or '',
            image=image_name,
        )
        db.session.add(post)
        db.session.commit()
        flash('Пост сообщества опубликован.', 'success')
        return redirect(url_for('main.group_profile', group_id=group.id))
    elif request.method == 'POST' and request.form.get('group_post_form') == '1':
        if not can_publish_posts:
            flash('Публиковать посты в сообществе могут только администраторы и владелец.', 'warning')
        else:
            errors = [message for messages in post_form.errors.values() for message in messages]
            if errors:
                flash(' '.join(errors), 'warning')
        return redirect(url_for('main.group_profile', group_id=group.id))

    owner = next((member for member in group.members if member.role == 'owner'), None)
    members = sorted(
        group.members,
        key=lambda member: (
            0 if member.role == 'owner' else 1 if member.role == 'admin' else 2,
            (member.user.full_name if member.user else '').lower(),
        ),
    )
    recent_messages = (
        Message.query.options(joinedload(Message.author))
        .filter_by(chat_id=group.id)
        .order_by(Message.created_at.desc())
        .limit(8)
        .all()
    )
    group_posts = (
        Post.query.options(
            joinedload(Post.author),
            joinedload(Post.comments).joinedload(Comment.author),
            joinedload(Post.likes),
        )
        .filter_by(group_id=group.id)
        .order_by(Post.created_at.desc())
        .limit(20)
        .all()
    )
    liked_comment_ids = {
        row[0] for row in db.session.query(CommentLike.comment_id).filter_by(user_id=current_user.id).all()
    }
    comment_form = CommentForm()

    friend_ids = db.session.query(Friendship.friend_id).filter_by(user_id=current_user.id).subquery()
    member_user_ids = [member.user_id for member in group.members]
    invite_candidates = []
    if membership and membership.role in ['owner', 'admin']:
        invite_candidates = (
            User.query
            .filter(User.id.in_(friend_ids), ~User.id.in_(member_user_ids))
            .order_by(User.is_online.desc(), User.full_name.asc())
            .limit(12)
            .all()
        )

    return render_template(
        'main/group_profile.html',
        group=group,
        membership=membership,
        owner=owner,
        members=members,
        recent_messages=recent_messages,
        group_posts=group_posts,
        post_form=post_form,
        comment_form=comment_form,
        liked_comment_ids=liked_comment_ids,
        can_publish_posts=can_publish_posts,
        invite_candidates=invite_candidates,
        invite_url=build_group_invite_url(group),
    )


@main_bp.route('/search')
@login_required
def search():
    query = request.args.get('q', '').strip()
    search_type = request.args.get('type', 'all').strip().lower()

    users = []
    groups = []
    posts = []
    messages = []
    friend_ids_set = set()
    outgoing_request_ids = set()
    if query:
        users = User.query.filter(User.username.ilike(f'%{query}%') | User.full_name.ilike(f'%{query}%')).limit(20).all()
        groups = Chat.query.filter(Chat.is_group.is_(True), Chat.title.ilike(f'%{query}%')).limit(20).all()
        posts = (
            Post.query
            .filter(Post.group_id.is_(None), Post.body.ilike(f'%{query}%'))
            .order_by(Post.created_at.desc())
            .limit(20)
            .all()
        )
    else:
        users = User.query.order_by(User.is_online.desc(), User.full_name.asc()).limit(20).all()
        groups = Chat.query.filter(Chat.is_group.is_(True)).order_by(Chat.created_at.desc()).limit(20).all()
        posts = Post.query.filter(Post.group_id.is_(None)).order_by(Post.created_at.desc()).limit(20).all()

    for post in posts:
        post.search_preview = build_post_preview(post.body)

    own_archived_post_ids = load_archived_post_ids(current_user)

    if users:
        friend_ids_set = {row[0] for row in db.session.query(Friendship.friend_id).filter_by(user_id=current_user.id).all()}
        outgoing_request_ids = {row[0] for row in db.session.query(FriendRequest.receiver_id).filter_by(sender_id=current_user.id).all()}
    group_membership_set = load_group_membership_set(current_user.id, groups)

    if search_type == 'people':
        groups = []
        posts = []
        messages = []
    elif search_type == 'posts':
        users = []
        groups = []
        messages = []
    elif search_type == 'groups':
        users = []
        posts = []
        messages = []
    elif search_type not in {'all', 'people', 'posts', 'groups'}:
        search_type = 'all'

    for post in posts:
        if post.author_id == current_user.id:
            if post.id in own_archived_post_ids:
                post.search_url = url_for('main.profile', posts='archive', focus_post=post.id) + f'#post-{post.id}'
            else:
                post.search_url = url_for('main.profile', focus_post=post.id) + f'#post-{post.id}'
        else:
            post.search_url = url_for('main.user_profile', user_id=post.author_id, focus_post=post.id) + f'#post-{post.id}'

    return render_template(
        'main/search.html',
        query=query,
        search_type=search_type,
        users=users,
        groups=groups,
        posts=posts,
        messages=messages,
        friend_ids_set=friend_ids_set,
        outgoing_request_ids=outgoing_request_ids,
        group_membership_set=group_membership_set,
    )


@main_bp.route('/post/<int:post_id>')
@login_required
def open_post(post_id):
    post = Post.query.filter_by(id=post_id, group_id=None).first_or_404()

    if post.author_id == current_user.id:
        archived_post_ids = load_archived_post_ids(current_user)
        if post.id in archived_post_ids:
            target = url_for('main.profile', posts='archive', focus_post=post.id)
        else:
            target = url_for('main.profile', focus_post=post.id)
    else:
        target = url_for('main.user_profile', user_id=post.author_id, focus_post=post.id)

    return redirect(f'{target}#post-{post.id}')


@main_bp.route('/admin/user/<int:user_id>/edit-name', methods=['GET', 'POST'])
@login_required
def admin_edit_user_name(user_id):
    if not current_user.is_admin:
        abort(403)

    user = User.query.get_or_404(user_id)
    form = AdminEditUserNameForm(obj=user)

    if form.validate_on_submit():
        user.full_name = (form.full_name.data or '').strip()
        db.session.commit()
        flash('Имя профиля обновлено.', 'success')
        return redirect(url_for('main.user_profile', user_id=user.id))

    return render_template('main/admin_edit_user_name.html', form=form, target_user=user)


@main_bp.route('/search/suggest')
@login_required
def search_suggest():
    query = request.args.get('q', '').strip()
    if query:
        users = (
            User.query
            .filter(User.id != current_user.id)
            .filter(User.username.ilike(f'%{query}%') | User.full_name.ilike(f'%{query}%'))
            .limit(5)
            .all()
        )
        groups = Chat.query.filter(Chat.is_group.is_(True), Chat.title.ilike(f'%{query}%')).limit(5).all()
    else:
        users = (
            User.query
            .filter(User.id != current_user.id)
            .order_by(User.is_online.desc(), User.full_name.asc())
            .limit(5)
            .all()
        )
        groups = Chat.query.filter(Chat.is_group.is_(True)).order_by(Chat.created_at.desc()).limit(5).all()

    return jsonify(
        {
            'users': [
                {
                    'id': user.id,
                    'name': user.full_name,
                    'avatar': url_for('static', filename=f"uploads/{user.avatar or 'default-avatar.svg'}"),
                    'subtitle': user.status or f"@{user.username}",
                    'profile_url': url_for('main.user_profile', user_id=user.id),
                }
                for user in users
            ],
            'groups': [
                {
                    'id': group.id,
                    'title': group.title or f'Группа #{group.id}',
                    'avatar': url_for('static', filename=f"uploads/{group.avatar or 'default-avatar.svg'}"),
                    'members_count': len(group.members),
                    'profile_url': url_for('main.group_profile', group_id=group.id),
                }
                for group in groups
            ],
        }
    )


@main_bp.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    form = SettingsForm(data=current_user.settings or {})
    if form.validate_on_submit():
        allowed_themes = ['light', 'dark', 'black-white', 'white-black']
        current_user.settings = {
            **(current_user.settings or {}),
            'privacy_profile_public': form.privacy_profile_public.data,
            'appearance_theme': form.appearance_theme.data if form.appearance_theme.data in allowed_themes else 'light',
            'notifications_enabled': form.notifications_enabled.data,
        }
        db.session.commit()
        flash('Настройки сохранены.', 'success')
        return redirect(url_for('main.settings'))

    return render_template('main/settings.html', form=form)


@main_bp.route('/notifications/read/<int:notification_id>', methods=['POST'])
@login_required
def read_notification(notification_id):
    notification = Notification.query.get_or_404(notification_id)
    if notification.user_id == current_user.id:
        notification.is_read = True
        db.session.commit()
    return ('', 204)


@main_bp.route('/info/<string:slug>')
def info_page(slug):
    page = INFO_PAGES.get((slug or '').strip().lower())
    if not page:
        abort(404)
    return render_template('main/info_page.html', page=page)
