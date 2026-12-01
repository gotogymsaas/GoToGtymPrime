"""Mapa del sitio para buscadores.

Solo lo que tiene sentido indexar: portada, tienda, tarjetas de regalo,
Journal, Acerca de, Contacto, cada producto y cada entrada publicada. Las
paginas traducidas se listan en espanol y en ingles, enlazadas entre si.

Quedan fuera, a proposito:
- las paginas de politicas, que son de consulta y no atraen busquedas propias;
- todo lo privado (carrito, checkout, cuenta, paneles), que tambien se
  excluye en `robots.txt` y con `noindex`;
- el Journal en ingles: sus entradas estan escritas solo en espanol.
"""
from blog.models import Post
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from tienda.catalog import storefront_products


class _Traducido(Sitemap):
    """Direcciones que existen en los dos idiomas del sitio."""

    i18n = True
    languages = ['es', 'en']
    alternates = True
    x_default = True


class PaginasPublicas(_Traducido):
    changefreq = 'weekly'

    _PRIORIDADES = {'home': 1.0, 'tienda:producto_list': 0.9}

    def items(self):
        return ['home', 'tienda:producto_list', 'tarjeta_regalo', 'acerca_de', 'contacto']

    def location(self, item):
        return reverse(item)

    def priority(self, item):  # type: ignore[override]
        return self._PRIORIDADES.get(item, 0.5)


class PortadaDelJournal(Sitemap):
    i18n = True
    languages = ['es']
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        return ['blog:post_list']

    def location(self, item):
        return reverse(item)


class Productos(_Traducido):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return storefront_products().order_by('pk')

    def location(self, item):
        return reverse('tienda:producto_detail', args=[item.pk])


class EntradasDelJournal(Sitemap):
    i18n = True
    languages = ['es']
    changefreq = 'monthly'
    priority = 0.6

    def items(self):
        return Post.objects.filter(is_published=True).order_by('-published')

    def location(self, item):
        return reverse('blog:post_detail', args=[item.slug])

    def lastmod(self, item):
        return item.updated


SITEMAPS = {
    'paginas': PaginasPublicas,
    'productos': Productos,
    'portada_journal': PortadaDelJournal,
    'journal': EntradasDelJournal,
}
