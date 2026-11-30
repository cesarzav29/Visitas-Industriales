from django import forms

class RegresarSolicitudForm(forms.Form):
    comentario = forms.CharField(
        label="Comentario / Observaciones",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Explica qué debe corregir el docente..."}),
        required=True
    )