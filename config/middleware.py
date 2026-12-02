"""
Middleware chong cache trinh duyet cho moi truong DEV.

Ly do can thiet:
Khi sua template (Django khong tu dong reload khi browser da cache HTML),
trinh duyet van dung ban HTML CU -> hien loi cu len tren man hinh ma source
da sua. Header 'no-store' + 'no-cache' buoc browser phai tai lai tuong phan.

Chi bat khi DEBUG = True (khong ap dung cho production).
"""
import os
from django.conf import settings
from django.utils.deprecation import MiddlewareMixin


class NoCacheMiddleware(MiddlewareMixin):
    """Chong cache HTML khi dang phat trien local (tu dong tat tren Vercel/Production)."""

    def process_response(self, request, response):
        # Khong ap dung tren Vercel Serverless hoac Production de giu toc do tai trang nhanh
        if not settings.DEBUG or os.environ.get('VERCEL') or os.environ.get('AWS_LAMBDA_FUNCTION_NAME'):
            return response

        # Chi ap dung cho HTML (khong phai file tinh, API JSON, anh...)
        content_type = response.get('Content-Type', '') or ''
        if 'text/html' not in content_type:
            return response

        # Chi ngan cache ban HTML dong (TUYET DOI khong dung Clear-Site-Data vi se xoa sach cache CSS/JS/Font/Anh!)
        response['Cache-Control'] = 'no-cache, must-revalidate'
        return response
