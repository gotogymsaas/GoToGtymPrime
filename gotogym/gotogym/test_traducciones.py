"""Traducciones al ingles de las pantallas de compra y de cuenta."""
from django.test import TestCase
from django.utils import translation


class TraduccionesTests(TestCase):
    def tearDown(self):
        # LocaleMiddleware deja activo el idioma de la ultima peticion en el hilo.
        translation.activate('es')

    def _html(self, ruta):
        return self.client.get(ruta).content.decode()

    def test_el_carrito_vacio_se_ve_en_cada_idioma(self):
        self.assertIn('Your cart is empty.', self._html('/en/carrito/'))
        self.assertIn('Tu carrito está vacío.', self._html('/es/carrito/'))

    def test_el_login_y_el_pie_estan_traducidos(self):
        en = self._html('/en/accounts/acceso/')
        self.assertIn('Forgot your password?', en)
        self.assertNotIn('¿Olvidaste tu contraseña?', en)

    def test_recuperar_contrasena_en_ingles(self):
        self.assertIn('Recover your <em>access</em>', self._html('/en/accounts/password_reset/'))

    def test_los_plurales_siguen_la_regla_de_cada_idioma(self):
        from django.utils.translation import ngettext
        casos = {
            'en': ('%(counter)s product', '%(counter)s products'),
        }
        for idioma, (uno, varios) in casos.items():
            with translation.override(idioma):
                self.assertEqual(ngettext('%(counter)s producto', '%(counter)s productos', 1), uno)
                self.assertEqual(ngettext('%(counter)s producto', '%(counter)s productos', 3), varios)

    def test_los_nombres_de_los_idiomas_no_se_traducen(self):
        from django.utils.translation import gettext
        for idioma in ('es', 'en'):
            with translation.override(idioma):
                for nombre in ('Español', 'English'):
                    self.assertEqual(gettext(nombre), nombre, f'{nombre} en {idioma}')

    def test_las_pantallas_de_cuenta_estan_traducidas(self):
        self.assertIn('Log in to <em>your account</em>', self._html('/en/accounts/acceso/'))
        self.assertIn('Create your <em>account</em>', self._html('/en/accounts/register/'))

    def test_las_direcciones_en_portugues_redirigen_a_espanol(self):
        for origen, destino in (
            ('/pt/', '/es/'),
            ('/pt', '/es/'),
            ('/pt/tienda/?talla=M', '/es/tienda/?talla=M'),
            ('/pt//evil.example/', '/es//evil.example/'),
        ):
            respuesta = self.client.get(origen)
            self.assertEqual(respuesta.status_code, 301, origen)
            self.assertEqual(respuesta['Location'], destino, origen)
