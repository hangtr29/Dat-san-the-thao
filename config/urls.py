from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect
from config.db_storage import serve_db_media

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', lambda request: redirect('facilities:facility_list'), name='home'),
    path('users/', include('users.urls', namespace='users')),
    path('facilities/', include('facilities.urls', namespace='facilities')),
    path('bookings/', include('bookings.urls', namespace='bookings')),
    # RESTful API + JWT (dùng cho Frontend ReactJS/Flutter)
    path('api/', include('api.urls')),
    # Phục vụ ảnh upload lưu trong Database (bền vững trên mọi container Vercel)
    re_path(r'^media/(?P<path>.*)$', serve_db_media, name='serve_db_media'),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
