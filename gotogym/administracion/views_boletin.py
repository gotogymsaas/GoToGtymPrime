"""Suscripciones al boletin: lista, exportacion, baja y eliminacion."""
import csv

from atencion.models import SuscripcionBoletin
from atencion.services import dar_de_baja_del_boletin
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .permissions import require_perms
from .views import _celda_segura

COLUMNAS = ("correo", "idioma", "autorizado_el", "texto_autorizado")


@require_perms("atencion.view_suscripcionboletin")
def boletin_list(request):
    estado = "bajas" if request.GET.get("estado") == "bajas" else "activas"
    query = request.GET.get("q", "").replace("\x00", "").strip()
    suscripciones = SuscripcionBoletin.objects.filter(activa=estado == "activas")
    if query:
        suscripciones = suscripciones.filter(email__icontains=query)
    page_obj = Paginator(suscripciones, 20).get_page(request.GET.get("page"))
    return render(request, "administracion/boletin.html", {
        "page_obj": page_obj, "estado": estado, "query": query,
        "activas": SuscripcionBoletin.objects.filter(activa=True).count(),
    })


@require_perms("atencion.view_suscripcionboletin")
def boletin_export_csv(request):
    """Solo las suscripciones activas: son las unicas a las que se puede
    escribir."""
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = f'attachment; filename="boletin_{timezone.localdate()}.csv"'
    respuesta.write("﻿")  # BOM: Excel abre bien los acentos
    escritor = csv.writer(respuesta)
    escritor.writerow(COLUMNAS)
    for suscripcion in SuscripcionBoletin.objects.filter(activa=True).iterator():
        escritor.writerow([_celda_segura(valor) for valor in (
            suscripcion.email,
            suscripcion.idioma,
            timezone.localtime(suscripcion.aceptada_en).strftime("%Y-%m-%d %H:%M"),
            suscripcion.consentimiento,
        )])
    return respuesta


@require_perms("atencion.change_suscripcionboletin")
@require_POST
def boletin_unsubscribe(request, pk):
    suscripcion = get_object_or_404(SuscripcionBoletin, pk=pk)
    if suscripcion.activa:
        dar_de_baja_del_boletin(suscripcion)
        messages.success(request, f"{suscripcion.email} quedó dado de baja.")
    return redirect("admin_boletin")


@require_perms("atencion.delete_suscripcionboletin")
@require_POST
def boletin_delete(request, pk):
    """Supresion de los datos, cuando la persona la pide."""
    suscripcion = get_object_or_404(SuscripcionBoletin, pk=pk)
    correo = suscripcion.email
    suscripcion.delete()
    messages.success(request, f"Se eliminaron los datos de {correo}.")
    return redirect("admin_boletin")
