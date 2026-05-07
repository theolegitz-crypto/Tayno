from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import BooleanField, PasswordField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, EqualTo, Length, Optional, ValidationError


def validate_email_like(form, field):
    value = (field.data or '').strip()
    if '@' not in value or '.' not in value.split('@')[-1]:
        raise ValidationError('Введите корректный email.')


def validate_username_slug(form, field):
    value = (field.data or '').strip()
    if not value:
        return
    if not all(ch.isalnum() or ch in '._' for ch in value):
        raise ValidationError('Username может содержать только буквы, цифры, точки и подчеркивания.')


class RegisterForm(FlaskForm):
    full_name = StringField('Имя и фамилия', validators=[DataRequired(), Length(max=120)])
    username = StringField('Имя пользователя', validators=[DataRequired(), Length(min=3, max=80), validate_username_slug])
    email = StringField('Email', validators=[DataRequired(), Length(max=255), validate_email_like])
    password = PasswordField('Пароль', validators=[DataRequired(), Length(min=8)])
    confirm_password = PasswordField('Повторите пароль', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Создать аккаунт')


class LoginForm(FlaskForm):
    email = StringField('Email', validators=[DataRequired(), Length(max=255), validate_email_like])
    password = PasswordField('Пароль', validators=[DataRequired()])
    remember = BooleanField('Запомнить меня')
    submit = SubmitField('Войти')


class EditProfileForm(FlaskForm):
    full_name = StringField('Имя и фамилия', validators=[DataRequired(), Length(max=120)])
    status = StringField('Статус', validators=[Optional(), Length(max=255)])
    bio = TextAreaField('О себе', validators=[Optional(), Length(max=1000)])
    avatar = FileField('Аватар', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'gif', 'webp'])])
    submit = SubmitField('Сохранить профиль')


class AdminEditUserNameForm(FlaskForm):
    full_name = StringField('Имя профиля', validators=[DataRequired(), Length(max=120)])
    submit = SubmitField('Сохранить имя')


class RequestResetForm(FlaskForm):
    email = StringField('Email', validators=[DataRequired(), Length(max=255), validate_email_like])
    submit = SubmitField('Отправить ссылку')


class ResetPasswordForm(FlaskForm):
    password = PasswordField('Новый пароль', validators=[DataRequired(), Length(min=8)])
    confirm_password = PasswordField('Повторите пароль', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Обновить пароль')


class MessageForm(FlaskForm):
    body = TextAreaField('Сообщение', validators=[Optional(), Length(max=4000)])
    attachment = FileField('Вложение')
    submit = SubmitField('Отправить')


class GroupForm(FlaskForm):
    title = StringField('Название группы', validators=[DataRequired(), Length(max=120)])
    description = TextAreaField('Описание сообщества', validators=[Optional(), Length(max=500)])
    avatar = FileField('Аватар группы', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'gif', 'webp'])])
    submit = SubmitField('Создать группу')


class PostForm(FlaskForm):
    body = TextAreaField('Текст поста', validators=[Optional(), Length(max=3000)])
    image = FileField('Изображение', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'gif', 'webp'])])
    submit = SubmitField('Опубликовать')

    def validate(self, extra_validators=None):
        self.body.data = (self.body.data or '').strip()
        is_image_attached = bool(getattr(self.image.data, 'filename', ''))

        if not super().validate(extra_validators=extra_validators):
            return False

        if not self.body.data and not is_image_attached:
            self.body.errors.append('Добавьте текст поста или изображение.')
            return False

        return True


class CommentForm(FlaskForm):
    body = StringField('Комментарий', validators=[DataRequired(), Length(max=500)])
    submit = SubmitField('Отправить')


class StoryForm(FlaskForm):
    caption = StringField('Подпись', validators=[Optional(), Length(max=255)])
    media = FileField(
        'Фото или видео истории',
        validators=[FileRequired(), FileAllowed(['jpg', 'jpeg', 'png', 'gif', 'webp', 'mp4', 'mov', 'webm', 'm4v'])],
    )
    submit = SubmitField('Опубликовать историю')


class SettingsForm(FlaskForm):
    privacy_profile_public = BooleanField('Публичный профиль')
    appearance_theme = StringField('Тема', validators=[DataRequired(), Length(max=20)])
    notifications_enabled = BooleanField('Включить уведомления')
    submit = SubmitField('Сохранить настройки')
