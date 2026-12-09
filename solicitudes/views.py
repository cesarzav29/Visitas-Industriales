from django.views.generic import ListView, DetailView, View, UpdateView
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages
from django.urls import reverse_lazy
from django.db.models import Q
from usuarios.permisos import RolRequeridoMixin
from usuarios.models import Rol
from .models import SolicitudVisita, HistorialEstado
from .forms import RegresarSolicitudForm, EditarSolicitudForm, RechazarSolicitudForm, SolicitudDocenteForm

# --- TQV-70 y TQV-71 · Panel del Jefe de Vinculación ---
class JefeVinculacionMixin(RolRequeridoMixin):
    roles_permitidos = [Rol.Clave.JEFE_PROY_VINC]

class BandejaSolicitudesView(JefeVinculacionMixin, ListView):
    model = SolicitudVisita
    template_name = "solicitudes/bandeja.html"
    context_object_name = "solicitudes"

    def get_queryset(self):
        return (SolicitudVisita.objects.filter(estado=SolicitudVisita.Estado.ENVIADA)
                .select_related("grupo", "grupo__materia", "docente", "empresa_opcion1").order_by("fecha_visita"))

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
        if solicitud.visita_vencida:
            messages.error(request, "La fecha de la visita ({:%d/%m/%Y}) ya pasó. Regrésala al docente o recházala.".format(solicitud.fecha_visita))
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
        elif solicitud.visita_vencida:
            messages.error(request, "La fecha de la visita ({:%d/%m/%Y}) ya pasó; no se puede recibir.".format(solicitud.fecha_visita))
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
                                    and solicitud.estado == SolicitudVisita.Estado.APROBADA
                                    and not solicitud.visita_vencida)
        return context
    
class DocenteMixin(RolRequeridoMixin):
    roles_permitidos = [Rol.Clave.DOCENTE]

class MisSolicitudesView(DocenteMixin, ListView):
    model = SolicitudVisita
    template_name = "solicitudes/solicitudes_docente.html"
    context_object_name = "solicitudes"

    # Grupos de estados para las tarjetas y el filtro
    FILTROS_ESTADO = {
        "borradores": ("Borradores", [SolicitudVisita.Estado.BORRADOR]),
        "revision": ("En revisión", [SolicitudVisita.Estado.ENVIADA, SolicitudVisita.Estado.VERIFICADA,
                                     SolicitudVisita.Estado.APROBADA]),
        "corregir": ("Por corregir", [SolicitudVisita.Estado.CON_OBSERVACIONES]),
        "recibidas": ("Recibidas por DGTV", [SolicitudVisita.Estado.RECIBIDA_DGTV]),
        "rechazadas": ("Rechazadas", [SolicitudVisita.Estado.RECHAZADA]),
    }

    def mis_solicitudes(self):
        # Solo muestra las solicitudes del docente logueado
        return SolicitudVisita.objects.filter(docente=self.request.user)

    def get_queryset(self):
        qs = self.mis_solicitudes().select_related("grupo", "grupo__materia", "empresa_opcion1")
        filtro = self.FILTROS_ESTADO.get(self.request.GET.get("estado"))
        if filtro:
            qs = qs.filter(estado__in=filtro[1])
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(folio__icontains=q) | Q(grupo__clave__icontains=q)
                           | Q(grupo__materia__nombre__icontains=q) | Q(empresa_opcion1__nombre__icontains=q))
        return qs.order_by("-fecha_envio", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        mias = self.mis_solicitudes()
        context["tarjetas"] = [
            (clave, texto, mias.filter(estado__in=estados).count())
            for clave, (texto, estados) in self.FILTROS_ESTADO.items()
        ]
        context["total"] = mias.count()
        context["estado"] = self.request.GET.get("estado", "")
        context["q"] = self.request.GET.get("q", "")
        return context
    
# --- TQV-72 · Reenvío por parte del docente ---
class CorregirYReenviarView(DocenteMixin, UpdateView):
    model = SolicitudVisita
    form_class = EditarSolicitudForm
    template_name = "solicitudes/corregir_solicitud.html"

    def get_form_class(self):
        # TQV-63: las solicitudes hechas con el formulario nuevo se corrigen con las mismas reglas de cupo
        return SolicitudDocenteForm if self.object.empresa_opcion1_id else EditarSolicitudForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if self.get_form_class() is SolicitudDocenteForm:
            kwargs["docente"] = self.request.user
        return kwargs
    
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

    def solicitudes_de_mi_departamento(self):
        """Solo las solicitudes de grupos del departamento del jefe (igual que la bandeja)."""
        qs = SolicitudVisita.objects.all()
        if self.request.user.departamento_id:
            qs = qs.filter(grupo__materia__carreras__departamento=self.request.user.departamento).distinct()
        return qs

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
        return qs.distinct().select_related("grupo", "grupo__materia", "docente", "empresa_opcion1").order_by("fecha_visita")

class DetalleJefeDeptoView(JefeDeptoMixin, DetailView):
    model = SolicitudVisita
    template_name = "solicitudes/detalle_jefe_depto.html"
    context_object_name = "solicitud"

    def get_queryset(self):
        return self.solicitudes_de_mi_departamento()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["historial"] = self.object.historial.select_related("usuario").order_by("-fecha")
        return context

# --- TQV-75 · Acciones del Jefe de Departamento ---
class AprobarSolicitudView(JefeDeptoMixin, View):
    def post(self, request, pk):
        solicitud = get_object_or_404(self.solicitudes_de_mi_departamento(), pk=pk)
        
        # Validación de seguridad: debe estar VERIFICADA
        if solicitud.estado != SolicitudVisita.Estado.VERIFICADA:
            messages.error(request, "Solo se pueden aprobar solicitudes en estado Verificada.")
            return redirect("solicitudes:detalle_jefe_depto", pk=pk)
        if solicitud.visita_vencida:
            messages.error(request, "La fecha de la visita ({:%d/%m/%Y}) ya pasó. Regrésala al docente o recházala.".format(solicitud.fecha_visita))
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
        solicitud = get_object_or_404(self.solicitudes_de_mi_departamento(), pk=pk)
        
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


# --- TQV-63 · Solicitud de visita del docente (formato -01) ---
from django.views.generic import CreateView

from datetime import timedelta

from django.utils import timezone

from periodos.services import obtener_periodo_abierto

from .models import DIAS_ANTICIPACION_MINIMA


class SolicitudDocenteFormMixin(DocenteMixin):
    """Guardar como borrador o enviar con el mismo formulario."""

    model = SolicitudVisita
    form_class = SolicitudDocenteForm
    template_name = "solicitudes/solicitud_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["docente"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["periodo"] = obtener_periodo_abierto()
        context["dias_anticipacion"] = DIAS_ANTICIPACION_MINIMA
        context["fecha_minima"] = timezone.localdate() + timedelta(days=DIAS_ANTICIPACION_MINIMA)
        return context

    def form_valid(self, form):
        enviar = self.request.POST.get("accion") == "enviar"
        with transaction.atomic():
            self.object = form.save(commit=False)
            if not self.object.pk:
                self.object.estado = SolicitudVisita.Estado.BORRADOR
            self.object.save()
            if enviar:
                self.object.enviar(self.request.user)
        if enviar:
            messages.success(self.request, f"Solicitud {self.object.folio} enviada al Jefe de Proyectos de Vinculación.")
        else:
            messages.success(self.request, "Borrador guardado. Puedes editarlo y enviarlo cuando esté listo.")
        return redirect("solicitudes:mis_solicitudes")


class NuevaSolicitudView(SolicitudDocenteFormMixin, CreateView):
    pass


class EditarBorradorView(SolicitudDocenteFormMixin, UpdateView):
    def get_queryset(self):
        return SolicitudVisita.objects.filter(docente=self.request.user, estado=SolicitudVisita.Estado.BORRADOR)


class FormatoSolicitudView(SeguimientoSolicitudView):
    """TQV-63 · Formato ITQ-VI-PO-001-01 lleno con los datos y las firmas digitales, listo para imprimir o guardar en PDF."""

    template_name = "solicitudes/formato_01.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        s = self.object
        materia = s.grupo.materia
        carreras = list(materia.carreras.select_related("departamento"))
        departamento = getattr(s.docente, "departamento", None) or (carreras[0].departamento if carreras else None)
        pasos = {p["titulo"]: p for p in context["pasos"]}
        semestre = s.periodo.semestre if s.periodo_id else ("ENE-JUN" if "ENE" in (s.grupo.periodo or "").upper() else "AGO-DIC")
        context.update({
            "departamento": departamento,
            "materia": materia,
            "carreras": ", ".join(c.nombre for c in carreras),
            "semestre": semestre,
            "firma_docente": pasos.get(SolicitudVisita.PASOS[0][1]),
            "firma_vinculacion": pasos.get(SolicitudVisita.PASOS[1][1]),
            "firma_depto": pasos.get(SolicitudVisita.PASOS[2][1]),
            "opciones": [s.empresa_opcion1, s.empresa_opcion2],
        })
        return context


# --- Historial de firmas: todo lo que firmó, aprobó, rechazó, regresó o recibió cada quien ---
from django.core.paginator import Paginator
from django.db.models import Count, Q

from .models import HistorialEstado

# Acciones de los jefes y DGTV (el envío del docente ya está en "Mis solicitudes")
ACCIONES_HISTORIAL = {k: v for k, v in HistorialEstado.ACCIONES.items() if k != SolicitudVisita.Estado.ENVIADA}


class HistorialSolicitudesView(RolRequeridoMixin, ListView):
    """Cada jefe (y DGTV) ve las solicitudes en las que actuó. El administrador ve las acciones de todos."""

    roles_permitidos = [Rol.Clave.JEFE_PROY_VINC, Rol.Clave.JEFE_DEPTO, Rol.Clave.DGTV, Rol.Clave.ADMIN]
    template_name = "solicitudes/historial.html"
    context_object_name = "registros"
    paginate_by = 15

    def base(self):
        qs = HistorialEstado.objects.filter(estado_nuevo__in=ACCIONES_HISTORIAL.keys())
        if not (self.request.user.is_superuser or self.request.user.rol_id and self.request.user.rol.clave == Rol.Clave.ADMIN):
            qs = qs.filter(usuario=self.request.user)
        return qs

    def get_queryset(self):
        qs = self.base().select_related(
            "usuario", "solicitud", "solicitud__grupo", "solicitud__grupo__materia", "solicitud__docente"
        )
        g = self.request.GET
        if g.get("accion") in ACCIONES_HISTORIAL:
            qs = qs.filter(estado_nuevo=g["accion"])
        q = g.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(solicitud__folio__icontains=q) | Q(solicitud__grupo__clave__icontains=q)
                | Q(solicitud__grupo__materia__nombre__icontains=q)
                | Q(solicitud__docente__nombres__icontains=q) | Q(solicitud__docente__apellido_paterno__icontains=q)
            )
        return qs.order_by("-fecha", "-id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        conteos = dict(self.base().order_by().values_list("estado_nuevo").annotate(n=Count("id")))
        filtros = self.request.GET.copy()
        filtros.pop("page", None)
        context.update({
            "acciones": [(clave, texto, conteos.get(clave, 0)) for clave, texto in ACCIONES_HISTORIAL.items()
                         if conteos.get(clave) or clave == self.request.GET.get("accion")],
            "total": sum(conteos.values()),
            "accion": self.request.GET.get("accion", ""),
            "q": self.request.GET.get("q", ""),
            "filtros_url": filtros.urlencode(),
            "ver_todos": self.request.user.is_superuser or (self.request.user.rol_id and self.request.user.rol.clave == Rol.Clave.ADMIN),
            "textos": ACCIONES_HISTORIAL,
        })
        return context
