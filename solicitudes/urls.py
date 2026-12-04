from django.urls import path
from . import views

app_name = "solicitudes"

urlpatterns = [
    path("bandeja/", views.BandejaSolicitudesView.as_view(), name="bandeja"),
    path("detalle/<int:pk>/", views.DetalleSolicitudView.as_view(), name="detalle"),

    # TQV-71 · Acciones del Jefe de Vinculación
    path("firmar/<int:pk>/", views.FirmarSolicitudView.as_view(), name="firmar"),
    path("regresar/<int:pk>/", views.RegresarSolicitudView.as_view(), name="regresar"),

    # TQV-72 · Panel del Docente
    path("mis-solicitudes/", views.MisSolicitudesView.as_view(), name="mis_solicitudes"),
    path("<int:pk>/corregir/", views.CorregirYReenviarView.as_view(), name="corregir"),

    # TQV-74 · Panel del Jefe de Departamento
    path("jefe-depto/", views.BandejaJefeDeptoView.as_view(), name="bandeja_jefe_depto"),
    path("jefe-depto/detalle/<int:pk>/", views.DetalleJefeDeptoView.as_view(), name="detalle_jefe_depto"),

    # TQV-75 · Acciones del Jefe de Departamento
    path("<int:pk>/aprobar/", views.AprobarSolicitudView.as_view(), name="aprobar"),
    path("<int:pk>/rechazar/", views.RechazarSolicitudView.as_view(), name="rechazar"),
    
    # TQV-77 · Recepción en DGTV y seguimiento
    path("dgtv/", views.BandejaDGTVView.as_view(), name="bandeja_dgtv"),
    path("<int:pk>/recibir/", views.RecibirSolicitudView.as_view(), name="recibir"),
    path("<int:pk>/seguimiento/", views.SeguimientoSolicitudView.as_view(), name="seguimiento"),
]