"""
Middleware для проверки блокировки пользователя.
"""

from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect


class BlockedUserMiddleware:
    """Принудительно завершает сессию, если пользователь был заблокирован администратором."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and getattr(request.user, 'is_blocked', False):
            logout(request)
            messages.error(request, 'Ваша учётная запись заблокирована администратором.')
            return redirect('accounts:login')
        return self.get_response(request)
