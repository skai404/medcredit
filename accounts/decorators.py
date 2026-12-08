"""
Декораторы разграничения доступа (RBAC) на серверной стороне.
"""

from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(*allowed_roles):
    """
    Проверяет, что текущий авторизованный пользователь имеет одну из разрешённых ролей.
    Суперпользователи Django всегда имеют доступ к роли admin.
    """
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            user = request.user
            if getattr(user, 'is_blocked', False):
                messages.error(request, 'Доступ запрещён: учётная запись заблокирована.')
                return redirect('accounts:login')

            has_access = user.role in allowed_roles or (
                'admin' in allowed_roles and user.is_superuser
            )
            if not has_access:
                raise PermissionDenied('У вас нет прав для доступа к этой странице.')
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator
