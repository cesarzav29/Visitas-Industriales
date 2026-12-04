from django.views.generic import ListView, DetailView, View, UpdateView
from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages
from django.urls import reverse_lazy
from usuarios.permisos import RolRequeridoMixin
from usuarios.models import Rol
from .models import SolicitudVisita, HistorialEstado
from .forms import RegresarSolicitudForm, EditarSolicitudForm, RechazarSolicitudForm

# --- TQV-70 y TQV-71 · Panel del Jefe de Vinculación ---
class JefeVinculacionMixin(RolRequeridoMixin):
    roles_permitidos = [Rol.Clave.JEFE_PROY_VINC]

class BandejaSolicitudesView(JefeVinculacionMixin, ListView):
    model = SolicitudVisita
    template_name = "solicitudes/bandeja.html"
    context_object_name = "solicitudes"

    def get_queryset(self):
        return SolicitudVisita.objects.filter(estado=SolicitudVisita.Estado.ENVIADA).order_by("-fecha_envio")

class DetalleSolicitudView(JefeVinculacionMixin, DetailView):
    model = SolicitudVisita
    template_name = "solicitudes/detalle.html"
    context_object_name = "solicitud"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form_regresar"] = RegresarSolicitudForm()
        context["historial"] = self.object.historial.select_related("usuario").order_by("-fecha")
        return context

class FirmarSolicitudView(JefeVinculacionMixin, View):
    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudVisita, pk=pk)
        if solicitud.estado != SolicitudVisita.Estado.ENVIADA:
            messages.error(request, "Esta solicitud no está en estado Enviada.")
            return redirect("solicitudes:detalle", pk=pk)

        solicitud.cambiar_estado(
            nuevo_estado=SolicitudVisita.Estado.VERIFICADA,
            usuario=request.user,
            comentario="Firmada por el Jefe de Vinculación"
        )

        messages.success(request, "La solicitud ha sido firmada y verificada correctamente.")
        return redirect("solicitudes:detalle", pk=pk)

class RegresarSolicitudView(JefeVinculacionMixin, View):
    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudVisita, pk=pk)
        if solicitud.estado != SolicitudVisita.Estado.ENVIADA:
            messages.error(request, "Esta solicitud no está en estado Enviada.")
            return redirect("solicitudes:detalle", pk=pk)

        form = RegresarSolicitudForm(request.POST)
        if form.is_valid():
            comentario = form.cleaned_data["comentario"]
            
            solicitud.cambiar_estado(
                nuevo_estado=SolicitudVisita.Estado.CON_OBSERVACIONES,
                usuario=request.user,
                comentario=comentario
            )

            messages.warning(request, "La solicitud ha sido regresada al docente con observaciones.")
            return redirect("solicitudes:detalle", pk=pk)
        else:
            messages.error(request, "El comentario es obligatorio para regresar la solicitud.")
            return redirect("solicitudes:detalle", pk=pk)


# --- TQV-77 · Recepción de solicitudes en DGTV y seguimiento ---
from django.core.exceptions import PermissionDenied

class DGTVMixin(RolRequeridoMixin):
    roles_permitidos = [Rol.Clave.DGTV, Rol.Clave.ADMIN]

class BandejaDGTVView(DGTVMixin, ListView):
    """Solicitudes que ya firmaron los dos jefes (pendientes de recibir) y las ya recibidas."""
    model = SolicitudVisita
    template_name = "solicitudes/bandeja_dgtv.html"
    context_object_name = "solicitudes"

    def get_queryset(self):
        estado = (SolicitudVisita.Estado.RECIBIDA_DGTV if self.request.GET.get("ver") == "recibidas"
                  else SolicitudVisita.Estado.APROBADA)
        return (SolicitudVisita.objects.filter(estado=estado)
                .select_related("grupo", "grupo__materia", "docente").order_by("fecha_visita"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["ver"] = "recibidas" if self.request.GET.get("ver") == "recibidas" else "pendientes"
        context["total_pendientes"] = SolicitudVisita.objects.filter(estado=SolicitudVisita.Estado.APROBADA).count()
        context["total_recibidas"] = SolicitudVisita.objects.filter(estado=SolicitudVisita.Estado.RECIBIDA_DGTV).count()
        return context

class RecibirSolicitudView(DGTVMixin, View):
    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudVisita, pk=pk)
        if solicitud.estado != SolicitudVisita.Estado.APROBADA:
            messages.error(request, "Solo se pueden recibir solicitudes aprobadas por el Jefe del Departamento Académico.")
        else:
            solicitud.cambiar_estado(SolicitudVisita.Estado.RECIBIDA_DGTV, request.user, request.POST.get("comentario", "").strip())
            messages.success(request, f"Solicitud {solicitud.pk} recibida. Ya puedes iniciar la gestión con la empresa.")
        return redirect("solicitudes:seguimiento", pk=solicitud.pk)

class SeguimientoSolicitudView(DetailView):
    """Detalle con la línea de tiempo de firmas. Lo ven DGTV, los jefes, el admin y el docente dueño."""
    model = SolicitudVisita
    template_name = "solicitudes/seguimiento.html"
    context_object_name = "solicitud"
    ROLES_QUE_VEN_TODAS = [Rol.Clave.DGTV, Rol.Clave.ADMIN, Rol.Clave.JEFE_PROY_VINC, Rol.Clave.JEFE_DEPTO]

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            from django.contrib.auth.views import redirect_to_login
            return redirect_to_login(request.get_full_path())
        return super().dispatch(request, *args, **kwargs)

    def get_object(self, queryset=None):
        solicitud = super().get_object(queryset)
        usuario = self.request.user
        if not (usuario.tiene_rol(*self.ROLES_QUE_VEN_TODAS) or solicitud.docente_id == usuario.pk):
            raise PermissionDenied
        return solicitud

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        solicitud = self.object
        context["pasos"] = solicitud.linea_de_tiempo()
        context["historial"] = solicitud.historial.select_related("usuario")
        context["puede_recibir"] = (self.request.user.tiene_rol(Rol.Clave.DGTV, Rol.Clave.ADMIN)
                                    and solicitud.estado == SolicitudVisita.Estado.APROBADA)
        return context
    
class DocenteMixin(RolRequeridoMixin):
    roles_permitidos = [Rol.Clave.DOCENTE]

class MisSolicitudesView(DocenteMixin, ListView):
    model = SolicitudVisita
    template_name = "solicitudes/solicitudes_docente.html"
    context_object_name = "solicitudes"

    def get_queryset(self):
        # Solo muestra las solicitudes del docente logueado
        return SolicitudVisita.objects.filter(docente=self.request.user).order_by("-fecha_envio")
    
# --- TQV-72 · Reenvío por parte del docente ---
class CorregirYReenviarView(DocenteMixin, UpdateView):
    model = SolicitudVisita
    form_class = EditarSolicitudForm
    template_name = "solicitudes/corregir_solicitud.html"
    
    def get_queryset(self):
        # Solo el dueño puede editar su solicitud y solo si está con observaciones
        return SolicitudVisita.objects.filter(docente=self.request.user, estado=SolicitudVisita.Estado.CON_OBSERVACIONES)

    def form_valid(self, form):
        # 1. Guarda los cambios del formulario en la base de datos
        self.object = form.save()
        
        # 2. Cambia el estado y guarda en historial
        self.object.cambiar_estado(
            nuevo_estado=SolicitudVisita.Estado.ENVIADA,
            usuario=self.request.user,
            comentario="Solicitud corregida y reenviada por el docente."
        )
        
        messages.success(self.request, "Solicitud corregida y reenviada correctamente.")
        return redirect("solicitudes:mis_solicitudes")

 # --- TQV-74 · Panel del Jefe de Departamento Académico ---
class JefeDeptoMixin(RolRequeridoMixin):
    roles_permitidos = [Rol.Clave.JEFE_DEPTO]

class BandejaJefeDeptoView(JefeDeptoMixin, ListView):
    model = SolicitudVisita
    template_name = "solicitudes/bandeja_jefe_depto.html"
    context_object_name = "solicitudes"

    def get_queryset(self):
        # 1. Solo mostramos las solicitudes en estado VERIFICADA
        qs = SolicitudVisita.objects.filter(estado=SolicitudVisita.Estado.VERIFICADA)
        
        # 2. Filtramos por el departamento del jefe logueado
        if self.request.user.departamento:
            qs = qs.filter(grupo__materia__carreras__departamento=self.request.user.departamento)
        
        # Evitamos duplicados si una materia está en varias carreras del mismo depto
        return qs.distinct().select_related("grupo", "grupo__materia", "docente").order_by("-fecha_envio")

class DetalleJefeDeptoView(JefeDeptoMixin, DetailView):
    model = SolicitudVisita
    template_name = "solicitudes/detalle_jefe_depto.html"
    context_object_name = "solicitud"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["historial"] = self.object.historial.select_related("usuario").order_by("-fecha")
        return context

# --- TQV-75 · Acciones del Jefe de Departamento ---
class AprobarSolicitudView(JefeDeptoMixin, View):
    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudVisita, pk=pk)
        
        # Validación de seguridad: debe estar VERIFICADA
        if solicitud.estado != SolicitudVisita.Estado.VERIFICADA:
            messages.error(request, "Solo se pueden aprobar solicitudes en estado Verificada.")
            return redirect("solicitudes:detalle_jefe_depto", pk=pk)

        solicitud.cambiar_estado(
            nuevo_estado=SolicitudVisita.Estado.APROBADA,
            usuario=request.user,
            comentario="Aprobada por el Jefe de Departamento Académico."
        )
        messages.success(request, "La solicitud ha sido aprobada exitosamente.")
        return redirect("solicitudes:detalle_jefe_depto", pk=pk)

class RechazarSolicitudView(JefeDeptoMixin, View):
    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudVisita, pk=pk)
        
        # Validación de seguridad: debe estar VERIFICADA
        if solicitud.estado != SolicitudVisita.Estado.VERIFICADA:
            messages.error(request, "Solo se pueden rechazar solicitudes en estado Verificada.")
            return redirect("solicitudes:detalle_jefe_depto", pk=pk)

        form = RechazarSolicitudForm(request.POST)
        if form.is_valid():
            motivo = form.cleaned_data["motivo"]
            
            solicitud.cambiar_estado(
                nuevo_estado=SolicitudVisita.Estado.RECHAZADA,
                usuario=request.user,
                comentario=motivo
            )
            messages.warning(request, "La solicitud ha sido rechazada y se ha notificado al docente.")
            return redirect("solicitudes:detalle_jefe_depto", pk=pk)
        else:
            messages.error(request, "El motivo del rechazo es obligatorio.")
            return redirect("solicitudes:detalle_jefe_depto", pk=pk)