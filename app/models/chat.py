from datetime import datetime

from app.extensions import db


class Chat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=True)
    description = db.Column(db.Text, nullable=False, default='')
    avatar = db.Column(db.String(255), nullable=True)
    is_group = db.Column(db.Boolean, nullable=False, default=False)
    invite_code = db.Column(db.String(64), nullable=True, unique=True, index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    members = db.relationship('ChatMember', back_populates='chat', cascade='all, delete-orphan')
    messages = db.relationship('Message', back_populates='chat', cascade='all, delete-orphan')


class ChatMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    chat_id = db.Column(db.Integer, db.ForeignKey('chat.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='member')
    joined_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    chat = db.relationship('Chat', back_populates='members')
    user = db.relationship('User')

    __table_args__ = (db.UniqueConstraint('chat_id', 'user_id', name='uq_chat_user'),)


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    chat_id = db.Column(db.Integer, db.ForeignKey('chat.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    body = db.Column(db.Text, nullable=False, default='')
    attachment = db.Column(db.String(255), nullable=True)
    attachment_type = db.Column(db.String(30), nullable=True)
    edited_at = db.Column(db.DateTime, nullable=True)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)
    is_pinned = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    chat = db.relationship('Chat', back_populates='messages')
    author = db.relationship('User', back_populates='messages')
    reads = db.relationship('MessageRead', back_populates='message', cascade='all, delete-orphan')


class MessageRead(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey('message.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    read_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    message = db.relationship('Message', back_populates='reads')

    __table_args__ = (db.UniqueConstraint('message_id', 'user_id', name='uq_message_read'),)

