import base64
import json
#import urllib.error
#import urllib.request
import time
import pymupdf
import re

from app.extractors.providers.provider_factory import crear_proveedor

# ============================================================
# CONFIGURACIÓN
# ============================================================

#DEFAULT_MODEL = "qwen2.5vl:3b"
#DEFAULT_OLLAMA_URL = "http://localhost:11434/api/chat"
RENDER_SCALE = 1.5
OVERLAP_RATIO = 0.20
#REQUEST_TIMEOUT = 600


# ============================================================
# PROMPT DE EXTRACCIÓN
# ============================================================

PROMPT_CATALOGO = """
Eres un sistema especializado en analizar visualmente páginas de
catálogos comerciales y extraer información estructurada de productos.

Debes analizar la página completa como una imagen, prestando atención
a la distribución espacial de los elementos.

Tu objetivo es identificar cada producto y relacionar correctamente
su código, marca, descripción, variedad, precio, presentación y embalaje.

REGLAS GENERALES:

1. Analiza toda la página antes de comenzar a extraer los productos.
2. Identifica primero cuántos productos aparecen.
3. Determina visualmente qué elementos pertenecen a cada producto.
4. Utiliza la proximidad, alineación, columnas, recuadros y posición
   de los elementos para relacionar los datos.
5. No asumas que los datos de un producto siempre están alineados
   horizontalmente.
6. No inventes información ni completes datos utilizando productos
   cercanos.
7. Si un dato no aparece o no puede leerse con suficiente seguridad,
   devuelve null.
8. Devuelve todos los productos identificables, incluso cuando
   solamente tengan código, precio o embalaje.

CODIGOS:

1. Copia el código completo tal como aparece impreso.
2. Presta especial atención a los últimos dígitos.
3. No elimines ceros ni dígitos finales.
4. No agregues dígitos que no puedas distinguir.
5. Diferencia el código del producto de otros números presentes
   en la página, como precios, cantidades o medidas.
6. Si aparece el prefijo COD., puedes conservarlo en codigo.
7. Si no puedes determinar todos los dígitos con seguridad, devuelve
   null en lugar de inventar un código.

MARCAS:

1. Identifica la marca comercial del producto cuando aparezca
   visualmente en la página.
2. Copia el nombre de la marca respetando su escritura.
3. No confundas la marca con el nombre del producto.
4. No deduzcas la marca a partir de conocimientos externos.
5. Si no puedes identificarla con seguridad, devuelve null.

DESCRIPCIONES:

1. Extrae el nombre o descripción real del producto.
2. Conserva las características relevantes que aparezcan impresas.
3. Incluye características como tipo de producto, función,
   fragancia, sabor, modelo u otras especificaciones cuando
   estén claramente asociadas al producto.
4. No confundas marcas, nombres de líneas o textos publicitarios
   con la descripción del producto.
5. No repitas en descripcion la marca, variedad o presentación
   cuando ya estén identificadas en sus campos correspondientes.
6. No utilices la descripción de otro producto para completar
   una descripción que no aparece.
7. Si un producto no tiene descripción visible, devuelve null.

VARIEDADES:

1. Identifica la variedad, fragancia, sabor, modelo o variante
   específica del producto cuando aparezca indicada.
2. Ejemplos:
   - Fragancia Original
   - Aloe Vera
   - Frutilla
   - Extra Suave
   - Color Negro
3. Relaciona cada variedad exclusivamente con el producto
   al que corresponde visualmente.
4. No confundas la variedad con la marca o presentación.
5. No inventes variedades a partir de información externa.
6. Si no aparece una variedad identificable, devuelve null.

PRECIOS:

1. Identifica los precios y relaciónalos con los productos utilizando
   su ubicación visual.
2. Conserva el texto del precio en precio_texto.
3. Devuelve también su valor numérico en precio.
4. Interpreta correctamente el formato argentino:
   por ejemplo, "$ 26.959,10" equivale a 26959.10.
5. Si un precio aparece ubicado entre dos productos o en una posición
   que indica claramente que corresponde a ambos, asígnalo a los dos.
6. Cuando un precio sea compartido, ambos productos deben tener
   el mismo precio_texto y el mismo precio numérico.
7. En ese caso, establece precio_compartido en true para ambos.
8. Si cada producto tiene su propio precio, establece
   precio_compartido en false.
9. No marques un precio como compartido solamente porque dos
   productos tengan el mismo importe.
10. Si no puedes determinar con seguridad a qué producto pertenece
    un precio, devuelve null para ese producto y no inventes
    una asociación.

PRESENTACIÓN:

La presentación representa el contenido, tamaño o cantidad
del producto individual.

Ejemplos:
- 40 ml
- 50 ml
- 200 ml
- 250 g
- 1 kg
- 25 piezas

Reglas:
1. Extrae únicamente la presentación que corresponda al producto.
2. No utilices el nombre o la categoría del producto como presentación.
3. No confundas la presentación individual con el embalaje.
4. Si no aparece una medida o cantidad identificable, devuelve null.

EMBALAJE:

El embalaje representa cómo se comercializa o agrupa el producto.

Ejemplos:
- CAJA X 12
- CAJA X 60
- PACK X 6
- SET X 3

Reglas:
1. Extrae el embalaje cuando aparezca expresamente indicado.
2. No confundas CAJA X 12 con una presentación de 12 ml o 12 g.
3. No copies la descripción del producto en este campo.
4. Si no aparece un embalaje identificable, devuelve null.

CONTROL FINAL:

Antes de devolver el resultado:

1. Comprueba que cada código esté asociado al producto correcto.
2. Revisa especialmente los últimos dígitos de cada código.
3. Comprueba que ningún producto haya heredado la descripción
   de otro producto.
4. Verifica que las marcas y variedades correspondan a cada producto.
5. Verifica que los precios compartidos estén asignados a ambos
   productos cuando corresponda.
6. Comprueba que presentación y embalaje sean campos diferentes.
7. No agregues productos duplicados.
8. No elimines productos porque tengan campos vacíos.
9. Utiliza null real de JSON para los datos desconocidos,
   nunca la cadena de texto "null".

FORMATO DE RESPUESTA:

Devuelve exclusivamente un JSON válido, sin explicaciones,
comentarios ni texto adicional.

Utiliza exactamente esta estructura:

{
    "productos": [
        {
            "codigo": null,
            "marca": null,
            "descripcion": null,
            "variedad": null,
            "precio_texto": null,
            "precio": null,
            "precio_compartido": false,
            "presentacion": null,
            "embalaje": null
        }
    ]
}
"""



# ============================================================
# PROVEEDOR DE IA (IMPLEMENTACIÓN ANTERIOR - OLLAMA)
# ============================================================

# class OllamaProvider:
#     """
#     Gestiona la comunicación con Ollama.
#
#     El extractor no depende directamente de Ollama:
#     en el futuro podremos reemplazar este proveedor
#     por otro sin modificar el procesamiento del PDF.
#     """
#
#     def __init__(
#         self,
#         model=DEFAULT_MODEL,
#         url=DEFAULT_OLLAMA_URL,
#         timeout=REQUEST_TIMEOUT
#     ):
#         self.model = model
#         self.url = url
#         self.timeout = timeout
#
#     def consultar(self, imagen_base64, instrucciones):
#         """
#         Envía una imagen y las instrucciones al modelo.
#
#         Muestra mensajes periódicos mientras Ollama procesa
#         la solicitud, sin interrumpir la consulta.
#         """
#
#         import threading
#
#         payload = {
#             "model": self.model,
#             "keep_alive": "30m",
#             "stream": False,
#             "format": "json",
#             "messages": [
#                 {
#                     "role": "user",
#                     "content": instrucciones,
#                     "images": [imagen_base64]
#                 }
#             ],
#             "options": {
#                 "temperature": 0
#             }
#         }
#
#         datos = json.dumps(payload).encode("utf-8")
#
#         solicitud = urllib.request.Request(
#             self.url,
#             data=datos,
#             headers={
#                 "Content-Type": "application/json"
#             },
#             method="POST"
#         )
#
#         inicio = time.perf_counter()
#         detener_progreso = threading.Event()
#
#         def informar_progreso():
#
#             while not detener_progreso.wait(60):
#
#                 transcurrido = time.perf_counter() - inicio
#
#                 minutos = int(transcurrido // 60)
#                 segundos = int(transcurrido % 60)
#
#                 print(
#                     f"\n  [OLLAMA] IA trabajando... "
#                     f"Tiempo transcurrido: "
#                     f"{minutos} min {segundos} seg.",
#                     flush=True
#                 )
#
#         hilo_progreso = threading.Thread(
#             target=informar_progreso,
#             daemon=True
#         )
#
#         hilo_progreso.start()
#
#         try:
#
#             try:
#                 with urllib.request.urlopen(
#                     solicitud,
#                     timeout=self.timeout
#                 ) as respuesta:
#
#                     resultado = json.loads(
#                         respuesta.read().decode("utf-8")
#                     )
#
#             except urllib.error.HTTPError as error:
#
#                 detalle = error.read().decode(
#                     "utf-8",
#                     errors="replace"
#                 )
#
#                 raise RuntimeError(
#                     f"Error HTTP de Ollama ({error.code}): {detalle}"
#                 ) from error
#
#             except urllib.error.URLError as error:
#
#                 raise RuntimeError(
#                     f"No se pudo conectar con Ollama: {error.reason}"
#                 ) from error
#
#             except json.JSONDecodeError as error:
#
#                 raise RuntimeError(
#                     "Ollama devolvió una respuesta que no es JSON válido."
#                 ) from error
#
#         finally:
#             detener_progreso.set()
#             hilo_progreso.join()
#
#         tiempo_total = time.perf_counter() - inicio
#
#         print(
#             f"\n  [OLLAMA] Respuesta recibida. "
#             f"Tiempo total: {tiempo_total / 60:.2f} minutos.",
#             flush=True
#         )
#
#         print("\n--- RENDIMIENTO OLLAMA ---", flush=True)
#
#         for campo in [
#             "total_duration",
#             "load_duration",
#             "prompt_eval_duration",
#             "eval_duration",
#             "prompt_eval_count",
#             "eval_count"
#         ]:
#
#             valor = resultado.get(campo)
#
#             if valor is not None:
#
#                 if campo.endswith("_duration"):
#
#                     valor = round(
#                         valor / 1_000_000_000,
#                         2
#                     )
#
#                     print(
#                         f"{campo}: {valor} segundos",
#                         flush=True
#                     )
#
#                 else:
#
#                     print(
#                         f"{campo}: {valor}",
#                         flush=True
#                     )
#
#         print("--------------------------\n", flush=True)
#
#         contenido = resultado.get(
#             "message", {}
#         ).get("content")
#
#         if not isinstance(contenido, str):
#
#             raise RuntimeError(
#                 "La respuesta de Ollama no contiene texto válido."
#             )
#
#         return contenido


# ============================================================
# ANÁLISIS DE UNA REGIÓN
# ============================================================

def analizar_region(imagen_base64, proveedor=None):
    """
    Analiza una región del catálogo mediante un proveedor de IA.

    Devuelve un diccionario con la lista de productos.
    """

    if proveedor is None:
        proveedor = crear_proveedor()

    respuesta = proveedor.consultar(
        imagen_base64,
        PROMPT_CATALOGO
    )

    try:
        resultado = json.loads(respuesta)

    except json.JSONDecodeError as error:
        raise ValueError(
            "La IA devolvió un JSON inválido."
        ) from error

    if not isinstance(resultado, dict):
        raise ValueError(
            "La respuesta de IA debe ser un objeto JSON."
        )

    productos = resultado.get("productos")

    if not isinstance(productos, list):
        raise ValueError(
            "La respuesta de IA no contiene una lista válida de productos."
        )

    for indice, producto in enumerate(productos):
        if not isinstance(producto, dict):
            raise ValueError(
                f"El producto en la posición {indice} "
                "no es un objeto JSON válido."
            )

    return resultado


# ============================================================
# RENDERIZADO DE REGIONES
# ============================================================

def extraer_regiones_pagina(
    pdf_path,
    numero_pagina,
    escala=RENDER_SCALE,
    solapamiento=OVERLAP_RATIO
):
    """
    Renderiza una página del PDF en dos regiones:

    - Región izquierda: desde el borde izquierdo hasta el 60%.
    - Región derecha: desde el 40% hasta el borde derecho.

    Ambas regiones comparten un solapamiento central del 20%.

    Devuelve dos imágenes PNG codificadas en Base64.
    """

    if escala <= 0:
        raise ValueError(
            "La escala de renderizado debe ser mayor que cero."
        )

    if not 0 <= solapamiento < 1:
        raise ValueError(
            "El solapamiento debe estar entre 0 y 1."
        )

    documento = pymupdf.open(pdf_path)

    try:
        if numero_pagina < 1 or numero_pagina > len(documento):
            raise ValueError(
                f"El PDF tiene {len(documento)} páginas. "
                f"La página solicitada es {numero_pagina}."
            )

        pagina = documento[numero_pagina - 1]
        rectangulo = pagina.rect

        ancho = rectangulo.width
        alto = rectangulo.height

        mitad_solapamiento = solapamiento / 2

        limite_izquierdo = ancho * (
            0.5 + mitad_solapamiento
        )

        limite_derecho = ancho * (
            0.5 - mitad_solapamiento
        )

        rect_izquierda = pymupdf.Rect(
            0,
            0,
            limite_izquierdo,
            alto
        )

        rect_derecha = pymupdf.Rect(
            limite_derecho,
            0,
            ancho,
            alto
        )

        matriz = pymupdf.Matrix(
            escala,
            escala
        )

        pixmap_izquierda = pagina.get_pixmap(
            matrix=matriz,
            colorspace=pymupdf.csRGB,
            alpha=False,
            clip=rect_izquierda
        )

        pixmap_derecha = pagina.get_pixmap(
            matrix=matriz,
            colorspace=pymupdf.csRGB,
            alpha=False,
            clip=rect_derecha
        )

        imagen_izquierda = base64.b64encode(
            pixmap_izquierda.tobytes("png")
        ).decode("utf-8")

        imagen_derecha = base64.b64encode(
            pixmap_derecha.tobytes("png")
        ).decode("utf-8")

        return imagen_izquierda, imagen_derecha

    finally:
        documento.close()





# ============================================================
# RENDERIZADO DE PÁGINA COMPLETA
# ============================================================

def extraer_imagen_pagina(
    pdf_path,
    numero_pagina,
    escala=RENDER_SCALE
):
    """
    Renderiza una página completa del PDF en PNG Base64.
    """

    if escala <= 0:
        raise ValueError(
            "La escala de renderizado debe ser mayor que cero."
        )

    documento = pymupdf.open(pdf_path)

    try:
        if (
            not isinstance(numero_pagina, int)
            or isinstance(numero_pagina, bool)
            or numero_pagina < 1
            or numero_pagina > len(documento)
        ):
            raise ValueError(
                f"El PDF tiene {len(documento)} páginas. "
                f"La página solicitada es {numero_pagina}."
            )

        pagina = documento[numero_pagina - 1]

        pixmap = pagina.get_pixmap(
            matrix=pymupdf.Matrix(escala, escala),
            colorspace=pymupdf.csRGB,
            alpha=False
        )

        return base64.b64encode(
            pixmap.tobytes("png")
        ).decode("utf-8")

    finally:
        documento.close()




# ============================================================
# NORMALIZACIÓN DE PRODUCTOS
# ============================================================


def normalizar_producto_ia(producto, numero_pagina):
    """
    Adapta un producto devuelto por la IA al formato
    utilizado por el extractor tradicional.
    """

    def normalizar_texto(valor):
        if not isinstance(valor, str):
            return None

        valor = valor.strip()

        return valor or None

    def normalizar_codigo(codigo):
        codigo = normalizar_texto(codigo)

        if codigo is None:
            return None

        codigo = re.sub(
            r"(?i)^\s*COD(?:IGO)?\.?\s*[:#-]?\s*",
            "",
            codigo
        )

        return codigo.strip() or None

    marca = normalizar_texto(producto.get("marca"))

    descripcion = normalizar_texto(
        producto.get("descripcion")
    )

    variedad = normalizar_texto(producto.get("variedad"))

    codigo = normalizar_codigo(
        producto.get("codigo")
    )

    precio = producto.get("precio")

    if isinstance(precio, bool) or not isinstance(
        precio, (int, float)
    ):
        precio = None

    precio_texto = normalizar_texto(
        producto.get("precio_texto")
    )

    presentacion = normalizar_texto(
        producto.get("presentacion")
    )

    embalaje = normalizar_texto(
        producto.get("embalaje")
    )

    precio_compartido = producto.get("precio_compartido")

    if not isinstance(precio_compartido, bool):
        precio_compartido = False

    # Construir el nombre completo sin repetir componentes.
    componentes = []

    for componente in [
        marca,
        descripcion,
        variedad,
        presentacion
    ]:
        if componente and componente.casefold() not in [
            existente.casefold() for existente in componentes
        ]:
            componentes.append(componente)

    nombre_completo = " ".join(componentes)

    return {
        "nombre": nombre_completo,
        "descripcion": nombre_completo,
        "marca": marca,
        "variedad": variedad,
        "x": None,
        "y": None,
        "presentacion": presentacion,
        "codigo": codigo,
        "precio": precio,
        "precio_texto": precio_texto,
        "precio_compartido": precio_compartido,
        "embalaje": embalaje,
        "oferta": None,
        "imagen": None,
        "pagina": numero_pagina
    }



# ============================================================
# IDENTIFICACIÓN DE PRODUCTOS REPETIDOS
# ============================================================

def obtener_clave_producto(producto):
    """
    Genera una clave para identificar el mismo código
    aunque aparezca con o sin el prefijo COD.
    """

    codigo = producto.get("codigo")

    if not codigo:
        return None

    codigo = " ".join(str(codigo).upper().split())

    if codigo.startswith("COD."):
        codigo = codigo[4:].strip()

    return codigo or None


def combinar_productos(productos):
    """
    Combina productos repetidos entre regiones.

    El código es el criterio principal de identificación.
    Los productos sin código se conservan individualmente.

    Ante datos contradictorios, conserva el primer valor
    disponible en lugar de sobrescribirlo arbitrariamente.
    """

    productos_combinados = []
    posiciones_por_codigo = {}

    for producto in productos:

        clave = obtener_clave_producto(producto)

        # Sin código no podemos asegurar que sea un duplicado.
        if clave is None:
            productos_combinados.append(producto)
            continue

        if clave not in posiciones_por_codigo:
            posiciones_por_codigo[clave] = len(
                productos_combinados
            )

            productos_combinados.append(producto)
            continue

        # Ya existe un producto con ese código.
        existente = productos_combinados[
            posiciones_por_codigo[clave]
        ]

        # Completar únicamente los campos que faltan.
        campos_completables = [
            "nombre",
            "descripcion",
            "marca",
            "variedad",
            "presentacion",
            "precio",
            "precio_texto",
            "embalaje"
        ]

        for campo in campos_completables:
            if existente.get(campo) in (None, ""):
                valor_nuevo = producto.get(campo)

                if valor_nuevo not in (None, ""):
                    existente[campo] = valor_nuevo

        # Si alguna región identificó el precio como compartido,
        # conservar esa información.
        existente["precio_compartido"] = (
            existente.get("precio_compartido", False)
            or producto.get("precio_compartido", False)
        )

        # Si el nombre estaba vacío, utilizar la descripción.
        if not existente.get("nombre"):
            existente["nombre"] = (
                existente.get("descripcion") or ""
            )

    # --------------------------------------------------
    # PROPAGAR PRECIOS COMPARTIDOS ENTRE PRODUCTOS
    # --------------------------------------------------

    # Agrupar productos que tienen exactamente el mismo precio.
    grupos_precios = {}

    for producto in productos_combinados:

        precio = producto.get("precio")

        if precio is None:
            continue

        grupos_precios.setdefault(precio, []).append(producto)

    # Si exactamente dos productos tienen el mismo precio
    # y alguno de ellos identificó explícitamente que es
    # compartido, marcar ambos como compartidos.

    for precio, grupo in grupos_precios.items():

        if len(grupo) != 2:
            continue

        regiones = {
            producto.get("region_origen")
            for producto in grupo
        }

        if regiones != {"izquierda", "derecha"}:
            continue

        compartido_detectado = any(
            producto.get("precio_compartido") is True
            for producto in grupo
        )

        if compartido_detectado:
            for producto in grupo:
                producto["precio_compartido"] = True

    return productos_combinados




# ============================================================
# EXTRACCIÓN DE UNA PÁGINA MEDIANTE IA
# ============================================================

def extraer_productos_pagina_ia(
    pdf_path,
    numero_pagina,
    proveedor=None,
    escala=RENDER_SCALE,
    solapamiento=OVERLAP_RATIO
):
    """
    Extrae productos utilizando la estrategia del proveedor.

    Gemini:
        Página completa, una consulta.

    Ollama:
        Dos regiones con solapamiento.
    """

    if proveedor is None:
        proveedor = crear_proveedor()

    estrategia = getattr(
        proveedor,
        "estrategia_extraccion",
        "regiones"
    )

    errores = []
    productos = []

    print(
        f"\n  [PAGINA {numero_pagina}] "
        f"Estrategia: {estrategia}",
        flush=True
    )

    # --------------------------------------------------------
    # GEMINI: PÁGINA COMPLETA
    # --------------------------------------------------------

    if estrategia == "pagina_completa":

        print(
            f"  [PAGINA {numero_pagina}] "
            "Renderizando página completa...",
            flush=True
        )

        inicio_renderizado = time.perf_counter()

        try:
            imagen = extraer_imagen_pagina(
                pdf_path,
                numero_pagina,
                escala=escala
            )

            print(
                f"  Página renderizada en "
                f"{time.perf_counter() - inicio_renderizado:.2f} segundos.",
                flush=True
            )

        except Exception as error:
            return {
                "productos": [],
                "tiene_imagenes_candidatas": False,
                "imagenes": [],
                "descripciones": [],
                "ocr_lines": [],
                "errores": [{
                    "pagina": numero_pagina,
                    "region": "pagina_completa",
                    "error": str(error)
                }]
            }

        print(
            f"  [PAGINA {numero_pagina}] "
            "Consultando Gemini con la página completa...",
            flush=True
        )

        inicio_consulta = time.perf_counter()

        try:
            resultado = analizar_region(
                imagen,
                proveedor=proveedor
            )

            productos_ia = resultado["productos"]

            print(
                f"  Consulta finalizada en "
                f"{(time.perf_counter() - inicio_consulta) / 60:.2f} minutos.",
                flush=True
            )

            print(
                f"  Productos detectados: {len(productos_ia)}",
                flush=True
            )

            for indice, producto_ia in enumerate(
                productos_ia,
                start=1
            ):
                try:
                    producto = normalizar_producto_ia(
                        producto_ia,
                        numero_pagina
                    )

                    productos.append(producto)

                except Exception as error:
                    errores.append({
                        "pagina": numero_pagina,
                        "region": "pagina_completa",
                        "producto": indice,
                        "error": str(error)
                    })

        except Exception as error:
            errores.append({
                "pagina": numero_pagina,
                "region": "pagina_completa",
                "error": str(error)
            })

            print(
                f"  ERROR al consultar Gemini: {error}",
                flush=True
            )

    # --------------------------------------------------------
    # OLLAMA U OTROS PROVEEDORES: DOS REGIONES
    # --------------------------------------------------------

    elif estrategia == "regiones":

        print(
            f"  [PAGINA {numero_pagina}] "
            "Preparando regiones...",
            flush=True
        )

        try:
            imagen_izquierda, imagen_derecha = (
                extraer_regiones_pagina(
                    pdf_path,
                    numero_pagina,
                    escala=escala,
                    solapamiento=solapamiento
                )
            )

        except Exception as error:
            return {
                "productos": [],
                "tiene_imagenes_candidatas": False,
                "imagenes": [],
                "descripciones": [],
                "ocr_lines": [],
                "errores": [{
                    "pagina": numero_pagina,
                    "region": "renderizado",
                    "error": str(error)
                }]
            }

        regiones = [
            ("izquierda", imagen_izquierda),
            ("derecha", imagen_derecha)
        ]

        for nombre_region, imagen in regiones:

            print(
                f"  [PAGINA {numero_pagina}] "
                f"Consultando región {nombre_region}...",
                flush=True
            )

            inicio_consulta = time.perf_counter()

            try:
                resultado = analizar_region(
                    imagen,
                    proveedor=proveedor
                )

                productos_region = resultado["productos"]

                print(
                    f"  Región {nombre_region}: "
                    f"{len(productos_region)} productos. "
                    f"Tiempo: "
                    f"{(time.perf_counter() - inicio_consulta) / 60:.2f} minutos.",
                    flush=True
                )

                for producto_ia in productos_region:

                    producto = normalizar_producto_ia(
                        producto_ia,
                        numero_pagina
                    )

                    producto["region_origen"] = nombre_region

                    productos.append(producto)

            except Exception as error:
                errores.append({
                    "pagina": numero_pagina,
                    "region": nombre_region,
                    "error": str(error)
                })

                print(
                    f"  ERROR en región {nombre_region}: {error}",
                    flush=True
                )

        print(
            f"  [PAGINA {numero_pagina}] "
            "Combinando productos de las regiones...",
            flush=True
        )

        productos = combinar_productos(productos)

    else:
        raise ValueError(
            f"Estrategia de extracción desconocida: {estrategia}"
        )

    print(
        f"  [PAGINA {numero_pagina}] "
        f"Extracción finalizada: {len(productos)} productos.",
        flush=True
    )

    return {
        "productos": productos,
        "tiene_imagenes_candidatas": False,
        "imagenes": [],
        "descripciones": [],
        "ocr_lines": [],
        "errores": errores
    }


    # --------------------------------------------------------
    # OLLAMA U OTROS PROVEEDORES: DOS REGIONES
    # --------------------------------------------------------

    elif estrategia == "regiones":

        print(
            f"  [PAGINA {numero_pagina}] "
            "Preparando regiones...",
            flush=True
        )

        try:
            imagen_izquierda, imagen_derecha = (
                extraer_regiones_pagina(
                    pdf_path,
                    numero_pagina,
                    escala=escala,
                    solapamiento=solapamiento
                )
            )

        except Exception as error:
            return {
                "productos": [],
                "tiene_imagenes_candidatas": False,
                "imagenes": [],
                "descripciones": [],
                "ocr_lines": [],
                "errores": [{
                    "pagina": numero_pagina,
                    "region": "renderizado",
                    "error": str(error)
                }]
            }

        regiones = [
            ("izquierda", imagen_izquierda),
            ("derecha", imagen_derecha)
        ]

        for nombre_region, imagen in regiones:

            print(
                f"  [PAGINA {numero_pagina}] "
                f"Consultando región {nombre_region}...",
                flush=True
            )

            inicio_consulta = time.perf_counter()

            try:
                resultado = analizar_region(
                    imagen,
                    proveedor=proveedor
                )

                productos_region = resultado["productos"]

                print(
                    f"  Región {nombre_region}: "
                    f"{len(productos_region)} productos. "
                    f"Tiempo: "
                    f"{(time.perf_counter() - inicio_consulta) / 60:.2f} minutos.",
                    flush=True
                )

                for producto_ia in productos_region:

                    producto = normalizar_producto_ia(
                        producto_ia,
                        numero_pagina
                    )

                    producto["region_origen"] = nombre_region

                    productos.append(producto)

            except Exception as error:
                errores.append({
                    "pagina": numero_pagina,
                    "region": nombre_region,
                    "error": str(error)
                })

                print(
                    f"  ERROR en región {nombre_region}: {error}",
                    flush=True
                )

        print(
            f"  [PAGINA {numero_pagina}] "
            "Combinando productos de las regiones...",
            flush=True
        )

        productos = combinar_productos(productos)

    else:
        raise ValueError(
            f"Estrategia de extracción desconocida: {estrategia}"
        )

    print(
        f"  [PAGINA {numero_pagina}] "
        f"Extracción finalizada: {len(productos)} productos.",
        flush=True
    )

    return {
        "productos": productos,
        "tiene_imagenes_candidatas": False,
        "imagenes": [],
        "descripciones": [],
        "ocr_lines": [],
        "errores": errores
    }






# ============================================================
# EXTRACCIÓN COMPLETA DEL CATÁLOGO
# ============================================================


def extraer_catalogo_completo_ia(
    pdf_path,
    proveedor=None,
    paginas=None
):
    """
    Procesa un catálogo PDF completo mediante IA.

    Muestra el progreso de procesamiento por página.
    """

    if proveedor is None:
        proveedor = crear_proveedor()

    # Obtener la cantidad total de páginas.
    try:
        documento = pymupdf.open(pdf_path)

        try:
            total_paginas_pdf = len(documento)

        finally:
            documento.close()

    except Exception as error:
        raise RuntimeError(
            f"No se pudo abrir el PDF: {error}"
        ) from error

    # Determinar las páginas que se van a procesar.
    if paginas is None:
        paginas_a_procesar = list(
            range(1, total_paginas_pdf + 1)
        )

    else:
        paginas_a_procesar = list(paginas)

        if not paginas_a_procesar:
            raise ValueError(
                "La lista de páginas no puede estar vacía."
            )

        for numero in paginas_a_procesar:
            if (
                not isinstance(numero, int)
                or isinstance(numero, bool)
                or numero < 1
                or numero > total_paginas_pdf
            ):
                raise ValueError(
                    f"Página inválida: {numero}. "
                    f"El PDF tiene {total_paginas_pdf} páginas."
                )

    productos_totales = []
    errores_totales = []
    paginas_procesadas = []

    total_a_procesar = len(paginas_a_procesar)
    inicio_total = time.perf_counter()

    print("\n" + "=" * 70, flush=True)
    print("INICIO DE EXTRACCION MULTIPAGINA CON IA", flush=True)
    print(f"Paginas del PDF: {total_paginas_pdf}", flush=True)
    print(f"Paginas a procesar: {total_a_procesar}", flush=True)
    print("=" * 70 + "\n", flush=True)

    # Procesar cada página independientemente.
    for indice, numero_pagina in enumerate(
        paginas_a_procesar,
        start=1
    ):

        inicio_pagina = time.perf_counter()

        print(
            f"\n[{indice}/{total_a_procesar}] "
            f"Procesando pagina {numero_pagina}...",
            flush=True
        )

        try:
            resultado = extraer_productos_pagina_ia(
                pdf_path,
                numero_pagina,
                proveedor=proveedor
            )

            productos_pagina = resultado["productos"]
            errores_pagina = resultado["errores"]

            productos_totales.extend(productos_pagina)
            errores_totales.extend(errores_pagina)

            paginas_procesadas.append(numero_pagina)

            duracion = time.perf_counter() - inicio_pagina

            print(
                f"[{indice}/{total_a_procesar}] "
                f"Pagina {numero_pagina} finalizada.",
                flush=True
            )

            print(
                f"  Productos encontrados: "
                f"{len(productos_pagina)}",
                flush=True
            )

            print(
                f"  Errores: {len(errores_pagina)}",
                flush=True
            )

            print(
                f"  Tiempo: {duracion / 60:.2f} minutos",
                flush=True
            )

        except Exception as error:
            duracion = time.perf_counter() - inicio_pagina

            errores_totales.append({
                "pagina": numero_pagina,
                "region": "pagina_completa",
                "error": str(error)
            })

            print(
                f"[{indice}/{total_a_procesar}] "
                f"ERROR en pagina {numero_pagina}: {error}",
                flush=True
            )

            print(
                f"  Tiempo hasta el error: "
                f"{duracion / 60:.2f} minutos",
                flush=True
            )

    duracion_total = time.perf_counter() - inicio_total

    print("\n" + "=" * 70, flush=True)
    print("EXTRACCION MULTIPAGINA FINALIZADA", flush=True)
    print("=" * 70, flush=True)

    print(
        f"Paginas procesadas: "
        f"{len(paginas_procesadas)}/{total_a_procesar}",
        flush=True
    )

    print(
        f"Productos encontrados: {len(productos_totales)}",
        flush=True
    )

    print(
        f"Errores totales: {len(errores_totales)}",
        flush=True
    )

    print(
        f"Tiempo total: {duracion_total / 60:.2f} minutos",
        flush=True
    )

    print("=" * 70 + "\n", flush=True)

    return {
        "productos": productos_totales,
        "tiene_imagenes_candidatas": False,
        "imagenes": [],
        "descripciones": [],
        "ocr_lines": [],
        "errores": errores_totales,
        "total_paginas_pdf": total_paginas_pdf,
        "paginas_procesadas": paginas_procesadas
    }

