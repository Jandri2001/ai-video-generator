# Curiosidades del motor — generador de vídeos

Genera vídeos verticales (1080x1920, de 45 a 60 s, en español) de curiosidades del mundo del motor:

- empiezan con un gancho tipo «¿Sabías que...?»;
- tienen voz en off de IA pausada, ilustraciones editoriales generadas por IA (tipo revista de motor) con zoom suave y cifras grandes en pantalla;
- llevan subtítulos que resaltan la palabra que se está diciendo;
- terminan con un cierre invitando a seguir la cuenta.

No llevan música: la pones tú desde la app.

| Parte | Servicio | Coste aprox. por vídeo |
|---|---|---|
| Guion con fuentes | Claude Haiku 5.5 + búsqueda web (Anthropic) | ~0,05 € |
| Voz con tiempos por palabra | Azure Speech, voz neuronal `es-ES-AlvaroNeural` | 0 € (plan gratuito: 500.000 caracteres al mes) |
| Ilustraciones | FLUX.1 schnell en fal.ai | ~0,03 € (unas 10 imágenes) |
| **Total** | | **~0,08 €** (tope configurable: `MAX_COSTE_VIDEO=0.30`) |

## Estructura

| Archivo | Para qué sirve |
|---|---|
| `main.py` | Menú principal: `--tema`, `--sorprendeme`, `--ideas`, `--lote`, `--reanudar-lote`, `--solo-guion`, `--guion`, `--dry-run`, `--salida` |
| `lote.py` | Lotes: propone N temas, los apruebas, genera y revisa los guiones, produce los vídeos y los copia a la cola de `uploader` |
| `guion.py` | Busca la información, escribe el guion por escenas con gancho, cifras y fuentes, y comprueba esas fuentes |
| `voz.py` | Voz de Azure con el momento exacto de cada palabra y de cada cambio de escena |
| `estilos.py` | **Único sitio donde se define el estilo de las ilustraciones**: `editorial` (por defecto), `contornos` y `cartoon`, con sus paletas y las reglas comunes |
| `imagenes.py` | Ilustraciones con estilo, paleta y semilla iguales en todo el vídeo, sin texto, logos, matrículas legibles ni personas reconocibles |
| `montaje.py` | ffmpeg: zoom suave, fundidos, subtítulos palabra a palabra y cifras en grande |
| `config.py` / `utils.py` | Configuración del `.env`, precios, tope de gasto y mensajes |

Cada vídeo sale en su propia carpeta dentro de `salida\`, por ejemplo `salida\2026-11-13-por-que-los-coches-tienen-fusibles\`, con:

- `<nombre>.mp4`: el vídeo.
- `<nombre>.txt`: el título en la línea 1 y los hashtags en la línea 2. Es el mismo formato que lee la cola de `uploader`.
- `fuentes.txt`: cada cifra con su fuente, y cada afirmación con fecha (norma, regla, récord...) con la cita de su fuente.
- `trabajo\`: guion, voz, imágenes, subtítulos y costes, por si quieres repetir algún paso.

## 1. Instalar

Necesitas Python 3.10 o superior y ffmpeg. Si no tienes ffmpeg: `winget install Gyan.FFmpeg`.

```powershell
cd generator
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Crear las cuentas y pegar las claves en `.env`

Abre `.env` con el Bloc de notas y pega cada clave justo después del `=`, sin comillas ni espacios. Las claves solo van en ese archivo, que está en `.gitignore`. El programa nunca las muestra: si aparecieran en un mensaje de error, saldrían como `[oculto]`.

### Anthropic (guion) → `ANTHROPIC_API_KEY`

1. Entra en <https://console.anthropic.com> y crea la cuenta.
2. En **Settings → Billing**, añade saldo prepago. El mínimo son 5 $, que dan para unos 90 guiones. Si quieres, desactiva la recarga automática.
3. En **Settings → API keys → Create key**, copia la clave (empieza por `sk-ant-`). Solo se muestra una vez.
4. Si el guion da un error de permiso con la búsqueda web, actívala en la configuración de tu organización en la consola de Anthropic.

### Azure Speech (voz) → `AZURE_SPEECH_KEY` y `AZURE_SPEECH_REGION`

1. Entra en <https://portal.azure.com> y crea la cuenta. Pide tarjeta para verificar, pero el plan F0 es gratis.
2. Busca **"Voz" / "Speech services"** → **Crear**:
   - **Grupo de recursos:** uno nuevo, por ejemplo `curiosidades`.
   - **Región:** `West Europe`.
   - **Plan de tarifa:** **Free F0**.
3. Abre el recurso → **Claves y punto de conexión**. Copia **CLAVE 1** en `AZURE_SPEECH_KEY` y la región en `AZURE_SPEECH_REGION`, por ejemplo `westeurope`.

### fal.ai (ilustraciones) → `FAL_KEY`

1. Entra en <https://fal.ai> e inicia sesión (por ejemplo con GitHub).
2. En **Billing** (<https://fal.ai/dashboard/billing>), añade saldo. Con 5 $ hay para unas 1600 imágenes, unos 160 vídeos.
3. En **Keys** (<https://fal.ai/dashboard/keys>) → **Add key**, copia la clave completa.

## 3. Usar

```powershell
python main.py --dry-run                         # prueba SIN gastar: costes y vídeo de prueba local
python main.py --tema "por qué los coches tienen fusibles" --solo-guion
python main.py --guion "salida\2026-11-13-por-que-los-coches-tienen-fusibles"   # producir ese guion
python main.py --tema "el récord de velocidad en tierra"   # todo seguido
python main.py --sorprendeme                     # 5 curiosidades con fuente y eliges una
python main.py --ideas                           # 20 ideas con fuente y eliges cuáles (p. ej. 2,5,11)
python main.py --tema "..." --salida D:\videos
python main.py --lote 15                         # lote de 15 vídeos (sección 4)
```

**Antes de cada gasto el programa se detiene y pregunta:**

1. Muestra el coste estimado del guion o de las propuestas y espera tu «s».
2. Muestra el **guion completo**, con cada cifra, su fuente y una marca:
   - ✔ si la fuente es una página que Claude consultó de verdad en la búsqueda;
   - ✖ NO VERIFICADA si no lo es.
   Espera a que lo des por bueno. Si no lo das por bueno, el guion queda guardado: puedes editar `trabajo\guion.json` a mano y seguir después con `--guion`.
3. Muestra el coste estimado de la voz y las ilustraciones y espera tu «s».
4. Si la voz sale de 40–60 s, avisa y pregunta antes de generar las imágenes.

El programa se para si un paso fuera a superar `MAX_COSTE_VIDEO`, que es en euros. Los precios que usa para estimar están en `.env.example`: actualízalos si cambian las tarifas.

## 4. Lotes: varios vídeos de una vez

```powershell
python main.py --lote 2 --dry-run      # ensayo SIN gastar (temas de ejemplo, vídeos locales)
python main.py --lote 2                # lote real pequeño: pruébalo así antes de uno grande
python main.py --lote 15               # lote grande
python main.py --lote 15 --solo-guion  # solo los guiones (para revisarlos con calma)
python main.py --reanudar-lote "salida\lotes\lote-2026-11-13-1830.json"   # seguir uno a medias
python main.py --lote 5 --semilla-tema "récords de velocidad"   # lote sobre un asunto concreto
```

**Aprendizajes:** la propuesta de temas lee `aprendizajes.md` (lo editas tú, con tres secciones: temas que han funcionado, temas que no y ganchos que han funcionado) y se lo pasa a Claude como contexto. Claude da algo más de peso a lo parecido a lo que funcionó y evita lo que no, sin perder variedad. Son hipótesis: no cambian ninguna regla ni comprobación.

**Qué hace `--lote 15`, paso a paso:**

1. **Propuestas.** Muestra lo que cuesta buscar los temas (unos céntimos) y espera tu «s». Claude propone 15 temas más 3 de reserva. Cada tema trae su gancho (9 palabras o menos), su dato principal y su fuente. Hay temas de historia, mecánica, física, seguridad, récords, mitos y trucos, de marcas y épocas distintas.
2. **Descarte automático.** Se quitan solos los temas que:
   - tienen una fuente que Claude no consultó de verdad, o que es una red social, un foro o un blog;
   - tienen un gancho de más de 9 palabras o que no es una pregunta;
   - repiten un tema que ya existe en `salida\`, en `salida\_subidos\`, en un lote en curso o en la cola o `subidos` de Instagram.

   Si un tema solo **se parece** a otro ya hecho, no se quita: se marca con ⚠ y decides tú.
3. **Tú editas la lista.** Hasta que escribas `ok` no se gasta nada más:
   - `q 2,5`: quita los temas 2 y 5.
   - `c 3 el origen del cinturón de seguridad`: cambia el tema 3 por uno tuyo.
   - `a la historia del airbag`: añade un tema tuyo.
   - `r 1`: pasa la reserva R1 a la lista.
   - `m`: pide más propuestas (te dice antes lo que cuestan).
   - `x`: sale sin gastar nada más.
4. **Coste del lote.** Muestra el coste total estimado y espera tu «s». Un vídeo cuesta unos 0,08 €, así que 15 vídeos son unos 1,20 €.
5. **Guiones.** Se genera un guion con fuentes para cada tema.
6. **Revisión.** Ves cada guion completo, con sus cifras y fuentes, y respondes `s` (producir), `n` (descartar) o `p` (dejarlo para después y editarlo a mano). El programa avisa con ⚠ de lo que puede inducir a error:
   - datos de hace más de 5 años cuando la narración no dice el año;
   - estadísticas sin año;
   - fuentes poco fiables o sin verificar;
   - hashtags quitados;
   - las advertencias que el propio guionista apunta (datos de un solo país, cifras discutidas, simplificaciones...).
7. **Producción.** Para cada guion aprobado se generan la voz, las ilustraciones y el montaje, sin más preguntas. La carpeta de cada vídeo se copia a `uploader\cola-curiosidades\videos\<nombre>\` con el `.mp4`, el `.txt` (título y hashtags) y `fuentes.txt`.

**Topes:**

- `MAX_COSTE_VIDEO`: tope por vídeo, 0,30 € por defecto.
- `MAX_COSTE_LOTE`: tope del lote entero, propuestas incluidas; 3 € por defecto.

Si un paso fuera a pasarse de cualquiera de los dos, el programa se para antes de gastar.

**Si algo se para** (un error, un tope, Ctrl+C...), el estado queda guardado en `salida\lotes\lote-<fecha>.json`. `--reanudar-lote` sigue por donde iba: no repite ni vuelve a pagar los guiones ya hechos, y reutiliza las ilustraciones ya generadas.

**Si la respuesta de Claude se corta** («max_tokens»): cada respuesta puede tener hasta `GUION_MAX_TOKENS=32000` tokens (antes 16000), contando el razonamiento interno del modelo. Si aun así se corta, el programa reintenta **una sola vez** de forma automática:

- con `GUION_MAX_TOKENS_REINTENTO=64000` tokens;
- con como mucho `BUSQUEDAS_REINTENTO=3` búsquedas;
- pidiendo a Claude que razone de forma breve.

El intento cortado también se cobra, y se suma al gasto del vídeo y del lote. Si el reintento también se corta, da error y el lote sigue con el siguiente tema. Solo se paga lo que Claude genera de verdad, no el límite: un guion normal cuesta lo mismo que antes.

**El ensayo (`--dry-run`) no copia nada a la cola de Instagram,** para que no se suba por error un vídeo de prueba. Sus vídeos quedan en `salida\_prueba-lote\`.

### Hashtags

Cada vídeo lleva entre 5 y 8 hashtags en español:

- siempre `#coches #curiosidades #motor`;
- 2 a 5 específicos del tema que propone Claude.

El programa quita los repetidos, los de moda que no describen el vídeo (`#fyp`, `#viral`, `#parati`...) y los de marcas que no salen en el vídeo.

## 5. Estilo de las ilustraciones

El estilo se define en un único sitio: `estilos.py`. Se elige en el `.env`:

| `ESTILO_IMAGENES=` | Cómo queda |
|---|---|
| `editorial` (por defecto) | Ilustración editorial seria, tipo revista de motor o documental. Los coches tienen un diseño realista pero genérico. Hay más detalle en el fondo y profundidad, y luz de cine: lateral, atardeceres, reflejos y contraluces. |
| `contornos` | Novela gráfica: contornos gruesos de tinta, sombreado en 2 o 3 tonos y paleta limitada |
| `cartoon` | El estilo anterior: cartoon plano vectorial, más infantil |
| un texto propio en inglés | Se usa tal cual como estilo |

En todos los estilos:

- **Una paleta por vídeo.** Se elige con la semilla del vídeo y se repite en todas sus imágenes, para que el vídeo sea coherente.
- **Composición vertical 9:16.** El sujeto va en el centro y quedan zonas tranquilas arriba (cifras) y abajo (subtítulos).
- **Cero texto en las imágenes.** A cada prompt se le añade siempre: carrocería lisa de un solo color y «no text, no letters, no signs, no banners, no billboards, no readable or pseudo-text anywhere, no numbers on cars, no stickers, no writing on any surface», además de sin logos, sin emblemas y sin matrículas legibles. De las descripciones se quitan los elementos que suelen traer letras: carteles, pancartas, pórticos con rótulo, marcadores, dorsales... A Claude se le pide que no los incluya.
  - FLUX schnell **no admite prompt negativo**: su API en fal.ai no tiene ese campo. Por eso todo va dentro del prompt.
  - El codificador de texto de FLUX schnell suele quedarse con unos 256 tokens (≈190 palabras) e ignora el resto. Por eso el prompt es compacto y lleva este orden: escena → época → reglas → estilo → paleta → composición. El ensayo (`--dry-run`) avisa si el prompt de alguna imagen pasa de 190 palabras.
- **Personas:** solo como siluetas oscuras o de espaldas, nunca con la cara visible. Los coches, sin caras ni ojos.
- **Época coherente.** Cada escena puede llevar en el guion un campo `"epoca"`: «1923», «década de 1990», «1923 y 1971» o «actual». Si no lo lleva, se usan los años que dice su narración. El prompt incluye ese año y cómo eran los coches de esa década. Por ejemplo, para 1923: deportivos abiertos de los años 20 con ruedas de radios y guardabarros sueltos, nunca deportivos de los 60. Las tablas están en `EPOCAS`, en `estilos.py`. Claude rellena `epoca` al escribir el guion.
- **Limpieza de las descripciones.** Se quitan de las descripciones de escena las palabras que contradicen el estilo, como «cartoon», «cute» o «smiling». Así los guiones antiguos también se dibujan en estilo editorial.

Para ver el prompt exacto que se enviaría a FLUX, sin gastar nada:

```powershell
python main.py --dry-run --solo-guion
python main.py --dry-run --solo-guion --guion "salida\<carpeta del vídeo>"
```

**Regenerar solo las imágenes de un vídeo.** Mueve sus `img_*.jpg` fuera de `trabajo` (por ejemplo a `trabajontiguo2`) y ejecuta `python main.py --guion "salida\<carpeta>"`. Las imágenes que falten se generan de nuevo (unos 0,03 €). La voz se reutiliza, sin coste, si `voz.wav` y `palabras.json` corresponden al mismo texto, voz, velocidad y pausas. Si cambia algo de eso, se genera de nuevo.

Para añadir un estilo nuevo, copia uno de `ESTILOS` en `estilos.py`, cámbiale el nombre y ponlo en `ESTILO_IMAGENES`.

**Calidad y coste.** Se sigue usando FLUX schnell en fal.ai con 4 pasos (lo máximo que recomienda el modelo) a 720x1280. fal.ai cobra por megapíxel redondeado hacia arriba, así que el coste no cambia: unos 0,03 € por vídeo en imágenes. Generar a 1080x1920 (2,1 MP, que se cobra como 3 MP) triplicaría ese coste: unos 0,06 € más por vídeo. No está activado.

## 6. Voz y duración

- **Velocidad:** `AZURE_VELOCIDAD=-3%`, un 10 % más lenta que el `+8%` anterior. Con `-5%` sería un 12 % más lenta, pero el vídeo dura unos 1,5 s más.
- **Pausas:** 550 ms después del gancho (`PAUSA_GANCHO_MS`) y 320 ms entre escenas (`PAUSA_ESCENAS_MS`).
- **Cambio de imagen:** el fundido ocurre dentro de la pausa. La imagen nueva ya está entera cuando empieza su frase.
- **Sincronización:** los subtítulos y las cifras se colocan con los tiempos reales de cada palabra que da Azure, así que se adaptan solos a la velocidad.
- **Longitud del guion:**
  - cada escena, como mucho 16 palabras;
  - el guion completo, entre 120 y 135 palabras;
  - el vídeo, entre 45 y 60 s.

  Antes de generar la voz, el programa estima la duración (`CARACTERES_POR_SEGUNDO`, medido con un vídeo real). Si algo no cumple, avisa y pregunta antes de gastar. Puedes acortar `trabajo\guion.json` y seguir con `--guion`. En un lote, el aviso sale en la revisión de cada guion.
- **Ojo:** a esta velocidad, unas 125 palabras ya son unos 58–60 s. Por eso a Claude se le piden 120–125 palabras. Un guion de 135 palabras con palabras largas puede pasar de 60 s, y el programa lo avisará.
- **Voz femenina:** `AZURE_VOZ=es-ES-ElviraNeural`.

## 7. Cifras en pantalla

La cifra se busca en la transcripción de Azure comparando solo letras y dígitos. Se quitan los espacios, los puntos y las comas de miles: «2.209 km» → `2209km`. Así se encuentra aunque Azure junte o separe las palabras de otra forma («2.209 km», «1923 a 5.335 km»...).

Si dos cifras van seguidas, la primera desaparece cuando aparece la segunda.

## 7b. Montaje: ritmo, transiciones y gancho

El montaje no gasta nada: usa la voz y las ilustraciones que ya hay.

El montaje es tranquilo: planos largos y cámara lenta.

- **Plano nuevo cada 3,5-4,5 s** (`PLANO_MIN=3.5` y `PLANO_MAX=4.5`, se pueden cambiar en el `.env`). Si una escena dura más, su ilustración se reutiliza en otro plano:
  - con otro encuadre: plano general, plano medio o detalle a la izquierda o a la derecha;
  - con otro movimiento: acercar, alejar, desplazar o subir.

  Los cortes caen en los huecos entre palabras. Una escena que dura poco más de 4,5 s no se parte, para no dejar planos cortos. Con 11 escenas salen unos 17 planos.
- **Cámara:** zoom y paneo lentos y continuos, con la mitad de intensidad que antes (`ZOOM=0.035` y `PANEO=0.42` en `config.py`). No hay empujones al entrar en cada escena.
- **Primer segundo:**
  - un destello muy tenue;
  - un golpe de zoom suave que sube y se asienta en 0,9 s;
  - el gancho en grande arriba, con «¿SABÍAS QUE» en amarillo. Entra con un rebote sutil (130 % → 96 → 102 → 100) y se queda mientras se dice.
- **Cambio de escena** (en la pausa de la voz): corte limpio. Solo 1 de cada 3 cambios lleva un destello blanco muy suave (22 % de opacidad) y corto (0,14 s). Se ajusta con `DESTELLO_CADA` en el `.env`: 0 = sin destellos en los cambios de escena.
- **Cifras grandes:** entran con un rebote sutil (140 % → 95 → 102 → 100, sin giro). A la vez, la imagen de fondo hace un pequeño golpe de zoom del 3 % que sube y baja en 0,6 s.
- **Sin cambios:** los subtítulos, la voz y los datos.

Ten en cuenta que los detalles son recortes de una imagen de 720x1280, así que se ven algo menos nítidos que el plano general.

## 8. Revisión de datos: normas, reglas y récords con fecha

Antes de producir cada vídeo, sigues viendo el guion con sus cifras y fuentes, y el programa espera tu confirmación.

Hay además un aviso en rojo, **«REVISA: NORMAS, REGLAS O RÉCORDS SIN RESPALDO PARA ESA FECHA»**. Sale cuando una frase dice que algo era norma, regla, ley, obligación, límite o récord en un año o una década concretos y no tiene respaldo. Cuenta como respaldo, en la misma escena:

- una afirmación con la **cita literal** de una fuente consultada que menciona ese año. Claude tiene que darla en la lista `afirmaciones` del guion;
- o una cifra con fuente consultada cuyo `periodo` es ese año.

Ejemplo real: en el guion de Le Mans, la frase «En los años noventa se añadieron límites» da aviso, porque ninguna fuente comprobada lo respalda para esa década. Que no tenga respaldo no significa que sea falso: compruébalo en la fuente antes de publicar.

## 9. Fotos reales de Wikimedia Commons (`--fotos`)

Con `--fotos` (`python main.py --tema "..." --fotos` o `python main.py --lote 5 --fotos`), el guionista puede proponer una búsqueda (`foto_busqueda`) en 2 o 3 escenas como mucho, nunca en el gancho y nunca de personas. Es gratis. Sin el flag, todo funciona como siempre.

- **Licencias:** solo CC0, dominio público o CC BY, leídas de los metadatos de la API. Se rechazan CC BY-SA, NC, ND, las dudosas, las que tienen restricciones (p. ej. derechos de imagen de personas) y las fotos sin autor.
- **Si no hay foto válida**, esa escena va con ilustración de IA y el vídeo sigue.
- **Encuadre:** 1080x1920 sin deformar, con la propia foto desenfocada de fondo; lleva el mismo movimiento que las ilustraciones.
- **Créditos:** una línea `Foto: autor / licencia / Wikimedia Commons` por foto en el `.txt` (desde la línea 3) y el detalle en `fuentes.txt`. Los datos se guardan en `trabajo\fotos.json`, así que re-montar con `--guion` vuelve a poner los créditos.
- **Opcional:** `WIKIMEDIA_CONTACTO` en el `.env` añade un contacto al User-Agent, como recomienda Wikimedia.

## Reglas de contenido que aplica el programa

- **Ilustraciones generadas** (salvo las fotos reales con licencia libre de `--fotos`). A cada imagen se le añade siempre: sin texto, sin logotipos, sin matrículas legibles, sin caras en los coches y personas solo como siluetas lejanas. Los coches se describen de forma genérica, sin nombres de marca.
- **Datos:** a Claude se le exige usar solo fuentes fiables, descartar lo que no se pueda verificar y no inventar cifras. El programa comprueba que cada fuente se consultó realmente, pero **revisa tú el guion antes de confirmar**: la IA puede equivocarse.
- **Originalidad:** se copia solo el formato, nunca textos ni ideas concretas de otras cuentas.
