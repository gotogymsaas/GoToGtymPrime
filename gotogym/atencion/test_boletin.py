"""Boletin del pie: alta con autorizacion, y su gestion en el panel."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from .models import SuscripcionBoletin


class AltaEnElBoletinTests(TestCase):
    def tearDown(self):
        translation.activate('es')

    def _enviar(self, idioma='es', **datos):
        return self.client.post(f'/{idioma}/boletin/', {'next': f'/{idioma}/tienda/', **datos}, follow=True)

    def test_el_pie_envia_al_boletin_con_casilla_obligatoria_y_enlace_de_datos(self):
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn(f'action="{reverse("boletin_suscribir")}"', html)
        self.assertIn('name="acepta" type="checkbox" required', html)
        self.assertIn(f'href="{reverse("politica_tratamiento_datos")}"', html)

    def test_con_autorizacion_guarda_el_correo_y_el_texto_aceptado(self):
        respuesta = self._enviar(email='Ana@Example.com', acepta='on')

        self.assertRedirects(respuesta, '/es/tienda/')
        self.assertContains(respuesta, 'Listo: te enviaremos las novedades de GoToGym.')
        suscripcion = SuscripcionBoletin.objects.get()
        self.assertEqual(suscripcion.email, 'ana@example.com')
        self.assertTrue(suscripcion.activa)
        self.assertIn('Autorizo a GoToGym', suscripcion.consentimiento)
        self.assertEqual(suscripcion.idioma, 'es')

    def test_en_ingles_guarda_el_texto_que_la_persona_vio(self):
        self._enviar('en', email='ana@example.com', acepta='on')
        suscripcion = SuscripcionBoletin.objects.get()
        self.assertEqual(suscripcion.idioma, 'en')
        self.assertIn('I authorize GoToGym', suscripcion.consentimiento)

    def test_sin_autorizacion_no_guarda_nada(self):
        respuesta = self._enviar(email='ana@example.com')
        self.assertContains(respuesta, 'Marca la casilla de autorización')
        self.assertFalse(SuscripcionBoletin.objects.exists())

    def test_un_correo_invalido_no_se_guarda(self):
        respuesta = self._enviar(email='ana', acepta='on')
        self.assertContains(respuesta, 'Escribe un correo válido')
        self.assertFalse(SuscripcionBoletin.objects.exists())

    def test_repetir_el_alta_no_duplica_y_reactiva_una_baja(self):
        self._enviar(email='ana@example.com', acepta='on')
        SuscripcionBoletin.objects.update(activa=False)
        self._enviar(email='ANA@example.com', acepta='on')
        self.assertEqual(SuscripcionBoletin.objects.count(), 1)
        self.assertTrue(SuscripcionBoletin.objects.get().activa)

    def test_no_redirige_fuera_del_sitio(self):
        respuesta = self.client.post(
            reverse('boletin_suscribir'),
            {'email': 'ana@example.com', 'acepta': 'on', 'next': 'https://evil.example/'},
        )
        self.assertEqual(respuesta['Location'], reverse('home'))

    def test_solo_acepta_post(self):
        self.assertEqual(self.client.get(reverse('boletin_suscribir')).status_code, 405)

    @override_settings(RATE_LIMIT_ENABLED=True)
    def test_limita_los_envios_repetidos(self):
        for numero in range(5):
            self.client.post(reverse('boletin_suscribir'), {'email': f'a{numero}@example.com', 'acepta': 'on'})
        respuesta = self.client.post(reverse('boletin_suscribir'), {'email': 'a9@example.com', 'acepta': 'on'})
        self.assertEqual(respuesta.status_code, 429)


class BoletinEnElPanelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.admin = Usuario.objects.create_superuser(email='jefa@example.com', username='jefa', password='x')
        cls.cliente = Usuario.objects.create_user(email='c@example.com', username='c', password='x')

    def setUp(self):
        self.client.post(reverse('boletin_suscribir'), {'email': 'ana@example.com', 'acepta': 'on'})
        self.client.post(reverse('boletin_suscribir'), {'email': '=formula@example.com', 'acepta': 'on'})
        self.suscripcion = SuscripcionBoletin.objects.get(email='ana@example.com')

    def test_un_cliente_no_ve_la_lista_ni_la_exporta(self):
        self.client.force_login(self.cliente)
        for nombre in ('admin_boletin', 'admin_boletin_export'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 302, nombre)

    def test_la_lista_muestra_las_activas(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('admin_boletin')), 'ana@example.com')

    def test_exporta_solo_las_activas_y_neutraliza_formulas(self):
        SuscripcionBoletin.objects.filter(pk=self.suscripcion.pk).update(activa=False)
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('admin_boletin_export'))
        texto = respuesta.content.decode('utf-8-sig')
        self.assertIn('text/csv', respuesta['Content-Type'])
        self.assertNotIn('ana@example.com', texto)
        self.assertIn("'=formula@example.com", texto)

    def test_dar_de_baja_conserva_el_registro(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('admin_boletin_baja', args=[self.suscripcion.pk]))
        self.suscripcion.refresh_from_db()
        self.assertFalse(self.suscripcion.activa)
        self.assertIsNotNone(self.suscripcion.baja_en)

    def test_eliminar_borra_los_datos(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('admin_boletin_eliminar', args=[self.suscripcion.pk]))
        self.assertFalse(SuscripcionBoletin.objects.filter(pk=self.suscripcion.pk).exists())
