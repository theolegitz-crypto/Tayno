import os
import secrets
from pathlib import Path

from werkzeug.utils import secure_filename


ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
ALLOWED_MEDIA_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | {'mp4', 'mov', 'avi', 'pdf', 'txt', 'doc', 'docx', 'zip'}


def allowed_file(filename, allowed_extensions=ALLOWED_MEDIA_EXTENSIONS):
    if '.' not in filename:
        return False
    extension = filename.rsplit('.', 1)[1].lower()
    return extension in allowed_extensions


def save_upload(file_storage, upload_root):
    filename = secure_filename(file_storage.filename)
    random_prefix = secrets.token_hex(8)
    final_name = f'{random_prefix}_{filename}'
    Path(upload_root).mkdir(parents=True, exist_ok=True)
    output_path = os.path.join(upload_root, final_name)
    file_storage.save(output_path)
    return final_name

