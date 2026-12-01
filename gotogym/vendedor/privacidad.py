"""Consulta y revocación de personalización comercial del titular.

M14: no exporta identidad OIDC, medidas corporales, mensajes ni datos de otro
usuario. Mantiene la evidencia de las decisiones; no es un ledger jurídico
interoperable entre APP y Shop ni modifica condiciones contractuales.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from . import consentimiento
from .models import (
    SCOPE_FIELDS,
    CommerceConsentAuditEvent,
    CommerceMemoryItem,
    CommercePersonalizationConsent,
    TailoringMeasurement,
)
from .personalizacion import CONCLUSIONS_SCOPE, SCOPES_VISIBLES

MAX_EVENTS = 100


def _datos_del_recibo(user, now):
    row = CommercePersonalizationConsent.objects.filter(user=user).first()
    audit = CommerceConsentAuditEvent.objects.filter(user=user)
    latest = list(audit.order_by("-pk").values(
        "scope", "allowed", "consent_version", "notice_version", "created_at")[:MAX_EVENTS])
    return {
        "schema_version": 1,
        "product": "gotogym_shop",
        "purpose": "commerce_personalization",
        "current": consentimiento._projection(row, now),
        "recent_decisions": latest,
        "decision_count": audit.count(),
        "recent_limit": MAX_EVENTS,
        "data_categories": {
            "measurements_recorded": TailoringMeasurement.objects.filter(user=user).exists(),
            "commercial_memory_recorded": CommerceMemoryItem.objects.filter(user=user).exists(),
        },
        "legal_equivalence_to_other_products": False,
    }


def _contexto_de_la_pagina(datos):
    """Los mismos datos del archivo, con los nombres que el cliente ve en Mi
    cuenta en lugar de las claves internas."""
    nombres = {scope: etiqueta for scope, etiqueta, _descripcion in SCOPES_VISIBLES}
    nombres[CONCLUSIONS_SCOPE] = _("Usar mis resultados de Alta Costura para recomendarme")
    actual = datos["current"]
    permisos = []
    for scope, nombre in nombres.items():
        vence = actual["expires_at"].get(scope)
        permisos.append({
            "nombre": nombre,
            "activo": actual["scopes"][scope],
            "vence": timezone.datetime.fromisoformat(vence) if vence else None,
        })
    return {
        "permisos": permisos,
        "decisiones": [
            {"fecha": d["created_at"], "nombre": nombres.get(d["scope"], d["scope"]), "concedido": d["allowed"]}
            for d in datos["recent_decisions"]
        ],
        "total_decisiones": datos["decision_count"],
        "hay_medidas": datos["data_categories"]["measurements_recorded"],
        "hay_memoria": datos["data_categories"]["commercial_memory_recorded"],
    }


@never_cache
@login_required
@require_GET
def recibo(request):
    """Recibo privado de permisos propios: no equivale a aprobar otra finalidad.

    Se muestra como pagina; con `?formato=json` se descarga el mismo registro
    para conservarlo."""
    datos = _datos_del_recibo(request.user, timezone.now())
    if request.GET.get("formato") == "json":
        response = JsonResponse(datos, json_dumps_params={"indent": 2})
        response["Content-Disposition"] = 'attachment; filename="gotogym-permisos.json"'
    else:
        response = render(request, "vendedor/recibo.html", _contexto_de_la_pagina(datos))
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@never_cache
@csrf_protect
@login_required
@require_POST
def revocar_todo(request):
    """Revoca todos los scopes opcionales, sin tocar cuenta, órdenes o planes.

    Confirmación explícita de formulario; no se procesa en GET. Nunca se borra
    el rastro mínimo de auditoría de las decisiones de consentimiento.
    """
    if request.POST.get("confirm") != "REVOCAR_PERSONALIZACION":
        return JsonResponse({"error": "confirmation_required"}, status=400)
    with transaction.atomic():
        for scope in SCOPE_FIELDS:
            consentimiento.aplicar(request.user, scope, False)
        # Limpia incluso datos huérfanos previos o permisos ya caducados.
        TailoringMeasurement.objects.filter(user=request.user).delete()
        CommerceMemoryItem.objects.filter(user=request.user).delete()
    messages.success(request, _("Se desactivó la personalización comercial opcional."))
    response = redirect(reverse("edit_profile") + "#personalizacion")
    response["Cache-Control"] = "no-store"
    return response
