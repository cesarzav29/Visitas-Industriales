from django.contrib.auth.forms import AuthenticationForm


class LoginForm(AuthenticationForm):
    """Formulario de inicio de sesión con correo y contraseña (estilo Bootstrap)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Correo electrónico"
        self.fields["username"].widget.attrs.update({"class": "form-control", "placeholder": "nombre@queretaro.tecnm.mx"})
        self.fields["password"].label = "Contraseña"
        self.fields["password"].widget.attrs.update({"class": "form-control"})


# --- Firma autógrafa digitalizada ---
import base64
import binascii

from django import forms

TAMANO_MAXIMO_FIRMA = 1024 * 1024  # 1 MB
PREFIJOS_FIRMA = ("data:image/png;base64,", "data:image/jpeg;base64,")


class FirmaForm(forms.Form):
    """La imagen llega como data URL desde el navegador (dibujada en el recuadro o subida como archivo)."""

    firma = forms.CharField(widget=forms.HiddenInput, error_messages={"required": "Dibuja o sube tu firma antes de guardar."})

    def clean_firma(self):
        firma = self.cleaned_data["firma"].strip()
        prefijo = next((p for p in PREFIJOS_FIRMA if firma.startswith(p)), None)
        if not prefijo:
            raise forms.ValidationError("La firma debe ser una imagen PNG o JPG.")
        try:
            datos = base64.b64decode(firma[len(prefijo):], validate=True)
        except (binascii.Error, ValueError):
            raise forms.ValidationError("La imagen de la firma está dañada. Vuelve a subirla.")
        if len(datos) > TAMANO_MAXIMO_FIRMA:
            raise forms.ValidationError("La imagen pesa más de 1 MB. Usa una más pequeña.")
        firmas_png = datos.startswith(b"\x89PNG")
        firmas_jpg = datos.startswith(b"\xff\xd8")
        if not (firmas_png or firmas_jpg):
            raise forms.ValidationError("La firma debe ser una imagen PNG o JPG.")
        return firma
