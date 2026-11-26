from django.contrib.auth.views import LoginView, LogoutView
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.http import require_safe


@require_safe
def health(request):
    return JsonResponse({'status': 'ok'})


urlpatterns = [
    path('salud/', health, name='health'),
    path('ingresar/', LoginView.as_view(template_name='registration/login.html', redirect_authenticated_user=True), name='login'),
    path('salir/', LogoutView.as_view(), name='logout'),
    path('', include('obra_control.urls')),
]
