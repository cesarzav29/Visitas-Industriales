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