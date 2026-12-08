from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import IniciarSesionView, MiFirmaView

app_name = "usuarios"

urlpatterns = [
    path("login/", IniciarSesionView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("mi-firma/", MiFirmaView.as_view(), name="mi_firma"),
]
