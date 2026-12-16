
import re
import pymupdf

from app.extractors.pdf_extractor import extract_pdf
from app.extractors.ai_catalog_extractor import extraer_catalogo_completo_ia
from app.extractors.word_extractor import extract_word


# ============================================================
# PATRONES DEL CLASIFICADOR
# ============================================================

PATRON_CODIGO = re.compile(
    r"\b(?:COD(?:IGO)?\.?\s*)\d{3,8}\b",
    re.IGNORECASE
)

PATRON_PRECIO = re.compile(
    r"(?:\$|ARS\s*)\s*\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})?"
    r"|\b\d{3,}(?:[.,]\d{2})\b",
    re.IGNORECASE
)

PATRON_PRESENTACION = re.compile(
    r"\b(?:"
    r"CAJA\s*X?\s*\d+|"
    r"PACK\s*X?\s*\d+|"
    r"SET\s*X?\s*\d+|"
    r"\d+(?:[.,]\d+)?\s*(?:ML|L|G|KG|GR|MG|LT|LTS)|"
    r"\d+\s*(?:PIEZAS|UNIDADES|UNID\.?|U)"
    r")\b",
    re.IGNORECASE
)

PATRON_PUBLICIDAD = re.compile(
    r"\b(?:"
    r"OFERTA|PROMOCION|PROMOCIÓN|"
    r"DESCUENTO|NUEVO|"
    r"APROVECHA|"
    r"2X1|3X2|"
    r"LLEVANDO|"
    r"EXCLUSIVO|"
    r"CONOCÉ|CONOCE"
    r")\b",
    re.IGNORECASE
)


# ============================================================
# CLASIFICACIÓN INDIVIDUAL DE PÁGINAS
# ============================================================


def clasificar_pagina(page, numero):
    """
    Analiza una página y determina si contiene productos
    que requieren interpretación visual mediante IA
    o si puede procesarse tradicionalmente.
    """

    data = page.get_text("dict")

    textos = []
    imagenes = []

    for block in data.get("blocks", []):

        bbox = block.get("bbox", (0, 0, 0, 0))

        if block.get("type") == 0:

            texto = "\n".join(
                span.get("text", "")
                for line in block.get("lines", [])
                for span in line.get("spans", [])
            ).strip()

            if texto:
                textos.append(texto)

        elif block.get("type") == 1:

            x0, y0, x1, y1 = bbox

            ancho = max(0, x1 - x0)
            alto = max(0, y1 - y0)

            if ancho > 0 and alto > 0:
                imagenes.append({
                    "area": ancho * alto,
                    "width": ancho,
                    "height": alto
                })

    texto_completo = " ".join(textos)

    texto_normalizado = re.sub(
        r"\s+",
        " ",
        texto_completo
    )

    area_pagina = page.rect.width * page.rect.height

    area_imagenes = sum(
        imagen["area"] for imagen in imagenes
    )

    proporcion_imagenes = (
        area_imagenes / area_pagina
        if area_pagina > 0 else 0
    )

    cantidad_imagenes = len(imagenes)

    cantidad_codigos = len(
        PATRON_CODIGO.findall(texto_normalizado)
    )

    cantidad_precios = len(
        PATRON_PRECIO.findall(texto_normalizado)
    )

    cantidad_presentaciones = len(
        PATRON_PRESENTACION.findall(texto_normalizado)
    )

    cantidad_palabras = len(texto_normalizado.split())

    cantidad_publicidad = len(
        PATRON_PUBLICIDAD.findall(texto_normalizado)
    )

    # --------------------------------------------------------
    # PUNTUACIÓN
    # --------------------------------------------------------

    puntaje = 0
    motivos = []

    if cantidad_codigos >= 2:
        puntaje += 4
        motivos.append("varios_codigos")

    elif cantidad_codigos == 1:
        puntaje += 2
        motivos.append("un_codigo")

    if cantidad_precios >= 2:
        puntaje += 4
        motivos.append("varios_precios")

    elif cantidad_precios == 1:
        puntaje += 1
        motivos.append("un_precio")

    if cantidad_presentaciones >= 2:
        puntaje += 3
        motivos.append("varias_presentaciones")

    elif cantidad_presentaciones == 1:
        puntaje += 1
        motivos.append("una_presentacion")

    if cantidad_imagenes >= 2:
        puntaje += 2
        motivos.append("varias_imagenes")

    if proporcion_imagenes >= 0.08:
        puntaje += 1
        motivos.append("superficie_visual_relevante")

    if cantidad_palabras >= 30:
        puntaje += 1
        motivos.append("texto_suficiente")

    # --------------------------------------------------------
    # CLASIFICACIÓN
    # --------------------------------------------------------

    # Sin imágenes: conservar para el extractor tradicional.
    # Puede contener una lista de precios o productos en texto.
    if not imagenes:

        clasificacion = "TRADICIONAL_SIN_IMAGENES"

    # Varios productos con un precio compartido.
    elif (
        cantidad_codigos >= 2
        and cantidad_precios >= 1
        and cantidad_imagenes >= 2
    ):

        clasificacion = "CATALOGO_CANDIDATO_IA"
        motivos.append("varios_productos_con_precio_compartido")

    # Varios productos con códigos y precios.
    elif (
        cantidad_codigos >= 2
        and cantidad_precios >= 2
        and puntaje >= 8
    ):

        clasificacion = "CATALOGO_CANDIDATO_IA"

    # Varios códigos asociados a imágenes.
    elif (
        cantidad_codigos >= 3
        and cantidad_precios >= 1
        and (
            cantidad_imagenes >= 2
            or proporcion_imagenes >= 0.03
        )
    ):

        clasificacion = "CATALOGO_CANDIDATO_IA"
        motivos.append("varios_codigos_con_imagenes")

    # Un solo producto con código, precio, presentación e imagen.
    elif (
        cantidad_codigos >= 1
        and cantidad_precios >= 1
        and cantidad_presentaciones >= 1
        and cantidad_imagenes >= 1
    ):

        clasificacion = "CATALOGO_CANDIDATO_IA"
        motivos.append("producto_individual_con_imagen")

    # Un código, varios precios y evidencia visual.
    elif (
        cantidad_codigos >= 1
        and cantidad_precios >= 2
        and cantidad_imagenes >= 1
    ):

        clasificacion = "CATALOGO_CANDIDATO_IA"
        motivos.append("producto_con_varios_precios")

    # Publicidad sin indicios de productos.
    elif (
        cantidad_precios == 0
        and cantidad_codigos == 0
        and cantidad_presentaciones == 0
        and cantidad_publicidad > 0
    ):

        clasificacion = "PUBLICIDAD_TRADICIONAL"

    # Contenido visual sin indicios de productos.
    elif (
        cantidad_codigos == 0
        and cantidad_presentaciones == 0
        and cantidad_precios <= 1
    ):

        clasificacion = "PUBLICIDAD_O_CONTENIDO_VISUAL"
        

    # Página dudosa: conservar para revisión tradicional.
    else:

        clasificacion = "DUDOSO_TRADICIONAL"

    return {
        "pagina": numero,
        "clasificacion": clasificacion,
        "puntaje_catalogo": puntaje,
        "cantidad_imagenes": cantidad_imagenes,
        "superficie_imagenes_pct": round(
            proporcion_imagenes * 100,
            2
        ),
        "cantidad_codigos": cantidad_codigos,
        "cantidad_precios": cantidad_precios,
        "cantidad_presentaciones": cantidad_presentaciones,
        "cantidad_palabras": cantidad_palabras,
        "cantidad_terminos_publicitarios": cantidad_publicidad,
        "motivos": motivos,
        "texto_muestra": texto_normalizado[:350]
    }




# ============================================================
# PROCESAMIENTO DEL PDF
# ============================================================



def process_pdf(file_path: str):

    print("\n" + "=" * 70, flush=True)
    print("[DOCUMENT] INICIANDO CLASIFICACIÓN DEL PDF", flush=True)
    print("=" * 70, flush=True)

    paginas_ia = []
    paginas_tradicionales = []
    paginas_descartadas = []
    clasificaciones = []
    paginas_validacion_ia = []

    # --------------------------------------------------------
    # 1. Clasificar todas las páginas
    # --------------------------------------------------------

    with pymupdf.open(file_path) as documento:

        total_paginas = len(documento)

        print(
            f"[DOCUMENT] Total de páginas: {total_paginas}",
            flush=True
        )

        for numero, pagina in enumerate(documento, start=1):

            resultado = clasificar_pagina(pagina, numero)
            clasificaciones.append(resultado)

            tipo = resultado["clasificacion"]

            if tipo == "CATALOGO_CANDIDATO_IA":

                paginas_ia.append(numero)

            elif tipo in (
                "PUBLICIDAD_TRADICIONAL",
                "PUBLICIDAD_O_CONTENIDO_VISUAL"
            ):

                paginas_descartadas.append(numero)

            else:

                # Incluye TRADICIONAL_SIN_IMAGENES
                # y DUDOSO_TRADICIONAL.
                paginas_tradicionales.append(numero)

            print(
                f"[CLASIFICADOR] Página {numero}/{total_paginas} | "
                f"{tipo} | "
                f"Códigos: {resultado['cantidad_codigos']} | "
                f"Precios: {resultado['cantidad_precios']} | "
                f"Imágenes: {resultado['cantidad_imagenes']}",
                flush=True
            )

    # Las páginas tradicionales también serán verificadas por IA.
    paginas_validacion_ia = paginas_tradicionales.copy()

    print("\n[DOCUMENT] CLASIFICACIÓN FINALIZADA", flush=True)

    print(f"[DOCUMENT] Páginas para IA: {paginas_ia}", flush=True)

    print(
        f"[DOCUMENT] Páginas tradicionales: "
        f"{paginas_tradicionales}",
        flush=True
    )

    print(
        f"[DOCUMENT] Páginas para validación IA: "
        f"{paginas_validacion_ia}",
        flush=True
    )

    print(
        f"[DOCUMENT] Páginas descartadas: "
        f"{paginas_descartadas}",
        flush=True
    )

    # --------------------------------------------------------
    # 2. Procesar páginas tradicionales
    # --------------------------------------------------------

    if paginas_tradicionales:

        print(
            "\n[DOCUMENT] Procesando páginas con extractor tradicional...",
            flush=True
        )

        extraccion_tradicional = extract_pdf(
            file_path,
            paginas=paginas_tradicionales
        )

    else:

        print(
            "\n[DOCUMENT] No hay páginas para el extractor tradicional.",
            flush=True
        )

        extraccion_tradicional = {
            "total_pages": total_paginas,
            "pages": [],
            "tables": [],
            "full_text": "",
            "extraction_info": {},
            "productos": []
        }

    # --------------------------------------------------------
    # 3. Procesar páginas de catálogo con IA
    # --------------------------------------------------------

    productos_ia = []
    errores_ia = []
    paginas_ia_procesadas = []

    if paginas_ia:

        print(
            "\n[DOCUMENT] Enviando páginas de catálogo a IA...",
            flush=True
        )

        resultado_ia = extraer_catalogo_completo_ia(
            file_path,
            paginas=paginas_ia
        )

        productos_ia = resultado_ia.get("productos", [])
        errores_ia = resultado_ia.get("errores", [])

        paginas_ia_procesadas = resultado_ia.get(
            "paginas_procesadas",
            []
        )

        print("\n========== DEBUG RESULTADO IA ==========")
        print("Productos IA:", productos_ia)
        print("Errores IA:", errores_ia)
        print("Páginas procesadas:", paginas_ia_procesadas)

        print(
            f"[DOCUMENT] Productos encontrados por IA: "
            f"{len(productos_ia)}",
            flush=True
        )

    else:

        print(
            "\n[DOCUMENT] No se encontraron páginas que requieran IA.",
            flush=True
        )

    # --------------------------------------------------------
    # 4. VALIDAR PÁGINAS TRADICIONALES CON IA
    # --------------------------------------------------------

    productos_validacion_ia = []
    errores_validacion_ia = []
    paginas_validadas_ia = []

    if paginas_validacion_ia:

        print("\n" + "=" * 70, flush=True)
        print(
            "[DOCUMENT] INICIANDO VALIDACIÓN DE EXTRACCIÓN TRADICIONAL",
            flush=True
        )
        print("=" * 70, flush=True)

        try:

            resultado_validacion = extraer_catalogo_completo_ia(
                file_path,
                paginas=paginas_validacion_ia
            )

            productos_validacion_ia = resultado_validacion.get(
                "productos", []
            )

            errores_validacion_ia = resultado_validacion.get(
                "errores", []
            )

            paginas_validadas_ia = resultado_validacion.get(
                "paginas_procesadas", []
            )

            print("\n========== DEBUG VALIDACIÓN IA ==========")

            print(
                "Páginas enviadas:",
                paginas_validacion_ia
            )

            print(
                "Productos detectados por IA:",
                len(productos_validacion_ia)
            )

            print(
                "Productos de validación:",
                productos_validacion_ia
            )

            print(
                "Errores de validación:",
                errores_validacion_ia
            )

            print(
                "Páginas verificadas:",
                paginas_validadas_ia
            )

            print("\n[DOCUMENT] VALIDACIÓN FINALIZADA", flush=True)

        except Exception as error:

            errores_validacion_ia.append({
                "region": "validacion_completa",
                "error": str(error)
            })

            print(
                f"[DOCUMENT] ERROR EN VALIDACIÓN IA: {error}",
                flush=True
            )

    else:

        print(
            "\n[DOCUMENT] No hay páginas tradicionales para validar.",
            flush=True
        )

    # --------------------------------------------------------
    # 5. Unificar resultados tradicionales y catálogo IA
    # --------------------------------------------------------

    productos_tradicionales = extraccion_tradicional.get(
        "productos",
        []
    )

    # IMPORTANTE:
    # Los productos de validación NO se agregan aquí.
    # Solamente se unifican los productos originales.

    productos_finales = (
        productos_tradicionales + productos_ia
    )

    extraccion_tradicional["productos"] = productos_finales

    # --------------------------------------------------------
    # 6. Guardar información de procesamiento
    # --------------------------------------------------------

    extraccion_tradicional["errores_ia"] = errores_ia

    extraccion_tradicional["paginas_ia"] = paginas_ia

    extraccion_tradicional["paginas_ia_procesadas"] = (
        paginas_ia_procesadas
    )

    extraccion_tradicional["paginas_tradicionales"] = (
        paginas_tradicionales
    )

    extraccion_tradicional["paginas_descartadas"] = (
        paginas_descartadas
    )

    # Resultados independientes de validación.

    extraccion_tradicional["productos_validacion_ia"] = (
        productos_validacion_ia
    )

    extraccion_tradicional["errores_validacion_ia"] = (
        errores_validacion_ia
    )

    extraccion_tradicional["paginas_validacion_ia"] = (
        paginas_validacion_ia
    )

    extraccion_tradicional["paginas_validadas_ia"] = (
        paginas_validadas_ia
    )

    extraccion_tradicional["clasificacion_paginas"] = (
        clasificaciones
    )

    # --------------------------------------------------------
    # 7. Estadísticas finales
    # --------------------------------------------------------

    extraccion_tradicional["total_paginas_pdf"] = total_paginas

    extraccion_tradicional["total_paginas_ia"] = len(paginas_ia)

    extraccion_tradicional["total_paginas_tradicionales"] = (
        len(paginas_tradicionales)
    )

    extraccion_tradicional["total_paginas_descartadas"] = (
        len(paginas_descartadas)
    )

    extraccion_tradicional["total_paginas_validacion_ia"] = (
        len(paginas_validadas_ia)
    )

    print("\n========== DEBUG EXTRACCION FINAL ==========")

    print(
        "Productos tradicionales:",
        len(productos_tradicionales)
    )

    print(
        "Productos IA:",
        len(productos_ia)
    )

    print(
        "Productos detectados para validación:",
        len(productos_validacion_ia)
    )

    print(
        "Productos finales:",
        len(productos_finales)
    )

    print(
        "Errores IA:",
        len(errores_ia)
    )

    print(
        "Errores validación:",
        len(errores_validacion_ia)
    )

    print("\n" + "=" * 70, flush=True)
    print("[DOCUMENT] PROCESAMIENTO DEL PDF FINALIZADO", flush=True)
    print("=" * 70, flush=True)

    return extraccion_tradicional




# ============================================================
# PUNTO DE ENTRADA
# ============================================================

def process_document(file_path: str, extension: str):

    if extension.lower() == ".pdf":
        return process_pdf(file_path)

    elif extension.lower() == ".docx":
        return extract_word(file_path)

    else:
        raise ValueError("Formato de archivo no soportado")
