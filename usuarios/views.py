"""TQV-29 · Inicio y cierre de sesión."""
from django.contrib.auth.views import LoginView

from .forms import LoginForm


class IniciarSesionView(LoginView):
    template_name = "usuarios/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


# --- Firma autógrafa digitalizada ---
from django.contrib import messages
from .models import Rol
from .permisos import RolRequeridoMixin
from django.shortcuts import redirect
from django.views.generic import FormView

from .forms import FirmaForm


class MiFirmaView(RolRequeridoMixin, FormView):
    """Cada usuario sube o dibuja su firma una sola vez; solo puede cambiar la suya.
    Solo la usan quienes firman formatos: docente, los dos jefes y DGTV (oficios -02 y -04)."""

    roles_permitidos = [Rol.Clave.DOCENTE, Rol.Clave.JEFE_PROY_VINC, Rol.Clave.JEFE_DEPTO, Rol.Clave.DGTV]

    template_name = "usuarios/mi_firma.html"
    form_class = FirmaForm

    def post(self, request, *args, **kwargs):
        if "borrar" in request.POST:
            request.user.firma = ""
            request.user.save(update_fields=["firma"])
            messages.success(request, "Se borró tu firma. En los formatos saldrá solo «Firmado electrónicamente».")
            return redirect("usuarios:mi_firma")
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        self.request.user.firma = form.cleaned_data["firma"]
        self.request.user.save(update_fields=["firma"])
        messages.success(self.request, "Tu firma quedó guardada. Aparecerá en los formatos que firmes.")
        return redirect("usuarios:mi_firma")
