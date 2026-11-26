from django.conf import settings
from django.contrib.auth.views import redirect_to_login


class PrivateWorkspaceMiddleware:
    """Require a session on the hosted workspace, without changing local flows."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (getattr(settings, 'REQUIRE_WORKSPACE_LOGIN', False)
                and request.path_info not in ('/ingresar/', '/salud/')
                and not request.path_info.startswith('/admin/')
                and not (request.user.is_authenticated and request.user.is_active)):
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        return self.get_response(request)


def deployment_context(request):
    return {'hosted_workspace': getattr(settings, 'REQUIRE_WORKSPACE_LOGIN', False)}
