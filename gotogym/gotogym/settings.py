import logging
import os
import sys
import urllib.parse
from pathlib import Path
from typing import Any

from django.core.exceptions import ImproperlyConfigured

from .registro_errores import configuracion_logging


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(',') if item.strip()]


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.lower() in ('1', 'true', 'yes', 'on')

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = _as_bool(os.environ.get('DEBUG'), False)

# Contexto de ejecucion. `--settings=` fija DJANGO_SETTINGS_MODULE antes de
# importar este modulo, asi que se puede saber aqui si es desarrollo o
# pruebas sin esperar a que settings_local/settings_test lo sobreescriban.
_MODULO_DE_CONFIGURACION = os.environ.get('DJANGO_SETTINGS_MODULE', '')
_EN_PRUEBAS = sys.argv[1:2] == ['test'] or _MODULO_DE_CONFIGURACION.endswith('settings_test')
_EN_DESARROLLO = DEBUG or _MODULO_DE_CONFIGURACION.endswith('settings_local')
# "Produccion" es todo lo que no es desarrollo ni pruebas: ahi los valores
# seguros son el predeterminado y inseguro hay que pedirlo expresamente.
PRODUCCION = not (_EN_PRUEBAS or _EN_DESARROLLO)

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if PRODUCCION:
        # Arrancar con una clave publica y conocida deja firmas de sesion,
        # tokens y enlaces de recuperacion falsificables por cualquiera.
        raise ImproperlyConfigured(
            'Falta DJANGO_SECRET_KEY. En producción es obligatoria: genera una con '
            '`python -c "import secrets; print(secrets.token_urlsafe(64))"`.'
        )
    SECRET_KEY = 'clave-solo-para-desarrollo-y-pruebas-no-usar-nunca-en-produccion-0123456789'
DEFAULT_ALLOWED_HOSTS = (
    'localhost,127.0.0.1,'
    'gotogym.store,www.gotogym.store,developers.gotogym.store,'
    'api.gotogym.store,gotogym-prime.azurewebsites.net,'
    'app-gotogym-api-green-pnvfv3.azurewebsites.net'
)
ALLOWED_HOSTS = _split_csv(os.environ.get('ALLOWED_HOSTS', DEFAULT_ALLOWED_HOSTS))

INSTALLED_APPS = [
    'gotogym.apps.SitioAdminConfig',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    'widget_tweaks',
    'accounts',
    'gotogym_oidc',
    'blog',
    'products',
    'inventory',
    'orders',
    'payments',
    'shipping',
    'contabilidad',
    'afiliados',
    'tienda',
    'carrito',
    'administracion',
    'analitica',
    'vendedor',
    'atencion',
    'tareas',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    # Despues de WhiteNoise, que ya entrega los estaticos comprimidos.
    'gotogym.middleware.CompresionDeTextoMiddleware',
    'gotogym.middleware.CSPMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'gotogym.middleware.DefaultLanguageMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'accounts.oidc.RequireOIDCTermsMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'afiliados.middleware.ReferralTrackingMiddleware',
    # Ultimo a proposito: renderiza la pagina de los 405/429 con la sesion y el
    # usuario ya resueltos por los anteriores.
    'gotogym.errores.PaginaDeErrorMiddleware',
]

ROOT_URLCONF = 'gotogym.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'gotogym' / 'templates',
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'carrito.context_processors.cart_count',
                'accounts.oidc.oidc_habilitado',
                'gotogym.csp.csp_nonce',
                'administracion.context_processors.compras_pausadas',
                'administracion.context_processors.pagos_habilitados',
                'administracion.context_processors.modo_sin_pago',
                'administracion.context_processors.coach_habilitado',
                'blog.context_processors.journal_visibility',
                'vendedor.context_processors.vendedor',
            ],
        },
    },
]

WSGI_APPLICATION = 'gotogym.wsgi.application'

# Motor de base de datos, en orden de prioridad:
#
# 1. DATABASE_URL  -> PostgreSQL. Es el motor objetivo para los entornos
#    desplegados; el driver (psycopg2-binary) esta en requirements.txt.
# 2. Sin variables -> SQLite local, para poder ejecutar manage.py sin
#    configuracion previa. Nunca apunta a un servidor remoto por defecto.
#
# MySQL ya no es una opcion: su driver (mysqlclient) no esta en
# requirements.txt. Si el entorno aun declara MYSQL_*, el arranque falla con
# un mensaje claro en vez de caer en una base que no se puede usar.
_db_url = os.environ.get('DATABASE_URL', '')
if _db_url:
    _p = urllib.parse.urlparse(_db_url)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': _p.path.lstrip('/'),
            'USER': urllib.parse.unquote(_p.username or ''),
            'PASSWORD': urllib.parse.unquote(_p.password or ''),
            'HOST': _p.hostname,
            'PORT': str(_p.port or 5432),
            'OPTIONS': {'sslmode': 'require'},
            # Reutiliza la conexion entre peticiones en vez de negociar TLS y
            # autenticarse en cada una. Cada proceso (o hilo) conserva una
            # conexion abierta: el total no debe pasar del limite del servidor.
            # `DB_CONN_MAX_AGE=0` vuelve a una conexion por peticion.
            'CONN_MAX_AGE': int(os.environ.get('DB_CONN_MAX_AGE', '60')),
            'CONN_HEALTH_CHECKS': True,
        }
    }
elif os.environ.get('MYSQL_HOST') or os.environ.get('MYSQL_DATABASE'):
    raise ImproperlyConfigured(
        'MySQL ya no esta soportado (el driver mysqlclient no se instala). '
        'Define DATABASE_URL con la cadena de conexion de PostgreSQL y quita '
        'las variables MYSQL_*.'
    )
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': str(BASE_DIR / 'db.sqlite3'),
        }
    }


AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'accounts.validators.ContrasenaSegura'},
]

# Internacionalización. Import a mitad de archivo, a proposito: vive justo
# junto a lo unico que lo usa (LANGUAGES, dos lineas abajo).
from django.utils.translation import gettext_lazy as _  # noqa: E402

LANGUAGES = [
    ('es', _('Español')),
    ('en', _('English')),
]

LANGUAGE_CODE = 'es'
LOCALE_PATHS = [
    BASE_DIR / 'locale',
]

TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
]
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Con `manage.py test` los estaticos no pasan por `collectstatic`: el backend
# con manifiesto fallaria al resolver cualquier {% static %} (o resolveria
# contra un manifiesto viejo). Para pruebas se usa el backend sin hash, el
# mismo que usa settings_test.
if sys.argv[1:2] == ['test']:
    STORAGES = {
        **STORAGES,
        'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
    }

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CSRF_TRUSTED_ORIGINS = _split_csv(os.environ.get('CSRF_TRUSTED_ORIGINS', ''))

# HTTPS. En produccion todo esto esta ACTIVO por defecto; en desarrollo y
# pruebas, apagado (no hay certificado). Cada variable puede forzar el valor
# contrario. `SECURE_PROXY_SSL_HEADER` es lo que permite a Django saber que
# la peticion llego por HTTPS detras del proxy de Azure App Service; sin
# el, activar la redireccion produciria un bucle infinito, por eso las dos
# banderas comparten el mismo valor por defecto.
if _as_bool(os.environ.get('SECURE_PROXY_SSL_HEADER'), PRODUCCION):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = _as_bool(os.environ.get('SECURE_SSL_REDIRECT'), PRODUCCION)
# Las comprobaciones de salud llegan por HTTP desde la propia plataforma: no
# deben recibir una redireccion.
SECURE_REDIRECT_EXEMPT = [r'^healthz$', r'^crm/healthz$']
SESSION_COOKIE_SECURE = _as_bool(os.environ.get('SESSION_COOKIE_SECURE'), PRODUCCION)
CSRF_COOKIE_SECURE = _as_bool(os.environ.get('CSRF_COOKIE_SECURE'), PRODUCCION)
# HSTS le ordena al navegador no volver a usar HTTP con este dominio. Es
# dificil de deshacer, asi que se sube etapa a etapa comprobando que todo el
# sitio funciona por HTTPS (ver environments/azure/.env.release.example). En
# produccion esta en la segunda etapa (una semana); la variable permite volver
# atras o subir a un ano. Fuera de produccion esta apagado.
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '604800' if PRODUCCION else '0'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = _as_bool(os.environ.get('SECURE_HSTS_INCLUDE_SUBDOMAINS'), False)
SECURE_HSTS_PRELOAD = _as_bool(os.environ.get('SECURE_HSTS_PRELOAD'), False)

# Cache. Tiene que ser compartida entre procesos: el limite de tasa solo es
# fiable asi, y con varios workers de gunicorn una cache en memoria multiplica
# el limite por el numero de workers.
#
# 1. REDIS_URL     -> Redis. Lo mejor cuando existe.
# 2. DATABASE_URL  -> tabla en la misma base de datos (`django_cache`). No
#    requiere infraestructura nueva; `migrate` la crea sola.
# 3. Sin variables -> memoria local de cada proceso, suficiente en desarrollo
#    y pruebas.
REDIS_URL = os.environ.get('REDIS_URL', '')
CACHES: dict[str, dict[str, Any]]
if REDIS_URL:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': REDIS_URL,
            'KEY_PREFIX': 'gotogym',
        },
    }
elif _db_url:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
            'LOCATION': 'django_cache',
            # Por defecto la tabla se recorta a 300 entradas: con unos cientos
            # de visitantes los contadores del limitador se borrarian antes de
            # vencer y cada cliente recuperaria su cupo.
            'TIMEOUT': 300,
            'OPTIONS': {'MAX_ENTRIES': 20000},
        },
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'gotogym-local',
        },
    }

# Tareas en segundo plano (ver gotogym/tasks.py). "sync" ejecuta en el mismo
# proceso; cuando exista una cola, se cambia aqui sin tocar quien encola.
TASK_BACKEND = os.environ.get('TASK_BACKEND', 'sync')
# Con TASK_BACKEND=tareas.backend.DatabaseBackend (ver tareas/LEEME.md):
# intentos antes de dar una tarea por fallida, segundos entre ciclos del
# trabajador, segundos tras los que una tarea "en curso" se da por perdida y
# dias que se conservan las tareas terminadas.
TAREAS_MAX_INTENTOS = int(os.environ.get('TAREAS_MAX_INTENTOS', '5'))
TAREAS_INTERVALO_SEGUNDOS = float(os.environ.get('TAREAS_INTERVALO_SEGUNDOS', '10'))
TAREAS_TIEMPO_MAXIMO_SEGUNDOS = int(os.environ.get('TAREAS_TIEMPO_MAXIMO_SEGUNDOS', '900'))
TAREAS_RETENCION_DIAS = int(os.environ.get('TAREAS_RETENCION_DIAS', '30'))

# Limite de tasa (ver gotogym/ratelimit.py). Las pruebas lo apagan: comparten
# la misma IP y la misma cache durante toda la suite.
RATE_LIMIT_ENABLED = _as_bool(os.environ.get('RATE_LIMIT_ENABLED'), True)

# Content-Security-Policy (ver `gotogym.middleware.CSPMiddleware`):
# `reportar` (por defecto) solo avisa a /csp-reporte/ de lo que la politica
# bloquearia; `aplicar` hace que el navegador bloquee; `apagado` quita la cabecera.
CSP_MODO = os.environ.get('CSP_MODO', 'reportar').strip().lower()
if CSP_MODO not in ('reportar', 'aplicar', 'apagado'):
    # Un valor mal escrito no debe tumbar el sitio: se vuelve al modo que no
    # bloquea nada y se deja constancia en el log.
    logging.getLogger(__name__).critical(
        "CSP_MODO debe ser 'reportar', 'aplicar' o 'apagado' (recibido: %r); se usa 'reportar'.", CSP_MODO,
    )
    CSP_MODO = 'reportar'

# Cuantos proxies de confianza hay delante de la aplicacion (en Azure App
# Service, uno). Con 1, la IP real del cliente es la ultima de
# X-Forwarded-For; con 0 se usa la conexion directa. Sin esto, detras del
# proxy todos los visitantes compartirian la misma IP y el limite de tasa
# bloquearia a todos a la vez.
TRUSTED_PROXY_HOPS = int(os.environ.get('TRUSTED_PROXY_HOPS', '1' if PRODUCCION else '0'))

# Ruta del administrador de Django. Cambiarla por una no obvia (variable
# ADMIN_URL, por ejemplo `gestion-xxxx/`) la saca de los barridos automaticos.
# Solo entran superusuarios (ver gotogym/admin_site.py).
ADMIN_URL = os.environ.get('ADMIN_URL', 'admin/').strip('/') + '/'

# Panel de simulacion de pagos: visible en desarrollo (DEBUG) o si se activa
# explicitamente. Nunca debe quedar accesible en produccion real.
PAYMENTS_MOCK_UI_ENABLED = _as_bool(os.environ.get('PAYMENTS_MOCK_UI_ENABLED'), False)

# Horas que un pedido puede seguir pendiente de pago antes de cancelarse solo
# (ver orders.services.cancel_expired_orders). 48 cubre un pago en efectivo.
ORDER_PAYMENT_WINDOW_HOURS = int(os.environ.get('ORDER_PAYMENT_WINDOW_HOURS', '48'))

# Proveedor de pago activo en el checkout. "mock" (default, en todo entorno
# que no declare esta variable) o "mercadopago". Cambiar esto no requiere
# tocar el checkout ni las vistas de payments, solo esta variable.
PAYMENT_PROVIDER = os.environ.get('PAYMENT_PROVIDER', 'mock')

# Variables críticas de integraciones para runtime.
MERCADOPAGO_ACCESS_TOKEN = os.environ.get('MERCADOPAGO_ACCESS_TOKEN', '')
MERCADOPAGO_WEBHOOK_SECRET = os.environ.get('MERCADOPAGO_WEBHOOK_SECRET', '')
# Compatibilidad: prioriza ALEGRA_API_TOKEN y usa ALEGRA_TOKEN como fallback.
ALEGRA_API_TOKEN = os.environ.get('ALEGRA_API_TOKEN') or os.environ.get('ALEGRA_TOKEN', '')
ALEGRA_EMAIL = os.environ.get('ALEGRA_EMAIL', '')

# Facturacion electronica con Alegra (ver orders/facturacion.py). Apagada por
# defecto: con las credenciales puestas pero sin esta variable, ningun pedido
# genera factura.
ALEGRA_FACTURACION_ACTIVA = _as_bool(os.environ.get('ALEGRA_FACTURACION_ACTIVA'), False)
# True emite ante la DIAN (requiere habilitacion y una numeracion electronica
# en Alegra); False deja la factura sin emitir electronicamente.
ALEGRA_EMITIR_ELECTRONICA = _as_bool(os.environ.get('ALEGRA_EMITIR_ELECTRONICA'), True)
# Id de la numeracion (resolucion) de Alegra. Vacio usa la predeterminada.
ALEGRA_NUMBER_TEMPLATE_ID = os.environ.get('ALEGRA_NUMBER_TEMPLATE_ID', '')
# Id del impuesto IVA en Alegra y su tarifa. Sin id, las lineas van sin impuesto.
ALEGRA_IVA_TAX_ID = os.environ.get('ALEGRA_IVA_TAX_ID', '')
ALEGRA_IVA_PORCENTAJE = os.environ.get('ALEGRA_IVA_PORCENTAJE', '19')
# Si el precio publicado en la tienda ya incluye IVA. Alegra espera el precio
# sin impuestos, asi que con True se descuenta el IVA antes de enviarlo.
ALEGRA_PRECIOS_INCLUYEN_IVA = _as_bool(os.environ.get('ALEGRA_PRECIOS_INCLUYEN_IVA'), True)
# Medio de pago DIAN de la factura cuando no se puede deducir de Mercado Pago
# (que informa si fue tarjeta, transferencia PSE o efectivo). Catalogo de
# Alegra Colombia.
ALEGRA_MEDIO_DE_PAGO = os.environ.get('ALEGRA_MEDIO_DE_PAGO', 'INSTRUMENT_NOT_DEFINED')
# Medio de pago de un pedido pagado por completo con tarjeta de regalo (no
# pasa por Mercado Pago). Vacio: usa ALEGRA_MEDIO_DE_PAGO. Lo define el contador.
ALEGRA_MEDIO_DE_PAGO_TARJETA_REGALO = os.environ.get('ALEGRA_MEDIO_DE_PAGO_TARJETA_REGALO', '')
# Contacto de Alegra para ventas sin documento del comprador. Vacio: un
# pedido sin documento queda con la factura fallida hasta que se complete.
ALEGRA_CONSUMIDOR_FINAL_ID = os.environ.get('ALEGRA_CONSUMIDOR_FINAL_ID', '')
# Id de un producto generico de Alegra para todas las lineas. Vacio: cada SKU
# se busca (o se crea) como producto propio en Alegra.
ALEGRA_ITEM_GENERICO_ID = os.environ.get('ALEGRA_ITEM_GENERICO_ID', '')
# Fecha (AAAA-MM-DD) desde la que `emitir_facturas_pendientes` factura pedidos
# pagados que aun no tienen factura. Vacio: solo reintenta los ya intentados.
ALEGRA_FACTURAR_DESDE = os.environ.get('ALEGRA_FACTURAR_DESDE', '')

# Modo shadow del Journal: cuando está en False (por defecto), la sección no se
# muestra en la navegación principal (menú superior, menú móvil) ni en enlaces
# destacados del sitio, manteniéndose activa la app, sus rutas y su contenido en
# segundo plano sin eliminar nada.
JOURNAL_VISIBLE = _as_bool(os.environ.get('JOURNAL_VISIBLE'), False)

# Vendedor de IA (app `vendedor`). La inteligencia vive en el servicio del
# Coach; esta tienda arma un paquete acotado, lo firma y valida la respuesta.
# VENDEDOR_ENABLED es el corte tecnico de emergencia (encendido por defecto):
# apagado, el boton no se muestra y la ruta responde 404. La decision de
# negocio la toma el administrador con el interruptor "Habilitar Coach" del
# panel. Se muestre o no, que haya una IA detras depende de COACH_API_URL: sin
# ella Quantum Coach se ve igual y responde que la IA no esta disponible por
# ahora; ver vendedor/exposicion.py.
VENDEDOR_ENABLED = _as_bool(os.environ.get('VENDEDOR_ENABLED'), True)
# URL del endpoint de mensajes del Coach. Vacia, el vendedor solo responde con
# el Coach simulado en desarrollo y pruebas; en produccion el panel dice que la
# IA no esta disponible (nunca se muestran respuestas simuladas a clientes
# reales).
COACH_API_URL = os.environ.get('COACH_API_URL', '').strip()
COACH_SERVICE_KEY_ID = os.environ.get('COACH_SERVICE_KEY_ID', '')
COACH_SERVICE_SECRET = os.environ.get('COACH_SERVICE_SECRET', '')
# Contrato v2 (asercion de identidad para personalizar con contexto del Coach).
# Apagado hasta que el Coach acepte la cabecera de contrato '2'. La credencial
# de identidad es distinta de la de servicio: ver vendedor/identidad.py.
VENDEDOR_CONTRATO_V2 = _as_bool(os.environ.get('VENDEDOR_CONTRATO_V2'), False)
# Buzon del equipo que recibe las solicitudes de atencion humana (app atencion).
ATENCION_EMAIL = os.environ.get('ATENCION_EMAIL', 'support@gotogym.store')
VENDEDOR_IDENTIDAD_CLAVE_ID = os.environ.get('VENDEDOR_IDENTIDAD_CLAVE_ID', '')
VENDEDOR_IDENTIDAD_SECRETO = os.environ.get('VENDEDOR_IDENTIDAD_SECRETO', '')
# Mensajes por minuto y visitante. Los anonimos tienen menos margen.
VENDEDOR_RATE_ANON = int(os.environ.get('VENDEDOR_RATE_ANON', '6'))
VENDEDOR_RATE_AUTH = int(os.environ.get('VENDEDOR_RATE_AUTH', '12'))
# Espera maxima al Coach. Cada turno ocupa un worker de gunicorn (hay 2,
# sincronos), asi que este tiempo es capacidad que el resto del sitio pierde.
VENDEDOR_TIMEOUT_SECONDS = float(os.environ.get('VENDEDOR_TIMEOUT_SECONDS', '15'))
# Responder con el Coach simulado (sin red, rotulado como tal) en lugar de
# decir que la IA no esta disponible. Solo debe valer en desarrollo y
# pruebas: un cliente real nunca debe recibir una respuesta simulada.
VENDEDOR_COACH_SIMULADO = _as_bool(os.environ.get('VENDEDOR_COACH_SIMULADO'), _EN_DESARROLLO or _EN_PRUEBAS)
# Tope de mensajes por conversacion y por visitante y dia. Acotan el costo del
# modelo; al llegar al tope el visitante puede empezar otra conversacion o
# escribir a una persona.
VENDEDOR_MAX_TURNOS = int(os.environ.get('VENDEDOR_MAX_TURNOS', '30'))
VENDEDOR_MAX_MENSAJES_DIA = int(os.environ.get('VENDEDOR_MAX_MENSAJES_DIA', '100'))
# Politicas cuyo texto aun no ha validado la asesoria juridica (claves de
# vendedor/evidencia.py). Viajan al Coach sin su texto, solo con un aviso, para
# que el agente no repita un plazo que la tienda no ha confirmado. Hoy la de
# devoluciones: su plazo de reembolso (30 dias) puede no coincidir con la Ley
# 2439 de 2024. Cuando se valide, se quita de esta lista.
VENDEDOR_POLITICAS_PENDIENTES = _split_csv(os.environ.get('VENDEDOR_POLITICAS_PENDIENTES', 'devoluciones'))
# Porcentaje de visitantes que ven el vendedor (0-100). El grupo se deriva del
# hash del visitante, asi que es estable y permite comparar contra un control.
VENDEDOR_ROLLOUT_PERCENT = max(0, min(100, int(os.environ.get('VENDEDOR_ROLLOUT_PERCENT', '100'))))
# Otras soluciones de GoToGym a las que Quantum Coach puede llevar a alguien
# cuando pregunta por algo que no es de la tienda. El Coach solo nombra la
# clave; la direccion sale de aqui, nunca de su respuesta.
VENDEDOR_SOLUCIONES = {
    'coach_app': os.environ.get('VENDEDOR_URL_COACH_APP', 'https://app.gotogym.store/'),
    'developers': os.environ.get('VENDEDOR_URL_DEVELOPERS', 'https://developers.gotogym.store/'),
}
# Busqueda por foto (vendedor/vision.py). Quien puede subir una foto:
# `apagado`, `staff` (piloto con el equipo), `autenticados` o `todos`. Abierta
# a todos los visitantes; el costo de cada foto lo acotan los topes de abajo.
VENDEDOR_IMAGEN_ACCESO = os.environ.get('VENDEDOR_IMAGEN_ACCESO', 'todos').strip().lower()
# Endpoint de vision del Coach. Vacio = se deriva de COACH_API_URL
# (.../commerce/agent/message/ -> .../commerce/vision/describe/).
COACH_VISION_URL = os.environ.get('COACH_VISION_URL', '').strip()
# Fotos por minuto y por persona, por persona y dia, y en toda la tienda por
# dia (tope de costo). El dia va de medianoche a medianoche en hora local.
VENDEDOR_IMAGEN_RATE = int(os.environ.get('VENDEDOR_IMAGEN_RATE', '3'))
VENDEDOR_IMAGEN_MAX_DIA = int(os.environ.get('VENDEDOR_IMAGEN_MAX_DIA', '10'))
VENDEDOR_IMAGEN_MAX_DIA_GLOBAL = int(os.environ.get('VENDEDOR_IMAGEN_MAX_DIA_GLOBAL', '300'))

# Monitoreo de errores (Sentry). La configuración de despliegue y el preflight
# lo exigen en producción, pero su ausencia no debe impedir que la aplicación
# arranque y quede completamente indisponible por un fallo de configuración
# operativa. En ese caso se deja una alerta visible en el log de arranque.
SENTRY_DSN = os.environ.get('SENTRY_DSN', '')
if PRODUCCION and not SENTRY_DSN:
    logging.getLogger(__name__).critical(
        'Falta SENTRY_DSN: Sentry esta desactivado en produccion; '
        'configuralo antes de abrir ventas.'
    )
if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration
    from sentry_sdk.integrations.logging import LoggingIntegration

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[
            DjangoIntegration(),
            LoggingIntegration(level=logging.INFO, event_level=logging.ERROR),
        ],
        environment=os.environ.get('SENTRY_ENVIRONMENT', 'production'),
        # Commit desplegado: asocia cada error con la version que lo causo.
        release=os.environ.get('SENTRY_RELEASE') or None,
        # Las trazas cuestan segun el trafico y nadie las mira de continuo: se
        # suben por variable cuando se investiga algo.
        traces_sample_rate=float(os.environ.get('SENTRY_TRACES_SAMPLE_RATE', '0.05')),
        # sentry-sdk 3 reemplaza send_default_pii por data_collection y por
        # defecto recoge mas datos: se apagan identidad del usuario, cookies y
        # cuerpos de peticion (cabeceras y query siguen con la denylist sensible).
        data_collection={
            'user_info': False,
            'cookies': {'mode': 'off'},
            'http_bodies': [],
        },
    )

# Registro de errores en un archivo de texto (ver gotogym/registro_errores.py).
# Las pruebas escriben en un directorio temporal para no ensuciar el log real.
if _EN_PRUEBAS:
    import tempfile

    _LOG_DIR_POR_DEFECTO = str(Path(tempfile.gettempdir()) / 'gotogym_pruebas_logs')
else:
    _LOG_DIR_POR_DEFECTO = str(BASE_DIR.parent / 'logs')
LOG_DIR = os.environ.get('LOG_DIR') or _LOG_DIR_POR_DEFECTO
LOGGING = configuracion_logging(LOG_DIR)

# Paginas de error propias (ver gotogym/errores.py). El 500 es autonomo; 405 y
# 429 los cubre PaginaDeErrorMiddleware.
CSRF_FAILURE_VIEW = 'gotogym.errores.fallo_csrf'

AUTH_USER_MODEL = 'accounts.User'
LOGIN_URL = 'commercial_login'
LOGIN_REDIRECT_URL = 'home'

MEDIA_URL = '/media/'
# Las fotos subidas desde el panel se guardan aqui. En el App Service el disco
# de la aplicacion se reemplaza en cada despliegue: apuntar `MEDIA_ROOT` a una
# ruta bajo `/home` (almacenamiento persistente) evita perderlas.
MEDIA_ROOT = Path(os.environ.get('MEDIA_ROOT') or BASE_DIR / 'media')

# Valores por defecto de Django, declarados para que sean visibles. Ninguno
# limita el tamano de un archivo subido: el tope de las fotos del panel
# (5 MB) lo aplica `administracion.forms.validar_imagen`.
DATA_UPLOAD_MAX_MEMORY_SIZE = 2_621_440  # cuerpo de la peticion sin archivos
FILE_UPLOAD_MAX_MEMORY_SIZE = 2_621_440  # por encima, el archivo pasa a disco

# Material de marca para afiliados: fuera de MEDIA_ROOT, que se sirve a
# cualquiera. Se descarga por una vista que exige ser afiliado aprobado.
RECURSOS_AFILIADOS_ROOT = os.environ.get('RECURSOS_AFILIADOS_ROOT') or str(BASE_DIR / 'recursos_afiliados')

# Envío de correo (recuperación de contraseña, notificaciones transaccionales).
# Sin EMAIL_HOST en el entorno, cae a console backend para no romper en un
# despliegue que aún no tenga el proveedor SMTP configurado.
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
if EMAIL_HOST:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
    EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
    EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
    EMAIL_USE_TLS = _as_bool(os.environ.get('EMAIL_USE_TLS'), True)
    EMAIL_USE_SSL = _as_bool(os.environ.get('EMAIL_USE_SSL'), False)
    # Los correos se envian dentro de la peticion: un servidor que no responde
    # no debe dejar colgado al worker.
    EMAIL_TIMEOUT = int(os.environ.get('EMAIL_TIMEOUT', '10'))
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'GoToGym <no-reply@gotogym.store>')

# Direccion publica del sitio, para los enlaces que viajan en correos.
SITIO_URL = os.environ.get('SITIO_URL', 'https://gotogym.store').rstrip('/')

# Inicio de sesion unificado con la cuenta GoToGym (OIDC). Sin OIDC_ISSUER la
# tienda funciona solo con su login propio, como hasta ahora.
#
# Configurar el proveedor no lo enciende. Hay dos interruptores independientes,
# con los mismos nombres que usa el Coach para operarlos igual en las dos apps:
# * UNIVERSAL_IDENTITY_CANARY_ENABLED + OIDC_CANARY_OBJECT_IDS: solo entran las
#   personas cuyo identificador (`oid`) esta en la lista. El boton no se
#   muestra; quien prueba lo abre con `?sso=1` en la pantalla de acceso.
# * UNIVERSAL_IDENTITY_ENABLED: abre el inicio de sesion a todo el mundo.
# Apagar ambos (o quitar OIDC_ISSUER) devuelve la tienda a su login propio sin
# tocar cuentas, vinculos ni migraciones.
OIDC_CONFIGURADO = bool(os.environ.get('OIDC_ISSUER'))
OIDC_GLOBAL = OIDC_CONFIGURADO and _as_bool(os.environ.get('UNIVERSAL_IDENTITY_ENABLED'), False)
OIDC_CANARY = OIDC_CONFIGURADO and _as_bool(os.environ.get('UNIVERSAL_IDENTITY_CANARY_ENABLED'), False)
OIDC_CANARY_OBJECT_IDS = frozenset(_split_csv(os.environ.get('OIDC_CANARY_OBJECT_IDS', '')))
OIDC_HABILITADO = OIDC_GLOBAL or OIDC_CANARY
# Con True, "Iniciar sesion" lleva directo a la pantalla de GoToGym (sin el
# clic extra). El acceso propio sigue en /accounts/acceso/?legacy=1. Solo
# aplica con el inicio de sesion abierto a todos, nunca en el canary.
OIDC_SOLO_GOTOGYM = OIDC_GLOBAL and _as_bool(os.environ.get('OIDC_SOLO_GOTOGYM'), False)
GOTOGYM_OIDC = {
    'ENABLED': OIDC_HABILITADO,
    'ISSUER': os.environ.get('OIDC_ISSUER', ''),
    'DISCOVERY_URL': os.environ.get('OIDC_DISCOVERY_URL') or None,
    'CLIENT_ID': os.environ.get('OIDC_CLIENT_ID', ''),
    'CLIENT_SECRET': os.environ.get('OIDC_CLIENT_SECRET', ''),
    'REDIRECT_URI': os.environ.get('OIDC_REDIRECT_URI') or None,
    'POST_LOGOUT_REDIRECT_URI': os.environ.get('OIDC_POST_LOGOUT_REDIRECT_URI') or None,
    # En Entra External ID `sub` es distinto por aplicacion; `oid` es estable.
    'SUBJECT_CLAIM': os.environ.get('OIDC_SUBJECT_CLAIM', 'oid'),
    'ADAPTER': 'accounts.oidc.PrimeAdapter',
    # Valores que fallan cerrados y que ya no dependen del valor por defecto
    # del modulo compartido. Una cuenta nueva solo se crea si se pide.
    'REQUIRE_CLIENT_SECRET': True,
    'ALLOW_AUTO_CREATE': _as_bool(os.environ.get('OIDC_ALLOW_AUTO_CREATE'), False),
    'REQUIRE_EMAIL_VERIFIED_CLAIM': _as_bool(os.environ.get('OIDC_REQUIRE_EMAIL_VERIFIED_CLAIM'), True),
}
