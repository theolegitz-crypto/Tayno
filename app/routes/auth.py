from datetime import datetime
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import bcrypt, db
from app.forms import EditProfileForm, LoginForm, RegisterForm, RequestResetForm, ResetPasswordForm
from app.models.user import User
from app.services.email_service import send_email
from app.utils.helpers import save_upload

auth_bp = Blueprint('auth', __name__)


def is_safe_next_url(target):
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and parsed.scheme in ('', 'http', 'https')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.messages'))

    form = RegisterForm()
    if form.validate_on_submit():
        existing = User.query.filter(
            (User.email == form.email.data.lower()) | (User.username == form.username.data.lower())
        ).first()
        if existing:
            flash('Пользователь с таким email или username уже существует.', 'danger')
            return render_template('auth/register.html', form=form)

        password_hash = bcrypt.generate_password_hash(form.password.data).decode('utf-8')
        user = User(
            full_name=form.full_name.data.strip(),
            username=form.username.data.lower().strip(),
            email=form.email.data.lower().strip(),
            password_hash=password_hash,
        )
        db.session.add(user)
        db.session.commit()
        flash('Аккаунт создан. Теперь можно войти.', 'success')
        return redirect(url_for('auth.login'))
    elif request.method == 'POST':
        flash('Проверьте корректность введенных данных.', 'danger')

    return render_template('auth/register.html', form=form)


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.messages'))

    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower().strip()).first()
        password_ok = False
        if user:
            try:
                password_ok = bcrypt.check_password_hash(user.password_hash, form.password.data)
            except ValueError:
                password_ok = False

        if user and password_ok:
            user.is_online = True
            user.last_seen = datetime.utcnow()
            db.session.commit()
            login_user(user, remember=form.remember.data)
            next_page = request.args.get('next')
            return redirect(next_page if is_safe_next_url(next_page) else url_for('main.messages'))

        flash('Неверный email или пароль.', 'danger')
    elif request.method == 'POST':
        error_text = '; '.join(
            [f'{field}: {", ".join(messages)}' for field, messages in form.errors.items()]
        )
        flash(f'Ошибка формы: {error_text}', 'danger')

    return render_template('auth/login.html', form=form)


@auth_bp.route('/logout')
@login_required
def logout():
    current_user.is_online = False
    current_user.last_seen = datetime.utcnow()
    db.session.commit()
    logout_user()
    flash('Вы вышли из аккаунта.', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    form = EditProfileForm(obj=current_user)
    if form.validate_on_submit():
        current_user.full_name = form.full_name.data
        current_user.status = form.status.data or current_user.status
        current_user.bio = form.bio.data or ''

        uploaded_avatar = request.files.get('avatar')
        if uploaded_avatar and uploaded_avatar.filename:
            avatar_name = save_upload(uploaded_avatar, 'app/static/uploads')
            current_user.avatar = avatar_name

        db.session.commit()
        flash('Профиль обновлен.', 'success')
        return redirect(url_for('auth.profile'))

    return render_template('main/profile.html', form=form)


@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def request_password_reset():
    form = RequestResetForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        if user:
            token = user.get_reset_token()
            reset_link = url_for('auth.reset_password', token=token, _external=True)
            html_body = f"Перейдите по ссылке для сброса пароля: {reset_link}"
            send_email(user.email, 'Сброс пароля Tayno', html_body)

        flash('Если такой email существует, ссылка уже отправлена.', 'info')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_request.html', form=form)


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for('main.messages'))

    user = User.verify_reset_token(token)
    if not user:
        flash('Ссылка недействительна или срок действия истек.', 'danger')
        return redirect(url_for('auth.request_password_reset'))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.password_hash = bcrypt.generate_password_hash(form.password.data).decode('utf-8')
        db.session.commit()
        flash('Пароль обновлен. Теперь войдите в аккаунт.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_token.html', form=form)
