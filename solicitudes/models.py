from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from core.models import Empresa, Grupo

# Reglas del profe: un camión lleva máximo 40 alumnos (más el docente).
# Una solicitud = un grupo = un camión. Dos grupos se piden en dos solicitudes.
MAX_ALUMNOS_POR_CAMION = 40
# El procedimiento pide entregar la lista de asistencia mínimo 3 días antes de la visita,
# así que no se aceptan solicitudes para fechas pasadas ni con menos de 3 días de anticipación.
DIAS_ANTICIPACION_MINIMA = 3


class SolicitudVisita(models.Model):
    """Solicitud de visita a empresa (formato ITQ-VI-PO-001-01).

    Flujo: el docente la envía → el Jefe de Proyectos de Vinculación la firma (Verificada)
    → el Jefe del Departamento Académico la aprueba → DGTV la recibe.
    """

    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"
        ENVIADA = "ENVIADA", "Enviada"
        CON_OBSERVACIONES = "CON_OBSERVACIONES", "Con observaciones"
        VERIFICADA = "VERIFICADA", "Verificada por Vinculación"
        APROBADA = "APROBADA", "Aprobada por el Depto. Académico"
        RECHAZADA = "RECHAZADA", "Rechazada"
        RECIBIDA_DGTV = "RECIBIDA_DGTV", "Recibida por DGTV"

    class PuntoSalida(models.TextChoices):
        CENTRO = "CENTRO", "Campus Centro"
        NORTE = "NORTE", "Campus Norte"

    grupo = models.ForeignKey(Grupo, on_delete=models.CASCADE, related_name="solicitudes")
    numero_alumnos = models.PositiveIntegerField("Número de alumnos")
    empresas = models.TextField("Empresas a visitar")
    fecha_visita = models.DateField("Fecha de la visita")
    objetivo = models.TextField("Objetivo de la visita")

    # --- TQV-63 · Solicitud del docente (formato -01) ---
    folio = models.CharField(max_length=20, unique=True, null=True, blank=True)
    periodo = models.ForeignKey(
        "periodos.PeriodoVisitas", on_delete=models.PROTECT, null=True, blank=True, related_name="solicitudes"
    )
    empresa_opcion1 = models.ForeignKey(
        Empresa, on_delete=models.PROTECT, null=True, blank=True,
        related_name="solicitudes_opcion1", verbose_name="1.ª opción de empresa",
    )
    empresa_opcion2 = models.ForeignKey(
        Empresa, on_delete=models.PROTECT, null=True, blank=True,
        related_name="solicitudes_opcion2", verbose_name="2.ª opción de empresa",
    )
    punto_salida = models.CharField(
        "punto de salida", max_length=10, choices=PuntoSalida.choices, default=PuntoSalida.CENTRO
    )
    alumnos_hombres = models.PositiveIntegerField("hombres", default=0)
    alumnos_mujeres = models.PositiveIntegerField("mujeres", default=0)

    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.ENVIADA)
    docente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="solicitudes_enviadas")
    fecha_envio = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Solicitud de visita"
        verbose_name_plural = "Solicitudes de visita"
        ordering = ["-fecha_envio"]

    def __str__(self):
        return f"Folio {self.folio or f'(sin enviar, id {self.id})'} - {self.grupo}"

    @property
    def visita_vencida(self):
        """La fecha de la visita ya pasó: ya no se puede firmar, aprobar ni recibir."""
        return self.fecha_visita < timezone.localdate()

    @property
    def editable_por_docente(self):
        return self.estado == self.Estado.BORRADOR

    def save(self, *args, **kwargs):
        # El texto de empresas se arma solo con las opciones del catálogo (lo usan las bandejas)
        if self.empresa_opcion1_id:
            texto = f"1.ª opción: {self.empresa_opcion1.nombre}"
            if self.empresa_opcion2_id:
                texto += f"\n2.ª opción: {self.empresa_opcion2.nombre}"
            self.empresas = texto
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"empresas"}
        super().save(*args, **kwargs)

    def enviar(self, usuario):
        """Pasa el borrador a Enviada: le da el siguiente folio consecutivo (001, 002, … 021) y lo deja en el historial."""
        with transaction.atomic():
            folios = (SolicitudVisita.objects.select_for_update()
                      .exclude(folio__isnull=True).exclude(folio="").values_list("folio", flat=True))
            ultimo = max((int(f) for f in folios if f.isdigit()), default=0)
            self.folio = f"{ultimo + 1:03d}"
            self.fecha_envio = timezone.now()
            self.save(update_fields=["folio", "fecha_envio"])
            return self.cambiar_estado(self.Estado.ENVIADA, usuario, "Solicitud enviada por el docente.")

    # --- TQV-77 · cambios de estado con historial ---
    def cambiar_estado(self, nuevo_estado, usuario, comentario=""):
        """Cambia el estado y deja el registro en el historial (quién, cuándo y por qué)."""
        anterior = self.estado
        self.estado = nuevo_estado
        self.save(update_fields=["estado"])
        return HistorialEstado.objects.create(
            solicitud=self, estado_anterior=anterior, estado_nuevo=nuevo_estado,
            usuario=usuario, comentario=comentario,
        )

    PASOS = [
        (Estado.ENVIADA, "Enviada por el docente"),
        (Estado.VERIFICADA, "Firmada por el Jefe de Proyectos de Vinculación"),
        (Estado.APROBADA, "Aprobada por el Jefe del Departamento Académico"),
        (Estado.RECIBIDA_DGTV, "Recibida por DGTV"),
    ]

    def linea_de_tiempo(self):
        """Los 4 pasos de firmas con quién y cuándo; si se rechazó, el rechazo cierra la línea."""
        historial = list(self.historial.select_related("usuario"))
        pasos = []
        for estado, titulo in self.PASOS:
            registro = next((h for h in reversed(historial) if h.estado_nuevo == estado), None)
            if estado == self.Estado.ENVIADA and registro is None and self.estado != self.Estado.BORRADOR:
                # Solicitudes creadas antes del historial: se toma el envío original
                pasos.append({"titulo": titulo, "hecho": True, "usuario": self.docente, "fecha": self.fecha_envio, "comentario": ""})
                continue
            pasos.append({
                "titulo": titulo, "hecho": registro is not None,
                "usuario": registro.usuario if registro else None,
                "fecha": registro.fecha if registro else None,
                "comentario": registro.comentario if registro else "",
            })
        if self.estado == self.Estado.RECHAZADA:
            rechazo = next((h for h in reversed(historial) if h.estado_nuevo == self.Estado.RECHAZADA), None)
            pasos = [p for p in pasos if p["hecho"]]
            pasos.append({"titulo": "Rechazada", "hecho": True, "rechazo": True,
                          "usuario": rechazo.usuario if rechazo else None,
                          "fecha": rechazo.fecha if rechazo else None,
                          "comentario": rechazo.comentario if rechazo else ""})
        return pasos


class HistorialEstado(models.Model):
    """Cada cambio de estado de una solicitud: es la evidencia de las firmas digitales."""

    solicitud = models.ForeignKey(SolicitudVisita, on_delete=models.CASCADE, related_name="historial")
    estado_anterior = models.CharField(max_length=20, choices=SolicitudVisita.Estado.choices, blank=True)
    estado_nuevo = models.CharField(max_length=20, choices=SolicitudVisita.Estado.choices)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cambios_de_solicitudes")
    fecha = models.DateTimeField(auto_now_add=True)
    comentario = models.TextField(blank=True)

    class Meta:
        verbose_name = "Historial de estado"
        verbose_name_plural = "Historial de estados"
        ordering = ["fecha", "id"]

    ACCIONES = {
        SolicitudVisita.Estado.ENVIADA: "Envió",
        SolicitudVisita.Estado.VERIFICADA: "Firmó (verificó)",
        SolicitudVisita.Estado.CON_OBSERVACIONES: "Regresó con observaciones",
        SolicitudVisita.Estado.APROBADA: "Aprobó",
        SolicitudVisita.Estado.RECHAZADA: "Rechazó",
        SolicitudVisita.Estado.RECIBIDA_DGTV: "Recibió",
    }

    @property
    def accion(self):
        """Lo que hizo el usuario, en palabras (para el historial)."""
        return self.ACCIONES.get(self.estado_nuevo, self.get_estado_nuevo_display())

    def __str__(self):
        return f"{self.solicitud_id}: {self.estado_anterior or '—'} → {self.estado_nuevo}"
