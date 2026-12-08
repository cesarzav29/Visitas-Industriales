from django import forms
from .models import SolicitudVisita

class RegresarSolicitudForm(forms.Form):
    comentario = forms.CharField(
        label="Comentario / Observaciones",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Explica qué debe corregir el docente..."}),
        required=True
    )

class EditarSolicitudForm(forms.ModelForm):
    class Meta:
        model = SolicitudVisita
        fields = ["numero_alumnos", "empresas", "fecha_visita", "objetivo"]
        widgets = {
            "numero_alumnos": forms.NumberInput(attrs={"class": "form-control"}),
            "empresas": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "fecha_visita": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "objetivo": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

class RechazarSolicitudForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo del rechazo",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Explica por qué se rechaza la solicitud..."}),
        required=True
    )

# --- TQV-63 · Solicitud de visita del docente (formato -01) ---
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone

from core.models import Empresa, Grupo
from periodos.services import obtener_periodo_abierto, validar_fecha_visita

from .models import DIAS_ANTICIPACION_MINIMA, MAX_ALUMNOS_POR_CAMION


def _normalizar_periodo(texto):
    return "".join((texto or "").upper().split())


class SolicitudDocenteForm(forms.ModelForm):
    """Alta y edición del borrador. Aplica las reglas de cupo que pidió el profe."""

    class Meta:
        model = SolicitudVisita
        fields = [
            "grupo", "objetivo", "empresa_opcion1", "empresa_opcion2", "fecha_visita",
            "punto_salida", "numero_alumnos", "alumnos_hombres", "alumnos_mujeres",
        ]
        labels = {
            "grupo": "Grupo",
            "objetivo": "Objetivo de la visita (área o proceso a conocer)",
            "numero_alumnos": "Número de alumnos que van",
        }
        widgets = {
            "grupo": forms.Select(attrs={"class": "form-select"}),
            "objetivo": forms.Textarea(attrs={"class": "form-control", "rows": 3,
                                              "placeholder": "Ej. Conocer la línea de ensamble y su control de calidad"}),
            "empresa_opcion1": forms.Select(attrs={"class": "form-select"}),
            "empresa_opcion2": forms.Select(attrs={"class": "form-select"}),
            "fecha_visita": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "punto_salida": forms.Select(attrs={"class": "form-select"}),
            "numero_alumnos": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": MAX_ALUMNOS_POR_CAMION}),
            "alumnos_hombres": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
            "alumnos_mujeres": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
        }
        help_texts = {
            "numero_alumnos": f"Máximo {MAX_ALUMNOS_POR_CAMION} por camión, sin pasar de los inscritos del grupo ni del cupo de la empresa.",
            "empresa_opcion2": "Opcional. Se usa si la 1.ª opción no acepta la visita.",
        }

    def __init__(self, *args, docente=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.docente = docente
        self.periodo = obtener_periodo_abierto()
        # Solo sus propios grupos, y del periodo abierto
        grupos = Grupo.objects.filter(docente=docente).select_related("materia")
        if self.periodo:
            ids = [g.pk for g in grupos if _normalizar_periodo(g.periodo) == _normalizar_periodo(str(self.periodo))]
            grupos = grupos.filter(pk__in=ids)
        else:
            grupos = grupos.none()
        self.fields["grupo"].queryset = grupos.order_by("clave")
        self.fields["grupo"].label_from_instance = lambda g: f"{g.clave} · {g.materia.nombre}"
        empresas = Empresa.objects.filter(activa=True).order_by("nombre")
        for campo in ("empresa_opcion1", "empresa_opcion2"):
            self.fields[campo].queryset = empresas
            self.fields[campo].label_from_instance = lambda e: f"{e.nombre} (cupo {e.cupo_maximo})"
        self.fields["empresa_opcion1"].required = True
        self.fields["empresa_opcion1"].empty_label = "Elige una empresa"
        self.fields["empresa_opcion2"].empty_label = "Sin 2.ª opción"

    def clean_numero_alumnos(self):
        numero = self.cleaned_data["numero_alumnos"]
        if numero < 1:
            raise ValidationError("Debe ir al menos un alumno.")
        return numero

    def clean_fecha_visita(self):
        fecha = self.cleaned_data["fecha_visita"]
        hoy = timezone.localdate()
        if fecha < hoy:
            raise ValidationError("La fecha de la visita ya pasó. Elige una fecha futura.")
        minima = hoy + timedelta(days=DIAS_ANTICIPACION_MINIMA)
        if fecha < minima:
            raise ValidationError(
                f"La visita se debe solicitar con al menos {DIAS_ANTICIPACION_MINIMA} días de anticipación "
                f"(a partir del {minima:%d/%m/%Y}), para que alcancen las firmas y la lista de asistencia."
            )
        validar_fecha_visita(fecha)  # sin periodo abierto o fuera de fechas → error en el campo
        return fecha

    def clean(self):
        datos = super().clean()
        grupo = datos.get("grupo")
        opcion1, opcion2 = datos.get("empresa_opcion1"), datos.get("empresa_opcion2")
        numero = datos.get("numero_alumnos")

        if opcion1 and opcion2 and opcion1 == opcion2:
            self.add_error("empresa_opcion2", "La 2.ª opción debe ser una empresa distinta a la 1.ª.")

        if numero is not None:
            if numero > MAX_ALUMNOS_POR_CAMION:
                self.add_error("numero_alumnos",
                    f"Máximo {MAX_ALUMNOS_POR_CAMION} alumnos por camión (más el docente). "
                    "Si tienes más de un grupo, haz una solicitud por cada grupo.")
            if grupo:
                inscritos = grupo.inscripciones.filter(alumno__activo=True).count()
                if numero > inscritos:
                    self.add_error("numero_alumnos",
                        f"El grupo {grupo.clave} solo tiene {inscritos} alumno(s) inscrito(s); "
                        "solo pueden ir alumnos inscritos en la materia.")
            for empresa in (opcion1, opcion2):
                if empresa and numero > empresa.cupo_maximo:
                    self.add_error("numero_alumnos",
                        f"{empresa.nombre} acepta máximo {empresa.cupo_maximo} alumnos por visita.")
            hombres, mujeres = datos.get("alumnos_hombres"), datos.get("alumnos_mujeres")
            if hombres is not None and mujeres is not None and hombres + mujeres != numero:
                self.add_error("alumnos_mujeres",
                    f"Hombres + mujeres ({hombres + mujeres}) debe ser igual al número de alumnos ({numero}).")
        return datos

    def save(self, commit=True):
        solicitud = super().save(commit=False)
        solicitud.docente = self.docente
        solicitud.periodo = self.periodo
        if commit:
            solicitud.save()
        return solicitud
