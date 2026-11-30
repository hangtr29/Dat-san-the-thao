import io
import mimetypes
import os
import uuid
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.http import FileResponse, Http404, HttpResponse
from django.utils.deconstruct import deconstructible


@deconstructible
class DatabaseMediaStorage(Storage):
    """
    Django Storage backend lưu toàn bộ file ảnh upload (KYC, Bill, Avatar, Ảnh sân)
    vào bảng users_uploadedmedia trên Neon PostgreSQL / SQLite.
    Giúp ảnh không bao giờ bị mất (404) giữa các container Vercel Serverless.
    """

    def _optimize_image(self, raw_bytes: bytes, name: str):
        content_type = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        if not content_type.startswith('image/') or len(raw_bytes) <= 250 * 1024:
            return raw_bytes, content_type
        try:
            from PIL import Image
            im = Image.open(io.BytesIO(raw_bytes))
            im.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            if im.mode in ('RGBA', 'LA', 'P'):
                im = im.convert('RGB')
            im.save(buf, format='JPEG', quality=82, optimize=True)
            return buf.getvalue(), 'image/jpeg'
        except Exception:
            return raw_bytes, content_type

    def _save(self, name, content):
        from users.models import UploadedMedia

        clean_name = name.replace('\\', '/').lstrip('/')
        if UploadedMedia.objects.filter(name=clean_name).exists():
            root, ext = os.path.splitext(clean_name)
            clean_name = f"{root}_{uuid.uuid4().hex[:8]}{ext}"

        if hasattr(content, 'seek'):
            try:
                content.seek(0)
            except Exception:
                pass
        raw_bytes = content.read()
        data, content_type = self._optimize_image(raw_bytes, clean_name)

        UploadedMedia.objects.update_or_create(
            name=clean_name,
            defaults={'content_type': content_type, 'data': data},
        )
        return clean_name

    def _open(self, name, mode='rb'):
        from users.models import UploadedMedia

        clean_name = name.replace('\\', '/').lstrip('/')
        obj = UploadedMedia.objects.filter(name=clean_name).first()
        if not obj:
            raise FileNotFoundError(clean_name)
        return ContentFile(bytes(obj.data), name=clean_name)

    def exists(self, name):
        from users.models import UploadedMedia

        clean_name = name.replace('\\', '/').lstrip('/')
        return UploadedMedia.objects.filter(name=clean_name).exists()

    def delete(self, name):
        from users.models import UploadedMedia

        clean_name = name.replace('\\', '/').lstrip('/')
        UploadedMedia.objects.filter(name=clean_name).delete()

    def url(self, name):
        clean_name = name.replace('\\', '/').lstrip('/')
        media_url = getattr(settings, 'MEDIA_URL', '/media/')
        return f"{media_url.rstrip('/')}/{clean_name}"

    def size(self, name):
        from users.models import UploadedMedia

        clean_name = name.replace('\\', '/').lstrip('/')
        obj = UploadedMedia.objects.filter(name=clean_name).only('data').first()
        return len(obj.data) if obj else 0


def serve_db_media(request, path):
    """Phục vụ ảnh đã lưu trong Database (fallback sang MEDIA_ROOT cục bộ nếu có)."""
    from users.models import UploadedMedia

    clean_path = (path or '').replace('\\', '/').lstrip('/')
    obj = UploadedMedia.objects.filter(name=clean_path).first()
    if obj:
        resp = HttpResponse(bytes(obj.data), content_type=obj.content_type or 'image/jpeg')
        resp['Cache-Control'] = 'public, max-age=86400'
        return resp

    # Fallback cho file cục bộ (local dev)
    local_file = os.path.join(str(settings.MEDIA_ROOT), clean_path)
    if os.path.isfile(local_file):
        ctype = mimetypes.guess_type(local_file)[0] or 'application/octet-stream'
        return FileResponse(open(local_file, 'rb'), content_type=ctype)

    raise Http404("Không tìm thấy tệp ảnh.")
