
import re
import pymupdf

from app.extractors.pdf_extractor import extract_pdf
from app.extractors.ai_catalog_extractor import extraer_catalogo_completo_ia
from app.extractors.word_extractor import extract_word
from app.extractors.catalog_extractor import extraer_productos_pagina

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
    print("[DOCUMENT] INICIANDO PROCESAMIENTO HIBRIDO DEL PDF", flush=True)
    print("=" * 70, flush=True)

    # --------------------------------------------------------
    # 1. Clasificar todas las páginas
    # --------------------------------------------------------

    print("\n[DOCUMENT] Clasificando páginas...", flush=True)

    extraccion_tradicional = extract_pdf(file_path)

    total_paginas = extraccion_tradicional["total_pages"]

    paginas_tradicionales = (
        extraccion_tradicional["pages_to_process"]["traditional"]
    )

    paginas_ia = (
        extraccion_tradicional["pages_to_process"]["gemini"]
    )

    paginas_descartadas = (
        extraccion_tradicional["pages_to_process"]["ignore"]
    )

    clasificaciones = [
        {
            "pagina": page["page"],
            "clasificacion": page["classification"]["extractor"],
            "motivo": page["classification"]["reason"],
            "cantidad_precios": page["classification"]["price_count"],
            "cantidad_codigos": page["classification"]["code_count"],
            "ratio_imagenes": page["classification"]["image_ratio"]
        }
        for page in extraccion_tradicional["pages"]
    ]

    print("\n[DOCUMENT] CLASIFICACION FINALIZADA", flush=True)

    print(f"[DOCUMENT] Total páginas: {total_paginas}", flush=True)
    print(f"[DOCUMENT] Páginas tradicionales: {paginas_tradicionales}", flush=True)
    print(f"[DOCUMENT] Páginas IA: {paginas_ia}", flush=True)
    print(f"[DOCUMENT] Páginas descartadas: {paginas_descartadas}", flush=True)

    # --------------------------------------------------------
    # 2. Extraer productos de páginas tradicionales
    # --------------------------------------------------------

    productos_tradicionales = []

    if paginas_tradicionales:

        print(
            "\n[DOCUMENT] Procesando páginas con extractor tradicional...",
            flush=True
        )

        with pymupdf.open(file_path) as documento:

            for numero in paginas_tradicionales:

                print(
                    f"[TRADITIONAL] Procesando página {numero}/{total_paginas}",
                    flush=True
                )

                try:

                    pagina = documento[numero - 1]

                    resultado = extraer_productos_pagina(pagina)

                    print(
                        f"[DEBUG RETORNO] Página {numero}: "
                        f"tipo={type(resultado).__name__}, "
                        f"resultado={resultado}",
                        flush=True
                    )

                    if resultado is None:
                        print(
                            f"[DEBUG ERROR] extraer_productos_pagina devolvió None "
                            f"en página {numero}",
                            flush=True
                        )
                        continue

                    productos_pagina = resultado.get("productos") or []

                    print(
                        f"[DEBUG PRODUCTOS] Página {numero}: "
                        f"tipo={type(productos_pagina).__name__}",
                        flush=True
                    )

                    for producto in productos_pagina:

                        if isinstance(producto, dict):
                            producto.setdefault("pagina", numero)
                            producto.setdefault("origen", "tradicional")

                    productos_tradicionales.extend(productos_pagina)

                    print(
                        f"[TRADITIONAL] Página {numero}: "
                        f"{len(productos_pagina)} productos encontrados",
                        flush=True
                    )

                except Exception as error:

                    import traceback

                    print(
                        f"[TRADITIONAL] Error en página {numero}: {error}",
                        flush=True
                    )

                    traceback.print_exc()

    else:

        print(
            "\n[DOCUMENT] No hay páginas para el extractor tradicional.",
            flush=True
        )

    # --------------------------------------------------------
    # 3. Extraer productos de páginas clasificadas para IA
    # --------------------------------------------------------

    productos_ia = []
    errores_ia = []
    paginas_ia_procesadas = []

    if paginas_ia:

        print(
            "\n[DOCUMENT] Enviando páginas de catálogo a IA...",
            flush=True
        )

        try:

            resultado_ia = extraer_catalogo_completo_ia(
                file_path,
                paginas=paginas_ia
            )

            productos_ia = resultado_ia.get("productos", [])
            
            for producto in productos_ia:
                if isinstance(producto, dict):
                    producto.setdefault("origen", "ia")
                    
            
            errores_ia = resultado_ia.get("errores", [])

            paginas_ia_procesadas = resultado_ia.get(
                "paginas_procesadas",
                []
            )

            print("\n========== DEBUG RESULTADO IA ==========")
            print("Productos IA:", productos_ia)
            print("Errores IA:", errores_ia)
            print("Páginas procesadas:", paginas_ia_procesadas)

        except Exception as error:

            errores_ia.append({
                "error": str(error),
                "paginas": paginas_ia
            })

            print(
                f"[DOCUMENT] Error general en extracción IA: {error}",
                flush=True
            )

    else:

        print(
            "\n[DOCUMENT] No hay páginas que requieran IA.",
            flush=True
        )

    # --------------------------------------------------------
    # 4. Unificar productos
    # --------------------------------------------------------

    productos_finales = (
        productos_tradicionales + productos_ia
    )

    extraccion_tradicional["productos"] = productos_finales


    print("\n========== DEBUG PRODUCTOS CON PRECIO ==========")

    productos_con_precio = [
        producto
        for producto in productos_finales
        if producto.get("precio") is not None
    ]

    print("\n========== DEBUG PRODUCTOS SIN PRECIO ==========")

    productos_sin_precio = [
        producto
        for producto in productos_finales
        if producto.get("precio") is None
    ]

    print("Total sin precio:", len(productos_sin_precio))

    for i, producto in enumerate(productos_sin_precio):
        print(f"\nPRODUCTO SIN PRECIO {i + 1}:")
        print(
            f"Página: {producto.get('pagina')} | "
            f"X: {producto.get('x')} | "
            f"Y: {producto.get('y')}"
        )
        print("Datos:", producto)

    print("\n================================================")
    
    print("Total de productos:", len(productos_finales))
    print("Productos con precio:", len(productos_con_precio))

    for i, producto in enumerate(productos_con_precio[:5]):
        print(f"\nPRODUCTO {i + 1}:")
        print("Datos:", producto)

    print("\n================================================")
    # --------------------------------------------------------
    # 5. Guardar información del procesamiento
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

    extraccion_tradicional["clasificacion_paginas"] = (
        clasificaciones
    )

    # --------------------------------------------------------
    # 6. Estadísticas finales
    # --------------------------------------------------------

    extraccion_tradicional["total_paginas_pdf"] = total_paginas

    extraccion_tradicional["total_paginas_ia"] = len(paginas_ia)

    extraccion_tradicional["total_paginas_tradicionales"] = (
        len(paginas_tradicionales)
    )

    extraccion_tradicional["total_paginas_descartadas"] = (
        len(paginas_descartadas)
    )

    print("\n========== DEBUG EXTRACCION FINAL ==========")

    print("Productos tradicionales:", len(productos_tradicionales))
    print("Productos IA:", len(productos_ia))
    print("Productos finales:", len(productos_finales))
    print("Errores IA:", len(errores_ia))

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
