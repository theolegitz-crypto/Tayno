from datetime import datetime

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.forms import CommentForm, PostForm, StoryForm
from app.models.chat import Chat, ChatMember
from app.models.feed import Comment, CommentLike, Post, PostLike, Story, StoryLike, StoryReply
from app.models.social import Friendship
from app.utils.helpers import ALLOWED_IMAGE_EXTENSIONS, allowed_file, save_upload

feed_bp = Blueprint('feed', __name__)

STORY_VIDEO_EXTENSIONS = {'mp4', 'mov', 'webm', 'm4v'}
ALLOWED_STORY_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | STORY_VIDEO_EXTENSIONS

FEED_VIEW_META = {
    'all': {
        'title': 'Лента Tayno',
        'description': 'Свежие публикации, истории и активность ваших контактов в одном потоке.',
        'empty_message': 'Пока нет постов в общей ленте.',
    },
    'photos': {
        'title': 'Фотографии',
        'description': 'Только публикации с изображениями, чтобы быстро просматривать визуальный контент.',
        'empty_message': 'В этом разделе пока нет постов с фотографиями.',
    },
    'friends': {
        'title': 'Друзья',
        'description': 'Публикации ваших друзей и ваши собственные посты без лишнего шума.',
        'empty_message': 'У друзей пока нет новых публикаций.',
    },
    'interesting': {
        'title': 'Интересное',
        'description': 'Подборка записей с высокой активностью: лайки, комментарии и посты с медиа.',
        'empty_message': 'Сейчас нет выделяющихся публикаций для раздела «Интересное».',
    },
    'trending': {
        'title': 'Тренды',
        'description': 'Посты, которые прямо сейчас активнее всего обсуждают в Tayno.',
        'empty_message': 'Тренды пока не сформировались — нужны новые реакции и обсуждения.',
    },
    'reactions': {
        'title': 'Реакции',
        'description': 'Ваши лайки и обсуждения, чтобы быстро вернуться к важным публикациям.',
        'empty_message': 'Вы пока не лайкали и не комментировали посты.',
    },
}


def load_feed_posts(view):
    posts = Post.query.filter(Post.group_id.is_(None)).order_by(Post.created_at.desc()).limit(120).all()

    if view == 'photos':
        return [post for post in posts if post.image]

    if view == 'friends':
        friend_ids = {row[0] for row in db.session.query(Friendship.friend_id).filter_by(user_id=current_user.id).all()}
        friend_ids.add(current_user.id)
        return [post for post in posts if post.author_id in friend_ids]

    if view == 'interesting':
        return sorted(
            posts,
            key=lambda post: (
                len(post.likes) * 3 + len(post.comments) * 4 + (2 if post.image else 0),
                post.created_at,
            ),
            reverse=True,
        )

    if view == 'trending':
        return sorted(
            posts,
            key=lambda post: (
                len(post.comments) * 5 + len(post.likes) * 2,
                post.created_at,
            ),
            reverse=True,
        )

    if view == 'reactions':
        liked_post_ids = {row[0] for row in db.session.query(PostLike.post_id).filter_by(user_id=current_user.id).all()}
        commented_post_ids = {row[0] for row in db.session.query(Comment.post_id).filter_by(author_id=current_user.id).all()}
        selected_ids = liked_post_ids | commented_post_ids
        return [post for post in posts if post.id in selected_ids]

    return posts


def get_story_media_type(filename):
    extension = (filename.rsplit('.', 1)[-1] if '.' in filename else '').lower()
    return 'video' if extension in STORY_VIDEO_EXTENSIONS else 'image'


def wants_json_response():
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def can_moderate_post(post):
    return bool(post and (post.author_id == current_user.id or current_user.is_admin))


def can_moderate_comment(comment):
    return bool(comment and (comment.author_id == current_user.id or current_user.is_admin))


def can_moderate_story(story):
    return bool(story and (story.author_id == current_user.id or current_user.is_admin))


def serialize_story_reply(reply):
    avatar_filename = reply.author.avatar or 'default-avatar.svg'
    return {
        'id': reply.id,
        'author': reply.author.full_name,
        'authorAvatar': url_for('static', filename=f'uploads/{avatar_filename}'),
        'body': reply.body,
        'time': reply.created_at.strftime('%H:%M'),
    }


def serialize_story(story, liked_story_ids, reposted_root_ids):
    avatar_filename = story.author.avatar or 'default-avatar.svg'
    media_url = url_for('static', filename=f'uploads/{story.image}')
    replies = [serialize_story_reply(reply) for reply in list(story.replies)[:5]]
    root_story_id = story.root_story_id
    reposted_by_me = story.author_id == current_user.id or root_story_id in reposted_root_ids
    return {
        'id': story.id,
        'author': story.author.full_name,
        'authorAvatar': url_for('static', filename=f'uploads/{avatar_filename}'),
        'caption': story.caption or '',
        'mediaUrl': media_url,
        'mediaType': story.media_type or 'image',
        'time': story.created_at.strftime('%d.%m.%Y %H:%M'),
        'likesCount': len(story.likes),
        'repliesCount': len(story.replies),
        'liked': story.id in liked_story_ids,
        'isOwn': story.author_id == current_user.id,
        'canDelete': can_moderate_story(story),
        'rootStoryId': root_story_id,
        'isRepost': bool(story.original_story_id),
        'repostedByMe': reposted_by_me,
        'previewText': story.caption or ('Видеоистория' if story.is_video else 'Новая история'),
        'replies': replies,
    }


@feed_bp.route('/', methods=['GET', 'POST'])
@login_required
def index():
    form = PostForm()
    view = (request.args.get('view') or 'all').strip().lower()
    allowed_views = {'all', 'photos', 'friends', 'interesting', 'trending', 'reactions'}
    if view not in allowed_views:
        view = 'all'

    if form.validate_on_submit():
        image_name = None
        if form.image.data and form.image.data.filename:
            if not allowed_file(form.image.data.filename, ALLOWED_IMAGE_EXTENSIONS):
                flash('Неверный формат изображения.', 'danger')
                return redirect(url_for('feed.index', view=view))
            image_name = save_upload(form.image.data, current_app.config['UPLOAD_FOLDER'])

        post = Post(author_id=current_user.id, group_id=None, body=form.body.data or '', image=image_name)
        db.session.add(post)
        db.session.commit()
        flash('Пост опубликован.', 'success')
        return redirect(url_for('feed.index', view=view))
    elif request.method == 'POST':
        errors = [message for messages in form.errors.values() for message in messages]
        if errors:
            flash(' '.join(errors), 'warning')

    posts = load_feed_posts(view)[:50]
    liked_comment_ids = {
        row[0] for row in db.session.query(CommentLike.comment_id).filter_by(user_id=current_user.id).all()
    }
    comment_form = CommentForm()
    story_form = StoryForm()
    groups = Chat.query.filter_by(is_group=True).order_by(Chat.created_at.desc()).limit(8).all()
    group_ids = [group.id for group in groups]
    group_membership_set = {
        row[0]
        for row in db.session.query(Chat.id)
        .join(Chat.members)
        .filter(ChatMember.user_id == current_user.id, Chat.id.in_(group_ids))
        .all()
    } if group_ids else set()

    stories = (
        Story.query.options(
            joinedload(Story.author),
            selectinload(Story.likes),
            selectinload(Story.replies).joinedload(StoryReply.author),
        )
        .filter(Story.expires_at > datetime.utcnow())
        .order_by(Story.created_at.desc())
        .limit(12)
        .all()
    )
    liked_story_ids = {
        row[0] for row in db.session.query(StoryLike.story_id).filter_by(user_id=current_user.id).all()
    } if stories else set()
    reposted_root_ids = {
        row[0]
        for row in db.session.query(Story.original_story_id)
        .filter(
            Story.author_id == current_user.id,
            Story.original_story_id.isnot(None),
            Story.expires_at > datetime.utcnow(),
        )
        .all()
        if row[0]
    } if stories else set()
    stories_payload = [serialize_story(story, liked_story_ids, reposted_root_ids) for story in stories]

    return render_template(
        'feed/index.html',
        form=form,
        posts=posts,
        groups=groups,
        comment_form=comment_form,
        liked_comment_ids=liked_comment_ids,
        group_membership_set=group_membership_set,
        stories=stories,
        stories_payload=stories_payload,
        story_liked_ids=liked_story_ids,
        story_form=story_form,
        feed_view=view,
        feed_view_meta=FEED_VIEW_META.get(view, FEED_VIEW_META['all']),
    )


@feed_bp.route('/story/create', methods=['POST'])
@login_required
def create_story():
    form = StoryForm()
    if not form.validate_on_submit():
        flash('Добавьте фото или видео истории в формате JPG, PNG, WEBP, GIF, MP4, MOV или WEBM.', 'warning')
        return redirect(request.referrer or url_for('feed.index'))

    media_file = form.media.data
    if not media_file or not media_file.filename or not allowed_file(media_file.filename, ALLOWED_STORY_EXTENSIONS):
        flash('Неподдерживаемый формат истории.', 'warning')
        return redirect(request.referrer or url_for('feed.index'))

    media_name = save_upload(media_file, current_app.config['UPLOAD_FOLDER'])
    story = Story(
        author_id=current_user.id,
        image=media_name,
        media_type=get_story_media_type(media_name),
        caption=(form.caption.data or '').strip(),
    )
    db.session.add(story)
    db.session.commit()
    flash('История опубликована.', 'success')
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/story/<int:story_id>/like', methods=['POST'])
@login_required
def like_story(story_id):
    story = Story.query.get_or_404(story_id)
    existing = StoryLike.query.filter_by(story_id=story.id, user_id=current_user.id).first()
    if existing:
        db.session.delete(existing)
        liked = False
    else:
        db.session.add(StoryLike(story_id=story.id, user_id=current_user.id))
        liked = True
    db.session.commit()
    likes_count = StoryLike.query.filter_by(story_id=story.id).count()

    if wants_json_response():
        return jsonify({'ok': True, 'liked': liked, 'likesCount': likes_count})

    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/story/<int:story_id>/reply', methods=['POST'])
@login_required
def reply_story(story_id):
    story = Story.query.get_or_404(story_id)
    body = (request.form.get('body') or '').strip()
    if not body:
        if wants_json_response():
            return jsonify({'ok': False, 'error': 'Напишите комментарий к истории.'}), 400
        flash('Напишите комментарий к истории.', 'warning')
        return redirect(request.referrer or url_for('feed.index'))

    if len(body) > 500:
        if wants_json_response():
            return jsonify({'ok': False, 'error': 'Комментарий к истории не должен превышать 500 символов.'}), 400
        flash('Комментарий к истории не должен превышать 500 символов.', 'warning')
        return redirect(request.referrer or url_for('feed.index'))

    reply = StoryReply(story_id=story.id, author_id=current_user.id, body=body)
    db.session.add(reply)
    db.session.commit()
    replies_count = StoryReply.query.filter_by(story_id=story.id).count()

    if wants_json_response():
        return jsonify({
            'ok': True,
            'reply': serialize_story_reply(reply),
            'repliesCount': replies_count,
        })

    flash('Комментарий к истории отправлен.', 'success')
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/story/<int:story_id>/repost', methods=['POST'])
@login_required
def repost_story(story_id):
    story = Story.query.options(joinedload(Story.author), joinedload(Story.original_story)).get_or_404(story_id)
    root_story = story.original_story or story
    root_story_id = root_story.id

    if root_story.author_id == current_user.id:
        message = 'Это уже ваша история.'
        if wants_json_response():
            return jsonify({'ok': True, 'alreadyExists': True, 'repostedByMe': True, 'message': message})
        flash(message, 'info')
        return redirect(request.referrer or url_for('feed.index'))

    existing_repost = (
        Story.query
        .filter(
            Story.author_id == current_user.id,
            Story.original_story_id == root_story_id,
            Story.expires_at > datetime.utcnow(),
        )
        .order_by(Story.created_at.desc())
        .first()
    )
    if existing_repost:
        message = 'Эта история уже добавлена в ваши истории.'
        if wants_json_response():
            return jsonify({'ok': True, 'alreadyExists': True, 'repostedByMe': True, 'message': message})
        flash(message, 'info')
        return redirect(request.referrer or url_for('feed.index'))

    caption = root_story.caption or f'Репост истории {root_story.author.full_name}'
    repost = Story(
        author_id=current_user.id,
        original_story_id=root_story_id,
        image=root_story.image,
        media_type=root_story.media_type or 'image',
        caption=caption,
    )
    db.session.add(repost)
    db.session.commit()

    if wants_json_response():
        return jsonify({'ok': True, 'alreadyExists': False, 'repostedByMe': True, 'message': 'История добавлена в ваши истории.'})

    flash('История добавлена в ваши истории.', 'success')
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/story/<int:story_id>/delete', methods=['POST'])
@login_required
def delete_story(story_id):
    story = Story.query.get_or_404(story_id)
    if not can_moderate_story(story):
        if wants_json_response():
            return jsonify({'ok': False, 'error': 'Нельзя удалить чужую историю.'}), 403
        flash('Нельзя удалить чужую историю.', 'danger')
        return redirect(request.referrer or url_for('feed.index'))

    if story.original_story_id is None:
        Story.query.filter_by(original_story_id=story.id).update({'original_story_id': None}, synchronize_session=False)

    db.session.delete(story)
    db.session.commit()

    if wants_json_response():
        return jsonify({'ok': True, 'deletedStoryId': story_id, 'message': 'История удалена.'})

    flash('История удалена.', 'info')
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/like/<int:post_id>', methods=['POST'])
@login_required
def like(post_id):
    existing = PostLike.query.filter_by(post_id=post_id, user_id=current_user.id).first()
    if existing:
        db.session.delete(existing)
    else:
        db.session.add(PostLike(post_id=post_id, user_id=current_user.id))
    db.session.commit()
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/comment/<int:post_id>', methods=['POST'])
@login_required
def comment(post_id):
    form = CommentForm()
    if form.validate_on_submit():
        parent_id_raw = request.form.get('parent_comment_id', '').strip()
        parent_id = None
        if parent_id_raw.isdigit():
            parent = Comment.query.get(int(parent_id_raw))
            if parent and parent.post_id == post_id:
                parent_id = parent.id

        row = Comment(post_id=post_id, parent_id=parent_id, author_id=current_user.id, body=form.body.data)
        db.session.add(row)
        db.session.commit()
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/repost/<int:post_id>', methods=['POST'])
@login_required
def repost(post_id):
    post = Post.query.get_or_404(post_id)
    repost_body = ' '.join((post.body or '').split()).strip()
    while repost_body.casefold().startswith('репост:'):
        repost_body = repost_body.split(':', 1)[1].strip() if ':' in repost_body else ''
    final_body = f'Репост: {repost_body}' if repost_body else 'Репост'
    new_post = Post(author_id=current_user.id, group_id=None, body=final_body, image=post.image)
    db.session.add(new_post)
    db.session.commit()
    flash('Репост добавлен.', 'success')
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/comment/like/<int:comment_id>', methods=['POST'])
@login_required
def like_comment(comment_id):
    existing = CommentLike.query.filter_by(comment_id=comment_id, user_id=current_user.id).first()
    if existing:
        db.session.delete(existing)
    else:
        db.session.add(CommentLike(comment_id=comment_id, user_id=current_user.id))
    db.session.commit()
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/edit/<int:post_id>', methods=['POST'])
@login_required
def edit(post_id):
    post = Post.query.get_or_404(post_id)
    if post.author_id != current_user.id:
        flash('Нельзя редактировать чужой пост.', 'danger')
        return redirect(request.referrer or url_for('feed.index'))

    body = (request.form.get('body') or '').strip()
    image_file = request.files.get('image')
    remove_image = request.form.get('remove_image') == '1'
    next_image = post.image

    if image_file and image_file.filename:
        if not allowed_file(image_file.filename, ALLOWED_IMAGE_EXTENSIONS):
            flash('Неверный формат изображения.', 'danger')
            return redirect(request.referrer or url_for('feed.index'))
        next_image = save_upload(image_file, current_app.config['UPLOAD_FOLDER'])
    elif remove_image:
        next_image = None

    if not body and not next_image:
        flash('Пост не может быть пустым.', 'warning')
        return redirect(request.referrer or url_for('feed.index'))

    post.body = body
    post.image = next_image
    db.session.commit()
    flash('Пост обновлен.', 'success')
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/delete/<int:post_id>', methods=['POST'])
@login_required
def delete(post_id):
    post = Post.query.get_or_404(post_id)
    if not can_moderate_post(post):
        flash('Нельзя удалить чужой пост.', 'danger')
        return redirect(request.referrer or url_for('feed.index'))

    db.session.delete(post)
    db.session.commit()
    flash('Пост удален.', 'info')
    return redirect(request.referrer or url_for('feed.index'))


@feed_bp.route('/comment/delete/<int:comment_id>', methods=['POST'])
@login_required
def delete_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    if not can_moderate_comment(comment):
        flash('Нельзя удалить чужой комментарий.', 'danger')
        return redirect(request.referrer or url_for('feed.index'))

    db.session.delete(comment)
    db.session.commit()
    flash('Комментарий удален.', 'info')
    return redirect(request.referrer or url_for('feed.index'))
