import os
import sys
import django
from datetime import date

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.append(BASE_DIR)

# Configuración del entorno de Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from solicitudes.models import SolicitudVisita
from core.models import Grupo
from usuarios.models import Usuario

def crear_solicitud(avanzar_a=None):
    print("=== SIMULADOR DE FLUJO ===")
    
    try:
        docente = Usuario.objects.get(correo="docente@prueba.itq")
        vinculacion = Usuario.objects.get(correo="jefe_proy_vinc@prueba.itq")
        jefe_depto = Usuario.objects.get(correo="jefe_depto@prueba.itq")
        dgtv = Usuario.objects.get(correo="dgtv@prueba.itq")
    except Usuario.DoesNotExist as e:
        print(f"Falta el usuario: {e}")
        return

    grupo = Grupo.objects.first()
    if not grupo:
        print("No hay grupos en la base de datos.")
        return

    # Creación de solicitud en estado ENVIADA
    solicitud = SolicitudVisita.objects.create(
        grupo=grupo,
        numero_alumnos=25,
        empresas="Tech Solutions S.A. de C.V.",
        fecha_visita=date(2026, 12, 20),
        objetivo="Prueba de flujo paso a paso.",
        docente=docente,
        estado=SolicitudVisita.Estado.ENVIADA
    )
    print(f"Solicitud {solicitud.id} creada en estado: ENVIADA")

    # Avanzar estados si se solicita
    if avanzar_a:
        estado = avanzar_a.upper()
        
        if estado == "VERIFICADA":
            solicitud.cambiar_estado(SolicitudVisita.Estado.VERIFICADA, vinculacion, "Firmada en simulación")
            print(f"Avanzada a: VERIFICADA (por {vinculacion.correo})")
        
        elif estado == "APROBADA":
            if solicitud.estado == SolicitudVisita.Estado.ENVIADA:
                solicitud.cambiar_estado(SolicitudVisita.Estado.VERIFICADA, vinculacion, "Firmada en simulación")
            solicitud.cambiar_estado(SolicitudVisita.Estado.APROBADA, jefe_depto, "Aprobada en simulación")
            print(f"Avanzada a: APROBADA (por {jefe_depto.correo})")
        
        elif estado == "RECIBIDA_DGTV":
            if solicitud.estado == SolicitudVisita.Estado.ENVIADA:
                solicitud.cambiar_estado(SolicitudVisita.Estado.VERIFICADA, vinculacion, "Firmada en simulación")
            if solicitud.estado == SolicitudVisita.Estado.VERIFICADA:
                solicitud.cambiar_estado(SolicitudVisita.Estado.APROBADA, jefe_depto, "Aprobada en simulación")
            solicitud.cambiar_estado(SolicitudVisita.Estado.RECIBIDA_DGTV, dgtv, "Recibida en simulación")
            print(f"Avanzada a: RECIBIDA_DGTV (por {dgtv.correo})")
        
        else:
            print(f"Estado '{estado}' no reconocido. Usa: VERIFICADA, APROBADA o RECIBIDA_DGTV")

    print(f"\nSolicitud {solicitud.id} lista. Estado actual: {solicitud.get_estado_display()}")

# --- Ejecución ---
if __name__ == "__main__":
    import sys
    
    estado_a_avanzar = sys.argv[1] if len(sys.argv) > 1 else None
    crear_solicitud(estado_a_avanzar)