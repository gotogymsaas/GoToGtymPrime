from decimal import Decimal

from analitica.services import registrar_evento
from carrito.services import build_cart_context, read_cart, write_cart
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext
from gotogym.ajustes_tienda import MENSAJE_COMPRAS_PAUSADAS, compras_pausadas, confirma_sin_pagar
from gotogym.ratelimit import rate_limit
from products.forms import ProductReviewForm
from shipping.services import get_mock_quote
from tienda.catalog import curated_product_cards

from . import tarjetas_regalo
from .colombia_data import MUNICIPIOS_POR_DEPARTAMENTO
from .forms import (
    MENSAJE_DEMASIADOS_INTENTOS,
    CheckoutForm,
    GiftCardPurchaseForm,
    clasificar_codigo,
    error_de_tarjeta,
    parece_tarjeta,
)
from .models import Order, OrderItem, OrderStatus, PaymentStatus
from .services import (
    CheckoutError,
    cancel_expired_orders,
    confirmar_sin_pago,
    create_gift_card_order,
    create_order_from_cart,
    es_cupon_propio,
    get_usable_coupon,
)

REVIEWABLE_ORDER_STATUSES = {
    OrderStatus.CONFIRMED,
    OrderStatus.PREPARING,
    OrderStatus.SHIPPED,
    OrderStatus.IN_TRANSIT,
    OrderStatus.DELIVERED,
}


def _datos_de_usuario(user):
    """Lo que la casilla "Usar datos de usuario" vuelca en el formulario."""
    return {
        'first_name': user.first_name or '',
        'last_name': user.last_name or '',
        'document_type': user.document_type,
        'document_number': user.document_number,
        'email': user.email,
        'phone': user.phone or '',
    }


@login_required
def checkout(request):
    # Avanza lo que depende del tiempo (pedidos sin pagar que vencieron y sus
    # cupones) sin requerir una tarea periodica programada.
    cancel_expired_orders()
    if compras_pausadas(request):
        messages.warning(request, str(MENSAJE_COMPRAS_PAUSADAS))
        return redirect('carrito:cart_detail')
    cart, reiniciado = read_cart(request.session)
    if reiniciado:
        messages.warning(request, gettext('Tu carrito se reinició por una actualización del sistema.'))

    resumen = build_cart_context(cart)
    if not resumen['items']:
        messages.info(request, gettext('Tu carrito está vacío.'))
        return redirect('carrito:cart_detail')

    # float, no Decimal: es lo que necesita json_script para que el JS de
    # la cotizacion de envio pueda sumarlo sin parsearlo (mismo patron que
    # variantes_json en tienda/views.py).
    resumen['subtotal_float'] = float(resumen['subtotal'])
    resumen['coupon_discount'] = 0

    if request.method == 'POST':
        form = CheckoutForm(request.POST, user=request.user)
        if form.is_valid():
            try:
                pedido = create_order_from_cart(request.user, cart, form.cleaned_data)
            except CheckoutError as error:
                messages.error(request, str(error))
            else:
                # Medido en el servidor: es el ultimo paso del embudo y el
                # unico que un bloqueador de anuncios no puede ocultar.
                registrar_evento(
                    request, 'order_created',
                    valor=float(pedido.total),
                    articulos=sum(item.quantity for item in pedido.items.all()),
                    cupon=1 if pedido.coupon_id else 0,
                    afiliado=1 if pedido.referred_by_id else 0,
                    tarjeta_regalo=1 if pedido.gift_card_id else 0,
                )
                # El carrito solo se vacia si el pedido quedo creado.
                write_cart(request.session, {})
                if pedido.payment_status != PaymentStatus.APPROVED and confirma_sin_pagar(request):
                    return _confirmado_sin_pago(request, pedido)
                if pedido.payment_status == PaymentStatus.APPROVED:
                    # La tarjeta de regalo lo cubrio todo: no hay nada que pagar.
                    if pedido.order_status == OrderStatus.CONFIRMED:
                        messages.success(request, gettext(
                            'Tu tarjeta de regalo cubrió todo el pedido. ¡Quedó confirmado!'
                        ))
                    return redirect('orders:order_detail', order_number=pedido.order_number)
                return redirect('payments:pending', order_number=pedido.order_number)
    else:
        # Los datos personales (nombre, documento, correo, telefono) no se
        # precargan: el comprador los trae con la casilla "Usar datos de
        # usuario" (ver `datos_usuario`), o escribe otros si compra para
        # alguien mas.
        initial = {
            # Enlace de referido capturado por ReferralTrackingMiddleware:
            # precarga el codigo, pero el comprador sigue pudiendo cambiarlo.
            'coupon_code': request.session.get('referral_code', ''),
        }
        # Libreta de direcciones (G4): solo precarga los campos de entrega,
        # nunca crea ni modifica nada por si sola. El comprador puede
        # cambiar cualquier campo antes de confirmar, igual que siempre.
        direccion_default = request.user.addresses.filter(is_default=True).first()
        if direccion_default:
            initial.update({
                'country': direccion_default.country,
                'department': direccion_default.department,
                'city': direccion_default.city,
                'postal_code': direccion_default.postal_code,
                'address_line': direccion_default.address_line,
                'address_complement': direccion_default.address_complement,
            })
        form = CheckoutForm(user=request.user, initial=initial)

    return render(request, 'orders/checkout.html', {
        'form': form,
        'resumen': resumen,
        'datos_usuario': _datos_de_usuario(request.user),
        'municipios_por_departamento': MUNICIPIOS_POR_DEPARTAMENTO,
    })


@login_required
def cotizar_envio(request):
    """Cotizacion en vivo para el resumen del checkout, antes de confirmar.

    Usa exactamente el mismo calculo que create_order_from_cart (mismo
    subtotal, mismo motor de tarifas): el numero que ve el comprador aqui
    tiene que ser el mismo que se cobra al confirmar, o el resumen estaria
    mostrando una promesa que despues no cumple.

    El subtotal sale siempre del carrito en sesion, nunca de un parametro
    del cliente: si se aceptara un subtotal por GET, cualquiera podria
    pedir la tarifa de envio gratis mandando un monto inventado.
    """
    ciudad = (request.GET.get('city') or '').strip()
    if not ciudad:
        return JsonResponse({'error': gettext('Falta la ciudad.')}, status=400)

    cart, _reiniciado = read_cart(request.session)
    resumen = build_cart_context(cart)
    if not resumen['items']:
        return JsonResponse({'error': gettext('El carrito está vacío.')}, status=400)

    subtotal = Decimal(resumen['subtotal']).quantize(Decimal('0.01'))
    cotizacion = get_mock_quote(ciudad, subtotal)
    envio = Decimal(cotizacion['cost']).quantize(Decimal('0.01'))

    return JsonResponse({
        'cost': float(envio),
        'is_free': envio == 0,
        'estimated_days': cotizacion['estimated_days'],
        'method_name': cotizacion['method_name'],
        'subtotal': float(subtotal),
        'total': float(subtotal + envio),
    })


@login_required
def validar_cupon(request):
    """Vista previa en vivo del descuento de un cupon, antes de confirmar.

    Igual que `cotizar_envio`: el subtotal sale del carrito en sesion, nunca
    de un parametro del cliente, para que la vista previa no pueda inflarse
    con un monto inventado. El descuento real que se cobra siempre se
    recalcula de nuevo en `create_order_from_cart`.
    """
    codigo = (request.GET.get('code') or '').strip()
    cart, _reiniciado = read_cart(request.session)
    resumen = build_cart_context(cart)
    if not resumen['items']:
        return JsonResponse({'error': gettext('El carrito está vacío.')}, status=400)

    subtotal = Decimal(resumen['subtotal']).quantize(Decimal('0.01'))
    cupon = get_usable_coupon(codigo, user=request.user)
    if cupon is None:
        if es_cupon_propio(codigo, request.user):
            return JsonResponse({'valid': False, 'reason': 'own_code'})
        return JsonResponse({'valid': False})

    descuento = cupon.compute_discount(subtotal)
    return JsonResponse({
        'valid': True,
        'code': cupon.code,
        'discount': float(descuento),
        'discount_type': cupon.discount_type,
        'value': float(cupon.value),
    })


@login_required
@rate_limit('validar_codigo', limit=20, period_seconds=60)
def validar_codigo(request):
    """Vista previa del campo unico "Cupon o tarjeta de regalo": dice si el
    codigo es una tarjeta (con su saldo) o un cupon (con su descuento sobre el
    carrito). Como las vistas previas de cupon y tarjeta, no decide nada: el
    servidor lo recalcula al confirmar el pedido."""
    codigo = (request.GET.get('code') or '').strip()
    if not codigo:
        return JsonResponse({'valid': False, 'message': gettext('Escribe un código.')})
    tipo, tarjeta = clasificar_codigo(codigo, request.user)
    if tipo == 'bloqueado':
        return JsonResponse({'valid': False, 'message': str(MENSAJE_DEMASIADOS_INTENTOS)})
    if tipo == 'tarjeta':
        error = error_de_tarjeta(tarjeta.code, request.user)
        if error:
            return JsonResponse({'valid': False, 'message': error})
        return JsonResponse({
            'valid': True, 'kind': 'gift_card', 'code': tarjeta.code, 'label': tarjeta.masked_code,
            'balance': float(tarjeta.balance),
            'expires': date_format(timezone.localtime(tarjeta.expires_at), 'DATE_FORMAT'),
        })

    # El intento se cuenta antes de mirar el carrito: si no, un carrito vacio
    # dejaria probar codigos de tarjeta sin tope.
    cupon = get_usable_coupon(codigo, user=request.user)
    if cupon is None:
        if es_cupon_propio(codigo, request.user):
            return JsonResponse({'valid': False, 'message': gettext(
                'No puedes usar tu propio código de afiliado en tus compras.')})
        if parece_tarjeta(codigo):
            tarjetas_regalo.registrar_intento_fallido(request.user)
        return JsonResponse({'valid': False, 'message': gettext('El código no es válido.')})
    cart, _reiniciado = read_cart(request.session)
    resumen = build_cart_context(cart)
    if not resumen['items']:
        return JsonResponse({'valid': False, 'message': gettext('El carrito está vacío.')})
    subtotal = Decimal(resumen['subtotal']).quantize(Decimal('0.01'))
    return JsonResponse({
        'valid': True, 'kind': 'coupon', 'code': cupon.code, 'label': cupon.code,
        'discount': float(cupon.compute_discount(subtotal)),
    })


def _confirmado_sin_pago(request, pedido):
    """Modo de pruebas del equipo: confirma el pedido en vez de llevarlo a la
    pasarela y muestra su detalle."""
    pedido = confirmar_sin_pago(pedido, request.user)
    if pedido.order_status == OrderStatus.CONFIRMED:
        messages.success(request, gettext('Pedido de prueba confirmado sin pago.'))
    return redirect('orders:order_detail', order_number=pedido.order_number)


@login_required
@rate_limit('validar_tarjeta_regalo', limit=20, period_seconds=60)
def validar_tarjeta_regalo(request):
    """Vista previa en vivo del saldo de una tarjeta de regalo en el checkout.

    Solo informa el saldo: cuanto cubre del pedido lo calcula el navegador
    para mostrarlo, y el servidor lo vuelve a calcular (y lo toma, con la
    tarjeta bloqueada) en `create_order_from_cart`. Cada codigo equivocado
    cuenta para el tope de intentos de la cuenta."""
    codigo = tarjetas_regalo.normalizar_codigo(request.GET.get('code'))
    if not codigo:
        return JsonResponse({'valid': False, 'message': gettext('Escribe el código de tu tarjeta.')})
    error = error_de_tarjeta(codigo, request.user)
    if error:
        return JsonResponse({'valid': False, 'message': error})
    tarjeta = tarjetas_regalo.buscar_por_codigo(codigo)
    return JsonResponse({
        'valid': True,
        'code': tarjeta.display_code,
        'balance': float(tarjeta.balance),
        'expires': date_format(timezone.localtime(tarjeta.expires_at), 'DATE_FORMAT'),
    })


def tarjeta_regalo(request):
    """Pagina de las tarjetas de regalo: se ve sin sesion, pero comprar exige
    una cuenta (el pago y el pedido quedan a nombre de quien compra)."""
    pausadas = compras_pausadas(request)
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        form = GiftCardPurchaseForm(request.POST)
        if pausadas:
            messages.warning(request, str(MENSAJE_COMPRAS_PAUSADAS))
        elif form.is_valid():
            try:
                pedido = create_gift_card_order(request.user, form.cleaned_data)
            except CheckoutError as error:
                messages.error(request, str(error))
            else:
                if confirma_sin_pagar(request):
                    return _confirmado_sin_pago(request, pedido)
                return redirect('payments:pending', order_number=pedido.order_number)
    else:
        inicial = {}
        if request.user.is_authenticated:
            inicial['sender_name'] = request.user.get_full_name() or request.user.first_name
        form = GiftCardPurchaseForm(initial=inicial)

    return render(request, 'orders/tarjeta_regalo.html', {
        'form': form,
        'valores_sugeridos': [int(v) for v in tarjetas_regalo.VALORES_SUGERIDOS],
        'valor_minimo': int(tarjetas_regalo.VALOR_MINIMO),
        'valor_maximo': int(tarjetas_regalo.VALOR_MAXIMO),
        'meses_de_vigencia': tarjetas_regalo.MESES_DE_VIGENCIA,
        'largo_dedicatoria': tarjetas_regalo.LARGO_DEDICATORIA,
        'compras_pausadas': pausadas,
        'seo_alternativas': True,
    })


@login_required
def my_orders(request):
    orders = (
        Order.objects
        .filter(user=request.user)
        .select_related('address')
        .order_by('-created_at')
    )
    return render(request, 'orders/my_orders.html', {
        'orders': orders,
        'recommended_cards': [] if orders.exists() else curated_product_cards(limit=3),
    })


@login_required
def order_detail(request, order_number):
    pedido = get_object_or_404(
        Order.objects.prefetch_related('items__review').select_related(
            'address', 'shipping_quote', 'purchased_gift_card', 'gift_card',
        ),
        order_number=order_number,
        user=request.user,
    )
    return render(request, 'orders/order_detail.html', {
        'pedido': pedido,
        'puede_resenar': pedido.order_status in REVIEWABLE_ORDER_STATUSES,
        # A quien compro una tarjeta se le muestra a quien se envio, no el
        # codigo: el codigo es del destinatario.
        'tarjeta_comprada': getattr(pedido, 'purchased_gift_card', None) if pedido.is_gift_card_purchase else None,
    })


@login_required
def create_review(request, order_number, item_id):
    pedido = get_object_or_404(Order, order_number=order_number, user=request.user)
    item = get_object_or_404(
        OrderItem.objects.select_related('variant__product'), id=item_id, order=pedido,
    )
    if pedido.order_status not in REVIEWABLE_ORDER_STATUSES or not item.variant_id:
        messages.error(request, gettext('Solo puedes calificar productos de pedidos confirmados.'))
        return redirect('orders:order_detail', order_number=pedido.order_number)
    if hasattr(item, 'review'):
        messages.info(request, gettext('Ya calificaste este producto.'))
        return redirect('orders:order_detail', order_number=pedido.order_number)

    if request.method != 'POST':
        return redirect('orders:order_detail', order_number=pedido.order_number)

    form = ProductReviewForm(request.POST)
    if form.is_valid():
        review = form.save(commit=False)
        review.product = item.variant.product  # type: ignore[union-attr]
        review.order_item = item
        review.user = request.user
        review.save()
        messages.success(request, gettext('Gracias por compartir tu opinión.'))
    else:
        messages.error(request, gettext('Revisa la calificación e inténtalo de nuevo.'))
    return redirect('orders:order_detail', order_number=pedido.order_number)
