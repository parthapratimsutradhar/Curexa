import environ

# Initialize environment
env = environ.Env(
    # DEBUG
    DEBUG=(bool, False),

    # SECRET KEY
    SECRET_KEY=(str, ''),

    # DB
    DATABASE_NAME=(str, ''),
    DATABASE_USER=(str, ''),
    DATABASE_PASSWORD=(str, ''),
    DATABASE_HOST=(str, ''),
    DATABASE_PORT=(str, ''),

    # EMAIL
    EMAIL_ID=(str, ''),
    EMAIL_PASSWORD=(str, ''),

    # Deployment/cache
    ALLOWED_HOSTS=(list, []),
    CSRF_TRUSTED_ORIGINS=(list, []),
    CORS_ALLOWED_ORIGINS=(list, []),
    OTP_CACHE_BACKEND=(str, 'locmem'),
    OTP_CACHE_TABLE=(str, 'otp_cache'),
    TRUST_X_FORWARDED_PROTO=(bool, False),
    SECURE_SSL_REDIRECT=(bool, False),
    SECURE_HSTS_SECONDS=(int, 0),
)

env.read_env()