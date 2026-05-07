from dotenv import load_dotenv

from app import create_app
from app.extensions import bcrypt, db
from app.models.chat import Chat, ChatMember, Message
from app.models.feed import Post
from app.models.social import Friendship
from app.models.user import User
from app.services.chat_service import create_group_chat, get_or_create_private_chat

load_dotenv()
app = create_app()


def ensure_user(email, username, full_name, password, is_admin=False):
    user = User.query.filter_by(email=email).first()
    if user:
        return user
    user = User(
        email=email,
        username=username,
        full_name=full_name,
        password_hash=bcrypt.generate_password_hash(password).decode('utf-8'),
        is_admin=is_admin,
        status='Добро пожаловать в Tayno',
    )
    db.session.add(user)
    db.session.flush()
    return user


def run_seed():
    with app.app_context():
        db.create_all()

        admin = ensure_user('admin@tayno.local', 'admin', 'Tayno Admin', 'Admin12345', is_admin=True)
        alice = ensure_user('alice@tayno.local', 'alice', 'Alice Bell', 'Password123!')
        bob = ensure_user('bob@tayno.local', 'bob', 'Bob Gray', 'Password123!')

        if not Friendship.query.filter_by(user_id=alice.id, friend_id=bob.id).first():
            db.session.add(Friendship(user_id=alice.id, friend_id=bob.id))
            db.session.add(Friendship(user_id=bob.id, friend_id=alice.id))

        private_chat = get_or_create_private_chat(alice.id, bob.id)
        if Message.query.filter_by(chat_id=private_chat.id).count() == 0:
            db.session.add(Message(chat_id=private_chat.id, user_id=alice.id, body='Привет! Это тестовый чат Tayno.'))
            db.session.add(Message(chat_id=private_chat.id, user_id=bob.id, body='Отлично, всё работает.'))

        group = Chat.query.filter_by(is_group=True, title='Tayno Team').first()
        if not group:
            group = create_group_chat(
                admin.id,
                'Tayno Team',
                description='Основное тестовое сообщество для общения команды и проверки групповых функций.',
            )
        elif not (group.description or '').strip():
            group.description = 'Основное тестовое сообщество для общения команды и проверки групповых функций.'
        if not ChatMember.query.filter_by(chat_id=group.id, user_id=alice.id).first():
            db.session.add(ChatMember(chat_id=group.id, user_id=alice.id, role='member'))
        if not ChatMember.query.filter_by(chat_id=group.id, user_id=bob.id).first():
            db.session.add(ChatMember(chat_id=group.id, user_id=bob.id, role='member'))

        if Post.query.count() == 0:
            db.session.add(Post(author_id=admin.id, body='Добро пожаловать в Tayno! Здесь будет лента новостей.'))

        db.session.commit()
        print('Seed complete. Admin: admin@tayno.local / Admin12345')


if __name__ == '__main__':
    run_seed()
