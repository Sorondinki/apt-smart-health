import os
from pathlib import Path
BASE_DIR=Path(__file__).resolve().parent.parent
SECRET_KEY=os.environ['HEALTH_PILOT_SECRET']
if len(SECRET_KEY)<50: raise RuntimeError('Pilot secret must be random and at least 50 characters')
DEBUG=False
ALLOWED_HOSTS=['127.0.0.1','localhost']
INSTALLED_APPS=['django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','healthpilot']
MIDDLEWARE=['django.middleware.security.SecurityMiddleware','django.contrib.sessions.middleware.SessionMiddleware','django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','django.middleware.clickjacking.XFrameOptionsMiddleware','healthpilot.views.PilotHeaders']
ROOT_URLCONF='healthpilot.urls'
TEMPLATES=[{'BACKEND':'django.template.backends.django.DjangoTemplates','DIRS':[],'APP_DIRS':True,'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth']}}]
WSGI_APPLICATION='healthpilot.wsgi.application'
DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':os.environ.get('HEALTH_PILOT_DB',str(BASE_DIR/'pilot.sqlite3')), 'OPTIONS':{'timeout':10}}}
AUTH_PASSWORD_VALIDATORS=[{'NAME':'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},{'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator','OPTIONS':{'min_length':12}},{'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'},{'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'}]
LANGUAGE_CODE='en-us'; TIME_ZONE='Africa/Lagos'; USE_TZ=True
DEFAULT_AUTO_FIELD='django.db.models.BigAutoField'
LOGIN_URL='/login/'; SESSION_COOKIE_NAME='apt_health_pilot_session'; CSRF_COOKIE_NAME='apt_health_pilot_csrf'; SESSION_COOKIE_HTTPONLY=True; SESSION_COOKIE_SAMESITE='Strict'; CSRF_COOKIE_SAMESITE='Strict'; SESSION_COOKIE_AGE=1800; SESSION_EXPIRE_AT_BROWSER_CLOSE=True
X_FRAME_OPTIONS='DENY'; SECURE_CONTENT_TYPE_NOSNIFF=True; SECURE_REFERRER_POLICY='no-referrer'
DATA_UPLOAD_MAX_MEMORY_SIZE=16384; DATA_UPLOAD_MAX_NUMBER_FIELDS=20
# Deliberately local HTTP only, not public-facing. Never reverse proxy this pilot.
