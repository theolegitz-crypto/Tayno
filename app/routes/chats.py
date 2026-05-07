# -*- coding: utf-8 -*-
import json
import re
from datetime import datetime

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_socketio import emit, join_room
from sqlalchemy.orm import joinedload

from app.extensions import db, socketio
from app.forms import GroupForm, MessageForm
from app.models.chat import Chat, ChatMember, Message, MessageRead
from app.models.social import Notification
from app.models.user import User
from app.services.chat_service import create_group_chat, get_or_create_private_chat, is_user_in_chat
from app.utils.helpers import ALLOWED_MEDIA_EXTENSIONS, allowed_file, save_upload

chats_bp = Blueprint('chats', __name__)


def message_to_dict(message):
    return {
        'id': message.id,
        'chat_id': message.chat_id,
        'user_id': message.user_id,
        'username': message.author.username,
        'author_name': message.author.full_name,
        'author_profile_url': url_for('main.user_profile', user_id=message.author.id),
        'avatar': message.author.avatar,
        'body': message.body,
        'attachment': message.attachment,
        'attachment_type': message.attachment_type,
        'created_at': message.created_at.isoformat(),
        'edited_at': message.edited_at.isoformat() if message.edited_at else None,
        'is_deleted': message.is_deleted,
        'is_pinned': message.is_pinned,
    }


def chat_display_title(chat, viewer_id=None):
    if chat.is_group:
        return chat.title or f'Группа #{chat.id}'
    if viewer_id is not None:
        member = next((row for row in chat.members if row.user_id != viewer_id), None)
        if member and member.user:
            return member.user.full_name
        return None
    return chat.title or f'Личный чат #{chat.id}'


@chats_bp.route('/private/<int:user_id>', methods=['POST'])
@login_required
def private_chat(user_id):
    if user_id == current_user.id:
        flash('Нельзя открыть личный чат с самим собой.', 'warning')
        return redirect(url_for('main.messages'))
    target = User.query.get_or_404(user_id)
    chat = get_or_create_private_chat(current_user.id, target.id)
    return redirect(url_for('main.messages', chat_id=chat.id))


@chats_bp.route('/group/create', methods=['GET', 'POST'])
@login_required
def create_group():
    form = GroupForm()
    if form.validate_on_submit():
        avatar_name = None
        if form.avatar.data and form.avatar.data.filename:
            avatar_name = save_upload(form.avatar.data, current_app.config['UPLOAD_FOLDER'])

        chat = create_group_chat(
            current_user.id,
            form.title.data.strip(),
            description=(form.description.data or '').strip(),
            avatar=avatar_name,
        )
        flash('Сообщество создано. Можно сразу открыть чат или пригласить участников.', 'success')
        return redirect(url_for('main.group_profile', group_id=chat.id))

    return render_template('chats/group_create.html', form=form)


@chats_bp.route('/group/invite/<int:chat_id>/<int:user_id>', methods=['POST'])
@login_required
def invite_to_group(chat_id, user_id):
    member = ChatMember.query.filter_by(chat_id=chat_id, user_id=current_user.id).first_or_404()
    if member.role not in ['owner', 'admin']:
        abort(403)

    chat = Chat.query.get_or_404(chat_id)
    if not chat.is_group:
        abort(400)
    if user_id == current_user.id:
        flash('Вы уже состоите в этом сообществе.', 'info')
        return redirect(url_for('main.group_profile', group_id=chat.id))

    User.query.get_or_404(user_id)

    existing = ChatMember.query.filter_by(chat_id=chat.id, user_id=user_id).first()
    if not existing:
        if ChatMember.query.filter_by(chat_id=chat.id).count() >= 500:
            flash('Достигнут лимит участников группы (500).', 'danger')
            return redirect(url_for('main.group_profile', group_id=chat.id))
        db.session.add(ChatMember(chat_id=chat.id, user_id=user_id, role='member'))
        db.session.add(
            Notification(
                user_id=user_id,
                actor_id=current_user.id,
                type='group_invite',
                payload={'chat_id': chat.id, 'message': f'Вас пригласили в группу {chat.title}'},
            )
        )
        db.session.commit()
        
        socketio.emit('new_notification', {
            'type': 'group_invite',
            'message': f'Вас пригласили в группу {chat.title}',
            'chat_id': chat.id
        }, room=f'user_{user_id}')
        flash('Участник добавлен в сообщество.', 'success')
    else:
        flash('Пользователь уже состоит в сообществе.', 'info')

    return redirect(url_for('main.group_profile', group_id=chat.id))


@chats_bp.route('/join/<string:invite_code>', methods=['GET'])
@login_required
def join_by_invite(invite_code):
    chat = Chat.query.filter_by(invite_code=invite_code, is_group=True).first_or_404()
    existing = ChatMember.query.filter_by(chat_id=chat.id, user_id=current_user.id).first()
    if not existing:
        if ChatMember.query.filter_by(chat_id=chat.id).count() >= 500:
            flash('Достигнут лимит участников группы (500).', 'danger')
            return redirect(url_for('main.group_profile', group_id=chat.id))
        db.session.add(ChatMember(chat_id=chat.id, user_id=current_user.id, role='member'))
        db.session.commit()
        flash('Вы вступили в сообщество.', 'success')
    else:
        flash('Вы уже состоите в этом сообществе.', 'info')

    return redirect(url_for('main.messages', chat_id=chat.id))


@chats_bp.route('/group/<int:chat_id>/leave', methods=['POST'])
@login_required
def leave_group(chat_id):
    chat = Chat.query.filter_by(id=chat_id, is_group=True).first_or_404()
    membership = ChatMember.query.filter_by(chat_id=chat.id, user_id=current_user.id).first_or_404()

    other_members = (
        ChatMember.query
        .filter(ChatMember.chat_id == chat.id, ChatMember.user_id != current_user.id)
        .order_by(
            db.case(
                (ChatMember.role == 'admin', 0),
                else_=1,
            ),
            ChatMember.joined_at.asc(),
        )
        .all()
    )

    if membership.role == 'owner':
        if other_members:
            other_members[0].role = 'owner'
        else:
            db.session.delete(chat)
            db.session.commit()
            flash('Сообщество удалено, потому что вы были последним участником.', 'info')
            return redirect(url_for('main.messages'))

    db.session.delete(membership)
    db.session.commit()
    flash('Вы вышли из сообщества.', 'info')
    return redirect(url_for('main.messages'))


@chats_bp.route('/messages/<int:chat_id>', methods=['GET'])
@login_required
def messages(chat_id):
    if not is_user_in_chat(current_user.id, chat_id):
        abort(403)

    rows = Message.query.options(joinedload(Message.author)).filter_by(chat_id=chat_id).order_by(Message.created_at.asc()).all()
    return jsonify([message_to_dict(row) for row in rows])


@chats_bp.route('/share/targets', methods=['GET'])
@login_required
def share_targets():
    rows = (
        Chat.query.options(joinedload(Chat.members).joinedload(ChatMember.user))
        .join(ChatMember)
        .filter(ChatMember.user_id == current_user.id)
        .order_by(Chat.created_at.desc())
        .all()
    )
    payload = []
    for row in rows:
        title = chat_display_title(row, current_user.id)
        if not title:
            continue
        payload.append(
            {
                'id': row.id,
                'title': title,
                'is_group': row.is_group,
                'avatar': row.avatar,
            }
        )
    return jsonify(payload)


@chats_bp.route('/share-track', methods=['POST'])
@login_required
def share_track():
    data = request.get_json(silent=True) or {}
    title = (data.get('title') or '').strip()
    src = (data.get('src') or '').strip()
    cover = (data.get('cover') or '').strip()
    duration = (data.get('duration') or '').strip()
    kind = (data.get('kind') or '').strip()
    artist = (data.get('artist') or '').strip()
    provider = (data.get('provider') or '').strip()
    external_id = (data.get('external_id') or data.get('externalId') or '').strip()
    chat_ids_raw = data.get('chat_ids') or []

    if not title or not src:
        return jsonify({'error': 'Трек не передан'}), 400
    is_local_track = src.startswith('/static/audio/')
    is_internal_stream = src.startswith('/music/stream/')
    is_apple_music_track = provider == 'applemusic' and bool(external_id) and (
        src.startswith('https://music.apple.com/')
        or src.startswith('https://audio-ssl.itunes.apple.com/')
        or src.startswith('https://audio-ssl.itunes.apple.com')
    )
    if not (is_local_track or is_internal_stream or is_apple_music_track):
        return jsonify({'error': 'Недопустимый источник трека'}), 400

    chat_ids = []
    for value in chat_ids_raw:
        try:
            chat_ids.append(int(value))
        except (TypeError, ValueError):
            continue
    chat_ids = list(dict.fromkeys(chat_ids))
    if not chat_ids:
        return jsonify({'error': 'Выберите хотя бы один чат'}), 400

    payload = {
        'title': title,
        'src': src,
        'cover': cover,
        'duration': duration,
        'kind': kind,
        'artist': artist,
        'provider': provider,
        'external_id': external_id,
    }
    body = f"[TRACK]{json.dumps(payload, ensure_ascii=False)}[/TRACK]"

    delivered = []
    for chat_id in chat_ids:
        if not is_user_in_chat(current_user.id, chat_id):
            continue

        message = Message(
            chat_id=chat_id,
            user_id=current_user.id,
            body=body,
            attachment_type='track',
        )
        db.session.add(message)
        db.session.flush()

        socketio.emit('new_message', message_to_dict(message), room=f'chat_{chat_id}')

        recipients = ChatMember.query.filter(ChatMember.chat_id == chat_id, ChatMember.user_id != current_user.id).all()
        for member in recipients:
            db.session.add(
                Notification(
                    user_id=member.user_id,
                    actor_id=current_user.id,
                    type='new_message',
                    payload={'chat_id': chat_id, 'message': f'{current_user.username} поделился треком'},
                )
            )
            socketio.emit('new_notification', {'type': 'new_message', 'chat_id': chat_id}, room=f'user_{member.user_id}')

        delivered.append(chat_id)

    if not delivered:
        db.session.rollback()
        return jsonify({'error': 'Нет доступа к выбранным чатам'}), 403

    db.session.commit()
    return jsonify({'ok': True, 'delivered': delivered})


@chats_bp.route('/share-messages', methods=['POST'])
@login_required
def share_messages():
    data = request.get_json(silent=True) or {}
    source_chat_id = int(data.get('source_chat_id') or 0)
    message_ids_raw = data.get('message_ids') or []
    target_chat_ids_raw = data.get('target_chat_ids') or []

    if source_chat_id <= 0 or not is_user_in_chat(current_user.id, source_chat_id):
        return jsonify({'error': 'Нет доступа к исходному чату'}), 403

    message_ids = []
    for value in message_ids_raw:
        try:
            message_ids.append(int(value))
        except (TypeError, ValueError):
            continue
    message_ids = list(dict.fromkeys(message_ids))
    if not message_ids:
        return jsonify({'error': 'Сообщения не выбраны'}), 400

    target_chat_ids = []
    for value in target_chat_ids_raw:
        try:
            target_chat_ids.append(int(value))
        except (TypeError, ValueError):
            continue
    target_chat_ids = list(dict.fromkeys(target_chat_ids))
    if not target_chat_ids:
        return jsonify({'error': 'Выберите диалог для пересылки'}), 400

    source_messages = (
        Message.query.options(joinedload(Message.author))
        .filter(Message.chat_id == source_chat_id, Message.id.in_(message_ids))
        .order_by(Message.created_at.asc())
        .all()
    )
    if not source_messages:
        return jsonify({'error': 'Сообщения не найдены'}), 404

    delivered = []
    for target_chat_id in target_chat_ids:
        if not is_user_in_chat(current_user.id, target_chat_id):
            continue

        for source in source_messages:
            body = source.body or ''
            if body and not body.startswith('[TRACK]'):
                body = f'Переслано: {body}'

            copied = Message(
                chat_id=target_chat_id,
                user_id=current_user.id,
                body=body,
                attachment=source.attachment,
                attachment_type=source.attachment_type,
            )
            db.session.add(copied)
            db.session.flush()
            socketio.emit('new_message', message_to_dict(copied), room=f'chat_{target_chat_id}')

        recipients = ChatMember.query.filter(
            ChatMember.chat_id == target_chat_id,
            ChatMember.user_id != current_user.id
        ).all()
        for member in recipients:
            db.session.add(
                Notification(
                    user_id=member.user_id,
                    actor_id=current_user.id,
                    type='new_message',
                    payload={'chat_id': target_chat_id, 'message': 'Вам переслали сообщения'},
                )
            )
            socketio.emit('new_notification', {'type': 'new_message', 'chat_id': target_chat_id}, room=f'user_{member.user_id}')

        delivered.append(target_chat_id)

    if not delivered:
        db.session.rollback()
        return jsonify({'error': 'Нет доступа к выбранным чатам'}), 403

    db.session.commit()
    return jsonify({'ok': True, 'delivered': delivered})


@chats_bp.route('/message/<int:chat_id>', methods=['POST'])
@login_required
def send_message(chat_id):
    if not is_user_in_chat(current_user.id, chat_id):
        abort(403)

    form = MessageForm()
    if not form.validate_on_submit():
        return jsonify({'error': 'Ошибка валидации формы'}), 400

    body = (form.body.data or '').strip()
    attachment_name = None
    attachment_type = None

    if form.attachment.data and form.attachment.data.filename:
        if not allowed_file(form.attachment.data.filename, ALLOWED_MEDIA_EXTENSIONS):
            return jsonify({'error': 'Недопустимый тип файла'}), 400

        attachment_name = save_upload(form.attachment.data, current_app.config['UPLOAD_FOLDER'])
        ext = attachment_name.rsplit('.', 1)[1].lower() if '.' in attachment_name else ''
        attachment_type = 'image' if ext in ['png', 'jpg', 'jpeg', 'gif', 'webp'] else 'file'

    if not body and not attachment_name:
        return jsonify({'error': 'Сообщение не может быть пустым'}), 400

    message = Message(
        chat_id=chat_id,
        user_id=current_user.id,
        body=body,
        attachment=attachment_name,
        attachment_type=attachment_type,
    )
    db.session.add(message)
    db.session.commit()

    payload = message_to_dict(message)
    socketio.emit('new_message', payload, room=f'chat_{chat_id}')

    recipients = ChatMember.query.filter(ChatMember.chat_id == chat_id, ChatMember.user_id != current_user.id).all()
    recipient_ids = []
    for member in recipients:
        db.session.add(
            Notification(
                user_id=member.user_id,
                actor_id=current_user.id,
                type='new_message',
                payload={'chat_id': chat_id, 'message': f'Новое сообщение от {current_user.username}'},
            )
        )
        recipient_ids.append(member.user_id)

    # Mentions: notify users referenced as @username inside the message body.
    mentions = set(re.findall(r'@([A-Za-z0-9_\\.]+)', body))
    mentioned_ids = []
    if mentions:
        mentioned_users = User.query.filter(User.username.in_(mentions)).all()
        for mentioned in mentioned_users:
            if mentioned.id == current_user.id:
                continue
            if not is_user_in_chat(mentioned.id, chat_id):
                continue
            db.session.add(
                Notification(
                    user_id=mentioned.id,
                    actor_id=current_user.id,
                    type='mention',
                    payload={'chat_id': chat_id, 'message': f'{current_user.username} упомянул вас'},
                )
            )
            mentioned_ids.append(mentioned.id)
    db.session.commit()

    for uid in recipient_ids:
        socketio.emit('new_notification', {'type': 'new_message', 'chat_id': chat_id}, room=f'user_{uid}')
    for uid in mentioned_ids:
        socketio.emit('new_notification', {'type': 'mention', 'chat_id': chat_id}, room=f'user_{uid}')

    return jsonify(payload)


@chats_bp.route('/message/edit/<int:message_id>', methods=['POST'])
@login_required
def edit_message(message_id):
    message = Message.query.get_or_404(message_id)
    if message.user_id != current_user.id:
        abort(403)

    body = request.form.get('body', '').strip()
    if not body:
        return jsonify({'error': 'Сообщение не может быть пустым'}), 400

    message.body = body
    message.edited_at = datetime.utcnow()
    db.session.commit()

    payload = message_to_dict(message)
    socketio.emit('message_edited', payload, room=f'chat_{message.chat_id}')
    return jsonify(payload)


@chats_bp.route('/message/delete/<int:message_id>', methods=['POST'])
@login_required
def delete_message(message_id):
    message = Message.query.get_or_404(message_id)
    if message.user_id != current_user.id and not current_user.is_admin:
        abort(403)

    message.body = '[Сообщение удалено]'
    message.attachment = None
    message.attachment_type = None
    message.is_deleted = True
    db.session.commit()

    socketio.emit('message_deleted', {'id': message.id, 'chat_id': message.chat_id}, room=f'chat_{message.chat_id}')
    return jsonify({'ok': True})


@chats_bp.route('/message/pin/<int:message_id>', methods=['POST'])
@login_required
def pin_message(message_id):
    message = Message.query.get_or_404(message_id)
    member = ChatMember.query.filter_by(chat_id=message.chat_id, user_id=current_user.id).first_or_404()
    if member.role not in ['owner', 'admin']:
        abort(403)

    Message.query.filter_by(chat_id=message.chat_id, is_pinned=True).update({'is_pinned': False})
    message.is_pinned = True
    db.session.commit()

    payload = message_to_dict(message)
    socketio.emit('message_pinned', payload, room=f'chat_{message.chat_id}')
    return jsonify(payload)


@socketio.on('connect')
def socket_connect():
    if not current_user.is_authenticated:
        return False

    join_room(f'user_{current_user.id}')
    memberships = ChatMember.query.filter_by(user_id=current_user.id).all()
    for membership in memberships:
        join_room(f'chat_{membership.chat_id}')


@socketio.on('disconnect')
def socket_disconnect():
    if current_user.is_authenticated:
        if hasattr(current_user, 'last_seen'):
            current_user.last_seen = datetime.utcnow()
            db.session.commit()

@socketio.on('join_chat')
def socket_join_chat(data):
    chat_id = int(data.get('chat_id'))
    if is_user_in_chat(current_user.id, chat_id):
        join_room(f'chat_{chat_id}')


@socketio.on('typing')
def socket_typing(data):
    chat_id = int(data.get('chat_id'))
    if not is_user_in_chat(current_user.id, chat_id):
        return

    emit(
        'typing',
        {
            'chat_id': chat_id,
            'user_id': current_user.id,
            'username': current_user.username,
            'is_typing': bool(data.get('is_typing')),
        },
        room=f'chat_{chat_id}',
        include_self=False,
    )


@socketio.on('read_message')
def socket_read_message(data):
    message_id = int(data.get('message_id'))
    message = Message.query.get(message_id)
    if not message or not is_user_in_chat(current_user.id, message.chat_id):
        return

    existing = MessageRead.query.filter_by(message_id=message.id, user_id=current_user.id).first()
    if not existing:
        db.session.add(MessageRead(message_id=message.id, user_id=current_user.id))
        db.session.commit()

    emit(
        'message_read',
        {'message_id': message.id, 'user_id': current_user.id, 'chat_id': message.chat_id},
        room=f'chat_{message.chat_id}',
    )
