from datetime import date, timedelta
from django.test import TestCase
from django.urls import reverse

from core.models import Carrera, Departamento, Grupo, Materia
from usuarios.models import Rol, Usuario
from .models import SolicitudVisita, HistorialEstado

Estado = SolicitudVisita.Estado

def crear_usuario(correo, clave_rol):
    return Usuario.objects.create_user(
        correo, "Prueba123!", nombres="Prueba", apellido_paterno=clave_rol, rol=Rol.objects.get(clave=clave_rol)
    )

class FirmaYRegresoTests(TestCase):
    def setUp(self):
        self.docente = crear_usuario("docente_firma@prueba.itq", Rol.Clave.DOCENTE)
        self.vinculacion = crear_usuario("vinc_firma@prueba.itq", Rol.Clave.JEFE_PROY_VINC)
        
        depto = Departamento.objects.create(nombre="Sistemas y Computación")
        carrera = Carrera.objects.create(nombre="Ingeniería en Sistemas Computacionales", departamento=depto)
        materia = Materia.objects.create(clave="SCD-1027", nombre="Redes", semestre=5)
        materia.carreras.add(carrera)
        self.grupo = Grupo.objects.create(clave="5SA", materia=materia, docente=self.docente, periodo="AGO-DIC 2026")

        self.solicitud = SolicitudVisita.objects.create(
            grupo=self.grupo, numero_alumnos=30, empresas="Empresa A", fecha_visita=date.today() + timedelta(days=10),
            objetivo="Conocer el centro de datos", docente=self.docente, estado=Estado.ENVIADA,
        )

    # --- PRUEBAS TQV-72 ---
    def test_solo_vinculacion_puede_firmar(self):
        url = reverse("solicitudes:firmar", args=[self.solicitud.pk])
        
        # 1. El docente NO puede firmar
        self.client.force_login(self.docente)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, Estado.ENVIADA)

        # 2. El jefe de vinculación SÍ puede firmar
        self.client.force_login(self.vinculacion)
        self.assertRedirects(self.client.post(url), reverse("solicitudes:detalle", args=[self.solicitud.pk]))
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, Estado.VERIFICADA)
        
        # Verificamos que quedó en el historial
        ultimo = self.solicitud.historial.last()
        self.assertEqual(ultimo.estado_nuevo, Estado.VERIFICADA)
        self.assertEqual(ultimo.usuario, self.vinculacion)

    def test_regresar_exige_comentario(self):
        url = reverse("solicitudes:regresar", args=[self.solicitud.pk])
        self.client.force_login(self.vinculacion)
        
        # 1. Intentar regresar sin comentario (debe fallar)
        self.client.post(url, {"comentario": ""})
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, Estado.ENVIADA) # No cambió

        # 2. Regresar con comentario (debe funcionar)
        self.client.post(url, {"comentario": "Corregir la fecha"})
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, Estado.CON_OBSERVACIONES)
        
        ultimo = self.solicitud.historial.last()
        self.assertEqual(ultimo.comentario, "Corregir la fecha")
        self.assertEqual(ultimo.estado_nuevo, Estado.CON_OBSERVACIONES)