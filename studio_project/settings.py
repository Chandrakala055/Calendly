import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = 'django-insecure-change-this-in-production'

DEBUG = True

ALLOWED_HOSTS = ['*']

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'calendly_app',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'studio_project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

STATIC_URL = '/static/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ── Calendly Config ──────────────────────────────────────────────
CALENDLY_PAT = os.environ.get('CALENDLY_PAT', 'eyJraWQiOiIxY2UxZTEzNjE3ZGNmNzY2YjNjZWJjY2Y4ZGM1YmFmYThhNjVlNjg0MDIzZjdjMzJiZTgzNDliMjM4MDEzNWI0IiwidHlwIjoiUEFUIiwiYWxnIjoiRVMyNTYifQ.eyJpc3MiOiJodHRwczovL2F1dGguY2FsZW5kbHkuY29tIiwiaWF0IjoxNzcyNDQ1MDA0LCJqdGkiOiI1Y2YxN2RjNi1lOTMwLTQ5ODktOTViMi1jM2QyMDlkNjMwZTQiLCJ1c2VyX3V1aWQiOiI2Y2JhYjI0Yy1hNGQwLTRlYTgtYTcyMS0zM2ZmM2ZlZDgyMDgifQ.qE_GLou6tk6iJWgJz0SUFbiw8ewyco0TQO4mN1xJO-8PvG3_8crlNNJ5_-rS3VL2uEBq5ri9VuSdLfz3mOECyg')
CALENDLY_ORG_URI = os.environ.get('CALENDLY_ORG_URI', 'https://api.calendly.com/organizations/7c1a8aad-69fe-490c-9387-70419a21f269')

# Studio → Calendly Event Type URI mapping
STUDIO_EVENT_TYPES = {
    'mumbai': {
        'name': 'Mumbai Studio',
        'address': '123 Studio Road, Bandra, Mumbai 400050',
        'event_type_uri': 'https://api.calendly.com/event_types/AAAA1111',
    },
    'delhi': {
        'name': 'Delhi Studio',
        'address': '456 Creative Hub, Connaught Place, New Delhi 110001',
        'event_type_uri': 'https://api.calendly.com/event_types/BBBB2222',
    },
    'bangalore': {
        'name': 'Bangalore Studio',
        'address': '789 Tech Park, Koramangala, Bangalore 560034',
        'event_type_uri': 'https://api.calendly.com/event_types/CCCC3333',
    },
    'chennai': {
        'name': 'Chennai Studio',
        'address': '321 Marina Drive, Mylapore, Chennai 600004',
        'event_type_uri': 'https://api.calendly.com/event_types/DDDD4444',
    },
    'hyderabad': {
        'name': 'Hyderabad Studio',
        'address': '654 HITEC City, Madhapur, Hyderabad 500081',
        'event_type_uri': 'https://api.calendly.com/event_types/EEEE5555',
    },
}

# ── Calendly OAuth ───────────────────────────────────────────────
CALENDLY_CLIENT_ID = os.environ.get('CALENDLY_CLIENT_ID', '2HREgW3LS8rlf1zmbRzX6NwF2MhAQzGFxSeO3_YhafQ')
CALENDLY_CLIENT_SECRET = os.environ.get('CALENDLY_CLIENT_SECRET', 'jSWVL1VB1fj3kyKZMEdMMlUbBFXh3-9tJnsfcZBqjBk')
CALENDLY_REDIRECT_URI = 'http://localhost:8000/oauth/callback/'
