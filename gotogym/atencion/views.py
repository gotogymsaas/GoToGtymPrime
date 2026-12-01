"""Alta en el boletin desde el formulario del pie de pagina."""
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import get_language, gettext
from django.views.decorators.http import require_POST
from gotogym.ratelimit import rate_limit

from .forms import BoletinForm
from .services import suscribir_al_boletin


def _volver(request):
    """La pagina desde la que se envio el formulario, si es de este sitio."""
    destino = request.POST.get('next', '')
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return destino
    return reverse('home')


@require_POST
@rate_limit('boletin', limit=5, period_seconds=600)
def suscribir_boletin(request):
    """Los avisos de dato incompleto van como advertencia: algunas pantallas
    muestran los errores junto a su propio formulario y los omiten arriba."""
    formulario = BoletinForm(request.POST)
    if formulario.is_valid():
        suscribir_al_boletin(
            email=formulario.cleaned_data['email'],
            idioma=get_language() or 'es',
            consentimiento=gettext(
                'Autorizo a GoToGym a enviarme novedades y comunicaciones comerciales a este correo.'
            ),
            user=request.user,
        )
        # El mismo aviso exista o no el correo: el formulario no revela quien
        # esta suscrito.
        messages.success(request, gettext('Listo: te enviaremos las novedades de GoToGym.'))
    elif 'email' in formulario.errors:
        messages.warning(request, gettext('Escribe un correo válido para suscribirte.'))
    else:
        messages.warning(request, gettext('Marca la casilla de autorización para suscribirte.'))
    return redirect(_volver(request))
