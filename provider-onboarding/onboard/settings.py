import os
from pathlib import Path
BASE_DIR=Path(__file__).resolve().parent.parent
SECRET_KEY=os.environ['HEALTH_ONBOARD_SECRET']
if len(SECRET_KEY)<50: raise RuntimeError('Random application secret required')
PUBLIC=os.environ.get('HEALTH_ONBOARD_MODE')=='public'
SIGNUPS_OPEN=os.environ.get('HEALTH_SIGNUPS_OPEN')=='1'
RESEND_KEY=os.environ.get('HEALTH_RESEND_KEY','')
ORIGIN='https://hospital.bjsub.com.ng' if PUBLIC else 'http://127.0.0.1:46185'
OFFICE_OWNER_EMAIL='contact.aprotech@gmail.com'
if PUBLIC and SIGNUPS_OPEN and not RESEND_KEY: raise RuntimeError('Mail service required before opening registration')
ALLOWED_HOSTS=['hospital.bjsub.com.ng'] if PUBLIC else ['127.0.0.1','localhost']
DEBUG=False
INSTALLED_APPS=['django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','django_otp','django_otp.plugins.otp_totp','onboard']
MIDDLEWARE=['django.middleware.security.SecurityMiddleware','django.contrib.sessions.middleware.SessionMiddleware','django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','django_otp.middleware.OTPMiddleware','django.middleware.clickjacking.XFrameOptionsMiddleware','onboard.views.AccessHeaders']
ROOT_URLCONF='onboard.urls'
TEMPLATES=[{'BACKEND':'django.template.backends.django.DjangoTemplates','APP_DIRS':True,'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth']}}]
WSGI_APPLICATION='onboard.wsgi.application'
DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':os.environ.get('HEALTH_ONBOARD_DB',str(BASE_DIR/'onboard.sqlite3')),'OPTIONS':{'timeout':10,'transaction_mode':'IMMEDIATE'}}}
AUTH_PASSWORD_VALIDATORS=[{'NAME':'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},{'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator','OPTIONS':{'min_length':12}},{'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'},{'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'}]
LOGIN_URL='/login/'; SESSION_COOKIE_NAME='apt_health_onboard_session'; CSRF_COOKIE_NAME='apt_health_onboard_csrf'; SESSION_COOKIE_HTTPONLY=True; SESSION_COOKIE_SAMESITE='Lax'; CSRF_COOKIE_SAMESITE='Strict'; SESSION_COOKIE_AGE=1800; SESSION_EXPIRE_AT_BROWSER_CLOSE=True
SESSION_COOKIE_SECURE=PUBLIC; CSRF_COOKIE_SECURE=PUBLIC; SECURE_SSL_REDIRECT=PUBLIC
SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https') if PUBLIC else None
SECURE_HSTS_SECONDS=31536000 if PUBLIC else 0; SECURE_HSTS_INCLUDE_SUBDOMAINS=False; SECURE_HSTS_PRELOAD=False
SECURE_CONTENT_TYPE_NOSNIFF=True; SECURE_REFERRER_POLICY='same-origin'; X_FRAME_OPTIONS='DENY'; DATA_UPLOAD_MAX_MEMORY_SIZE=16384; DATA_UPLOAD_MAX_NUMBER_FIELDS=20
LANGUAGE_CODE='en-us'; TIME_ZONE='Africa/Lagos'; USE_TZ=True; DEFAULT_AUTO_FIELD='django.db.models.BigAutoField'; PASSWORD_RESET_TIMEOUT=1800
EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'; OTP_TOTP_ISSUER='APT Smart Health Office'

# Optional short-lived relay credentials for the private connectivity rehearsal.
HEALTH_TURN_SECRET=os.environ.get('HEALTH_TURN_SECRET','')
if HEALTH_TURN_SECRET and len(HEALTH_TURN_SECRET)<32: raise RuntimeError('TURN secret too short')
HEALTH_TURN_HOST='64.227.14.127'

# Nginx permits 600 KiB only for the authenticated evidence endpoint.
FILE_UPLOAD_MAX_MEMORY_SIZE=600*1024
DATA_UPLOAD_MAX_NUMBER_FILES=1

# Off by default. Enable only after Global has independently verified this
# product's relay and activated its own consent/attribution policy.
HEALTH_REFERRAL_ENABLED=os.environ.get('HEALTH_REFERRAL_ENABLED')=='1'
HEALTH_REFERRAL_SECRET=os.environ.get('APT_GLOBAL_HEALTH_REFERRAL_SECRET','')
if HEALTH_REFERRAL_ENABLED and (len(HEALTH_REFERRAL_SECRET.encode())<32 or HEALTH_REFERRAL_SECRET==SECRET_KEY):
    raise RuntimeError('Distinct Health referral signing secret required')
