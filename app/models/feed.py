from datetime import datetime, timedelta

from app.extensions import db


class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('chat.id'), nullable=True, index=True)
    body = db.Column(db.Text, nullable=False)
    image = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    author = db.relationship('User')
    group = db.relationship('Chat')
    comments = db.relationship('Comment', cascade='all, delete-orphan')
    likes = db.relationship('PostLike', cascade='all, delete-orphan')


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=True)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    author = db.relationship('User')
    likes = db.relationship('CommentLike', cascade='all, delete-orphan')
    parent = db.relationship('Comment', remote_side=[id], back_populates='replies')
    replies = db.relationship('Comment', back_populates='parent', cascade='all, delete-orphan')


class PostLike(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    __table_args__ = (db.UniqueConstraint('post_id', 'user_id', name='uq_post_like'),)


class CommentLike(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    comment_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    __table_args__ = (db.UniqueConstraint('comment_id', 'user_id', name='uq_comment_like'),)


class Story(db.Model):
    __table_args__ = (db.UniqueConstraint('author_id', 'original_story_id', name='uq_story_repost_per_user'),)

    id = db.Column(db.Integer, primary_key=True)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    original_story_id = db.Column(db.Integer, db.ForeignKey('story.id'), nullable=True, index=True)
    image = db.Column(db.String(255), nullable=False)
    media_type = db.Column(db.String(16), nullable=False, default='image')
    caption = db.Column(db.String(255), nullable=False, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    expires_at = db.Column(
        db.DateTime,
        default=lambda: datetime.utcnow() + timedelta(hours=24),
        nullable=False,
        index=True,
    )

    author = db.relationship('User')
    original_story = db.relationship('Story', remote_side=[id], backref='reposts')
    likes = db.relationship('StoryLike', cascade='all, delete-orphan')
    replies = db.relationship(
        'StoryReply',
        cascade='all, delete-orphan',
        order_by='StoryReply.created_at.desc()',
    )

    @property
    def is_video(self):
        return (self.media_type or 'image') == 'video'

    @property
    def root_story_id(self):
        return self.original_story_id or self.id


class StoryLike(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    story_id = db.Column(db.Integer, db.ForeignKey('story.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    __table_args__ = (db.UniqueConstraint('story_id', 'user_id', name='uq_story_like'),)


class StoryReply(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    story_id = db.Column(db.Integer, db.ForeignKey('story.id'), nullable=False, index=True)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    body = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    author = db.relationship('User')
