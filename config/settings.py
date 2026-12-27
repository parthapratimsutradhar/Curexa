from pathlib import Path
from env_config import env
import os
from datetime import timedelta

BASE_DIR = Path(__file__).resolve().parent.parent
PRESCRIPTION_OCR_ENABLED = env.bool("PRESCRIPTION_OCR_ENABLED", default=True)
PRESCRIPTION_OCR_DEVICE = env("PRESCRIPTION_OCR_DEVICE", default="cpu")
PRESCRIPTION_OCR_MODEL_DIR = env("PRESCRIPTION_OCR_MODEL_DIR", default=str(BASE_DIR / "private_uploads" / "ml_models"))
PRESCRIPTION_OCR_OFFLINE = env.bool("PRESCRIPTION_OCR_OFFLINE", default=True)
PRESCRIPTION_OCR_LANG = env("PRESCRIPTION_OCR_LANG", default="en")
PRESCRIPTION_MAX_FILE_SIZE_MB = env.int("PRESCRIPTION_MAX_FILE_SIZE_MB", default=15)
PRESCRIPTION_MAX_PAGES = env.int("PRESCRIPTION_MAX_PAGES", default=10)
PRESCRIPTION_REVIEW_REQUIRED = env.bool("PRESCRIPTION_REVIEW_REQUIRED", default=True)
PRESCRIPTION_MODEL_VERSION = env("PRESCRIPTION_MODEL_VERSION", default="1.0.0")
PRESCRIPTION_OCR_PROCESSING_TIMEOUT_SECONDS = env.int(
    "PRESCRIPTION_OCR_PROCESSING_TIMEOUT_SECONDS",
    default=900,
)
SECRET_KEY = env('SECRET_KEY')
DEBUG = env('DEBUG')
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])

# Application definition
INSTALLED_APPS = [    
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles', 

    'django_extensions', # show_urls 

    # Third Party Apps
    'rest_framework',
    'rest_framework_simplejwt.token_blacklist',
    'drf_spectacular',
    'django_filters',
    
    'cloudinary',
    'cloudinary_storage',
    
    # Custom Apps
    'apps.accounts',
    'apps.admin_panel',
    'apps.core',
    'apps.docbook',
    'apps.doctors',
    'apps.medistore',
    'apps.orders',
    'apps.labtests'
]

# Auto-create centralized migration packages
migration_base = BASE_DIR / "apps" / "core" / "migrations"

migration_base.mkdir(parents=True, exist_ok=True)
(migration_base / "__init__.py").touch(exist_ok=True)

for app in INSTALLED_APPS:
    if app.startswith("apps."):
        app_name = app.split(".")[-1]

        if app_name not in {
            "accounts",
            "doctors",
            "docbook",
            "medistore",
            "orders",
            "labtests",
        }:
            continue

        folder = migration_base / app_name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "__init__.py").touch(exist_ok=True)

# Middleware
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
]


# Migration Modules
MIGRATION_MODULES = {
    'accounts': 'apps.core.migrations.accounts',
    'doctors': 'apps.core.migrations.doctors',
    'docbook': 'apps.core.migrations.docbook',
    'medistore': 'apps.core.migrations.medistore',
    'orders': 'apps.core.migrations.orders',
    'labtests': 'apps.core.migrations.labtests',
}


ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': ['templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.authenticated_user_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DATABASE_NAME'),
        'USER': env('DATABASE_USER'),
        'PASSWORD': env('DATABASE_PASSWORD'),
        'HOST': env('DATABASE_HOST'),
        'PORT': env('DATABASE_PORT'),
    }
}

# Password validation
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

# Caching
CACHES = {
}
OTP_CACHE_BACKEND = env("OTP_CACHE_BACKEND", default="locmem")
if OTP_CACHE_BACKEND == "db":
    CACHES["default"] = {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": env("OTP_CACHE_TABLE", default="otp_cache"),
    }
else:
    CACHES["default"] = {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "otp-cache",
    }

# REST Framework Configuration
REST_FRAMEWORK = {
    # Authentication
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'apps.core.utilities.authentication.CookieJWTAuthentication',
    ),

    # Permissions
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),

    # Throttling
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.UserRateThrottle',
        'rest_framework.throttling.AnonRateThrottle',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'user': '1000/day',
        'anon': '100/day',
    },

    # Filtering & Ordering
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.OrderingFilter',
    ),

    # Pagination
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,

    # Schema generation
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# Simple JWT Configuration
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),

    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,

    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
}


# CSRF Configuration
CSRF_COOKIE_HTTPONLY = False      # JS must read it
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG

if env.bool("TRUST_X_FORWARDED_PROTO", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=False)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = SECURE_HSTS_SECONDS > 0

# # Security Settings
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin-allow-popups'
SECURE_REFERRER_POLICY = 'no-referrer-when-downgrade'
# SECURE_SSL_REDIRECT = True
# SECURE_HSTS_SECONDS = 31536000
# SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# SECURE_HSTS_PRELOAD = True
# SECURE_BROWSER_XSS_FILTER = True
# SECURE_CONTENT_TYPE_NOSNIFF = True

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
APPOINTMENT_HOLD_MINUTES = env.int("APPOINTMENT_HOLD_MINUTES", default=10)
APPOINTMENT_CANCELLATION_CUTOFF_HOURS = env.int(
    "APPOINTMENT_CANCELLATION_CUTOFF_HOURS",
    default=2,
)
LAB_BOOKING_HOLD_MINUTES = env.int("LAB_BOOKING_HOLD_MINUTES", default=10)
LAB_TEST_MAX_ADVANCE_DAYS = env.int("LAB_TEST_MAX_ADVANCE_DAYS", default=30)
LAB_TEST_SLOT_CAPACITY = env.int("LAB_TEST_SLOT_CAPACITY", default=4)
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'

STATICFILES_DIRS = [
    os.path.join(BASE_DIR, 'static'),
]

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Email settings
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = env("EMAIL_ID")
EMAIL_HOST_PASSWORD = env("EMAIL_PASSWORD")
SITE_URL = env("SITE_URL", default="http://localhost:8000")
DEFAULT_FROM_EMAIL = "Curexa <" + env("EMAIL_ID") + ">"


GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", default="")

# Cloudinary credentials
CLOUD_NAME=env("CLOUD_NAME")
API_KEY= env("API_KEY")
API_SECRET= env("API_SECRET")

# Default file storage (optional, for all media files)
DEFAULT_FILE_STORAGE = 'cloudinary_storage.storage.MediaCloudinaryStorage'

# Razorpay
RAZORPAY_TEST_KEY_ID=env("RAZORPAY_KEY_ID", default=env("RAZORPAY_TEST_KEY_ID", default=""))
RAZORPAY_TEST_KEY_SECRET=env("RAZORPAY_KEY_SECRET", default=env("RAZORPAY_TEST_KEY_SECRET", default=""))
RAZORPAY_WEBHOOK_SECRET=env("RAZORPAY_WEBHOOK_SECRET", default="")