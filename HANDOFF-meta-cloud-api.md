# Handoff — Migración a Meta WhatsApp Cloud API

> Última sesión: **3–4 de diciembre de 2026**, desde la PC Windows (anteriores: 1-dic, 30, 26, 25, 20, 19, 15, 12 y 9 de nov; 18, 17, 9 y 2 de octubre)
> Rama: `feat/meta-cloud-api`. **`origin/main` ya contiene toda la rama** más el arreglo de documentos (`d0a144d`,
> push del 3-dic); ya no hace falta PR. El push a GitHub se hace con la cuenta `sebasrivera96` (la activa de `gh`
> en la PC Windows es la del trabajo y recibe 403).
> Mac: worktree `.claude/worktrees/meta-cloud-api/`. PC Windows: la rama está en el checkout principal `C:\Src\whatsapp-agentkit` (§4.0)
> Runbook de referencia: `guia-whatsapp-api-desde-cero.html` (en la raíz de la rama)

---

## 1. Dónde quedamos

> **▶▶ Actualización del 23-dic (manda sobre lo de abajo).** Verificado: Railway corre `c535aee` (con menú); Azure sigue en
> `0000013` (**sin** menú) y es quien recibe el webhook. Meta reporta error de pago `141006` en la WABA, que bloquea los
> mensajes iniciados por el negocio (plantillas). Arreglos previos al piloto hechos (§5.11), **sin desplegar**.
> **Siguiente:** (1) fusionar y desplegar en Railway; (2) corte del webhook (§5.7) y prueba por WhatsApp; (3) método de
> pago y plantilla (§5.11); (4) app en modo Activo (§5.4) y números del piloto en `NUMEROS_AUTORIZADOS`. Mientras no haya
> plantilla, el asesor debe escribirle al bot al menos cada 24 h para recibir los avisos.
>
> **▶ Para retomar (sesión del 3–4 dic).** El bot funciona de punta a punta con el **número real**
> (+52 81 2378 5486, Phone Number ID `1402192192987581`) en el ambiente de **pruebas de Azure** (revisión
> `wa-bot-test--0000013`, imagen `wa-bot-test:getfiles-pinned`, desplegada el 4-dic; la `0000011` respondía 500,
> ver §5.8.3). La Callback URL de Meta
> **sigue apuntando a Azure** (verificado por API el 4-dic): Railway corre `d0a144d` pero no recibe mensajes. El código ya es **solo Meta** (Whapi eliminado) y trae `main` fusionado.
> Requisitos técnicos del corte: ✅ PIN (ya no aplica, Meta lo retiró) y ✅ `META_VERIFY_TOKEN` rotado.
> **Siguiente, en este orden:**
> 1. **Aviso al asesor fuera de la ventana de 24 h (§5.6).** Crear la plantilla de utilidad en WhatsApp Manager
>    (requiere método de pago) y cambiar `meta.py`/`main.py` para enviarla como `type: "template"`. Ojo: los
>    parámetros de plantilla no admiten saltos de línea (error `131009`), y el mensaje al asesor hoy los trae.
> 2. **Corte a Railway (§5.7):** ✅ (3-dic) variables de Meta cargadas y `main` (`d0a144d`) desplegado y activo.
>    **Falta:** apuntar la Callback URL a Railway y borrar `WHATSAPP_PROVIDER` y `WEBHOOK_SECRET`. Lista original: cargar `META_ACCESS_TOKEN`, `META_PHONE_NUMBER_ID=1402192192987581`,
>    `META_VERIFY_TOKEN` (**el nuevo del `.env`**), `META_APP_SECRET`, Anthropic, SICAS, `AGENT_WHATSAPP_NUMBER`,
>    `PUBLIC_URL` y `ENVIRONMENT=production`; **borrar** `WHATSAPP_PROVIDER`, `WEBHOOK_SECRET` y lo de Whapi; desplegar
>    esta rama y apuntar la Callback URL a `https://whatsapp-agentkit-production-70dd.up.railway.app/webhook` (con el
>    `curl`/script de §4; hay que reenviar los 10 campos suscritos). Sube los secretos leyendo el `.env` con
>    python-dotenv, **nunca con el shell** (la contraseña de SICAS tiene `$`).
> 3. **Abrir a clientes:** app de Meta en modo **Activo** (§5.4) y quitar/ampliar `NUMEROS_AUTORIZADOS` (§5.5).
> 4. ~~Abrir el PR de la rama~~ (ya está en `main`, §5.10). Después del corte, decidir si se apaga Azure (`az group delete`).
>
> **Pedidos del usuario (30-nov):** ✅ pólizas vencidas ya no salen como vigentes (§5.8.2, revisión `0000009`);
> ✅ carátulas como PDF adjunto en vez del enlace largo de SICAS: desplegado y probado en WhatsApp el 1-dic (§5.8.1).
> **Pedido del 3-dic:** ✅ el bot no encontraba carátulas cuyo archivo no se llama igual que la póliza: arreglado con
> `GetFiles` (§5.8.3), revisión `0000013`. Falta probarlo por WhatsApp.
>
> Pendientes menores: `IDDocto=6230` sin archivos (investigación SICAS),
> `main.py` registra "Respuesta enviada" aunque falle el envío (§5.8). `MIGRACION_META*.md` (planes de ago/sep, ya
> superados por este handoff) siguen sin versionar en la PC Windows.

El bot **funciona de punta a punta con la API oficial de Meta**. *(Lo que sigue en esta sección es historial; la tabla
se actualizó el 30-nov.)*

| Pieza | Estado |
|---|---|
| Verificación del webhook (GET `hub.challenge`) | ✅ Meta la aceptó |
| Firma HMAC `X-Hub-Signature-256` validada con `META_APP_SECRET` | ✅ |
| App suscrita al campo `messages` | ✅ (se hizo por API) |
| App suscrita a la WABA (`subscribed_apps`) | ✅ (se hizo por API; era la "trampa cara" del runbook) |
| Claude responde + SICAS (búsqueda, verificación por fecha de nacimiento, pólizas, PDF) | ✅ probado desde `+1 737 888 9040` |
| Monitor de sesiones (aviso 2.5 min / cierre 5 min) | ✅ envía bien vía Meta |
| Envío a un número mexicano (`521…` → `52…`) | ⏳ **no probado en real**: `+52 81 8176 4764` no está registrado como destinatario de prueba (error `131030`) |
| Token permanente | ✅ usuario del sistema `backend-whatsapp` (ID `61595206172669`), sin caducidad — verificado 9-oct-2026 |
| Número real del negocio | ✅ **+52 81 2378 5486** dado de alta el 25/26-nov (WABA de producción `1503107408335964`, Phone Number ID `1402192192987581`, `CONNECTED`). PIN de dos pasos: ya no aplica (30-nov) |
| Token de `backend-whatsapp` | ✅ Rotado el 20-nov; el mismo está en `.env` y en Azure desde el 26-nov |
| `META_VERIFY_TOKEN` | ✅ Rotado el 30-nov (`.env`, Azure y suscripción de Meta); uvicorn ya no lo registra |
| Ambiente de pruebas en Azure (§4.1) | ✅ revisión `wa-bot-test--0000008` (30-nov), con el número real y código solo-Meta |
| Código | ✅ Solo Meta (Whapi eliminado el 30-nov); `main` fusionado; fail-closed exige `META_APP_SECRET` y `META_VERIFY_TOKEN` en producción |
| Hosting de producción con Meta | ❌ pendiente: decidido Railway (26-nov), falta el corte (§5.7) |
| Claves en `.env` local y Azure | ✅ rotadas en los dos (12-nov; Anthropic da 200, SICAS coincide) |

> **✅ 25/26-nov — número real dado de alta.** El error de cupo venía de intentar meter el +52 en la cuenta de
> **prueba** (*Test Messaging Account* `1702606288130438`, cuyo número de prueba no se puede borrar). Se resolvió con
> developers.facebook.com → app → Casos de uso → *Paso 2: Configuración de producción* → **Agregar número de teléfono**,
> que creó una **cuenta de mensajes de producción** nueva y registró el número ahí:
> - Cuenta de mensajes (WABA de producción): **`1503107408335964`** ("Gonzalez Loredo Asesoria Patrimonial")
> - Phone Number ID: **`1402192192987581`** (`+52 1 81 2378 5486`), `CONNECTED`, `CLOUD_API`, código `VERIFIED`,
>   nombre `AVAILABLE_WITHOUT_REVIEW`. **Sin PIN de dos pasos** (`is_pin_enabled: false`): pendiente ponerle uno.
> - Límite sin verificar: 2 números por portafolio (20 al verificar).
> - `backend-whatsapp` tiene asignadas la cuenta de WhatsApp y la de mensajes nuevas (acceso total); el permiso tardó
>   unos minutos en propagarse. La app está en `1503107408335964/subscribed_apps` ✅.
> - `.env` local: `META_PHONE_NUMBER_ID=1402192192987581`. `scripts/meta_alta.py` apunta a la cuenta nueva.
> - ✅ (26-nov) **Azure actualizado:** secreto `meta-access-token` = token nuevo (comparado contra `.env`: igual),
>   `META_PHONE_NUMBER_ID=1402192192987581`, revisión `wa-bot-test--0000007` (la `0000006` quedó desactivada).
>   Probado de punta a punta con el número real desde `+1 737 888 9040`: Claude responde, `buscar_cliente` en SICAS,
>   respuestas enviadas por Meta. `az` en la PC Windows: `az login --tenant 1757adc8-b1ab-426d-8d61-13a328891623`
>   (pide MFA) y `$env:AZURE_EXTENSION_DIR="$HOME\.azure\cliextensions-wabot"` (ahí está `containerapp`; la carpeta
>   normal tiene la extensión `azure-devops` rota del trabajo).
> - ⚠️ Uvicorn registra la query string: un `GET /webhook?hub.verify_token=…` de prueba dejó el `META_VERIFY_TOKEN`
>   en Log Analytics. Riesgo bajo (solo sirve para verificar la Callback URL); rotarlo si se quiere.
> - Pendiente: `IDDocto=6230` devolvió 0 archivos (ver investigación de documentos SICAS).
>
> **✅ Decisión (26-nov): producción en Railway** (proyecto `celebrated-serenity`, servicio `whatsapp-agentkit`).
> Fly.io descartado. Ver §5.7 para el conflicto de `WEBHOOK_SECRET` al fusionar con `main`.
>
> **⛔ Requisitos para pasar a producción (no hacer el corte sin esto):**
> 1. ~~PIN de verificación en dos pasos~~ — **ya no aplica (30-nov).** Meta está retirando el PIN de 6 dígitos para
>    números de Cloud API ("Account model evolution", fase 1 desde el 23-sep-2026). La señal oficial de que el número ya
>    está migrado es que **no aparece la pestaña "Verificación en dos pasos"** en WhatsApp Manager, y así está el nuestro.
>    `POST /1402192192987581` con `pin` respondió `success: true`, pero `is_pin_enabled` sigue en `false`: no hay PIN que
>    crear. La protección del número depende de la verificación por OTP, del token y de los permisos.
>    Aun así, `META_REGISTRATION_PIN` (6 dígitos) **se queda en `.env`**: Meta pide seguir mandando un `pin` válido en
>    `POST /<PHONE_ID>/register` hasta que anuncie otro cambio, aunque ya no lo valida. Guárdalo también en el gestor de
>    contraseñas. Nuevo subcomando: `python scripts/meta_alta.py pin <PHONE_ID>`.
> 2. ✅ **(30-nov) `META_VERIFY_TOKEN` rotado.** Se generó un token nuevo (`secrets.token_urlsafe(32)`), se guardó en
>    `.env` y en el secreto `meta-verify-token` de Azure, y se actualizó la suscripción de Meta por API con los mismos 10
>    campos (Meta respondió `success`, así que la verificación pasó). Antes se agregó a `agent/main.py` un filtro que
>    cambia la query string de `uvicorn.access` por `?<omitido>`. En el log de Azure quedó `GET /webhook?<omitido> 200`,
>    sin el token. Azure va en la revisión **`wa-bot-test--0000008`** (imagen `cli-containerapp-20261130182343864071`).
>    ⚠️ En la PC Windows, `az containerapp up` truena con `UnicodeEncodeError: 'charmap'` al mostrar el log de `pip`,
>    aunque la compilación en ACR sí termina. Solución: `az acr task list-runs -r cabf549cf279acr --top 3` para ver la
>    imagen que salió bien y luego `az containerapp update -n wa-bot-test -g rg-whatsapp-bot-test --image <imagen>`.
>    En Railway hay que usar este **mismo** token nuevo (no reutilizar valores anteriores al 12-nov).
> 3. Aviso al asesor que funcione fuera de la ventana de 24 h (§5.6).

> **▶ (histórico) Para retomar (sesión del 20-nov):** el alta del número real (§5.3) está **bloqueada por el cupo de números del
> portafolio**. El usuario quedó de revisar en la interfaz de Meta qué número ocupa el cupo (ver §5.3, "20-nov").
> Al retomar, pregúntale qué encontró. Después:
> 1. liberar el cupo (borrar el número que sobre, **con confirmación aparte**) o pedir más números a Meta;
> 2. repetir `python scripts/meta_alta.py add` y seguir con `request_code` → `verify_code` → `register`;
> 3. arreglar `az` en la PC Windows (§4.0) y subir a Azure el **token nuevo** y el nuevo `META_PHONE_NUMBER_ID`.

**Ya no hay producción con Whapi:** el canal de Whapi se borró el 9-nov. El servicio de Railway volvió a arrancar el 9-nov
(sigue con `WHATSAPP_PROVIDER=whapi`, así que está sano pero no contesta a nadie hasta el corte a Meta; ver §5.7).

> **🔄 12-nov — WABA nueva.** La WABA `1586670603131302` y su número de prueba desaparecieron del portafolio,
> así que el token devolvía *"Object does not exist"*. Se recreó todo desde developers.facebook.com → **Casos de uso**
> → WhatsApp → *Paso 1. Pruébalo*. Meta ahora separa dos activos: **Cuentas de WhatsApp** (el perfil del número) y
> **Cuentas de mensajes** (lo que la Cloud API trata como WABA: `phone_numbers`, `subscribed_apps`). A `backend-whatsapp`
> hay que asignarle **las dos** (Configuración del negocio → Cuentas → …) con control total. Se generó un **token nuevo**
> (en `.env` y en Azure), `META_PHONE_NUMBER_ID=1396953776843076` (en `.env` y en Azure, revisión `wa-bot-test--0000004`),
> la app se volvió a suscribir a `1702606288130438/subscribed_apps` y la Callback URL apunta a Azure.
> Destinatario de prueba `+1 737 888 9040` registrado de nuevo. El número de prueba aparece en estado `PENDING`.
> En los comandos de §4 cambia `1586670603131302` por `1702606288130438`.

---

## 2. Datos de Meta (no son secretos)

| Dato | Valor |
|---|---|
| Portafolio comercial | Gonzalez Loredo Asesoria Patrimonial (**sin verificar**) |
| App | Gonzalez Loredo WA Bot — App ID `28837436845844340` |
| Cuenta de mensajes (la que usa la Cloud API como "WABA") | `1702606288130438` (*Test Messaging Account*) — **nueva, 12-nov** |
| Cuenta de WhatsApp (perfil del número) | `1181996890926571` — la API responde *"not supported"*; no se usa |
| Número de prueba | `+1 555 190 7100` — **nuevo, 12-nov** |
| Phone Number ID (prueba) | `1396953776843076` — **nuevo, 12-nov** |
| ~~WABA vieja~~ | ~~`1586670603131302`~~, número `+1 555 200 1391` / `1264214943440306`: **ya no existen** |
| Destinatario de prueba registrado | `+1 737 888 9040` |
| Versión de Graph API usada | `v21.0` (configurable con `META_API_VERSION`) |

Los secretos (`META_ACCESS_TOKEN`, `META_APP_SECRET`, `META_VERIFY_TOKEN`, `ANTHROPIC_API_KEY`, SICAS, `META_REGISTRATION_PIN`) viven **solo** en el `.env` que git ignora. El vigente es el de la **PC Windows** (`C:\Src\whatsapp-agentkit\.env`, 30-nov). El de la Mac (`.claude/worktrees/meta-cloud-api/.env`) está **desactualizado**: tiene un token revocado y el verify token viejo.

> ℹ️ (30-nov) Los IDs de producción son la cuenta de mensajes **`1503107408335964`** y el número **`1402192192987581`**. Los de la tabla de arriba son de la cuenta de **prueba**.

> ℹ️ Desde el 12-nov la **Callback URL** apunta a Azure (`…azurecontainerapps.io/webhook`). Si levantas el túnel local,
> hay que cambiarla otra vez (§4); Meta admite una sola.

---

## 3. Qué cambió en el código (commit de esta sesión)

- **`agent/providers/meta.py` (nuevo):** adaptador de Meta Cloud API.
  - Verificación GET del webhook; responde 403 si el token no coincide.
  - Validación de la firma `X-Hub-Signature-256`. Si `META_APP_SECRET` está vacío, solo avisa en el log.
  - Parseo de mensajes `text`, `button` e `interactive`. Ignora los `statuses`.
  - Normaliza los números mexicanos `521XXXXXXXXXX` → `52XXXXXXXXXX` al **enviar**.
  - Parte los mensajes de más de 4096 caracteres.
  - Timeout de 10 s.
- **`agent/providers/base.py`:** nuevo método `webhook_autorizado()`. Whapi sigue usando `WEBHOOK_SECRET` y Meta lo sobreescribe con la firma HMAC.
- **`agent/main.py`:**
  - Usa `proveedor.webhook_autorizado()`.
  - **Dedup por `mensaje_id`**, porque Meta reintenta el webhook si tardamos.
- **`requirements.txt`:** `sqlalchemy` → `sqlalchemy[asyncio]`. SQLAlchemy 2.1 ya no instala `greenlet` y sin él la app **no arranca**. Esto también afecta a un rebuild en Railway de `main`.
- **`.env.example`:** variables de Meta documentadas (`META_APP_SECRET`, `META_API_VERSION`).

---

## 4. Cómo retomar el entorno local

### 4.0 PC Windows (`C:\Src\whatsapp-agentkit`, revisado el 20-nov)

| Pieza | Estado |
|---|---|
| Rama | `feat/meta-cloud-api` en el checkout principal (no hay worktree) |
| Python | 3.13.17 del sistema (sirve). **No hay `.venv`** ni se ha corrido `pip install -r requirements.txt` |
| `.env` | ✅ copiado de la Mac el 20-nov, con el token de `backend-whatsapp` generado ese día |
| Azure CLI 2.93 | ⚠️ **Dos problemas.** (1) La extensión `~\.azure\cliextensions\azure-devops` da *Access denied* y rompe todos los comandos; por ahora se esquiva con `$env:AZURE_EXTENSION_DIR` apuntando a una carpeta vacía, pero hay que borrarla o repararla. (2) La sesión está en la suscripción del trabajo (*COSMIC AKS PlayGround*): falta `az login` en el directorio personal y `az account set -s a7562d20-b172-4095-b1aa-d2e032909b39`. Probablemente también haya que instalar la extensión `containerapp` |
| gh | Hay dos cuentas con sesión; la activa es `sebastianr_microsoft`. Para hacer push al repo: `gh auth switch -u sebasrivera96` |

**`scripts/meta_alta.py`** (nuevo, 20-nov) hace el alta paso a paso. Lee el `.env` con python-dotenv y nunca imprime el token:
`check` (solo lectura), `add`, `request <PHONE_ID> SMS|VOICE`, `verify <PHONE_ID> <CODIGO>` y `register <PHONE_ID>`.
`register` usa `META_REGISTRATION_PIN` del `.env`, que **todavía no existe**: agrégalo con 6 dígitos antes de ese paso.

### 4.0.1 Mac

Herramientas instaladas en esta Mac: `~/.local/bin/uv`, `~/.local/bin/cloudflared`, `~/.local/bin/gh` (2.103.3, autenticado y configurado para `git push` desde el 15-nov) y `.venv/` con Python 3.11 dentro del worktree. Python del sistema = 3.9, **no sirve**.

```bash
cd ~/Documents/src/whatsapp-agentkit/.claude/worktrees/meta-cloud-api

# Terminal 1 — servidor
.venv/bin/uvicorn agent.main:app --port 8000

# Terminal 2 — túnel público (la URL cambia cada vez)
~/.local/bin/cloudflared tunnel --no-autoupdate --url http://localhost:8000
```

Actualizar la Callback URL en Meta por API (sin buscar la pantalla), con la URL nueva del túnel:

```bash
set -a; . ./.env; set +a
NUEVA_URL="https://<nuevo-subdominio>.trycloudflare.com/webhook"
curl -s -X POST "https://graph.facebook.com/v21.0/28837436845844340/subscriptions" \
  --data-urlencode "object=whatsapp_business_account" \
  --data-urlencode "callback_url=$NUEVA_URL" \
  --data-urlencode "verify_token=$META_VERIFY_TOKEN" \
  --data-urlencode "fields=messages" \
  --data-urlencode "access_token=28837436845844340|$META_APP_SECRET"
```

Comprobaciones útiles:

```bash
# ¿Qué token tengo y cuándo caduca?
curl -s -G https://graph.facebook.com/v21.0/debug_token \
  --data-urlencode "input_token=$META_ACCESS_TOKEN" --data-urlencode "access_token=$META_ACCESS_TOKEN"

# ¿Mi app sigue suscrita a la WABA? (debe aparecer "Gonzalez Loredo WA Bot")
curl -s "https://graph.facebook.com/v21.0/1586670603131302/subscribed_apps?access_token=$META_ACCESS_TOKEN"
```

> 🔒 Con `ENVIRONMENT=development`, el log imprime el system prompt completo y los datos de los clientes
> (nombres, fechas de nacimiento, pólizas). No compartas ni guardes esos logs. En producción usa `ENVIRONMENT=production`.

### 4.1 Ambiente de pruebas en Azure (creado el 18-oct)

Sustituye al túnel: URL fija con HTTPS y siempre encendido. **Solo para pruebas.** El crédito es de la suscripción
*Visual Studio Enterprise* (US$150/mes, solo dev/test), así que producción **no** va aquí.

| Dato | Valor |
|---|---|
| Suscripción | Visual Studio Enterprise Subscription (`a7562d20-b172-4095-b1aa-d2e032909b39`), directorio personal |
| Grupo de recursos | `rg-whatsapp-bot-test` (South Central US) |
| Container App | `wa-bot-test`, réplicas mín = máx = 1 (siempre encendida; el estado vive en memoria) |
| URL | `https://wa-bot-test.nicefield-03aa0d61.southcentralus.azurecontainerapps.io` |
| Webhook | `…/webhook`, verificación `hub.challenge` probada con curl ✅ |
| Secretos | `anthropic-api-key`, `meta-access-token`, `meta-verify-token`, `meta-app-secret`, `sicas-username`, `sicas-password` |
| Variables normales | `WHATSAPP_PROVIDER=meta`, `META_PHONE_NUMBER_ID`, `SICAS_API_URL`, `AGENT_WHATSAPP_NUMBER`, `PUBLIC_URL` (= la URL de arriba), `PORT=8000`, `DATABASE_URL` (SQLite local del contenedor) |
| Costo estimado | ~US$10–20/mes del crédito |

Azure CLI se instaló con `~/.local/bin/uv tool install --python 3.12 --with pip azure-cli` (sin Homebrew; el `--with pip`
es necesario para las extensiones). La sesión de `az login` queda guardada en `~/.azure`.

**Pendientes, en orden:**

1. ✅ **`ENVIRONMENT=production`** — aplicado por el usuario el 18-oct (revisión `wa-bot-test--0000003`). Los logs ya no imprimen datos de clientes.
2. ✅ (12-nov) **Apuntar Meta a Azure:** en developers.facebook.com → WhatsApp → Configuration, usa la Callback URL
   `https://wa-bot-test.nicefield-03aa0d61.southcentralus.azurecontainerapps.io/webhook` con el mismo `META_VERIFY_TOKEN`.
   También se puede hacer por API con el `curl` de arriba, cambiando `NUEVA_URL`. Meta admite **una sola** Callback URL:
   mientras apunte a Azure, el túnel local no recibe nada.
3. ✅ (13-nov) **Probar con un WhatsApp real** — funcionó: SICAS **no** bloquea las IPs de Azure (búsqueda, verificación y 13 pólizas). Lo de abajo queda como referencia. al número de prueba y revisar los logs. Pon atención a SICAS: no se sabe si exige
   IPs autorizadas. Si falla desde Azure pero funciona en local, ojo: el plan Consumption sale por **~190 IPs
   compartidas** de la región (`--query properties.outboundIpAddresses`), así que no es práctico pedirle a SICAS que
   las autorice todas. En ese caso habría que darle a la app una IP fija (ambiente con VNet + NAT Gateway,
   ~US$35/mes extra del crédito) o probar SICAS solo en local.
4. ✅ (13-nov) Monitor de sesiones probado: aviso a los 2.5 min y cierre a los 5 min llegan por Meta.

**Operación:**

```bash
# Redesplegar después de cambiar código (construye en la nube, no requiere Docker)
az containerapp up -n wa-bot-test -g rg-whatsapp-bot-test --source .

# Cambiar una variable o un secreto
az containerapp update -n wa-bot-test -g rg-whatsapp-bot-test --set-env-vars CLAVE=valor
az containerapp secret set -n wa-bot-test -g rg-whatsapp-bot-test --secrets meta-access-token=<valor>

# Ver logs en vivo
az containerapp logs show -n wa-bot-test -g rg-whatsapp-bot-test --follow --format text

# Borrar TODO el ambiente (app, registro de imágenes, logs)
az group delete -n rg-whatsapp-bot-test
```

### 4.2 Brecha de Railway (oct-2026) y rotación de claves

El 21-oct Railway reveló un incidente: es posible que se hayan descifrado variables de entorno de algunos clientes, y los atacantes
buscaban claves de IA. El 23-oct Railway avisó que este workspace coincidía con lo que buscaban (correo auténtico:
SPF/DKIM/DMARC pasan). Todo secreto guardado en Railway antes de esa fecha se considera filtrado.

| Secreto | Estado |
|---|---|
| `ANTHROPIC_API_KEY` | ✅ rotada (la vieja da 401) |
| `SICAS_USERNAME` / `SICAS_PASSWORD` | ✅ rotados |
| `WHAPI_TOKEN` | ✅ canal de Whapi borrado (9-nov); variable borrada de Railway |
| `WEBHOOK_SECRET` | ✅ variable borrada de Railway (ver §5.7: hay que crear una nueva para que arranque) |
| `.env` local de este worktree | ✅ actualizado el 12-nov (Anthropic da 200) |
| Secretos de Azure `wa-bot-test` | ✅ actualizados el 12-nov (revisión `wa-bot-test--0000003` reiniciada) |

**20-nov — segunda rotación del token de Meta.** En la revisión previa al alta, un script imprimió el
`META_ACCESS_TOKEN` en un chat (el script ya se corrigió). Se revocaron **todos** los tokens de `backend-whatsapp`; un
`debug_token` confirmó `is_valid: false` en los dos anteriores. Después se generó uno nuevo (sin caducidad) y se puso
en el `.env` de la PC Windows.
- **Generar un token nuevo NO revoca el anterior.** Hay que usar *Revocar tokens*, que borra todos los tokens de la app.
- El token nuevo trae también `manage_app_solution`, que el bot no usa. En la próxima rotación conviene desmarcarlo.
- ⚠️ **Pendiente:** el secreto `meta-access-token` de Azure tiene un token **revocado**, así que `wa-bot-test` no puede
  enviar mensajes. Súbelo desde el `.env` con `subprocess` (no con el shell) y reinicia la revisión.
- ⚠️ **Pendiente:** el `.env` de la Mac tiene un token revocado. Cópiale el nuevo.
- Para revisar un token revocado no sirve el propio token: usa el token de la app (`28837436845844340|<META_APP_SECRET>`)
  como `access_token` de `debug_token`.

**Arreglo del entorno local y de Azure, en orden:**

> ⚠️ **(12-nov) La contraseña de SICAS contiene `$`.** Cargar el `.env` con el shell (`. ./.env`) la recorta
> (16 → 11 caracteres) sin avisar, y así llegó mal a Azure: SICAS respondía *"Usuario o Contraseña Incorrecta"*.
> **No uses `set -a && . ./.env` para subir secretos de SICAS.** Léelos con `python-dotenv`, como la app, y llama a
> `az` sin shell (con `subprocess` y una lista de argumentos). Lo mismo aplica para comparar valores: compara contra
> `dotenv_values(".env")`, no contra las variables del shell.

1. **`.env` local:** en `.claude/worktrees/meta-cloud-api/.env`, reemplaza `ANTHROPIC_API_KEY`, `SICAS_USERNAME` y
   `SICAS_PASSWORD` con los valores nuevos. No los pegues en un chat ni en este archivo.
2. **Azure:** sube los mismos valores desde el `.env`, así no aparecen en la terminal ni en el historial, y reinicia
   la revisión para que los tome (los secretos no se recargan solos):
   ```bash
   cd .claude/worktrees/meta-cloud-api
   set -a && . ./.env && set +a
   az containerapp secret set -n wa-bot-test -g rg-whatsapp-bot-test \
     --secrets anthropic-api-key="$ANTHROPIC_API_KEY" sicas-username="$SICAS_USERNAME" sicas-password="$SICAS_PASSWORD"
   az containerapp revision restart -n wa-bot-test -g rg-whatsapp-bot-test \
     --revision $(az containerapp show -n wa-bot-test -g rg-whatsapp-bot-test --query properties.latestRevisionName -o tsv)
   ```
   (`az` está en `~/.local/bin/az` si no está en el `PATH`.)
3. **Verificar** sin imprimir las claves. Las dos deben dar `200`, y la comparación de SICAS debe decir `igual`:
   ```bash
   set -a && . ./.env && set +a
   curl -s -o /dev/null -w 'local: %{http_code}\n' https://api.anthropic.com/v1/models \
     -H "x-api-key: $ANTHROPIC_API_KEY" -H 'anthropic-version: 2023-06-01'
   AZ_KEY=$(az containerapp secret show -n wa-bot-test -g rg-whatsapp-bot-test --secret-name anthropic-api-key --query value -o tsv)
   curl -s -o /dev/null -w 'azure: %{http_code}\n' https://api.anthropic.com/v1/models \
     -H "x-api-key: $AZ_KEY" -H 'anthropic-version: 2023-06-01'
   [ "$(az containerapp secret show -n wa-bot-test -g rg-whatsapp-bot-test --secret-name sicas-password --query value -o tsv)" = "$SICAS_PASSWORD" ] \
     && echo 'sicas: igual' || echo 'sicas: distinto'
   ```
4. **Probar de punta a punta:** levanta el servidor local (§4) y escribe al número de prueba para confirmar que Claude
   contesta y que SICAS encuentra pólizas. Después repite contra Azure (§4.1).

---

## 5. Pendientes, en orden

### 5.1 Token permanente (Fase 6 del runbook) — ✅ hecho el 9-oct (punto 7 el 17-oct)

> Resultado: token de usuario del sistema `backend-whatsapp`, `expires_at: 0`, probado de punta a punta (envíos a Meta con `200 OK`).

1. `business.facebook.com` → ⚙️ Configuración del negocio → **Usuarios → Usuarios del sistema** → **Agregar**.
   - Nombre: `backend-whatsapp`.
   - Rol: **Empleado**.
2. **Asignar activos**:
   - la app *Gonzalez Loredo WA Bot*, con control total,
   - la cuenta de WhatsApp (WABA `1586670603131302`), con control total.
3. **Generar nuevo token**:
   - app: *Gonzalez Loredo WA Bot*,
   - permisos `whatsapp_business_messaging` y `whatsapp_business_management`,
   - caducidad **Nunca**.
4. Cópialo **de inmediato** (solo se muestra una vez) y pégalo en `META_ACCESS_TOKEN` del `.env`.
5. Verifica con `debug_token` (§4) que `expires_at` sea `0`, es decir, sin caducidad. Si quedó en 60 días, regenera.
6. Si el token aparece en una captura, chat o log, **rótalo**.
7. ✅ **Hecho el 17-oct:** https://t-protg.com/ quedó como URL de política de privacidad (verificado por API con `fields=privacy_policy_url`). Se hizo **a mano** en developers.facebook.com → app → *Configuración de la app → Básica*. Por API falla con el error `(#10) Changing app settings through API calls has been disabled`, y conviene dejar ese bloqueo activo.

### 5.2 Terminar la prueba del número mexicano (opcional pero recomendado)

> ⏳ **Pendiente (17-oct):** no controlamos ese número. Hay que **agendar una videollamada con la dueña
> del número** para hacer juntos los pasos 1–3: ella recibe el código de verificación y envía el "Hola".
> Antes de la llamada: levantar el servidor y el túnel (§4) y actualizar la Callback URL.
> El número ya está en `NUMEROS_AUTORIZADOS` en sus dos formatos (`528181764764` y `5218181764764`).

1. Meta → *Paso 1. Pruébalo* → **Destinatario** → agregar **+52 81 8176 4764**. País México y 10 dígitos, **sin el "1"**.
2. Confirmar el código que llega por WhatsApp a ese teléfono.
3. Desde ese teléfono escribir "Hola" al `+1 555 200 1391` y confirmar que la respuesta llega. Valida la conversión `521` → `52` en real.

### 5.3 Número real del negocio (Fase 5 / "Paso 2: Configuración de producción")

> ✅ **Decisión (17-oct):** usar un **chip prepago nuevo, solo para el bot**. El número de Whapi es de una
> asistente que lo sigue usando para hablar con los clientes, así que no se migra.
> ✅ **Número elegido (12-nov): +52 81 2378 5486.** En Meta se captura como país México y los 10 dígitos
> `8123785486` (sin el "1").
> ✅ **(20-nov) El chip ya está listo:** está activo, recibe SMS y llamadas, y nunca tuvo cuenta de WhatsApp.
> ✅ **Nombre visible decidido (20-nov): "Gonzalez Loredo Asesoria Patrimonial"**, sin acento, idéntico al portafolio.
>
> ⛔ **(20-nov) El alta falló.** `POST /1702606288130438/phone_numbers` devolvió **400**, código `100`, subcódigo
> `2388386`, *"Phone Numbers Count Exceeded Limit Per Business"*: *"delete an existing one from Meta Business Suite or
> request additional numbers"*. No se creó nada. Lo que se averiguó (todo con `GET`):
> - El portafolio es **Gonzalez Loredo Asesoria Patrimonial**, ID **`2027002114904103`**, `not_verified`.
> - La cuenta de mensajes `1702606288130438` solo tiene el número de prueba `+1 555-190-7100` (`CONNECTED`).
> - Desde la API no se pueden ver las demás cuentas del portafolio: el token no tiene `business_management` (403).
>   Se decidió **no** darle ese permiso al token solo para esto.
> - La WABA vieja `1586670603131302` y su número `1264214943440306` ya no existen (o no son accesibles), y la Cuenta de
>   WhatsApp `1181996890926571` no se puede consultar por API.
>
> **Siguiente:** el usuario revisa en la interfaz de Meta qué números ocupan el cupo:
> - WhatsApp Manager → *Números de teléfono* (revisa todas las cuentas en el selector de arriba a la izquierda);
> - *Configuración del negocio* → *Cuentas* → *Cuentas de WhatsApp*.
>
> Busca números viejos, el `+1 555 200 1391` y cualquier intento previo con el +52 81 2378 5486. Después hay dos caminos:
> borrar el número que sobre (**confírmalo aparte con el usuario**) o pedir más números a Meta.
> Luego vuelve a correr `python scripts/meta_alta.py add`.
> ℹ️ (19-nov) Revisado por API: la cuenta de mensajes `1702606288130438` solo tiene el número de prueba, que ya está
> `CONNECTED` (antes `PENDING`). El token sigue válido y la app sigue suscrita.
>
> **Plan de alta por API (cuando el chip esté activo).** Confirma cada paso con el usuario, porque se envían a Meta:
> 1. `POST /1702606288130438/phone_numbers` con `cc=52`, `phone_number=8123785486` y `verified_name=<nombre visible>`.
>    Devuelve el nuevo Phone Number ID. **Falta decidir el nombre visible.** Tiene que parecerse al nombre del
>    negocio, por ejemplo "Gonzalez Loredo Asesoría Patrimonial".
> 2. `POST /<PHONE_ID>/request_code` con `code_method=SMS` (o `VOICE`) y `language=es`.
> 3. `POST /<PHONE_ID>/verify_code` con `code=<código que llega al chip>`.
> 4. `POST /<PHONE_ID>/register` con `messaging_product=whatsapp` y `pin=<6 dígitos>`. **Guarda el PIN** en el `.env`
>    (no en este archivo); Meta lo pide si el número se vuelve a registrar.
> 5. Actualiza `META_PHONE_NUMBER_ID` en el `.env` y en Azure (`az containerapp update … --set-env-vars`) y prueba.
>
> Usa el token de `.env` leído con `python-dotenv`, no con el shell.
> **No instalarle WhatsApp.** Si ya tiene una cuenta de WhatsApp, bórrala desde la app (*Ajustes → Cuenta → Eliminar
> cuenta*) antes del alta; si no, Meta rechaza el número.

- **Decidir qué número conectar.** Un número conectado a la Cloud API **deja de funcionar en la app de WhatsApp del celular**. Si es el número que hoy usa Whapi, el cambio es definitivo, así que hay que planear el corte. Alternativa del runbook: un chip prepago dedicado, al que hay que recargar cada ~2 meses y nunca instalarle WhatsApp.
- En Meta: *Paso 2* → **Agregar número** → código por SMS o llamada → esperar a que se apruebe el **nombre visible**.
- Copia el **nuevo Phone Number ID** (será distinto al de prueba) y ponlo en `META_PHONE_NUMBER_ID`. La WABA no cambia.
- Si el número queda en estado "Pendiente", puede requerir registro por API con un PIN de 6 dígitos (`POST /<PHONE_ID>/register`).

### 5.4 Pasar la app a modo **Activo**

- ✅ La **URL de política de privacidad** ya está configurada (`https://t-protg.com/`, 17-oct). Ya no hace falta la ruta `/privacidad`.
- Falta cambiar el interruptor de la app de *Desarrollo* a **Activo**.

### 5.5 Abrir el bot a clientes reales

- **Lista blanca:** `NUMEROS_AUTORIZADOS` en `agent/main.py` hoy limita a quién contesta el bot. Para clientes reales hay que quitarla o ampliarla.
- ✅ (30-nov) `SELF_CHAT_NUMEROS` eliminado junto con el resto de la lógica de Whapi (§5.7).

### 5.6 Notificación al asesor (`AGENT_WHATSAPP_NUMBER`) — requiere plantilla

- Ese aviso lo inicia el negocio. Si el asesor no le escribió al número en las últimas 24 h, Meta lo acepta (200) **pero no lo entrega**.
- Solución: crear una **plantilla de utilidad** en WhatsApp Manager (requiere método de pago, ≈ US$0.01 por mensaje) y enviar la notificación como `type: "template"`. Esto requiere un cambio de código en `agent/providers/meta.py` y `agent/main.py`.

### 5.7 Hosting de producción

Meta no hospeda el código: el bot necesita un servidor con HTTPS. Comparativo de la sesión:

| Opción | Costo/mes | Nota |
|---|---|---|
| Railway Hobby (actual) | $5 | Funciona tal cual |
| Fly.io shared-cpu-1x 256 MB | ~$2 | Siempre encendido; requiere `fly.toml` |
| Render Free | $0 | Se duerme tras 15 min; el primer mensaje tarda ~1 min |
| Koyeb Free | $0 | Se duerme tras 1 h |
| Cloud Run (request-based) | ~$0 | ❌ los avisos de 2.5 y 5 min no se disparan con el CPU congelado |
| Oracle Always Free | $0 | Tú administras la VM; Oracle recupera VMs inactivas |
| AWS Lightsail 512 MB con IPv4 | $5 | Tú administras la VM y el HTTPS; no ahorra nada |
| AWS EC2 t4g.nano + IPv4 pública | ~$6–7 | AWS cobra la IPv4 aparte (~$3.65); más caro que Railway |
| Azure VM B1ls + IP pública | ~$6–7 | Igual que EC2: VM que administras tú |
| Azure App Service F1 (gratis) | $0 | ❌ sin *Always On* ni cuota de CPU suficiente; mismo problema que Cloud Run |

Precios aproximados (oct-2026, revisar antes de decidir). Requisitos del bot: siempre encendido (avisos de 2.5 y 5 min), HTTPS público y Docker. Conclusión (18-oct): AWS/Azure no salen más baratos que Railway para un solo contenedor pequeño. El único ahorro real es Fly.io (~$3/mes) u Oracle gratis, y solo vale la pena aprovechar el corte a Meta (que ya implica redeploy) para moverse.

Al desplegar, configura en el hosting:
- `META_ACCESS_TOKEN` (el permanente), `META_PHONE_NUMBER_ID` (del número real), `META_VERIFY_TOKEN`, `META_APP_SECRET`,
- las variables de Anthropic, SICAS y `AGENT_WHATSAPP_NUMBER`,
- `PUBLIC_URL` (para los PDFs de `/forms`) y `ENVIRONMENT=production`.

Después actualiza la Callback URL (§4) a `https://<dominio>/webhook`.

**Estado de Railway (9-nov):** el servicio `whatsapp-agentkit` (proyecto `celebrated-serenity`) se cayó ~14-oct con
`ModuleNotFoundError: No module named 'greenlet'`: un rebuild de `main` instaló SQLAlchemy 2.1, que ya no trae `greenlet`.
✅ **Arreglado el 9-nov:** `sqlalchemy[asyncio]` quedó en `main` (commit `44e1cee`, hecho desde la web de GitHub porque
esta Mac no tiene credenciales de GitHub), y se creó un `WEBHOOK_SECRET` nuevo en Railway. Se mantiene Railway como
candidato a producción. Si se usa Railway para Meta:

- **`WEBHOOK_SECRET` y `9f6986e`:** `main` tiene el commit `9f6986e`, que hace que la app **no arranque** con
  `ENVIRONMENT=production` sin `WEBHOOK_SECRET`. Por eso se creó uno nuevo en Railway; no lo borres mientras corra `main`.
- ✅ **(30-nov) `main` fusionado en esta rama** (commit `1a87912`). El arranque seguro ahora depende del proveedor:
  cada uno declara `secretos_requeridos()` y `main.py` no arranca en producción si falta alguno. Whapi exige
  `WEBHOOK_SECRET`; **Meta exige `META_APP_SECRET` y `META_VERIFY_TOKEN`** (en Railway hay que cargar los dos antes
  del corte, o el servicio no arranca). Probado: las 6 combinaciones de proveedor/entorno y, con la app fusionada,
  `hub.challenge` (200/403) y la firma `X-Hub-Signature-256` (200/401). Al pasar a Meta, `WEBHOOK_SECRET` ya no hace falta.
- ✅ **(30-nov) Whapi eliminado del código.** Se borró `agent/providers/whapi.py`, el filtro `from_me`/`SELF_CHAT_NUMEROS`,
  la caché anti-eco (`_registrar_enviado`/`_es_eco`; Meta no reenvía como entrante lo que envía el bot), las rutas
  `/webhook/messages`, `/webhook/messages/post`, `/webhook/chats/post` y `/webhook/statuses/post` (solo queda
  `/webhook`), el campo `es_propio` y `WEBHOOK_SECRET`. `obtener_proveedor()` siempre devuelve Meta: **`WHATSAPP_PROVIDER`
  ya no se lee**. En Railway hay que **borrar** `WHATSAPP_PROVIDER`, `WEBHOOK_SECRET` y cualquier rastro de Whapi al
  hacer el corte (el `.env` local también los tiene, pero no estorban). `README.md`/`CLAUDE.md` siguen hablando de
  Whapi/Twilio porque describen la plantilla genérica de AgentKit, no este bot.
- ⚠️ Mientras Railway siga corriendo `main` (Whapi), **no despliegues esta rama ahí** sin cargar antes las variables de
  Meta: con `ENVIRONMENT=production` no arrancaría.
- Antes de guardar `META_ACCESS_TOKEN` y `META_APP_SECRET` en Railway, recuerda la brecha (§4.2).

### 5.8 Mejoras menores detectadas

- ✅ (13-nov, commit `d42bc3a`) `httpx` registraba en INFO la URL de `GetToken` con usuario y contraseña de SICAS en
  texto plano, también en producción. Se silenció `httpx`/`httpcore` a WARNING en `agent/main.py`. En el Log Analytics
  de Azure quedó una versión **recortada** (11 de 16 caracteres) de la contraseña: conviene **rotarla**.
- ✅ (13-nov, commit `5624114`, revisión `wa-bot-test--0000006`) Con `ENVIRONMENT=production` los logs mostraban datos de
  clientes (`Tool … →` con nombre/RFC/fecha de nacimiento/pólizas, texto de mensajes y respuestas, aviso al asesor,
  URLs de documentos). Ahora ese contenido va a DEBUG y en INFO solo queda el evento. El Log Analytics de Azure conserva
  lo registrado antes del 13-nov.

- `main.py` registra `Respuesta a …` en el log aunque el envío haya fallado. Conviene usar el `bool` que devuelve `enviar_mensaje`.
- Los dedups (`_ids_procesados`, eco) y el estado de las conversaciones viven en memoria: se pierden al reiniciar o si el hosting se duerme.

### 5.8.1 Enlace directo a los PDF de SICAS (privacidad) — ✅ opción 1 desplegada y probada en WhatsApp (1-dic)

**Implementado (1-dic, revisión `wa-bot-test--0000010`, imagen `wa-bot-test:pdf-20261201162851`):**
`obtener_documento` ya no le da la URL a Claude; deja los archivos en `state.documentos_pendientes`. Después de la
respuesta de texto, `main.py` (`_enviar_documentos_pendientes`) descarga cada PDF con `SICASClient.descargar_archivo`
(solo https, tope 50 MB) y `ProveedorMeta.enviar_documento` lo sube a `/<PHONE_ID>/media` y lo manda como
`type: "document"` con el pie "Póliza <número>". Si la descarga o el envío fallan, se manda el enlace de SICAS como
respaldo (log `No se pudo adjuntar el documento`). Pruebas sin red: `python tests/test_documentos.py`.
El enlace de respaldo sigue siendo el de SICAS; si ocurre seguido, valorar la opción 2.

Nota de despliegue (1-dic): `az` truena con `PermissionError` al leer
`~/.azure/cliextensions/azure-devops/azure_devops-1.0.8.dist-info` (acceso denegado incluso a `icacls`). Se esquiva
con `$env:AZURE_EXTENSION_DIR` apuntando a una carpeta vacía; `az acr build -r cabf549cf279acr -t wa-bot-test:<tag>
--no-logs .` y luego `az containerapp update … --image …` (evita también el `UnicodeEncodeError` de `containerapp up`).

El bot entrega la póliza como un enlace directo al almacenamiento de SICAS
(`https://www.SICASOnline.info/SICASData/SICAS2138/Storage/CONT…/Cliente/DOC…/<poliza>.pdf`). La ruta es predecible
(número de contrato, documento y póliza) y, si se abre sin sesión, cualquiera con el enlace ve la póliza.
El enlace se queda en el chat, se puede reenviar y no caduca. Ya existía antes de la migración.

**Primero:** abrir uno de esos enlaces en una ventana privada para confirmar si SICAS pide sesión.

El usuario prefiere no mostrar ese enlace (13-nov). **Un acortador tipo TinyURL no basta:** solo oculta la URL, que
sigue siendo pública y sin caducidad. Además, los códigos cortos se pueden adivinar y el PDF pasa a depender de un
tercero. Opciones reales, de mejor a peor:

1. **Mandar el PDF como documento de WhatsApp.** El servidor descarga el PDF de SICAS, lo sube a Meta
   (`POST /<PHONE_ID>/media`) y lo envía con `type: "document"`. El cliente recibe el archivo y no ve ningún enlace.
   Cambio en `agent/providers/meta.py` (nuevo `enviar_documento`) y en el flujo de `obtener_documento`.
2. **Enlace propio que caduca:** `PUBLIC_URL/doc/<token>`, con un token aleatorio de un solo uso o de ~15 min que
   el servidor resuelve y le pide a SICAS. La URL de SICAS nunca sale del servidor. Como el estado vive en memoria,
   el token se pierde si el servidor reinicia.

**30-nov — el usuario lo vuelve a pedir:** en la prueba con el número real el bot entregó las 3 carátulas como enlaces
largos de SICASOnline. Prefiere el PDF como **archivo adjunto** en WhatsApp (opción 1); si no se puede, al menos un
enlace corto (opción 2, no un acortador público).

### 5.8.2 El bot lista pólizas vencidas como vigentes — ✅ arreglado y probado en WhatsApp (30-nov)

**Arreglo (30-nov, revisión `wa-bot-test--0000009`, imagen `20261130193232554447`):** `obtener_polizas` agrega
`vigente` (true/false/null, comparando `FHasta` contra hoy en UTC-6), `total_vigentes` y `fecha_hoy`; `prompts.yaml`
dice que solo se listen como vigentes las de `vigente: true`. Pruebas: `python tests/test_vigencia.py`. No se pudo ver
el formato real de `FHasta` porque SICAS rechazó las credenciales del `.env` local (Azure sí autentica): el parser
acepta `dd/mm/aaaa`, ISO y `/Date(ms)/`; si viene otro, `vigente` queda en `null`.

Visto el 30-nov con el número real: al pedir las pólizas de un cliente, el bot dijo "Estas son las vigentes" e incluyó
`9319AM01` con *vigente hasta 05/08/2026*, que ya venció (las otras dos, hasta 06/12/2026 y 05/08/2027, sí siguen
vigentes). El usuario quiere que se corrija.

Causa probable: `obtener_polizas` (`agent/tools.py`) le pasa a Claude `FHasta` y `Status_TXT` tal cual, y Claude decide
qué está vigente. Claude no sabe la fecha de hoy (no va en el system prompt) y `Status_TXT` de SICAS puede seguir
diciendo "Vigente" después del fin de vigencia. **Arreglo propuesto:** calcular en el código un campo `vigente: bool`
comparando `FHasta` con la fecha de hoy en hora de Monterrey (confirmar el formato de `FHasta` en SICAS: `dd/mm/aaaa`
o ISO), ordenar o separar vigentes y vencidas, y en `prompts.yaml` indicar que solo liste como vigentes las que tengan
`vigente: true` (y que las vencidas las mencione aparte solo si el cliente las pide). Agregar la fecha de hoy al system
prompt también ayuda.

### 5.8.3 Carátulas que no se llaman igual que la póliza — ✅ arreglado y desplegado en Azure (3–4 dic)

**Síntoma (3-dic):** con Alejandra Rivera (IDCli=212) el bot solo envió 1 de 4 carátulas (9085AD02) y dijo que las
otras no tenían documento, aunque en el Centro Digital de SICAS sí están.

**Causa:** `SICASClient.get_policy_document_link` usaba `/DigitalCenter/GetFilesAdv`. Según `Servicios REST.pdf`
(págs. 41-42), ese método aplica la regla de la agencia **"C. Digital - Configuración Documentos Link"**, configurada
en "Número de Documento": solo regresa archivos llamados **exactamente** como la póliza. No es un error de la API.
(`Catalogos_PRIV.xlsx` solo es un catálogo de campos; no documenta el Centro Digital.)

**Arreglo (commit `d0a144d`):**
- `sicas_client.py`: usa `/DigitalCenter/GetFiles` con `FolderRead=1, Identity=H02, ValuePK=IDDocto,
  TypeReadBasic=true`, que regresa la carpeta completa `DOC0000<IDDocto>`.
- `tools.py`: `elegir_caratula()` escoge el PDF por nombre (igual a la póliza > "carátula" > número sin "/año" +
  "póliza" > número > "póliza"; descarta endoso, comprobante, pago, credencial, tabla...). Si no hay pista, no adivina.
- `obtener_documento` envía solo la carátula y devuelve `otros_archivos` (enviables) y `no_enviables` (.zip, .xml,
  imágenes). Acepta `archivo` para mandar otro documento de la póliza si el cliente lo pide.
- Pruebas sin red: `python tests/test_documentos.py` (12 pruebas).

**Probado contra SICAS (solo lectura):** 9085AD02 → `9085AD02.pdf`; 1012767H/2026 → `Poliza 1012767H Ale 2021.pdf`;
RCGE419 → `Caratula.pdf`; VI0002935835 solo tiene `VI0002935835 (2).zip` y el bot avisa que lo pida al asesor.

**Descartado:** renombrar archivos por API. No hay endpoint para renombrar, mover ni borrar (solo `UploadFront` y
`UploadFiles`, que crearían copias), y los números con "/" no pueden ser nombre de archivo.

**Despliegue:** Railway (`main`, 3-dic) y Azure revisión **`wa-bot-test--0000013`**, imagen
`cabf549cf279acr.azurecr.io/wa-bot-test:getfiles-pinned` (4-dic).

**⚠️ Incidente (4-dic):** la primera imagen (`getfiles-d0a144d`, revisión `0000011`) respondía **500 a todo**
(webhook incluido) y el bot dejó de contestar ~15 min. Causa: `requirements.txt` usaba `>=` y el build instaló
`opentelemetry-api` 1.46.0 (recién publicado), que cambió la firma de `get_logger()`; la telemetría de FastAPI
truena con `TypeError` en cada petición. Se regresó a la imagen anterior (revisión `0000012`) y luego se fijaron
las versiones exactas de la imagen buena (`fastapi==0.165.0`, `opentelemetry-api==1.45.3`, etc.). La app está en
modo de **una sola revisión**: no se puede repartir tráfico; para regresar, `az containerapp update --image <tag anterior>`.
Antes de desplegar, probar la imagen en ACR: `az acr run -r cabf549cf279acr --cmd "<imagen> python -c ..." /dev/null`
con `TestClient(app).get('/')` (debe dar 200).

**Pendiente:** probarlo por WhatsApp; confirmar con el usuario si para 1012767H/2026 la carátula correcta es la de 2021
o `Duplicado de poliza.pdf`. Opcional: pasar a `URLSecurity=2` + `GetContentFile` para no depender de URLs directas.

### 5.9 Idea para después del corte: que el asesor conteste desde el número del bot

Con Meta, el número del bot no se puede usar en la app de WhatsApp. Hoy el asesor atiende desde su propio número tras la escalación, y eso basta. Un conocido usa un panel propio (PWA) para responder a mano desde el número del bot; **se decidió no hacerlo por ahora** (18-oct).

Retomar solo si aparece alguno de estos problemas:
- clientes confundidos porque el asesor les escribe desde otro número;
- la plantilla de §5.6 complica el aviso al asesor (un panel con push notifications lo evitaría).

Opciones, de menor a mayor esfuerzo:
1. **Comando de reenvío:** el asesor le escribe al bot `/r 5218… texto` y el bot lo reenvía al cliente. Sin interfaz nueva.
2. **Inbox existente** como Chatwoot (open source, compatible con Cloud API).
3. **Coexistencia de Meta** (mismo número en la app WhatsApp Business y en la API): confirmar si está disponible en México y sin verificación del negocio.
4. PWA propia: login, tiempo real, push y protección de datos de pólizas. Es un proyecto aparte.

### 5.10 Cerrar la rama

- ✅ (15-nov) Rama subida con `git push -u origin feat/meta-cloud-api`.
- ✅ (3-dic) `main` avanzado por fast-forward hasta `d0a144d` (toda la rama + arreglo de documentos) y subido a GitHub. Ya no hace falta PR.
- Cuando ya no se use, borra el worktree con `git worktree remove .claude/worktrees/meta-cloud-api`.

---

### 5.11 Arreglos previos al piloto (23-dic) — código listo, sin desplegar

- `/admin/*` exige el encabezado `X-Admin-Token` igual a `ADMIN_TOKEN`. Sin esa variable quedan deshabilitados (401).
- Audios, fotos, archivos, etc. reciben un aviso de "solo leo texto" (máximo uno por minuto por cliente).
- Si el aviso al asesor falla, el cliente lo sabe y el bot sigue atendiendo. Cubre el rechazo inmediato y el status
  `failed` que Meta manda después (p. ej. `131047`, fuera de 24 h). El registro de avisos vive en memoria.
- El recorte del historial y las escalaciones ya no dejan `tool_use`/`tool_result` sueltos, que Claude rechaza.
- El log ya no dice "Respuesta enviada" si el envío falló.
- Pruebas sin red: `python tests/test_piloto.py`.

**Plantilla por crear** en WhatsApp Manager (requiere método de pago): categoría *Utilidad*, idioma *Español (MEX)*,
nombre `aviso_asesor`, con este cuerpo:

> El cliente {{1}} necesita atención de un asesor. Detalle: {{2}}. Por favor comuníquese con el cliente lo antes posible.

Ya aprobada, definir `META_PLANTILLA_ASESOR=aviso_asesor` en el hosting (`META_PLANTILLA_IDIOMA` es `es_MX` por defecto).

**Antes de la apertura general:** validar la fecha de nacimiento en el código; hoy depende solo del prompt.

---

## 6. Limitaciones aceptadas (portafolio sin verificar)

- **250 conversaciones/día iniciadas por el negocio.** Las respuestas a clientes que escriben primero **no tienen límite**.
- Fuera de la ventana de 24 h solo se pueden enviar **plantillas aprobadas**.
- Para subir el límite: completar *Información del negocio* en el portafolio y luego *Centro de seguridad → Iniciar verificación*.
