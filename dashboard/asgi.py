import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dashboard.settings")

from django.core.asgi import get_asgi_application

django_application = get_asgi_application()

from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator
from django.conf import settings
from django.urls import re_path

from donors.bridge import BrowserViewer

application = ProtocolTypeRouter({
    "http": django_application,
    "websocket": OriginValidator(AuthMiddlewareStack(URLRouter([
        re_path(r"^ws/cbs/(?P<job_id>[0-9a-f-]{36})/$", BrowserViewer.as_asgi()),
    ])), [settings.APP_ORIGIN]),
})
