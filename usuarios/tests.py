"""Pruebas de TQV-28 y TQV-29.  Correr con:  python manage.py test usuarios"""
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse

from .models import Rol, Usuario
from .permisos import rol_requerido


class RolesTests(TestCase):
    def test_existen_todos_los_roles(self):
        self.assertEqual(Rol.objects.count(), len(Rol.Clave.choices))

    def test_superusuario_tiene_rol_admin(self):
        admin = Usuario.objects.create_superuser("admin@prueba.itq", "x", nombres="A", apellido_paterno="B")
        self.assertEqual(admin.rol.clave, Rol.Clave.ADMIN)


class PermisosTests(TestCase):
    def setUp(self):
        self.docente = Usuario.objects.create_user(
            "docente@prueba.itq", "Prueba123!", nombres="Ana", apellido_paterno="López",
            rol=Rol.objects.get(clave=Rol.Clave.DOCENTE),
        )

        @rol_requerido(Rol.Clave.JEFE_DEPTO)
        def solo_jefes(request):
            return HttpResponse("ok")

        self.vista = solo_jefes
        self.factory = RequestFactory()

    def test_rol_correcto_si_entra(self):
        self.assertTrue(self.docente.tiene_rol(Rol.Clave.DOCENTE))

    def test_rol_incorrecto_no_entra(self):
        request = self.factory.get("/")
        request.user = self.docente
        with self.assertRaises(PermissionDenied):
            self.vista(request)


class LoginTests(TestCase):
    def setUp(self):
        Usuario.objects.create_user(
            "docente@prueba.itq", "Prueba123!", nombres="Ana", apellido_paterno="López",
            rol=Rol.objects.get(clave=Rol.Clave.DOCENTE),
        )

    def test_inicio_pide_login(self):
        respuesta = self.client.get(reverse("home"))
        self.assertRedirects(respuesta, f"{reverse('usuarios:login')}?next=/")

    def test_login_correcto(self):
        respuesta = self.client.post(reverse("usuarios:login"), {"username": "docente@prueba.itq", "password": "Prueba123!"})
        self.assertRedirects(respuesta, reverse("home"), fetch_redirect_response=False)

    def test_login_incorrecto(self):
        respuesta = self.client.post(reverse("usuarios:login"), {"username": "docente@prueba.itq", "password": "mal"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["form"].errors)

    def test_cerrar_sesion(self):
        self.client.login(username="docente@prueba.itq", password="Prueba123!")
        respuesta = self.client.post(reverse("usuarios:logout"))
        self.assertRedirects(respuesta, reverse("usuarios:login"))


class FirmaDigitalizadaTests(TestCase):
    """Cada usuario sube o dibuja su firma y aparece en el formato -01."""

    PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            "docente.firma@prueba.itq", "Prueba123!", nombres="Laura", apellido_paterno="Méndez",
            rol=Rol.objects.get(clave=Rol.Clave.DOCENTE),
        )
        self.client.force_login(self.usuario)

    def test_guardar_y_borrar_firma(self):
        r = self.client.post(reverse("usuarios:mi_firma"), {"firma": self.PNG})
        self.assertRedirects(r, reverse("usuarios:mi_firma"))
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.firma, self.PNG)
        self.client.post(reverse("usuarios:mi_firma"), {"borrar": "1"})
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.firma, "")

    def test_rechaza_lo_que_no_es_imagen(self):
        for valor in ("hola", "data:image/png;base64,no-es-base64!!", "data:image/png;base64,aG9sYQ=="):
            r = self.client.post(reverse("usuarios:mi_firma"), {"firma": valor})
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.context["form"].errors)
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.firma, "")

    def test_admin_no_tiene_firma(self):
        admin = Usuario.objects.create_user("admin.firma@prueba.itq", "Prueba123!", nombres="Admin",
                                            apellido_paterno="X", rol=Rol.objects.get(clave=Rol.Clave.ADMIN))
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("usuarios:mi_firma")).status_code, 403)

    def test_requiere_sesion(self):
        self.client.logout()
        r = self.client.get(reverse("usuarios:mi_firma"))
        self.assertEqual(r.status_code, 302)
