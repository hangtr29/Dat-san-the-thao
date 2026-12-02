import os
import shutil
from datetime import timedelta
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Đọc file .env đơn giản (KEY=VALUE) và nạp vào os.environ nếu chưa có.
    Giúp đặt GOOGLE_MAPS_API_KEY (và các biến khác) mà không cần cài thêm thư viện."""
    if not path.exists():
        return
    try:
        # Đọc với encoding='utf-8-sig' để loại bỏ BOM (PowerShell 5.1 hay thêm BOM khi ghi file)
        content = path.read_text(encoding='utf-8-sig')
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, value = line.partition('=')
            key = key.strip().lstrip('\ufeff').strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except Exception:
        pass


_load_dotenv(BASE_DIR / '.env')

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = 'django-insecure-&5#l!k^^75ljders%n$e+nm#40)k!3e3hg28$ff2)e$4o8^w&)'

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

ALLOWED_HOSTS = ['*']

CSRF_TRUSTED_ORIGINS = [
    'https://*.vercel.app',
    'http://127.0.0.1:8000',
    'http://localhost:8000',
]

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Local Apps
    'users.apps.UsersConfig',
    'facilities.apps.FacilitiesConfig',
    'bookings.apps.BookingsConfig',
]

AUTH_USER_MODEL = 'users.User'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # CORS cho ReactJS/Flutter gọi API từ domain khác
    'corsheaders.middleware.CorsMiddleware',
    # Chống cache trình duyệt khi đang phát triển (tự động tắt ở DEBUG=False)
    'config.middleware.NoCacheMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                # Ngày giờ thực tế cho header (Thứ Năm, 19/11/2026)
                'facilities.context_processors.site_datetime',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

db_path = BASE_DIR / 'db.sqlite3'

# Trên môi trường Vercel Serverless (read-only filesystem ở /var/task),
# ta tự động sao chép db.sqlite3 sang /tmp/db.sqlite3 (nơi có toàn quyền đọc/ghi).
is_serverless = os.environ.get('VERCEL') or os.environ.get('AWS_LAMBDA_FUNCTION_NAME') or '/var/task' in str(BASE_DIR)

if is_serverless:
    tmp_db = '/tmp/db.sqlite3'
    if not os.path.exists(tmp_db):
        try:
            if db_path.exists():
                shutil.copyfile(str(db_path), tmp_db)
                os.chmod(tmp_db, 0o666)
            else:
                open(tmp_db, 'a').close()
                os.chmod(tmp_db, 0o666)
        except Exception:
            pass
    if os.path.exists(tmp_db):
        try:
            os.chmod(tmp_db, 0o666)
        except Exception:
            pass
        db_path = tmp_db

    # Lưu session vào signed cookies thay vì DB để tránh write database ở mỗi request trên serverless
    SESSION_ENGINE = 'django.contrib.sessions.backends.signed_cookies'
    SESSION_COOKIE_AGE = 86400 * 7
    SESSION_SAVE_EVERY_REQUEST = True

DATABASE_URL = (
    os.environ.get('DATABASE_URL')
    or os.environ.get('POSTGRES_URL')
    or os.environ.get('DATABASE_URL_UNPOOLED')
    or os.environ.get('POSTGRES_URL_NON_POOLING')
    or ''
).strip()

if DATABASE_URL:
    import dj_database_url

    DATABASES = {
        'default': dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=300,
            conn_health_checks=True,
            ssl_require=True,
        )
    }
    DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': db_path,
        }
    }

# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
LANGUAGE_CODE = 'vi'

TIME_ZONE = 'Asia/Ho_Chi_Minh'

USE_I18N = True

USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

# ---------------------------------------------------------------------------
# BẢN ĐỒ (Leaflet) - Cấu hình nhà cung cấp tile
# ---------------------------------------------------------------------------
# Google Maps API key (tùy chọn). Để trống => dùng tile Google Maps công khai
# (mt*.google.com) hoặc OpenStreetMap dự phòng, KHÔNG cần key.
#   - Tạo key miễn phí: https://console.cloud.google.com/apis/credentials
#   - Bật API: Maps JavaScript API + Maps Static API + Geocoding API
#   - Giới hạn theo HTTP referrer để tránh bị lạm dụng
#   - Nạp qua biến môi trường: GOOGLE_MAPS_API_KEY=xxx  (không hardcode)
GOOGLE_MAPS_API_KEY = os.environ.get('GOOGLE_MAPS_API_KEY', '').strip()

# Cho phép dùng tile Google Maps công khai (không cần key) làm dự phòng.
# Lưu ý: đây là endpoint nội bộ của Google, không phải API chính thức được
# hỗ trợ cho sản phẩm thương mại — nên dùng cho demo/môi trường dev.
# Khi deploy production, hãy đặt GOOGLE_MAPS_API_KEY để dùng API chính thức.
GOOGLE_MAPS_KEYLESS_TILES = os.environ.get(
    'GOOGLE_MAPS_KEYLESS_TILES', 'true'
).lower() in ('true', '1', 'yes')


# ===========================================================================
# TÀI KHOẢN NHẬN PHÍ DUY TRÌ CỦA ADMIN WEB (VietQR)
# ===========================================================================
# Chủ sân chuyển khoản phí duy trì vào tài khoản này rồi tải biên lai lên
# trang "Xác Thực & Gói Duy Trì". Trang gói dịch vụ sinh mã VietQR động
# (kèm đúng số tiền + nội dung) từ 4 giá trị dưới đây.
# Giá trị mặc định là TÀI KHOẢN DEMO đã dùng sẵn trong dữ liệu mẫu của dự án
# (trùng số demo 0988112233 trong users/apps.py / seed_data.py) — KHI ĐI VÀO
# VẬN HÀNH THẬT, Admin phải thay bằng tài khoản thật qua biến môi trường
# (file .env): ADMIN_PAYMENT_BANK_NAME / ADMIN_PAYMENT_BANK_ID /
# ADMIN_PAYMENT_ACCOUNT_NUMBER / ADMIN_PAYMENT_ACCOUNT_HOLDER.
ADMIN_PAYMENT_BANK_NAME = os.environ.get('ADMIN_PAYMENT_BANK_NAME', 'MBBank')
ADMIN_PAYMENT_BANK_ID = os.environ.get('ADMIN_PAYMENT_BANK_ID', 'mb')
ADMIN_PAYMENT_ACCOUNT_NUMBER = os.environ.get('ADMIN_PAYMENT_ACCOUNT_NUMBER', '0988112233')
ADMIN_PAYMENT_ACCOUNT_HOLDER = os.environ.get('ADMIN_PAYMENT_ACCOUNT_HOLDER', 'SPORTBOOK')


MEDIA_URL = '/media/'
if is_serverless:
    MEDIA_ROOT = '/tmp/media'
    os.makedirs(MEDIA_ROOT, exist_ok=True)
else:
    MEDIA_ROOT = BASE_DIR / 'media'

# Lưu toàn bộ ảnh upload (KYC, Bill, Avatar, Ảnh sân) vào Database (Neon PostgreSQL / SQLite)
# để không bao giờ bị mất ảnh (404) khi Vercel chạy nhiều container Serverless.
STORAGES = {
    'default': {
        'BACKEND': 'config.db_storage.DatabaseMediaStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

LOGIN_URL = '/users/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ===========================================================================
# RESTful API (Django REST Framework) & Xác thực JWT (SimpleJWT)
# ===========================================================================
# Yêu cầu đề tài: "Hoàn thiện RESTful API và Xác thực (Sử dụng JWT / Sanctum)".
# API phục vụ cho Frontend ReactJS/Flutter gọi từ domain khác (CORS đã bật).

INSTALLED_APPS += [
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'api',
]

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ),
    'DEFAULT_PAGINATION_CLASS': 'api.pagination.FlexiblePageNumberPagination',
    'PAGE_SIZE': 20,
    'DATETIME_FORMAT': '%Y-%m-%dT%H:%M:%S%z',
    'DATE_FORMAT': '%Y-%m-%d',
    'TIME_FORMAT': '%H:%M',
}

# --- JWT ---
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=1),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': False,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
}

# --- CORS: cho phép Frontend ReactJS/Flutter gọi API ---
CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOWED_ORIGINS = [
    'http://localhost:3000',   # React (Vite/CRA)
    'http://localhost:5173',   # React (Vite mặc định)
    'http://127.0.0.1:3000',
    'http://127.0.0.1:5173',
]
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS += [
    'http://localhost:3000',
    'http://localhost:5173',
    'http://127.0.0.1:3000',
    'http://127.0.0.1:5173',
]
