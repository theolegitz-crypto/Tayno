import secrets

from sqlalchemy import or_

from app.extensions import db
from app.models.chat import Chat, ChatMember


def get_or_create_private_chat(user_a_id, user_b_id):
    chat = (
        Chat.query.join(ChatMember)
        .filter(Chat.is_group.is_(False))
        .filter(ChatMember.user_id.in_([user_a_id, user_b_id]))
        .group_by(Chat.id)
        .having(db.func.count(ChatMember.id) == 2)
        .first()
    )

    if chat:
        return chat

    chat = Chat(is_group=False, created_by_id=user_a_id)
    db.session.add(chat)
    db.session.flush()
    db.session.add(ChatMember(chat_id=chat.id, user_id=user_a_id, role='owner'))
    db.session.add(ChatMember(chat_id=chat.id, user_id=user_b_id, role='member'))
    db.session.commit()
    return chat


def create_group_chat(creator_id, title, description='', avatar=None):
    chat = Chat(
        title=title,
        description=(description or '').strip(),
        avatar=avatar,
        is_group=True,
        created_by_id=creator_id,
        invite_code=secrets.token_urlsafe(16),
    )
    db.session.add(chat)
    db.session.flush()
    db.session.add(ChatMember(chat_id=chat.id, user_id=creator_id, role='owner'))
    db.session.commit()
    return chat


def user_chats_query(user_id):
    return (
        Chat.query.join(ChatMember)
        .filter(ChatMember.user_id == user_id)
        .order_by(Chat.created_at.desc())
    )


def is_user_in_chat(user_id, chat_id):
    return (
        ChatMember.query.filter_by(chat_id=chat_id, user_id=user_id).first()
        is not None
    )


def search_chats_for_user(user_id, search_text):
    return (
        user_chats_query(user_id)
        .filter(
            or_(
                Chat.title.ilike(f'%{search_text}%'),
                Chat.invite_code.ilike(f'%{search_text}%'),
            )
        )
        .all()
    )

