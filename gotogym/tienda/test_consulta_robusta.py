"""La tienda no falla con valores inventados en la direccion, y sus paginas de
texto salen comprimidas."""
import gzip

from django.test import TestCase
from django.urls import reverse


class FiltrosConValoresInvalidosTests(TestCase):
    def test_un_valor_que_la_base_no_sabe_leer_se_ignora(self):
        url = reverse('tienda:producto_list')
        for consulta in (
            {'precio_min': 'abc'}, {'precio_max': 'abc'}, {'precio_min': 'NaN'},
            {'precio_max': 'Infinity'}, {'precio_min': '-5'}, {'precio_max': '9' * 40},
            {'categoria': 'abc'}, {'categoria': '²'}, {'categoria': '9' * 40},
            {'filtro': 'a\x00b'}, {'talla': '\x00'}, {'color': '\x00'}, {'page': 'abc'},
        ):
            with self.subTest(consulta=consulta):
                self.assertEqual(self.client.get(url, consulta).status_code, 200)

    def test_el_precio_invalido_no_aparece_como_filtro_activo(self):
        respuesta = self.client.get(reverse('tienda:producto_list'), {'precio_min': 'abc', 'categoria': 'x'})
        self.assertFalse(respuesta.context['filtros_activos'])
        self.assertEqual(respuesta.context['precio_min'], '')

    def test_un_precio_valido_se_conserva(self):
        respuesta = self.client.get(reverse('tienda:producto_list'), {'precio_min': '1000', 'precio_max': '5000.50'})
        self.assertEqual(
            (respuesta.context['precio_min'], respuesta.context['precio_max']), ('1000', '5000.50'),
        )


class CompresionTests(TestCase):
    def test_las_paginas_salen_comprimidas_si_el_navegador_lo_admite(self):
        url = reverse('tienda:producto_list')
        comprimida = self.client.get(url, HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(comprimida['Content-Encoding'], 'gzip')
        self.assertIn(b'</html>', gzip.decompress(comprimida.content))
        self.assertNotIn('Content-Encoding', self.client.get(url))
