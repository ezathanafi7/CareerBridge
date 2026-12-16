"""Access control for views (REQ_F011): who may open which page."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """Allow a view only for logged-in users with one of the given roles.

    Not logged in -> redirected to the login page.  Logged in with another role -> 403 page.
    """

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def jobseeker_required(view_func):
    from apps.accounts.models import Role

    return role_required(Role.JOB_SEEKER)(view_func)


def employer_required(view_func):
    from apps.accounts.models import Role

    return role_required(Role.EMPLOYER)(view_func)


def admin_required(view_func):
    from apps.accounts.models import Role

    return role_required(Role.ADMIN)(view_func)
