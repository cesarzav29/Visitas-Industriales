"""Validaciones y correcciones: filtro por departamento, visitas vencidas y reglas de captura."""
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from core.empresas_forms import EmpresaForm
from core.forms import GrupoForm, MateriaForm, OperadorForm, UnidadForm
from core.models import Carrera, Departamento, Grupo, Materia
from periodos.models import PeriodoVisitas
from usuarios.models import Rol

from .models import SolicitudVisita
from .tests import crear_usuario

Estado = SolicitudVisita.Estado


class FlujoJefesTests(TestCase):
    def setUp(self):
        self.docente = crear_usuario("docente@prueba.itq", Rol.Clave.DOCENTE)
        self.vinculacion = crear_usuario("vinc@prueba.itq", Rol.Clave.JEFE_PROY_VINC)
        self.dgtv = crear_usuario("dgtv@prueba.itq", Rol.Clave.DGTV)
        self.sistemas = Departamento.objects.create(nombre="Sistemas y Computación")
        self.industrial = Departamento.objects.create(nombre="Ingeniería Industrial")
        self.jefe_sistemas = crear_usuario("sistemas@prueba.itq", Rol.Clave.JEFE_DEPTO)
        self.jefe_sistemas.departamento = self.sistemas
        self.jefe_sistemas.save()
        self.jefe_industrial = crear_usuario("industrial@prueba.itq", Rol.Clave.JEFE_DEPTO)
        self.jefe_industrial.departamento = self.industrial
        self.jefe_industrial.save()
        carrera = Carrera.objects.create(nombre="Ingeniería en Sistemas Computacionales", departamento=self.sistemas)
        materia = Materia.objects.create(clave="SCD-1027", nombre="Redes", semestre=5)
        materia.carreras.add(carrera)
        self.grupo = Grupo.objects.create(clave="5SA", materia=materia, docente=self.docente, periodo="AGO-DIC 2026")

    def _solicitud(self, estado=Estado.ENVIADA, dias=10):
        s = SolicitudVisita.objects.create(
            grupo=self.grupo, numero_alumnos=30, empresas="Empresa A", fecha_visita=date.today() + timedelta(days=dias),
            objetivo="Conocer el centro de datos", docente=self.docente, estado=Estado.ENVIADA,
        )
        if estado in (Estado.VERIFICADA, Estado.APROBADA):
            s.cambiar_estado(Estado.VERIFICADA, self.vinculacion)
        if estado == Estado.APROBADA:
            s.cambiar_estado(Estado.APROBADA, self.jefe_sistemas)
        return s

    # --- Jefe de departamento solo ve y firma lo de su departamento ---
    def test_jefe_de_otro_departamento_no_ve_ni_firma(self):
        s = self._solicitud(Estado.VERIFICADA)
        self.client.force_login(self.jefe_industrial)
        self.assertEqual(self.client.get(reverse("solicitudes:detalle_jefe_depto", args=[s.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("solicitudes:aprobar", args=[s.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("solicitudes:rechazar", args=[s.pk]), {"comentario": "x"}).status_code, 404)
        s.refresh_from_db()
        self.assertEqual(s.estado, Estado.VERIFICADA)

    def test_jefe_del_departamento_si_ve_el_detalle(self):
        s = self._solicitud(Estado.VERIFICADA)
        self.client.force_login(self.jefe_sistemas)
        self.assertEqual(self.client.get(reverse("solicitudes:detalle_jefe_depto", args=[s.pk])).status_code, 200)

    # --- Visitas con fecha pasada ---
    def _vencer(self, s):
        SolicitudVisita.objects.filter(pk=s.pk).update(fecha_visita=date.today() - timedelta(days=1))
        s.refresh_from_db()
        return s

    def test_no_se_firma_una_visita_vencida(self):
        s = self._vencer(self._solicitud(Estado.ENVIADA))
        self.assertTrue(s.visita_vencida)
        self.client.force_login(self.vinculacion)
        self.client.post(reverse("solicitudes:firmar", args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual(s.estado, Estado.ENVIADA)

    def test_no_se_aprueba_una_visita_vencida(self):
        s = self._vencer(self._solicitud(Estado.VERIFICADA))
        self.client.force_login(self.jefe_sistemas)
        self.client.post(reverse("solicitudes:aprobar", args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual(s.estado, Estado.VERIFICADA)

    def test_no_se_recibe_una_visita_vencida(self):
        s = self._vencer(self._solicitud(Estado.APROBADA))
        self.client.force_login(self.dgtv)
        self.client.post(reverse("solicitudes:recibir", args=[s.pk]), {"comentario": ""})
        s.refresh_from_db()
        self.assertEqual(s.estado, Estado.APROBADA)


class ValidacionesCatalogosTests(TestCase):
    def setUp(self):
        self.depto = Departamento.objects.create(nombre="Sistemas y Computación")
        self.carrera = Carrera.objects.create(nombre="ISC", departamento=self.depto)
        self.docente = crear_usuario("docente@prueba.itq", Rol.Clave.DOCENTE)

    def _materia(self, **cambios):
        datos = {"clave": "SCD-1027", "nombre": "Redes", "semestre": 5, "carreras": [self.carrera.pk]}
        datos.update(cambios)
        return MateriaForm(datos)

    def test_materia_clave_con_formato_de_reticula(self):
        self.assertTrue(self._materia(clave="scd-1027").is_valid())
        for mala in ("SCD1027", "SC-1027", "123-ABCD", "REDES"):
            self.assertIn("clave", self._materia(clave=mala).errors, mala)

    def test_materia_semestre_de_1_a_12(self):
        for malo in (0, 13, -1):
            self.assertIn("semestre", self._materia(semestre=malo).errors, malo)
        self.assertTrue(self._materia(semestre=12).is_valid())

    def test_grupo_periodo_con_formato_y_sin_duplicados(self):
        materia = Materia.objects.create(clave="SCD-1027", nombre="Redes", semestre=5)
        datos = {"clave": "5sa", "materia": materia.pk, "docente": self.docente.pk, "periodo": "AGO-DIC 2026"}
        form = GrupoForm(datos)
        self.assertTrue(form.is_valid(), form.errors)
        grupo = form.save()
        self.assertEqual(grupo.clave, "5SA")
        self.assertFalse(GrupoForm(datos).is_valid())  # mismo grupo, materia y periodo
        with self.assertRaises(ValidationError):
            Grupo(clave="5SB", materia=materia, docente=self.docente, periodo="Agosto 2026").full_clean()

    def test_periodo_fechas_dentro_del_semestre(self):
        bueno = PeriodoVisitas(semestre="AGO-DIC", anio=2026, fecha_inicio=date(2026, 8, 10), fecha_fin=date(2026, 12, 10))
        bueno.full_clean()
        for inicio, fin in ((date(2026, 7, 1), date(2026, 12, 1)), (date(2026, 8, 10), date(2027, 1, 10))):
            with self.assertRaises(ValidationError):
                PeriodoVisitas(semestre="AGO-DIC", anio=2026, fecha_inicio=inicio, fecha_fin=fin).full_clean()
        with self.assertRaises(ValidationError):
            PeriodoVisitas(semestre="ENE-JUN", anio=2027, fecha_inicio=date(2027, 1, 10), fecha_fin=date(2027, 7, 5)).full_clean()

    def test_operador_activo_con_licencia_vencida(self):
        ayer = (date.today() - timedelta(days=1)).isoformat()
        self.assertIn("vigencia_licencia", OperadorForm({"vigencia_licencia": ayer, "activo": "on"}).errors)
        self.assertNotIn("vigencia_licencia", OperadorForm({"vigencia_licencia": ayer}).errors)  # inactivo: se permite
        futuro = (date.today() + timedelta(days=90)).isoformat()
        self.assertNotIn("vigencia_licencia", OperadorForm({"vigencia_licencia": futuro, "activo": "on"}).errors)

    def test_empresa_telefonos_de_10_digitos(self):
        base = {"nombre": "Kio", "direccion": "Av. 1", "ciudad": "Querétaro", "telefono": "442-123-4567",
                "titular_nombre": "T", "titular_cargo": "D", "contacto_nombre": "C", "contacto_correo": "c@kio.mx",
                "contacto_telefono": "442 765 4321", "cupo_maximo": 30, "activa": "on"}
        form = EmpresaForm(base)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["telefono"], "4421234567")
        for malo in ("123", "44212345678", "abcdefghij"):
            self.assertIn("telefono", EmpresaForm({**base, "telefono": malo}).errors, malo)
            self.assertIn("contacto_telefono", EmpresaForm({**base, "contacto_telefono": malo}).errors, malo)

    def test_unidad_capacidad_maxima_60(self):
        datos = {"placas": "abc-123", "descripcion": "Autobús", "activa": "on"}
        self.assertIn("capacidad", UnidadForm({**datos, "capacidad": 61}).errors)
        self.assertNotIn("capacidad", UnidadForm({**datos, "capacidad": 60}).errors)
