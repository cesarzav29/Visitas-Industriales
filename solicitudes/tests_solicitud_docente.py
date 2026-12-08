"""TQV-63 · Solicitud de visita del docente (formato -01) y reglas de cupo."""
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse

from core.models import Alumno, Carrera, Departamento, Empresa, Grupo, Inscripcion, Materia
from periodos.models import PeriodoVisitas
from usuarios.models import Rol, Usuario

from .models import SolicitudVisita

Estado = SolicitudVisita.Estado


def crear_usuario(correo, clave_rol):
    return Usuario.objects.create_user(
        correo, "Prueba123!", nombres="Prueba", apellido_paterno=clave_rol, rol=Rol.objects.get(clave=clave_rol)
    )


def crear_empresa(nombre, cupo):
    return Empresa.objects.create(
        nombre=nombre, direccion="Av. 5 de Febrero 100", ciudad="Querétaro", telefono="4421234567",
        titular_nombre="Ing. Titular", titular_cargo="Director", contacto_nombre="Contacto",
        contacto_correo="contacto@empresa.mx", contacto_telefono="4427654321", cupo_maximo=cupo,
    )


class BaseSolicitudTests(TestCase):
    """Datos comunes: periodo abierto, grupo con 45 inscritos y dos empresas (cupo 30 y 40)."""

    def setUp(self):
        self.docente = crear_usuario("docente@prueba.itq", Rol.Clave.DOCENTE)
        self.otro_docente = crear_usuario("otro@prueba.itq", Rol.Clave.DOCENTE)
        self.vinculacion = crear_usuario("vinc@prueba.itq", Rol.Clave.JEFE_PROY_VINC)
        hoy = date.today()
        self.periodo = PeriodoVisitas.objects.create(
            semestre="AGO-DIC", anio=2026, fecha_inicio=hoy - timedelta(days=30), fecha_fin=hoy + timedelta(days=60), abierto=True
        )
        self.fecha_ok = (hoy + timedelta(days=10)).isoformat()
        depto = Departamento.objects.create(nombre="Sistemas y Computación")
        self.carrera = Carrera.objects.create(nombre="Ingeniería en Sistemas Computacionales", departamento=depto)
        materia = Materia.objects.create(clave="SCD-1027", nombre="Redes", semestre=5)
        materia.carreras.add(self.carrera)
        self.grupo = Grupo.objects.create(clave="5SA", materia=materia, docente=self.docente, periodo="AGO-DIC 2026")
        self.grupo_otro = Grupo.objects.create(clave="5SB", materia=materia, docente=self.otro_docente, periodo="AGO-DIC 2026")
        self._inscribir(self.grupo, 45)
        self.empresa30 = crear_empresa("Kio Networks", 30)
        self.empresa40 = crear_empresa("Axtel", 40)
        self.client.force_login(self.docente)

    def _inscribir(self, grupo, cantidad):
        for i in range(cantidad):
            alumno = Alumno.objects.create(
                no_control=f"2114{grupo.pk:02d}{i:02d}", nombres="Alumno", apellido_paterno=str(i),
                sexo="H", carrera=self.carrera, no_seguro_facultativo="12345678901",
            )
            Inscripcion.objects.create(alumno=alumno, grupo=grupo)

    def _datos(self, **extra):
        datos = {
            "grupo": self.grupo.pk, "objetivo": "Conocer el centro de datos",
            "empresa_opcion1": self.empresa30.pk, "empresa_opcion2": self.empresa40.pk,
            "fecha_visita": self.fecha_ok, "punto_salida": "CENTRO",
            "numero_alumnos": 30, "alumnos_hombres": 18, "alumnos_mujeres": 12, "accion": "borrador",
        }
        datos.update(extra)
        return datos

    def _errores(self, respuesta, campo):
        return " ".join(respuesta.context["form"].errors.get(campo, []))


class SolicitudDocenteTests(BaseSolicitudTests):

    def test_solo_el_docente_crea_solicitudes(self):
        self.assertEqual(self.client.get(reverse("solicitudes:nueva")).status_code, 200)
        self.client.force_login(crear_usuario("dgtv@prueba.itq", Rol.Clave.DGTV))
        self.assertEqual(self.client.get(reverse("solicitudes:nueva")).status_code, 403)

    def test_guardar_borrador_sin_folio(self):
        r = self.client.post(reverse("solicitudes:nueva"), self._datos())
        self.assertRedirects(r, reverse("solicitudes:mis_solicitudes"))
        s = SolicitudVisita.objects.get()
        self.assertEqual((s.estado, s.folio, s.docente, s.periodo), (Estado.BORRADOR, None, self.docente, self.periodo))
        self.assertEqual(s.empresas, "1.ª opción: Kio Networks\n2.ª opción: Axtel")
        self.assertFalse(s.historial.exists())

    def test_enviar_genera_folio_e_historial(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        primera, segunda = SolicitudVisita.objects.order_by("pk")
        self.assertEqual((primera.folio, segunda.folio), ("001", "002"))
        self.assertEqual(primera.estado, Estado.ENVIADA)
        h = primera.historial.get()
        self.assertEqual((h.estado_anterior, h.estado_nuevo, h.usuario), (Estado.BORRADOR, Estado.ENVIADA, self.docente))

    def test_borrador_se_edita_y_se_envia(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos())
        s = SolicitudVisita.objects.get()
        url = reverse("solicitudes:editar_borrador", args=[s.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, self._datos(numero_alumnos=25, alumnos_hombres=15, alumnos_mujeres=10, accion="enviar"))
        s.refresh_from_db()
        self.assertEqual((s.numero_alumnos, s.estado), (25, Estado.ENVIADA))
        self.assertIsNotNone(s.folio)
        # Ya enviada no se puede editar
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_no_puede_editar_borrador_de_otro_docente(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos())
        s = SolicitudVisita.objects.get()
        self.client.force_login(self.otro_docente)
        self.assertEqual(self.client.get(reverse("solicitudes:editar_borrador", args=[s.pk])).status_code, 404)

    def test_solo_sus_grupos(self):
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(grupo=self.grupo_otro.pk))
        self.assertTrue(self._errores(r, "grupo"))
        self.assertFalse(SolicitudVisita.objects.exists())

    def test_maximo_40_por_camion(self):
        # Un docente con 2 grupos no puede pedir 80 en una sola solicitud
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(
            empresa_opcion1=self.empresa40.pk, empresa_opcion2="", numero_alumnos=45, alumnos_hombres=25, alumnos_mujeres=20))
        self.assertIn("Máximo 40 alumnos por camión", self._errores(r, "numero_alumnos"))

    def test_no_mas_que_los_inscritos(self):
        grupo_chico = Grupo.objects.create(clave="5SC", materia=self.grupo.materia, docente=self.docente, periodo="AGO-DIC 2026")
        self._inscribir(grupo_chico, 20)
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(grupo=grupo_chico.pk, numero_alumnos=25,
                                                                         alumnos_hombres=15, alumnos_mujeres=10))
        self.assertIn("solo tiene 20 alumno(s) inscrito(s)", self._errores(r, "numero_alumnos"))

    def test_no_mas_que_el_cupo_de_la_empresa(self):
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(numero_alumnos=35, alumnos_hombres=20, alumnos_mujeres=15))
        self.assertIn("Kio Networks acepta máximo 30 alumnos", self._errores(r, "numero_alumnos"))
        # Con la empresa de cupo 40 sí pasa
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(
            empresa_opcion1=self.empresa40.pk, empresa_opcion2="", numero_alumnos=35, alumnos_hombres=20, alumnos_mujeres=15))
        self.assertRedirects(r, reverse("solicitudes:mis_solicitudes"))

    def test_opciones_distintas(self):
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(empresa_opcion2=self.empresa30.pk))
        self.assertIn("distinta", self._errores(r, "empresa_opcion2"))

    def test_hombres_mas_mujeres(self):
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(alumnos_hombres=10, alumnos_mujeres=10))
        self.assertIn("debe ser igual al número de alumnos", self._errores(r, "alumnos_mujeres"))

    def test_no_acepta_fechas_pasadas(self):
        ayer = (date.today() - timedelta(days=1)).isoformat()
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(fecha_visita=ayer, accion="enviar"))
        self.assertIn("ya pasó", self._errores(r, "fecha_visita"))
        self.assertFalse(SolicitudVisita.objects.exists())

    def test_anticipacion_minima_de_3_dias(self):
        en_dos_dias = (date.today() + timedelta(days=2)).isoformat()
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(fecha_visita=en_dos_dias))
        self.assertIn("al menos 3 días de anticipación", self._errores(r, "fecha_visita"))
        en_tres_dias = (date.today() + timedelta(days=3)).isoformat()
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(fecha_visita=en_tres_dias))
        self.assertRedirects(r, reverse("solicitudes:mis_solicitudes"))

    def test_fecha_dentro_del_periodo(self):
        fuera = (date.today() + timedelta(days=90)).isoformat()
        r = self.client.post(reverse("solicitudes:nueva"), self._datos(fecha_visita=fuera))
        self.assertIn("La fecha de visita debe estar entre", self._errores(r, "fecha_visita"))

    def test_sin_periodo_abierto_no_se_crea(self):
        self.periodo.abierto = False
        self.periodo.save()
        r = self.client.get(reverse("solicitudes:nueva"))
        self.assertContains(r, "No hay periodo de visitas abierto")
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        self.assertFalse(SolicitudVisita.objects.exists())

    def test_enviada_llega_a_la_bandeja_de_vinculacion(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        self.client.force_login(self.vinculacion)
        r = self.client.get(reverse("solicitudes:bandeja"))
        self.assertEqual(len(r.context["solicitudes"]), 1)

    def test_mis_solicitudes_muestra_folio(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        r = self.client.get(reverse("solicitudes:mis_solicitudes"))
        self.assertContains(r, ">001<")

    def test_folio_consecutivo_sigue_el_ultimo(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        SolicitudVisita.objects.update(folio="020")  # como si ya hubiera 20 solicitudes
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        self.assertEqual(SolicitudVisita.objects.order_by("-pk").first().folio, "021")

    def test_formato_01_con_datos_y_firmas(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        s = SolicitudVisita.objects.get()
        s.cambiar_estado(Estado.VERIFICADA, self.vinculacion)
        r = self.client.get(reverse("solicitudes:formato_01", args=[s.pk]))
        self.assertEqual(r.status_code, 200)
        for texto in ("SOLICITUD DE VISITAS A EMPRESAS", s.folio, "Kio Networks", "Axtel", "5SA",
                      "Ingeniería en Sistemas Computacionales", "Sistemas y Computación", "Firmado electrónicamente",
                      "Pendiente de firma", "ITQ-VI-PO-001-01"):
            self.assertContains(r, texto)
        # La firma digitalizada del docente sale en el formato
        self.docente.firma = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        self.docente.save()
        self.assertContains(self.client.get(reverse("solicitudes:formato_01", args=[s.pk])), 'alt="Firma"', count=1)
        # Otro docente no puede ver el formato
        self.client.force_login(self.otro_docente)
        self.assertEqual(self.client.get(reverse("solicitudes:formato_01", args=[s.pk])).status_code, 403)

    def test_jefes_ven_el_boton_del_formato(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        s = SolicitudVisita.objects.get()
        url_formato = reverse("solicitudes:formato_01", args=[s.pk])
        self.client.force_login(self.vinculacion)
        self.assertContains(self.client.get(reverse("solicitudes:detalle", args=[s.pk])), url_formato)
        self.assertEqual(self.client.get(url_formato).status_code, 200)


class HistorialSolicitudesTests(BaseSolicitudTests):
    """Cada jefe ve en su historial las solicitudes en las que actuó."""

    def _enviada(self):
        self.client.force_login(self.docente)
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        return SolicitudVisita.objects.order_by("-pk").first()

    def test_vinculacion_ve_lo_que_firmo_y_regreso(self):
        a, b = self._enviada(), self._enviada()
        a.cambiar_estado(Estado.VERIFICADA, self.vinculacion)
        b.cambiar_estado(Estado.CON_OBSERVACIONES, self.vinculacion, "Falta el objetivo")
        otro_jefe = crear_usuario("vinc2@prueba.itq", Rol.Clave.JEFE_PROY_VINC)
        self._enviada().cambiar_estado(Estado.VERIFICADA, otro_jefe)  # no debe salirle
        self.client.force_login(self.vinculacion)
        r = self.client.get(reverse("solicitudes:historial"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["total"], 2)
        self.assertContains(r, "Firmó (verificó)")
        self.assertContains(r, "Regresó con observaciones")
        r = self.client.get(reverse("solicitudes:historial"), {"accion": Estado.CON_OBSERVACIONES})
        self.assertEqual([h.solicitud for h in r.context["registros"]], [b])

    def test_busqueda_por_folio(self):
        a = self._enviada()
        a.cambiar_estado(Estado.VERIFICADA, self.vinculacion)
        self.client.force_login(self.vinculacion)
        r = self.client.get(reverse("solicitudes:historial"), {"q": a.folio})
        self.assertEqual(len(r.context["registros"]), 1)
        r = self.client.get(reverse("solicitudes:historial"), {"q": "999"})
        self.assertEqual(len(r.context["registros"]), 0)

    def test_docente_no_entra_y_admin_ve_todo(self):
        self._enviada().cambiar_estado(Estado.VERIFICADA, self.vinculacion)
        self.client.force_login(self.docente)
        self.assertEqual(self.client.get(reverse("solicitudes:historial")).status_code, 403)
        self.client.force_login(crear_usuario("admin.h@prueba.itq", Rol.Clave.ADMIN))
        r = self.client.get(reverse("solicitudes:historial"))
        self.assertTrue(r.context["ver_todos"])
        self.assertEqual(r.context["total"], 1)

    def test_mis_solicitudes_filtros(self):
        self.client.post(reverse("solicitudes:nueva"), self._datos())  # borrador
        self.client.post(reverse("solicitudes:nueva"), self._datos(accion="enviar"))
        r = self.client.get(reverse("solicitudes:mis_solicitudes"))
        self.assertEqual(r.context["total"], 2)
        self.assertEqual(dict((c, n) for c, _, n in r.context["tarjetas"])["borradores"], 1)
        r = self.client.get(reverse("solicitudes:mis_solicitudes"), {"estado": "revision"})
        self.assertEqual([s.estado for s in r.context["solicitudes"]], [Estado.ENVIADA])
        r = self.client.get(reverse("solicitudes:mis_solicitudes"), {"q": "001"})
        self.assertEqual(len(r.context["solicitudes"]), 1)
