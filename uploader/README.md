# Instagram Uploader

Herramienta personal en Python 3 para publicar **Reels** en **tu propia cuenta profesional** de Instagram con la API oficial **Instagram API with Instagram Login** (configuración unificada, sin página de Facebook).

## Estructura

| Archivo | Para qué sirve |
|---|---|
| `cola.py` | Cola automática: coge la siguiente subcarpeta, publica el Reel y la mueve a `subidos` |
| `uploader.py` | Crear contenedor, subir el vídeo, esperar al procesado y publicar. También `--cuenta` y `--limite` |
| `tunel.py` | URL temporal (cloudflared) para cuando la subida directa no funciona |
| `config.py` | Lee el `.env` y define endpoints y límites |
| `utils.py` | Mensajes por consola, barra de progreso y traducción de errores |
| `.env` | Tu identificador de acceso y tu ID de cuenta (no se sube a git) |

## Lo que dice la documentación de Meta (noviembre 2026)

- **Host y versión:** `https://graph.instagram.com/v27.0`. Con Instagram Login todos los endpoints van por `graph.instagram.com`.
- **ID de la cuenta:** con `graph.instagram.com` se obtiene con `GET /me?fields=user_id,username` (hay que usar **`user_id`**, no `id`). Con `graph.facebook.com` (identificadores que empiezan por `EAA`) ese campo no existe: el ID se copia del panel de Meta y el script lo comprueba con `GET /{INSTAGRAM_ACCOUNT_ID}?fields=username`.
- **Permisos actuales:**
  - `instagram_business_basic`
  - `instagram_business_content_publish`
  - Los nombres antiguos dejaron de usarse en enero de 2025.
- **Modo desarrollo:** con acceso estándar puedes publicar en tu propia cuenta sin pasar App Review, siempre que la cuenta tenga un rol en la app.
- **Límites:**
  - **Publicaciones:** la documentación da cifras distintas (50 o 100 cada 24 h). El script consulta el límite real antes de publicar.
  - **Vídeo:** MP4 o MOV en H.264 o HEVC con audio AAC, de 23 a 60 fps y como máximo 1920 px de ancho. Se recomienda 9:16.
  - **Duración y tamaño:** de 3 s a 15 min y como máximo 300 MB.
  - **Texto:** como máximo 2200 caracteres y 30 hashtags.
- **Publicación privada:** la API no la permite. Lo más parecido es un **reel de prueba**, que solo ven quienes no te siguen (opción `--prueba`).

## Cómo llega el vídeo a Instagram

Con `INSTAGRAM_UPLOAD_MODE=auto` (el valor por defecto):

1. **Subida directa** (`upload_type=resumable`). El archivo se envía desde tu PC a Meta y nunca hay una URL pública. La documentación no deja claro si esto funciona con Instagram Login.
2. Si Meta rechaza la subida directa, se usa una **URL temporal con cloudflared**:
   - Tu PC sirve **solo ese .mp4**, en una ruta aleatoria y a través de un túnel `https://xxxx.trycloudflare.com`.
   - El túnel se cierra en cuanto Instagram termina de procesar el vídeo, normalmente en pocos minutos.
   - El vídeo no se guarda en ningún servidor de terceros.

### Instalar cloudflared (solo hace falta para el plan B)

Es gratis y no necesita cuenta. Elige una de estas opciones:

- En PowerShell: `winget install --id Cloudflare.cloudflared`. Después cierra y vuelve a abrir la terminal.
- O descarga `cloudflared-windows-amd64.exe` desde <https://github.com/cloudflare/cloudflared/releases>, renómbralo a `cloudflared.exe`, ponlo en esta carpeta y añade `CLOUDFLARED_PATH=C:\ruta\a\cloudflared.exe` al `.env`.

Opcional: si instalas **ffmpeg** (`winget install Gyan.FFmpeg`), el script también comprueba la duración, los fps, la resolución y los códecs antes de subir.

## 1. Instalar

```powershell
cd uploader
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Rellenar el `.env`

1. Abre `.env` con el Bloc de notas.
2. Pega tu identificador de acceso justo después de `INSTAGRAM_ACCESS_TOKEN=`, sin comillas ni espacios. Guarda el archivo.
   - Lo generas en el panel de Meta: **tu app → Casos de uso → Administrar mensajes y contenido en Instagram → Configuración de la API con inicio de sesión de Instagram → Genera identificadores de acceso**.
   - Dura **60 días**. Cuando caduque, genera otro y pégalo en el mismo sitio.
3. Saca el ID de tu cuenta. Este comando hace una llamada real, pero solo de lectura:
   ```powershell
   python uploader.py --cuenta
   ```
   - Si ya tienes `INSTAGRAM_ACCOUNT_ID` en el `.env`, solo comprueba que el identificador es válido con `GET /{INSTAGRAM_ACCOUNT_ID}?fields=username` y muestra tu username. Funciona tanto con `graph.instagram.com` como con `graph.facebook.com`.
   - Si no lo tienes y usas `graph.instagram.com`, muestra el número `user_id`: ponlo en `INSTAGRAM_ACCOUNT_ID=`.
   - Con `graph.facebook.com` (identificadores que empiezan por `EAA`) no se puede pedir `user_id` a la API: copia el ID de tu cuenta desde el panel de Meta.

> **Si `--cuenta` da un error de identificador no válido (código 190):**
> - Comprueba que el identificador está pegado entero y en una sola línea.
> - Si tu identificador es de tipo Facebook (los de Instagram Login suelen empezar por `IG`), añade `INSTAGRAM_API_HOST=graph.facebook.com` al `.env` y pon en `INSTAGRAM_ACCOUNT_ID` el ID de tu cuenta copiado del panel de Meta.

El resto de opciones está explicado en `.env.example`.

## 3. Usar la cola

```powershell
python cola.py --listar          # pendientes, carpetas con problemas y ya subidos
python cola.py --dry-run         # qué publicaría (texto final, tamaño...) sin conectar
python cola.py                   # publica el siguiente vídeo pendiente
python cola.py --cantidad 3      # publica hasta 3
python cola.py --prueba          # publica como reel de prueba
python cola.py --carpeta D:\otra # otra carpeta de vídeos
python uploader.py --limite      # publicaciones usadas en las últimas 24 h
python cola.py --tanda 6         # tanda: 6 Reels seguidos (sección 4)
python cola.py --renovar         # cómo renovar el identificador de acceso
```

**Formato de cada subcarpeta:** un `.mp4` y un `.txt` con el mismo nombre.

- La línea 1 del `.txt` es el título.
- La línea 2 son los hashtags.
- El texto del Reel será `título #tag1 #tag2 ...`. Si te pasas de 30 hashtags o de 2200 caracteres, se quitan hashtags del final y el script avisa.

**Qué pasa con las carpetas:**

- La carpeta se mueve a `..\subidos` **solo** si Instagram confirma la publicación.
- Si algo falla, la carpeta se queda donde estaba y la cola se detiene.
- Nunca se borra ningún archivo.
- **No se añade música:** el Reel lleva el audio original del vídeo.

## 4. Subir en tandas

```powershell
python cola.py --curiosidades --tanda 6 --dry-run   # ensayo: qué subiría, sin conectar ni mover nada
python cola.py --curiosidades --tanda 6             # sube 6 seguidos de la cola de curiosidades
python cola.py --curiosidades --tanda 6 --espera 8  # con 8 minutos entre uno y otro
python cola.py --curiosidades --listar              # pendientes y ya subidos de esa cola
python cola.py --curiosidades --archivar-subidos --dry-run   # qué carpetas de salida archivaría
python cola.py --curiosidades --archivar-subidos             # las mueve a salida\_subidos (pide [s/n])
python cola.py --tanda 5                            # tanda de la cola por defecto
```

- **`--curiosidades`** usa la cola `cola-curiosidades\videos\`, donde copia los vídeos el comando `python main.py --lote N` de `generator`. Los publicados van a `cola-curiosidades\subidos\`. Sin `--curiosidades`, se usa la cola de siempre (`INSTAGRAM_COLA_VIDEOS`).
- **Antes de subir:**
  - muestra la lista de la tanda, con el título, los hashtags y la comprobación de cada vídeo;
  - pide tu confirmación (`s`);
  - comprueba la cuenta y cuántas publicaciones te quedan hoy. Si quedan menos que la tanda, sube solo las que caben.
- **Entre un Reel y el siguiente** espera 5 minutos, con una cuenta atrás (`--espera` o `INSTAGRAM_ESPERA_TANDA_MINUTOS`), y vuelve a comprobar el límite diario.
- **Si un vídeo falla, la tanda se para ahí:**
  - te dice cuál ha fallado y por qué;
  - su carpeta y las siguientes se quedan en la cola sin tocar;
  - solo pasan a `subidos` los que se publicaron bien.
- **Si se acaba el límite de publicaciones de Instagram** o hay un error de límite de la API, la tanda se para y lo dice. Vuelve a lanzarla unas horas después: seguirá por el vídeo que no se subió.
- Con `--prueba` la tanda sube reels de prueba; sin `--prueba`, Reels normales.
- `Ctrl+C` para la tanda. Lo publicado ya está en `subidos` y lo demás sigue en la cola.

## 5. Cuando caduca el identificador (60 días)

- **Para que te avise antes:** pon en el `.env` la fecha del día en que pegaste el identificador, por ejemplo `INSTAGRAM_TOKEN_FECHA=2026-11-13`. No es secreta. Cada tanda te dirá cuántos días le quedan y te avisará cuando falten 10 o menos.
- **Si caduca en plena subida** (error 190), el programa para sin mover nada y te muestra los pasos exactos para renovarlo. Puedes verlos en cualquier momento con:

```powershell
python cola.py --renovar
```

**Resumen, si tu identificador empieza por `EAA` (`INSTAGRAM_API_HOST=graph.facebook.com`):**

1. Abre el [Explorador de la API Graph](https://developers.facebook.com/tools/explorer/) y elige tu app.
2. En «Usuario o página», elige «Identificador de acceso de usuario».
3. Comprueba los permisos: `instagram_basic`, `instagram_content_publish`, `pages_show_list` y `pages_read_engagement`.
4. Pulsa **Generate Access Token** y acepta la ventana de Facebook.
5. Pulsa la «i» que hay junto al identificador → **Abrir en la herramienta de identificador de acceso** → **Ampliar identificador de acceso**. Así dura 60 días en vez de 1–2 horas.
6. Pega el identificador nuevo en `INSTAGRAM_ACCESS_TOKEN=` del `.env` y actualiza `INSTAGRAM_TOKEN_FECHA`.
7. Compruébalo con `python uploader.py --cuenta`. Es solo de lectura.

**Si es del tipo Instagram Login** (`graph.instagram.com`): ve a **tu app → Casos de uso → Administrar mensajes y contenido en Instagram → Configuración de la API con inicio de sesión de Instagram → Genera identificadores de acceso** y pulsa «Generar identificador» junto a tu cuenta.

## Seguridad

- El identificador de acceso solo está en `.env`, que está en `.gitignore`.
- Se envía en cabeceras HTTP, nunca en la URL.
- Cualquier mensaje de error que lo contenga se muestra como `[oculto]`.
