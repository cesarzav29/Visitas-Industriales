from django.contrib import admin
from .models import SolicitudVisita, HistorialEstado

@admin.register(SolicitudVisita)
class SolicitudVisitaAdmin(admin.ModelAdmin):
    list_display = ("id", "folio", "grupo", "docente", "fecha_visita", "estado")
    list_filter = ("estado", "fecha_visita")
    search_fields = ("grupo__clave", "docente__correo", "empresas")

@admin.register(HistorialEstado)
class HistorialEstadoAdmin(admin.ModelAdmin):
    list_display = ("solicitud", "estado_anterior", "estado_nuevo", "usuario", "fecha")
    list_filter = ("estado_nuevo", "fecha")
    search_fields = ("solicitud__id", "usuario__correo")