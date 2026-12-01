"""M11/M12/M14: recibo y revocación comercial bajo identidad de sesión propia."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from gotogym_oidc.models import ExternalIdentityLink

from .consentimiento import aplicar
from .estado import estado_usuario
from .models import (
    CommerceConsentAuditEvent,
    CommerceMemoryItem,
    CommercePersonalizationConsent,
    TailoringMeasurement,
)

ISSUER = "https://verified.example/tenant/v2.0"
CONFIG = {
    "GOTOGYM_OIDC": {"ISSUER": ISSUER, "SUBJECT_CLAIM": "oid"},
    "VENDEDOR_CONTRATO_V2": True,
    "VENDEDOR_IDENTIDAD_CLAVE_ID": "test-id",
    "VENDEDOR_IDENTIDAD_SECRETO": "different-test-secret",
}


@override_settings(**CONFIG)
class CommercialPrivacyFlowTests(TestCase):
    def setUp(self):
        model = get_user_model()
        self.a = model.objects.create_user(username="ccb_ana", email="ana@example.invalid", password="test-secret")
        self.b = model.objects.create_user(username="ccb_beto", email="beto@example.invalid", password="test-secret")
        self.client.force_login(self.a)
        ExternalIdentityLink.objects.create(user=self.a, issuer=ISSUER, subject="oid-a")

    def tearDown(self):
        # LocaleMiddleware deja activo el idioma de la ultima peticion en el hilo.
        translation.activate("es")

    def test_receipt_private_and_no_pii_or_raw_measurements(self):
        aplicar(self.a, "profile.basic", True)
        aplicar(self.b, "sports.preferences", True)
        TailoringMeasurement.objects.create(
            user=self.a, chest_cm=Decimal("91.5"), captured_at=timezone.now())
        url = reverse("vendedor:privacy_receipt")
        result = self.client.get(url, {"formato": "json"})
        self.assertEqual(result.status_code, 200)
        self.assertIn("attachment", result["Content-Disposition"])
        payload = result.json()
        self.assertTrue(payload["current"]["scopes"]["profile.basic"])
        self.assertFalse(payload["current"]["scopes"]["sports.preferences"])
        self.assertEqual(payload["decision_count"], 1)
        self.assertTrue(payload["data_categories"]["measurements_recorded"])
        self.assertFalse(payload["legal_equivalence_to_other_products"])
        self.assertIn("no-store", result["Cache-Control"])
        for forbidden in ("ana@example.invalid", "oid-a", "91.5", "beto@example.invalid"):
            self.assertNotIn(forbidden, result.content.decode())

    def test_receipt_page_is_readable_private_and_only_own_data(self):
        aplicar(self.a, "profile.basic", True)
        aplicar(self.a, "sports.preferences", True)
        aplicar(self.a, "sports.preferences", False)
        aplicar(self.b, "experiences.summary", True)
        TailoringMeasurement.objects.create(
            user=self.a, chest_cm=Decimal("91.5"), captured_at=timezone.now())

        result = self.client.get(reverse("vendedor:privacy_receipt"))

        self.assertEqual(result.status_code, 200)
        self.assertIn("text/html", result["Content-Type"])
        self.assertIn("no-store", result["Cache-Control"])
        self.assertContains(result, "Registro de mis permisos")
        self.assertContains(result, "Perfil deportivo básico")
        self.assertContains(result, "?formato=json")
        self.assertContains(result, 'content="noindex, nofollow"')
        self.assertEqual(result.context["total_decisiones"], 3)
        self.assertEqual(
            [p["nombre"] for p in result.context["permisos"] if p["activo"]], ["Perfil deportivo básico"])
        self.assertTrue(result.context["hay_medidas"])
        # Nombres para el cliente, nunca las claves internas ni valores ajenos.
        for forbidden in ("profile.basic", "sports.preferences", "oid-a", "91.5", "beto@example.invalid"):
            self.assertNotContains(result, forbidden)

    def test_receipt_page_in_english(self):
        result = self.client.get("/en/vendedor/personalizacion/recibo/")
        self.assertContains(result, "My permission record")
        self.assertContains(result, "You have not changed any permission yet.")

    def test_anonymous_cannot_read_receipt_or_revoke(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("vendedor:privacy_receipt")).status_code, 302)
        self.assertEqual(self.client.post(reverse("vendedor:privacy_revoke_all"),
                                          {"confirm": "REVOCAR_PERSONALIZACION"}).status_code, 302)

    def test_revocation_requires_explicit_confirmation(self):
        aplicar(self.a, "profile.basic", True)
        url = reverse("vendedor:privacy_revoke_all")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {}).status_code, 400)
        self.assertTrue(CommercePersonalizationConsent.objects.get(user=self.a).is_active("profile.basic"))

    def test_revoke_all_erases_optional_data_not_identity_or_other_accounts(self):
        aplicar(self.a, "profile.basic", True)
        aplicar(self.a, "tailoring.measurements", True)
        aplicar(self.a, "conversation.commerce_memory", True)
        aplicar(self.b, "profile.basic", True)
        TailoringMeasurement.objects.create(
            user=self.a, chest_cm=Decimal("91.5"), captured_at=timezone.now())
        CommerceMemoryItem.objects.create(
            user=self.a, kind="color", value="azul", confirmed_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=90))
        result = self.client.post(reverse("vendedor:privacy_revoke_all"),
                                  {"confirm": "REVOCAR_PERSONALIZACION"})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(CommercePersonalizationConsent.objects.get(user=self.a).active_scopes(), [])
        self.assertFalse(TailoringMeasurement.objects.filter(user=self.a).exists())
        self.assertFalse(CommerceMemoryItem.objects.filter(user=self.a).exists())
        self.assertTrue(CommercePersonalizationConsent.objects.get(user=self.b).is_active("profile.basic"))
        self.assertTrue(ExternalIdentityLink.objects.filter(user=self.a, subject="oid-a").exists())
        self.assertEqual(CommerceConsentAuditEvent.objects.filter(user=self.a, allowed=False).count(), 3)

    def test_state_proposes_one_nonblocking_next_step(self):
        request = RequestFactory().get("/es/vendedor/estado/")
        request.user = self.a
        request.session = SessionStore()
        before = estado_usuario(request)
        self.assertEqual(before["mode"], "consent_required")
        self.assertEqual(before["next_step"], "optional_personalization")
        aplicar(self.a, "profile.display_name", True)
        after = estado_usuario(request)
        self.assertEqual(after["mode"], "linked")
        self.assertEqual(after["next_step"], "ready")
        self.assertNotEqual(before["epoch"], after["epoch"])
