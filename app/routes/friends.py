from flask import Blueprint, flash, redirect, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models.social import FriendRequest, Friendship, Notification
from app.models.user import User

friends_bp = Blueprint('friends', __name__)


def are_friends(user_a_id, user_b_id):
    return (
        Friendship.query.filter_by(user_id=user_a_id, friend_id=user_b_id).first()
        is not None
    )


@friends_bp.route('/add/<int:user_id>', methods=['POST'])
@login_required
def add_friend(user_id):
    if user_id == current_user.id:
        flash('Нельзя добавить себя в друзья.', 'warning')
        return redirect(request.referrer or url_for('main.search'))

    target = User.query.get_or_404(user_id)
    if are_friends(current_user.id, target.id):
        flash('Вы уже друзья.', 'info')
        return redirect(request.referrer or url_for('main.search'))

    existing = FriendRequest.query.filter_by(sender_id=current_user.id, receiver_id=target.id).first()
    if existing:
        flash('Заявка уже отправлена.', 'info')
        return redirect(request.referrer or url_for('main.search'))

    reverse_request = FriendRequest.query.filter_by(sender_id=target.id, receiver_id=current_user.id).first()
    if reverse_request:
        db.session.add(Friendship(user_id=current_user.id, friend_id=target.id))
        db.session.add(Friendship(user_id=target.id, friend_id=current_user.id))
        db.session.add(
            Notification(
                user_id=target.id,
                actor_id=current_user.id,
                type='friend_accept',
                payload={'message': f'{current_user.username} принял вашу заявку'},
            )
        )
        db.session.delete(reverse_request)
        db.session.commit()
        flash('Пользователь уже хотел добавить вас. Вы теперь друзья.', 'success')
        return redirect(request.referrer or url_for('main.search'))

    request_row = FriendRequest(sender_id=current_user.id, receiver_id=target.id)
    db.session.add(request_row)
    db.session.add(
        Notification(
            user_id=target.id,
            actor_id=current_user.id,
            type='friend_request',
            payload={'message': f'{current_user.username} отправил вам заявку в друзья'},
        )
    )
    db.session.commit()
    flash('Заявка отправлена.', 'success')
    return redirect(request.referrer or url_for('main.search'))


@friends_bp.route('/accept/<int:request_id>', methods=['POST'])
@login_required
def accept_request(request_id):
    request_row = FriendRequest.query.get_or_404(request_id)
    if request_row.receiver_id != current_user.id:
        flash('Доступ запрещен.', 'danger')
        return redirect(url_for('main.index'))

    request_row.status = 'accepted'
    db.session.add(Friendship(user_id=request_row.sender_id, friend_id=request_row.receiver_id))
    db.session.add(Friendship(user_id=request_row.receiver_id, friend_id=request_row.sender_id))
    db.session.add(
        Notification(
            user_id=request_row.sender_id,
            actor_id=current_user.id,
            type='friend_accept',
            payload={'message': f'{current_user.username} принял вашу заявку'},
        )
    )
    db.session.delete(request_row)
    db.session.commit()
    flash('Заявка принята.', 'success')
    return redirect(url_for('main.index'))


@friends_bp.route('/decline/<int:request_id>', methods=['POST'])
@login_required
def decline_request(request_id):
    request_row = FriendRequest.query.get_or_404(request_id)
    if request_row.receiver_id != current_user.id:
        flash('Доступ запрещен.', 'danger')
        return redirect(url_for('main.index'))

    db.session.delete(request_row)
    db.session.commit()
    flash('Заявка отклонена.', 'info')
    return redirect(url_for('main.index'))


@friends_bp.route('/remove/<int:user_id>', methods=['POST'])
@login_required
def remove_friend(user_id):
    Friendship.query.filter_by(user_id=current_user.id, friend_id=user_id).delete()
    Friendship.query.filter_by(user_id=user_id, friend_id=current_user.id).delete()
    db.session.commit()
    flash('Пользователь удален из друзей.', 'info')
    return redirect(request.referrer or url_for('main.index'))
