# GoToGtymPrime
GoToGym Prime es el servicio al Cliente de la Marca GoToGym Sportwear as a Service.

Este repositorio contiene un monolito Django (`gotogym/`), con un modulo
`gotogym/integrations/` para los proveedores externos (Mercado Pago,
Alegra).

## Inicio Rápido

### Desarrollo Local (SQLite)

Requiere Python 3.12, el del CI y la imagen de despliegue (la suite también pasa con 3.11).
Desde la raíz del repositorio:

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows (Git Bash); en Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt

cd gotogym
python manage.py migrate --settings=gotogym.settings_local
python manage.py seed_journal --solo-faltantes --settings=gotogym.settings_local   # opcional: entradas del Journal
python manage.py createsuperuser --settings=gotogym.settings_local
python manage.py runserver --settings=gotogym.settings_local
```

En Windows, `EJECUTAR_LOCAL.bat` prepara el entorno, migra y arranca el servidor.

Accede a:
- Tienda: http://localhost:8000/
- Panel interno (cuentas del equipo): http://localhost:8000/es/admin-panel/
- Admin de Django (solo superusuarios): http://localhost:8000/es/admin/

### Producción (PostgreSQL, Azure App Service)

Producción no se levanta a mano con `runserver`: corre en Azure App Service,
detrás de gunicorn, desplegado por el workflow de GitHub Actions
(`.github/workflows/main_gotogymweb.yml`). La base de datos es PostgreSQL,
resuelta desde la variable de entorno `DATABASE_URL` (ver `gotogym/gotogym/settings.py`).

El **Startup Command vive en el Portal de Azure**, no en git. El comando
versionado y recomendado es el de `environments/azure/startup.sh` (migrar,
recolectar estáticos, cargar el Journal y arrancar gunicorn con
`--worker-class gthread --workers 2 --threads 8 --timeout 60`), y quien tenga
acceso al Portal debe igualarlo a `bash environments/azure/startup.sh`. Hasta
confirmarlo, producción puede estar corriendo la versión anterior (2 workers
síncronos, timeout 120). El `Dockerfile` ejecuta ese mismo script. Las
migraciones se aplican en el arranque, una vez por arranque; `wsgi.py` no migra.

**Guía completa:** Ver [docs/DESPLIEGUE.md](docs/DESPLIEGUE.md)

---

## Documentación

- **[docs/DESPLIEGUE.md](docs/DESPLIEGUE.md)** - Producción, variables de entorno, tareas periódicas y respaldos
- **[docs/GUIA_ACCESO.md](docs/GUIA_ACCESO.md)** - Cómo ejecutar el proyecto y entrar a cada panel
- **[docs/ANALISIS_ESTRUCTURA.md](docs/ANALISIS_ESTRUCTURA.md)** - Estructura, rutas, flujo de compra y configuración
- **[docs/TARJETAS_REGALO.md](docs/TARJETAS_REGALO.md)** - Tarjetas de regalo: reglas, canje, PDF, panel y modo de pruebas sin pago
- **[docs/FACTURACION_ALEGRA.md](docs/FACTURACION_ALEGRA.md)** - Facturación electrónica con Alegra
- **[docs/CONFIGURACION_CORREO.md](docs/CONFIGURACION_CORREO.md)** - Correo saliente con Azure Communication Services
- **[docs/DIAGRAMA_BD.md](docs/DIAGRAMA_BD.md)** - Diagrama de la base de datos
- **[environments/README.md](environments/README.md)** - Entornos de pruebas y validaciones del pipeline

---

## Arquitectura

### Proyecto Principal: `gotogym/` (Django Monolito)

**Apps implementadas:**
- `accounts` - Gestión de usuarios y autenticación
- `gotogym_oidc` - Universal Identity: vinculación de cuentas con el proveedor de identidad central (OIDC)
- `products` - Catálogo de productos y favoritos de cada cliente
- `inventory` - Inventario y stock
- `carrito` - Carrito de compras
- `tienda` - Tienda online (catálogo, PDP, lista de favoritos)
- `orders` - Checkout, pedidos y tarjetas de regalo (compra, canje, PDF y panel)
- `payments` - Pagos
- `shipping` - Cotización de envío
- `blog` - Sistema de blog
- `contabilidad` - Integración con Alegra
- `afiliados` - Gestión de afiliados y referidos
- `administracion` - Panel administrativo interno
- `analitica` - Analítica de producto sin PII
- `vendedor` - Quantum Coach, el asistente de IA de la tienda (contrato firmado con el servicio Coach, consentimiento, búsqueda por foto)
- `atencion` - Solicitudes de atención humana con radicado verificable y suscripciones al boletín
- `tareas` - Tareas en segundo plano

Las apps dependen solo hacia abajo y sin ciclos; lo comprueba `import-linter` (reglas en
`pyproject.toml`).

### Integraciones: `gotogym/integrations/`

- **Alegra** - API de contabilidad
- **MercadoPago** - Procesamiento de pagos

---

## Cómo funciona la tienda

- **Boletín:** el formulario del pie exige autorización y guarda el correo junto con el texto
  aceptado. En el panel interno, **Boletín** permite ver, exportar (CSV), dar de baja y
  eliminar. No envía campañas. Los administradores con grupo necesitan los permisos
  `atencion.*_suscripcionboletin`.
- **Fotos:** las versiones reducidas (AVIF/WebP) viven en `gotogym/static/derivados/` y se
  versionan. Al agregar fotos al repositorio, ejecuta
  `python manage.py generar_derivados_imagen --settings=gotogym.settings_local` y confirma el
  resultado. Una foto subida desde el panel que no esté en el repositorio se sirve tal cual.
- **Redes sociales y WhatsApp:** la única lista está en
  `gotogym/gotogym/templates/partials/_redes_sociales.html`.
- **Buscadores:** `/sitemap.xml` y las etiquetas `hreflang` cubren español e inglés (el
  Journal, solo español).

---

## Variables de Entorno

### Correo, pagos y monitoreo

`EMAIL_HOST` (con sus variables `EMAIL_*`), `PAYMENT_PROVIDER` (`mock` por defecto),
`MERCADOPAGO_ACCESS_TOKEN`, `MERCADOPAGO_WEBHOOK_SECRET` y `SENTRY_DSN` activan,
respectivamente, el envío real de correo, el proveedor de pago real y el monitoreo de
errores. `SITIO_URL` fija la dirección pública que llevan los enlaces de los correos. La
lista completa está en `docs/DESPLIEGUE.md`.

### Seguridad

- `CSP_MODO`: política de seguridad de contenido. `reportar` (por defecto) solo registra lo
  que bloquearía, `aplicar` lo bloquea y `apagado` la quita. Antes de pasar a `aplicar` hay
  que permitir en `form-action` el cierre de sesión con cuenta GoToGym, que redirige al
  proveedor de identidad, y probar el pago y Quantum Coach.
- Las plantillas no usan manejadores en línea (`onclick`, `onsubmit`): declara la acción con
  `data-confirmar`, `data-autoenviar`, `data-quitar` o `data-imprimir`
  (`gotogym/static/js/acciones.js`).
- `SECURE_HSTS_SECONDS`: en producción vale 604800 (una semana) por defecto.

## Pagos con Mercado Pago

Por defecto la tienda usa un proveedor de pago **simulado**. El proveedor real de
[Mercado Pago](https://www.mercadopago.com/) está construido (preferencias, webhook con
verificación de firma y reembolsos), pero **todavía no se probó con credenciales reales**.
Para activarlo en un entorno:

```bash
export PAYMENT_PROVIDER="mercadopago"
export MERCADOPAGO_ACCESS_TOKEN="<ACCESS_TOKEN>"
export MERCADOPAGO_WEBHOOK_SECRET="<SECRETO_DEL_WEBHOOK>"
```

Registra `/pagos/webhook/mercadopago/` como URL de notificaciones en Mercado Pago y
asegúrate de que `PAYMENTS_MOCK_UI_ENABLED` quede apagado fuera de desarrollo.

## Contabilidad con Alegra

Para emitir facturas y registrar gastos se utiliza [Alegra](https://www.alegra.com/).
Define las siguientes variables de entorno:

```bash
export ALEGRA_EMAIL="<EMAIL_DE_CUENTA>"
export ALEGRA_API_TOKEN="<TOKEN_DE_API>"
```

La facturación electrónica está apagada hasta definir `ALEGRA_FACTURACION_ACTIVA`
(ver [docs/FACTURACION_ALEGRA.md](docs/FACTURACION_ALEGRA.md)).

---

## Pruebas y validación

Desde la raíz, con el entorno de `requirements-dev.txt`:

```bash
bash environments/backend/validate_local.sh           # lint, capas, diseño, tipos, migraciones y pruebas
bash environments/backend/validate_local.sh --quick   # solo lint, capas y diseño

cd gotogym && python manage.py test --settings=gotogym.settings_test   # solo la suite
```

Activa los hooks una sola vez por clon:

```bash
bash environments/install_git_hooks.sh
```

Cada commit corre la validación rápida y cada push la completa. El CI añade cobertura mínima
del 90 %, `check --deploy`, un trabajo contra PostgreSQL y `pip-audit`.
`run_backend_checks.sh` y `run_all_checks.sh` crean su propio entorno con rutas de
Linux/macOS: en Windows usa `validate_local.sh`. Detalles en
[environments/README.md](environments/README.md).

---

## Dependencias

| Archivo | Contenido |
|---|---|
| `requirements.txt` | Lo que se instala en el despliegue |
| `requirements-dev.txt` | Lo anterior más las herramientas de calidad |
| `package.json` | Solo Tailwind: `npm ci` y `npm run build:css`; el CSS compilado se versiona |

Dependabot propone cada semana las versiones menores y de parche, que se integran solas si
el CI pasa; los saltos mayores se revisan a mano. Tras cambiar una versión:

```bash
pip install -r requirements-dev.txt
bash environments/backend/validate_local.sh
```

`sentry-sdk` sigue en la serie 2: la 3 quita `send_default_pii` y recoge por defecto más
datos, así que subirla exige reescribir `sentry_sdk.init` en `gotogym/gotogym/settings.py`.

---

## Soporte Multi-idioma

El proyecto soporta 2 idiomas:
- Español (por defecto)
- English

Las direcciones antiguas en portugués (`/pt/...`) redirigen a la misma página en español.

Con el selector en inglés, todo el sitio de cara al cliente sale en inglés: tienda, carrito, checkout, cuenta, área de afiliados, Journal, políticas, términos y correos. Los correos del pedido salen en el idioma en que se hizo la compra (`Order.language`).

**Cómo agregar o cambiar un texto**
1. Envuélvelo: `{% trans "..." %}` / `{% blocktrans %}` en plantillas; `gettext` / `gettext_lazy` en Python (no uses `_`, a veces es una variable descartable).
2. Agrega su traducción en `gotogym/locale/en/LC_MESSAGES/django.po` y recompila `django.mo`. Con gettext: `python manage.py compilemessages`. Sin él (Windows), desde `gotogym/`:
   ```bash
   python -c "import polib; polib.pofile('locale/en/LC_MESSAGES/django.po').save_as_mofile('locale/en/LC_MESSAGES/django.mo')"
   ```
3. Los textos largos (políticas, términos, Journal) viven en módulos o plantillas por idioma: `politicas_contenido_en.py`, `terms_and_conditions_en.html`, `afiliados/terminos_en.html`, `blog/journal_en.py`.
4. El contenido que viene de la base de datos (nombre y descripción de productos, categorías, colores, tallas) se traduce con el filtro `traducir`, que usa el `.po` como diccionario: la clave es el texto tal como está guardado. Un producto nuevo se ve en español hasta que sus textos se agreguen, y al editarlos en el panel hay que actualizar las claves.
5. El catálogo en español (`locale/es`) también corrige la ortografía de algunos textos guardados; se compila igual.

`gotogym/gotogym/test_ingles_completo.py` recorre las páginas de `/en/` y falla si encuentra texto en español.

---

## Tecnologías

- **Backend:** Python 3.12 y Django 5.2, con gunicorn y WhiteNoise
- **Base de datos:** PostgreSQL (producción, Azure) / SQLite (desarrollo y tests)
- **Frontend:** Django Templates + Tailwind 3 (CSS compilado y versionado, sin build de Node en el despliegue)
- **Monitoreo:** Sentry (se activa con `SENTRY_DSN`)
- **Autenticación:** Sesiones de Django, con reglas de contraseña y límite de intentos de acceso
- **Pagos:** Mercado Pago (proveedor real construido, apagado por defecto)
- **Contabilidad:** Alegra API
- **PDF:** reportlab (la tarjeta de regalo que se adjunta al correo, vectorial y con TT Norms; ver `docs/TARJETAS_REGALO.md`)
- **Imágenes:** Pillow (fotos de producto y derivados); pypdf lee los PDF que el cliente adjunta a Quantum Coach

---

## Estructura

```
GoToGtymPrime/
├── gotogym/                 # Django principal
│   ├── accounts/           # Usuarios
│   ├── products/           # Productos
│   ├── carrito/            # Carrito
│   ├── tienda/             # Tienda (catálogo, favoritos)
│   ├── orders/             # Pedidos y tarjetas de regalo
│   ├── vendedor/           # Quantum Coach
│   ├── atencion/           # Atención humana
│   ├── gotogym_oidc/       # Universal Identity (OIDC)
│   ├── integrations/       # Integraciones externas
│   │   ├── alegra/
│   │   ├── mercadopago/
│   └── ...                 # Otras apps
├── environments/           # Scripts de CI, despliegue y checks
├── design/                 # Fuentes tipográficas fuente (no se despliegan)
└── docs/                   # Documentación (no se despliega)
```

---

## Contribuir

1. Crea una rama desde `main` (`git checkout -b mejoras/descripcion-corta`).
2. Activa una sola vez por clon los hooks locales (`bash environments/install_git_hooks.sh`): cada commit pasa por el lint y cada push por la validación del pipeline.
3. Antes de subir, ejecuta las validaciones en tu equipo: `bash environments/backend/validate_local.sh`. En Linux/macOS, `bash environments/run_all_checks.sh` añade la cobertura y el smoke del frontend (detalles en [environments/README.md](environments/README.md)).
4. Sube la rama y abre un pull request hacia `main`. El workflow `CI` (`.github/workflows/ci.yml`) corre en cada pull request: el cambio no se integra si falla.
5. Cada push a `main` (es decir, cada merge) despliega a producción: vuelve a correr `CI` y, si pasa, `.github/workflows/main_gotogymweb.yml` construye el paquete, lo publica en Azure y verifica el sitio (`/readyz` incluido). Ver [docs/DESPLIEGUE.md](docs/DESPLIEGUE.md).

---

## Licencia

Este proyecto es privado y propiedad de GoToGym SaaS.

---

## Contacto

Para más información, consulta la documentación en el directorio `docs/` o ejecuta el script de verificación:

```bash
bash verificar_db.sh
```
