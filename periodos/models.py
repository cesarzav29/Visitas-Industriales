from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def anio_actual():
    return timezone.localdate().year


class PeriodoVisitas(models.Model):
    class Semestre(models.TextChoices):
        ENE_JUN = "ENE-JUN", "ENE-JUN"
        AGO_DIC = "AGO-DIC", "AGO-DIC"

    semestre = models.CharField(max_length=7, choices=Semestre.choices)
    anio = models.PositiveSmallIntegerField(
        "año", default=anio_actual,
        validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    fecha_inicio = models.DateField("fecha de inicio")
    fecha_fin = models.DateField("fecha de fin")
    abierto = models.BooleanField(default=False)

    MESES_SEMESTRE = {"ENE-JUN": (1, 6, "enero a junio"), "AGO-DIC": (8, 12, "agosto a diciembre")}

    def clean(self):
        super().clean()
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin < self.fecha_inicio:
            raise ValidationError({
                "fecha_fin": "La fecha de fin debe ser igual o posterior a la fecha de inicio.",
            })
        # Las fechas deben caer en los meses y el año del semestre (AGO-DIC 2026 → ago–dic de 2026)
        rango = self.MESES_SEMESTRE.get(self.semestre)
        if rango and self.anio:
            mes_ini, mes_fin, texto = rango
            errores = {}
            for campo in ("fecha_inicio", "fecha_fin"):
                fecha = getattr(self, campo)
                if fecha and (fecha.year != self.anio or not mes_ini <= fecha.month <= mes_fin):
                    errores[campo] = f"Para {self.semestre} {self.anio} la fecha debe estar entre {texto} de {self.anio}."
            if errores:
                raise ValidationError(errores)

    def __str__(self):
        return f"{self.semestre} {self.anio}"

    class Meta:
        verbose_name = "periodo de visitas"
        verbose_name_plural = "periodos de visitas"
        ordering = ["-anio", "-fecha_inicio", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(fecha_fin__gte=models.F("fecha_inicio")),
                name="periodo_fechas_ordenadas",
            ),
            models.CheckConstraint(
                condition=models.Q(anio__gte=1, anio__lte=9999),
                name="periodo_anio_valido",
            ),
            models.UniqueConstraint(
                fields=["abierto"], condition=models.Q(abierto=True),
                name="periodo_solo_uno_abierto",
            ),
        ]
