import re
import fitz
from pathlib import Path

import pytesseract
import io
import unicodedata

from PIL import Image, ImageOps

from app.extractors.pdf_extractor import (
    extract_pdf,
    extract_page_layout
)

PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)

PAGINA_INICIAL = 31
PAGINA_FINAL = 35


def probar_ocr_imagen(pagina_numero):

    #print("\n" + "=" * 60)
    #print(f"PRUEBA OCR DE IMAGEN - PÁGINA {pagina_numero}")
    #print("=" * 60)

    # Abrir PDF
    documento = fitz.open(PDF_PATH)

    # PyMuPDF utiliza índices desde cero
    pagina = documento[pagina_numero - 1]

    # Obtener distribución de la página
    layout = extract_page_layout(pagina)

    imagenes = layout["images"]

    print(f"Imágenes encontradas: {len(imagenes)}")

    if not imagenes:
        print("No se encontraron imágenes.")
        documento.close()
        return

    for indice, imagen_info in enumerate(imagenes):

        # Coordenadas de la imagen
        rect = fitz.Rect(
            imagen_info["x0"],
            imagen_info["y0"],
            imagen_info["x1"],
            imagen_info["y1"]
        )

        # Renderizar el recorte con ampliación
        pix = pagina.get_pixmap(
            matrix=fitz.Matrix(4, 4),
            clip=rect,
            alpha=False
        )

        # Convertir a imagen PIL
        imagen = Image.open(
            io.BytesIO(pix.tobytes("png"))
        )

        # Guardar recorte original
        ruta_imagen = Path(
            f"diagnostico_nivea_pagina_{pagina_numero}_{indice}.png"
        )

        imagen.save(ruta_imagen)

        print(f"\nImagen guardada: {ruta_imagen}")
        print(f"Resolución: {imagen.width} x {imagen.height}")

        # ==================================================
        # DIVIDIR IMAGEN EN REGIONES
        # ==================================================

        ancho, alto = imagen.size

        # ==========================================
        # REGIÓN 1: LOGOTIPO NIVEA SUN
        # ==========================================

        region_logo = imagen.crop((
            int(ancho * 0.17),
            int(alto * 0.12),
            int(ancho * 0.36),
            int(alto * 0.24)
        ))

        # Convertir a escala de grises
        region_logo = region_logo.convert("L")

        # Mejorar contraste
        region_logo = ImageOps.autocontrast(region_logo)

        # Ampliar para facilitar el reconocimiento
        region_logo = region_logo.resize(
            (
                region_logo.width * 5,
                region_logo.height * 5
            ),
            Image.Resampling.LANCZOS
        )

        # ==========================================
        # REGIÓN 2: VARIANTE DEL PRODUCTO
        # ==========================================

        region_variante = imagen.crop((
            int(ancho * 0.12),
            int(alto * 0.27),
            int(ancho * 0.52),
            int(alto * 0.44)
        ))

        # Ampliar ambas regiones
        region_logo = region_logo.resize(
            (
                region_logo.width * 3,
                region_logo.height * 3
            ),
            Image.Resampling.LANCZOS
        )

        region_variante = region_variante.resize(
            (
                region_variante.width * 3,
                region_variante.height * 3
            ),
            Image.Resampling.LANCZOS
        )

        # ==========================================
        # REGIÓN 3: PANEL NARANJA
        # ==========================================

        region_panel = imagen.crop((
            int(ancho * 0.68),
            0,
            int(ancho * 0.98),
            int(alto * 0.78)
        ))

        # Rotar para dejar el texto horizontal
        panel_rotado = region_panel.rotate(
            270,
            expand=True
        )

        # Mejorar contraste
        panel_gris = panel_rotado.convert("L")

        panel_mejorado = panel_gris.point(
            lambda pixel: 255 if pixel > 180 else 0
        )

        # Ampliar para facilitar la lectura
        panel_mejorado = panel_mejorado.resize(
            (
                panel_mejorado.width * 2,
                panel_mejorado.height * 2
            ),
            Image.Resampling.LANCZOS
        )

        # ==========================================
        # REGIÓN 4: CARACTERÍSTICAS Y CONTENIDO
        # ==========================================

        region_caracteristicas = imagen.crop((
            int(ancho * 0.10),
            int(alto * 0.48),
            int(ancho * 0.60),
            int(alto * 0.82)
        ))

        # ==========================================
        # AGRUPAR REGIONES
        # ==========================================

        regiones = {
            "LOGOTIPO NIVEA SUN": region_logo,
            "VARIANTE DEL PRODUCTO": region_variante,
            "PANEL NARANJA MEJORADO": panel_mejorado,
            "CARACTERISTICAS": region_caracteristicas
        }

        # ==================================================
        # EJECUTAR OCR POR REGIÓN
        # ==================================================

        for nombre, region in regiones.items():

            print(f"\n--- OCR {nombre} ---")

            # Ejecutar Tesseract
            # Configuración específica según la región
            configuraciones = {
                "LOGOTIPO NIVEA SUN": "--oem 3 --psm 6",
                "VARIANTE DEL PRODUCTO": "--oem 3 --psm 11",
                "PANEL NARANJA MEJORADO": "--oem 3 --psm 6",
                "CARACTERISTICAS": "--oem 3 --psm 6"
            }

            config = configuraciones.get(
                nombre,
                "--oem 3 --psm 6"
            )

            texto = pytesseract.image_to_string(
                region,
                lang="spa+eng",
                config=config
            )

            print(
                texto.strip()
                if texto.strip()
                else "Sin texto reconocido."
            )

            # Guardar imagen de cada región
            nombre_archivo = (
                nombre.lower()
                .replace(" ", "_")
            )

            ruta_region = Path(
                f"diagnostico_{pagina_numero}_{indice}_{nombre_archivo}.png"
            )

            region.save(ruta_region)

            print(f"Imagen de región guardada: {ruta_region}")

    documento.close()
    
    

def ocr_imagenes_pagina(pagina, escala=3, conf_minima=40, psm=11, invertir=False):
    """
    Ejecuta OCR sobre las imágenes relevantes de una página.
    Recibe la página ya abierta para evitar abrir el PDF repetidamente.
    Devuelve líneas con coordenadas compatibles con line_blocks.
    """
    layout = extract_page_layout(pagina)
    resultados = []

    for indice, info in enumerate(layout.get("images", [])):

        ancho = info["x1"] - info["x0"]
        alto = info["y1"] - info["y0"]

        # Ignorar imágenes decorativas muy pequeñas.
        if ancho < 50 or alto < 50:
            continue

        rect = fitz.Rect(
            info["x0"], info["y0"],
            info["x1"], info["y1"]
        )

        pix = pagina.get_pixmap(
            matrix=fitz.Matrix(escala, escala),
            clip=rect,
            alpha=False
        )

        img = Image.open(
            io.BytesIO(pix.tobytes("png"))
        ).convert("L")

        img = ImageOps.autocontrast(img)

        if invertir:
            img = ImageOps.invert(img)

        datos = pytesseract.image_to_data(
            img,
            lang="spa+eng",
            config=f"--oem 3 --psm {psm}",
            output_type=pytesseract.Output.DICT,
        )

        lineas = {}

        for i, texto in enumerate(datos["text"]):

            texto = texto.strip()

            try:
                conf = float(datos["conf"][i])
            except (ValueError, TypeError):
                conf = -1

            if not texto or conf < conf_minima:
                continue

            clave = (
                datos["block_num"][i],
                datos["par_num"][i],
                datos["line_num"][i]
            )

            x0 = info["x0"] + datos["left"][i] / escala
            y0 = info["y0"] + datos["top"][i] / escala
            x1 = x0 + datos["width"][i] / escala
            y1 = y0 + datos["height"][i] / escala

            if clave not in lineas:
                lineas[clave] = {
                    "palabras": [],
                    "x0": x0,
                    "y0": y0,
                    "x1": x1,
                    "y1": y1,
                    "conf": []
                }

            linea = lineas[clave]

            linea["palabras"].append(texto)
            linea["conf"].append(conf)

            linea["x0"] = min(linea["x0"], x0)
            linea["y0"] = min(linea["y0"], y0)
            linea["x1"] = max(linea["x1"], x1)
            linea["y1"] = max(linea["y1"], y1)

        for linea in lineas.values():

            resultados.append({
                "text": " ".join(linea["palabras"]),
                "x0": linea["x0"],
                "y0": linea["y0"],
                "x1": linea["x1"],
                "y1": linea["y1"],
                "conf": sum(linea["conf"]) / len(linea["conf"]),
                "imagen": indice
            })

    return sorted(
        resultados,
        key=lambda r: (r["y0"], r["x0"])
    )


def ocr_imagen_completa(
    pagina_numero,
    escala=3,
    conf_minima=40,
    psm=11,
    invertir=False
):
    """
    Mantiene la interfaz anterior para poder ejecutar
    una sola pasada de OCR por número de página.
    """
    documento = fitz.open(PDF_PATH)

    try:
        pagina = documento[pagina_numero - 1]

        return ocr_imagenes_pagina(
            pagina,
            escala=escala,
            conf_minima=conf_minima,
            psm=psm,
            invertir=invertir
        )

    finally:
        documento.close()


def ocr_multipase(pagina_numero):
    """
    Ejecuta varias configuraciones de OCR sobre las imágenes
    de una página y elimina duplicados sin mezclar imágenes.
    """

    pasadas = [
        dict(escala=3, psm=11, invertir=False),
        dict(escala=3, psm=11, invertir=True),
        dict(escala=2, psm=6, invertir=False),
    ]

    documento = fitz.open(PDF_PATH)

    try:
        pagina = documento[pagina_numero - 1]

        todas = []

        for configuracion in pasadas:

            resultados = ocr_imagenes_pagina(
                pagina,
                **configuracion
            )

            todas.extend(resultados)

    finally:
        documento.close()

    # Priorizar las lecturas de mayor confianza.
    todas.sort(key=lambda r: -r["conf"])

    unicas = []

    for r in todas:

        cx = (r["x0"] + r["x1"]) / 2
        cy = (r["y0"] + r["y1"]) / 2

        duplicada = any(
            r["imagen"] == u["imagen"]
            and abs(
                cx - (u["x0"] + u["x1"]) / 2
            ) < 15
            and abs(
                cy - (u["y0"] + u["y1"]) / 2
            ) < 8
            for u in unicas
        )

        if not duplicada:
            unicas.append(r)

    return sorted(
        unicas,
        key=lambda r: (r["y0"], r["x0"])
    )



def ocr_multipase_desde_pagina(pagina):
    """
    Ejecuta varias configuraciones de OCR sobre una página
    ya abierta, sin volver a abrir el PDF.
    """

    pasadas = [
        dict(escala=3, psm=11, invertir=False),
        dict(escala=3, psm=11, invertir=True),
        dict(escala=2, psm=6, invertir=False),
    ]

    todas = []

    for configuracion in pasadas:

        resultados = ocr_imagenes_pagina(
            pagina,
            **configuracion
        )

        todas.extend(resultados)

    # Priorizar las lecturas de mayor confianza.
    todas.sort(key=lambda r: -r["conf"])

    unicas = []

    for r in todas:

        cx = (r["x0"] + r["x1"]) / 2
        cy = (r["y0"] + r["y1"]) / 2

        duplicada = any(
            r["imagen"] == u["imagen"]
            and abs(
                cx - (u["x0"] + u["x1"]) / 2
            ) < 15
            and abs(
                cy - (u["y0"] + u["y1"]) / 2
            ) < 8
            for u in unicas
        )

        if not duplicada:
            unicas.append(r)

    return sorted(
        unicas,
        key=lambda r: (r["y0"], r["x0"])
    )
    


def extraer_presentaciones_ocr(lineas):
    """Medidas tipo '50 ml', '50g', o número y unidad en líneas separadas."""
    correccion = {"mi": "ml", "gr": "g"}
    resultado = []

    for l in lineas:
        m = re.search(
            r"\b(\d{1,4}(?:[.,]\d+)?)\s*(ml|mi|gr|g|kg)\b",
            l["text"], re.IGNORECASE
        )
        if m:
            unidad = m.group(2).lower()
            resultado.append({
                "valor": f"{m.group(1)} {correccion.get(unidad, unidad)}",
                "x": (l["x0"] + l["x1"]) / 2,
                "y": l["y0"],
            })

    numeros = [l for l in lineas if re.fullmatch(r"\d{2,3}", l["text"].strip())]
    unidades = [l for l in lineas if re.fullmatch(r"(ml|mi)", l["text"].strip(), re.IGNORECASE)]

    for n in numeros:
        for u in unidades:
            cx_n = (n["x0"] + n["x1"]) / 2
            cx_u = (u["x0"] + u["x1"]) / 2
            if abs(cx_n - cx_u) < 30 and 0 <= u["y0"] - n["y1"] <= 20:
                resultado.append({
                    "valor": f"{n['text'].strip()} ml",
                    "x": cx_n,
                    "y": n["y0"],
                })

    return resultado


def lineas_ocr_utiles(lineas, conf_minima=80, largo_minimo=4):
    """Descarta el ruido: baja confianza, textos cortos o sin letras."""
    utiles = []
    for l in lineas:
        t = re.sub(r"\s+", " ", l["text"]).strip()
        if l["conf"] < conf_minima or len(t) < largo_minimo:
            continue
        if sum(c.isalpha() for c in t) / len(t) < 0.6:
            continue
        utiles.append({**l, "text": t})
    return utiles


def diagnosticar_bloques_texto():
    documento = fitz.open(PDF_PATH)

    for numero in range(25, 31):
        pagina = documento[numero - 1]
        layout = extract_page_layout(pagina)

        print("\n" + "=" * 70)
        print(f"DIAGNÓSTICO DE BLOQUES - PÁGINA {numero}")
        print("=" * 70)

        print("\n--- TEXT BLOCKS ---")
        for bloque in layout.get("text_blocks", []):
            print(bloque)

        print("\n--- LINE BLOCKS ---")
        for bloque in layout.get("line_blocks", []):
            print(bloque)

    documento.close()
    
    
    

def detectar_precio(texto):
    """Detecta importes monetarios sin confundir cualquier número con un precio."""
    texto = str(texto or "").strip()

    # En esta primera prueba exigimos al menos dos dígitos.
    if not re.search(r"\d{2,}", texto):
        return None

    texto_limpio = re.sub(r"(?i)\s|\$|ars", "", texto)

    if not re.fullmatch(r"[\d.,]+", texto_limpio):
        return None

    if "," in texto_limpio and "." in texto_limpio:
        if texto_limpio.rfind(",") > texto_limpio.rfind("."):
            texto_limpio = texto_limpio.replace(".", "").replace(",", ".")
        else:
            texto_limpio = texto_limpio.replace(",", "")
    elif "," in texto_limpio:
        texto_limpio = (
            texto_limpio.replace(",", ".")
            if re.search(r",\d{1,2}$", texto_limpio)
            else texto_limpio.replace(",", "")
        )
    elif "." in texto_limpio and not re.search(r"\.\d{1,2}$", texto_limpio):
        texto_limpio = texto_limpio.replace(".", "")

    try:
        return float(texto_limpio)
    except ValueError:
        return None




def analizar_pagina(pagina):
    bloques = pagina.get("layout_blocks", [])

    codigos = []
    precios = []
    presentaciones = []
    ofertas = []

    for bloque in bloques:
        texto = bloque.get("text", "").strip()

        if not texto:
            continue

        # Detectar códigos
        coincidencias = re.findall(
            r"\bCOD\.?\s*(\d{1,6})\b",
            texto,
            re.IGNORECASE
        )

        for codigo in coincidencias:
            codigos.append({
                **bloque,
                "valor": codigo
            })

        # Detectar precios
        precio = detectar_precio(texto)

        if precio is not None:
            precios.append({
                **bloque,
                "valor": precio
            })

        # Detectar presentaciones
        if re.search(
            r"\b\d+(?:[.,]\d+)?\s*(?:ML|L|G|KG|CAJA|PACK|UNIDAD|BOLSA)\b",
            texto,
            re.IGNORECASE
        ):
            presentaciones.append(bloque)

        # Detectar ofertas
        if re.search(r"\bOFERTA\b", texto, re.IGNORECASE):
            ofertas.append(bloque)

    imagenes = pagina.get("images", [])

    tiene_producto = bool(
        codigos
        and precios
        and imagenes
    )

    return {
        "tiene_producto": tiene_producto,
        "codigos": codigos,
        "precios": precios,
        "presentaciones": presentaciones,
        "ofertas": ofertas,
        "imagenes": imagenes
    }




def normalizar_ocr(texto):
    texto = texto.lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(
        caracter for caracter in texto
        if unicodedata.category(caracter) != "Mn"
    )
    return texto



def descripcion_ocr_por_posicion(pagina, x_codigo):
    imagenes = pagina.get("images", [])
    lineas_ocr = pagina.get("ocr_lines", [])

    if not imagenes or not lineas_ocr:
        return None

    # --------------------------------------------------
    # IDENTIFICAR LA IMAGEN DEL PRODUCTO
    # --------------------------------------------------

    imagenes_validas = []

    for indice, imagen in enumerate(imagenes):
        ancho = imagen["x1"] - imagen["x0"]
        alto = imagen["y1"] - imagen["y0"]

        if ancho >= 50 and alto >= 50:
            centro = (imagen["x0"] + imagen["x1"]) / 2

            imagenes_validas.append({
                "indice": indice,
                "centro": centro
            })

    if not imagenes_validas:
        return None

    imagen_cercana = min(
        imagenes_validas,
        key=lambda item: abs(item["centro"] - x_codigo)
    )

    distancia = abs(imagen_cercana["centro"] - x_codigo)

    if distancia > 120:
        return None

    indice_imagen = imagen_cercana["indice"]

    # --------------------------------------------------
    # PALABRAS Y EXPRESIONES DEL NOMBRE DEL PRODUCTO
    # --------------------------------------------------

    palabras_producto = [
        "gel micelar limpiador",
        "leche y tonico",
        "leche & tonico",
        "toallitas desmaquillantes",
        "toallitas micelares",
        "skin breathe",
        "rose care",
        "fluido",
        "anti-manchas",
        "anti manchas",
        "crema de noche",
        "crema facial de dia",
        "anti-arrugas",
        "anti arrugas",
        "mascarilla facial hidratante",
        "gel exfoliante",
        "reparadora",
        "hidratante",
        "facial",
        "desmaquillantes",
        "micelares"
    ]

    # --------------------------------------------------
    # RECOPILAR LÍNEAS OCR DE LA IMAGEN
    # --------------------------------------------------

    lineas_candidatas = []

    for linea in lineas_ocr:

        if linea.get("imagen") != indice_imagen:
            continue

        texto = linea.get("text", "").strip()
        confianza = linea.get("conf", 0)

        if not texto or confianza < 40:
            continue

        texto_normalizado = normalizar_ocr(texto)

        if any(
            normalizar_ocr(palabra) in texto_normalizado
            for palabra in palabras_producto
        ):
            lineas_candidatas.append(linea)

    if not lineas_candidatas:
        return None

    # --------------------------------------------------
    # PRIORIZAR LAS LÍNEAS CON NOMBRES MÁS COMPLETOS
    # --------------------------------------------------

    lineas_candidatas.sort(
        key=lambda linea: (
            linea["y0"],
            -linea.get("conf", 0)
        )
    )

    textos = []

    for linea in lineas_candidatas:
        texto = linea["text"].strip()

        if texto not in textos:
            textos.append(texto)

    return " ".join(textos)




def asociar_productos_dobles(pagina):
    """
    Detecta productos individuales o dobles mediante la posición
    de sus descripciones, códigos, presentaciones y precios.

    También contempla catálogos con varios productos por página,
    como las páginas de Simpli Crock.
    """

    lineas = pagina.get("line_blocks", [])
    productos = []

    # --------------------------------------------------
    # 1. Detectar encabezados de categorías Simpli Crock
    # --------------------------------------------------

    textos = [
        linea["text"].strip().upper()
        for linea in lineas
    ]

    categoria = None

    if "GATOS ADULTOS" in textos:
        categoria = "GATOS ADULTOS"

    elif "PERROS ADULTOS" in textos:
        categoria = "PERROS ADULTOS"

    elif "PERROS" in textos and "CACHORROS" in textos:
        categoria = "PERROS CACHORROS"

    elif "GATOS" in textos and "CACHORROS" in textos:
        categoria = "GATOS CACHORROS"
        

    # --------------------------------------------------
    # 2. Detectar múltiples productos Simpli Crock
    # --------------------------------------------------

    if categoria:

        codigos = []

        # Detectar todos los códigos
        for linea in lineas:

            texto = linea["text"].strip()

            coincidencia = re.search(
                r"\bC[oó]d\.?\s*(\d{1,6})\b",
                texto,
                re.IGNORECASE
            )

            if coincidencia:
                codigos.append({
                    "codigo": coincidencia.group(1),
                    "x": (linea["x0"] + linea["x1"]) / 2,
                    "y": linea["y0"]
                })

        print("Códigos detectados:", codigos)

        # Detectar líneas que contienen presentación y precio
        lineas_precios = []

        for linea in lineas:

            texto = linea["text"].strip()

            presentacion = re.search(
                r"\b\d+(?:[.,]\d+)?\s*K\b",
                texto,
                re.IGNORECASE
            )

            # Extraer directamente el precio de la línea
            coincidencia_precio = re.search(
                r"\$\s*([\d.]+,\d{2})",
                texto
            )

            if presentacion and coincidencia_precio:

                precio_texto = coincidencia_precio.group(1)

                precio = float(
                    precio_texto
                    .replace(".", "")
                    .replace(",", ".")
                )

                lineas_precios.append({
                    "presentacion": presentacion.group(0).strip(),
                    "precio": precio,
                    "x": (linea["x0"] + linea["x1"]) / 2,
                    "y": linea["y0"]
                })

        print("Líneas de precios detectadas:", lineas_precios)

        # Asociar cada código con su presentación y precio
        precios_utilizados = set()

        for codigo in codigos:

            candidatos = []

            for indice, linea_precio in enumerate(lineas_precios):

                if indice in precios_utilizados:
                    continue

                diferencia_y = (
                    linea_precio["y"] - codigo["y"]
                )

                diferencia_x = abs(
                    linea_precio["x"] - codigo["x"]
                )

                if (
                    0 <= diferencia_y <= 40
                    and diferencia_x < 160
                ):
                    candidatos.append((
                        diferencia_y + diferencia_x * 0.1,
                        indice
                    ))

            if not candidatos:
                continue

            _, indice = min(candidatos)

            linea_precio = lineas_precios[indice]
            precios_utilizados.add(indice)

            descripcion = f"SIMPLI CROCK {categoria}"

            productos.append({
                "nombre": descripcion,
                "descripcion": descripcion,
                "x": codigo["x"],
                "y": codigo["y"],
                "presentacion": linea_precio["presentacion"],
                "codigo": codigo["codigo"],
                "precio": linea_precio["precio"],
                "oferta": None
            })

        print("Productos Simpli Crock asociados:", len(productos))

        # Si encontramos los productos, devolverlos
        if len(productos) >= 2:
            return sorted(productos, key=lambda p: p["y"])

        # Si no se encontraron suficientes registros,
        # continuar con la lógica anterior.
        productos = []


    # ==========================================================
    # CASO 2: CATÁLOGOS CON MÚLTIPLES PRODUCTOS
    # ==========================================================

    codigos_multi = []
    precios_multi = []
    presentaciones_multi = []
    descripciones_multi = []

    for linea in lineas:

        texto = linea.get("text", "").strip()

        if not texto:
            continue

        centro_x = (linea["x0"] + linea["x1"]) / 2

        # Detectar códigos
        coincidencia = re.search(
            r"\bCOD\.?\s*(\d{1,6})\b",
            texto,
            re.IGNORECASE
        )

        if coincidencia:
            codigos_multi.append({
                "codigo": coincidencia.group(1),
                "x": centro_x,
                "y": linea["y0"]
            })
            continue

        # Detectar precios
        coincidencia = re.search(
            r"\$\s*([\d.]+,\d{2})",
            texto
        )

        if coincidencia:
            precio = float(
                coincidencia.group(1)
                .replace(".", "")
                .replace(",", ".")
            )

            precios_multi.append({
                "precio": precio,
                "x": centro_x,
                "y": linea["y0"]
            })
            continue

        # Detectar presentaciones CAJA X N
        coincidencia = re.search(
            r"\bCAJA\s*X\s*(\d+)\b",
            texto,
            re.IGNORECASE
        )

        if coincidencia:
            presentaciones_multi.append({
                "presentacion": f"CAJA X {coincidencia.group(1)}",
                "x": centro_x,
                "y": linea["y0"]
            })
            continue

        # Guardar posibles descripciones
        if len(texto) >= 8:
            descripciones_multi.append({
                "texto": texto,
                "x": centro_x,
                "y": linea["y0"]
            })

    # Activar únicamente cuando existen varios códigos
    # y al menos un precio y una presentación.
    if (
        len(codigos_multi) >= 2
        and len(precios_multi) >= 1
        and len(presentaciones_multi) >= 1
    ):

        productos_multi = []

        # Agrupar descripciones cercanas entre sí.
        grupos_descripcion = []

        for descripcion in sorted(
            descripciones_multi,
            key=lambda d: d["y"]
        ):

            grupo_encontrado = None

            for grupo in grupos_descripcion:

                ultimo = grupo[-1]

                if (
                    abs(descripcion["y"] - ultimo["y"]) < 35
                    and abs(descripcion["x"] - ultimo["x"]) < 120
                ):
                    grupo_encontrado = grupo
                    break

            if grupo_encontrado is not None:
                grupo_encontrado.append(descripcion)
            else:
                grupos_descripcion.append([descripcion])

        # Convertir cada grupo en una descripción.
        descripciones_agrupadas = []

        for grupo in grupos_descripcion:

            texto_grupo = " ".join(
                elemento["texto"]
                for elemento in grupo
            )

            descripciones_agrupadas.append({
                "texto": texto_grupo,
                "x": sum(e["x"] for e in grupo) / len(grupo),
                "y": sum(e["y"] for e in grupo) / len(grupo)
            })



        # --------------------------------------------------
        # PREPARAR OCR Y RELACIONAR CADA PRODUCTO CON SU IMAGEN
        # --------------------------------------------------

        imagenes = pagina.get("images", [])
        lineas_ocr = pagina.get("ocr_lines", [])

        # Palabras que pueden formar parte del nombre comercial.
        palabras_producto = re.compile(
            r"\b("
            r"GEL|EXFOLIANTE|MICELAR|MICELARES|LIMPIADOR|"
            r"LECHE|T[ÓO]NICO|ROSE|CARE|TOALLITAS|"
            r"DESMAQUILLANTES|SKIN|BREATHE|CELLULAR|"
            r"ANTI[- ]MANCHAS|FLUIDO|D[IÍ]A|CREMA|"
            r"NOCHE|REPARADORA|MASCARILLA|FACIAL|"
            r"HIDRATANTE|ANTI[- ]ARRUGAS"
            r")\b",
            re.IGNORECASE
        )

        # Frases publicitarias o informativas que no son el nombre.
        textos_genericos = [
            "BENEFICIOS CLAVE",
            "TODO TIPO DE PIEL",
            "CONTROLA LA OLEOSIDAD",
            "REMUEVE EL MAQUILLAJE",
            "CUIDA Y SUAVIZA TU PIEL",
            "A PRUEBA DE AGUA",
            "CON AGUA DE ROSAS",
            "AGUA DE ROSAS ORGANICA",
            "HIDRATACION INTENSIVA",
            "AYUDA A QUE LA PIEL",
            "CONTENIDO",
            "ACEITE DE ARGAN",
            "ACIDO HIALURONICO"
            "AGUA DE ROSAS ORGANICA Y ACIDO HIALURONICO",
            "AGUA DE ROSAS NATURAL CONCENTRADA",
            "VITAMINA E",
            "ACEITE DE ARGAN",
            "CALCIO",
            "CONTENIDO 1 MASCARILLA FACIAL",
            "TODO TIPO DE PIEL",
        ]


        def descripcion_desde_ocr(indice_imagen):

            lineas_validas = []
            textos_normalizados = set()

            for linea_ocr in lineas_ocr:

                if linea_ocr.get("imagen") != indice_imagen:
                    continue

                texto = linea_ocr.get("text", "").strip()
                confianza = linea_ocr.get("conf", 0)

                if not texto or confianza < 75:
                    continue

                texto_upper = texto.upper()
                texto_normalizado = normalizar_ocr(texto_upper)

                # Evitar una lectura incorrecta de la marca ROSE CARE.
                if re.search(r"\bPOSE\s+CARE\b", texto_upper):
                    continue

                # Descartar frases publicitarias e información secundaria.
                if any(
                    normalizar_ocr(generico) in texto_normalizado
                    for generico in textos_genericos
                ):
                    continue

                # Conservar solamente líneas relacionadas con nombres de productos.
                if not palabras_producto.search(texto_upper):
                    continue

                # Eliminar números sueltos, pero conservar medidas como 400 ML o 50 G.
                texto_limpio = re.sub(
                    r"\b\d+(?!\s*(?:ML|L|G|KG)\b)\b",
                    "",
                    texto_upper,
                    flags=re.IGNORECASE
                )

                # Eliminar caracteres que no aportan al nombre.
                texto_limpio = re.sub(
                    r"[^A-ZÁÉÍÓÚÜÑ0-9\s&-]",
                    " ",
                    texto_limpio
                )

                texto_limpio = re.sub(
                    r"\s+",
                    " ",
                    texto_limpio
                ).strip()

                # Quitar conectores que quedan al final de una línea.
                texto_limpio = re.sub(
                    r"\b(CON|CO|Y|DE|EL|LA)\s*$",
                    "",
                    texto_limpio
                ).strip()

                # Descartar líneas que no contienen palabras relevantes.
                if len(texto_limpio) < 4:
                    continue

                # Evitar duplicados.
                clave = normalizar_ocr(texto_limpio)

                if clave in textos_normalizados:
                    continue

                textos_normalizados.add(clave)

                lineas_validas.append({
                    "texto": texto_limpio,
                    "x0": linea_ocr.get("x0", 0),
                    "y0": linea_ocr.get("y0", 0),
                    "conf": confianza
                })

            if not lineas_validas:
                return ""

            # Mantener el orden de lectura de la imagen.
            lineas_validas.sort(
                key=lambda linea: (
                    linea["y0"],
                    linea["x0"]
                )
            )

            textos_finales = []

            for linea in lineas_validas:
                texto = linea["texto"]

                if texto not in textos_finales:
                    textos_finales.append(texto)

            return " ".join(textos_finales)


        def imagen_del_producto(x_producto):

            imagenes_validas = []

            for indice, imagen in enumerate(imagenes):

                x0 = imagen.get("x0", 0)
                x1 = imagen.get("x1", 0)
                y0 = imagen.get("y0", 0)
                y1 = imagen.get("y1", 0)

                ancho = x1 - x0
                alto = y1 - y0

                # Ignorar imágenes decorativas pequeñas.
                if ancho < 50 or alto < 50:
                    continue

                centro = (x0 + x1) / 2

                if x0 <= x_producto <= x1:
                    distancia = 0
                else:
                    distancia = abs(x_producto - centro)

                imagenes_validas.append({
                    "indice": indice,
                    "distancia": distancia
                })

            if not imagenes_validas:
                return None

            imagen_cercana = min(
                imagenes_validas,
                key=lambda imagen: imagen["distancia"]
            )

            # No asociar imágenes demasiado alejadas.
            if imagen_cercana["distancia"] > 120:
                return None

            return imagen_cercana["indice"]



        # Crear un producto por cada código.
        for codigo in codigos_multi:

            # Asociar precio por cercanía horizontal.
            if len(precios_multi) == 1:
                precio_asociado = precios_multi[0]["precio"]
            else:
                precio_asociado = min(
                    precios_multi,
                    key=lambda p: abs(p["x"] - codigo["x"])
                )["precio"]

            # Asociar presentación por cercanía horizontal.
            if len(presentaciones_multi) == 1:
                presentacion_asociada = (
                    presentaciones_multi[0]["presentacion"]
                )
            else:
                presentacion_asociada = min(
                    presentaciones_multi,
                    key=lambda p: abs(p["x"] - codigo["x"])
                )["presentacion"]


            # --------------------------------------------------
            # ASOCIAR DESCRIPCIÓN NATIVA Y OCR
            # --------------------------------------------------

            descripcion_asociada = ""

            # Primero buscamos una descripción nativa cercana
            # horizontalmente al código.
            if descripciones_agrupadas:

                grupo_cercano = min(
                    descripciones_agrupadas,
                    key=lambda d: abs(d["x"] - codigo["x"])
                )

                distancia = abs(
                    grupo_cercano["x"] - codigo["x"]
                )

                # Evitar compartir una descripción lejana
                # entre productos diferentes.
                if distancia <= 130:
                    descripcion_asociada = grupo_cercano["texto"]

            # Identificar la imagen correspondiente al código.
            indice_imagen = imagen_del_producto(codigo["x"])

            # Intentar obtener una descripción desde esa imagen.
            descripcion_ocr = ""

            if indice_imagen is not None:
                descripcion_ocr = descripcion_desde_ocr(
                    indice_imagen
                )

            # El OCR tiene prioridad cuando encontró un nombre
            # comercial reconocible para esa imagen.
            if descripcion_ocr:
                descripcion_asociada = descripcion_ocr


            # Caso especial: dos variantes dentro de una
            # misma descripción, como Iluminadora y Regeneradora.
            descripcion_upper = descripcion_asociada.upper()

            if (
                "ILUMINADORA" in descripcion_upper
                and "REGENERADORA" in descripcion_upper
                and len(codigos_multi) == 2
            ):

                base = re.split(
                    r"\bILUMINADORA\b",
                    descripcion_asociada,
                    maxsplit=1,
                    flags=re.IGNORECASE
                )[0].strip()

                if codigo["codigo"] == codigos_multi[0]["codigo"]:
                    descripcion_asociada = (
                        f"{base} Iluminadora"
                    )
                else:
                    descripcion_asociada = (
                        f"{base} Regeneradora"
                    )

            # Extraer ML, L, G o KG de la descripción.
            presentacion_medida = None

            coincidencia_medida = re.search(
                r"\b\d+(?:[.,]\d+)?\s*(?:ML|L|G|KG)\b",
                descripcion_asociada,
                re.IGNORECASE
            )

            if coincidencia_medida:

                presentacion_medida = (
                    coincidencia_medida.group(0).strip()
                )

                descripcion_asociada = (
                    descripcion_asociada[
                        :coincidencia_medida.start()
                    ].strip()
                )

            if presentacion_medida:
                descripcion_asociada = (
                    descripcion_asociada
                    + " "
                    + presentacion_medida
                ).strip()

            productos_multi.append({
                "nombre": descripcion_asociada,
                "descripcion": descripcion_asociada,
                "x": codigo["x"],
                "y": codigo["y"],
                "presentacion": presentacion_asociada,
                "codigo": codigo["codigo"],
                "precio": precio_asociado,
                "oferta": None
            })

        return sorted(
            productos_multi,
            key=lambda p: p["x"]
        )



    # ==========================================================
    # CASO 3: PRODUCTO INDIVIDUAL CON PRESENTACIÓN CAJA X N
    # ==========================================================

    lineas = pagina.get("line_blocks", [])
    bloques_texto = pagina.get("text_blocks", [])
    imagenes = pagina.get("images", [])

    codigos_caja = []
    precios_caja = []
    presentaciones_caja = []

    for linea in lineas:

        texto = linea.get("text", "").strip()

        if not texto:
            continue

        # Detectar código
        coincidencia_codigo = re.search(
            r"\bCOD\.?\s*(\d{1,6})\b",
            texto,
            re.IGNORECASE
        )

        if coincidencia_codigo:
            codigos_caja.append({
                **linea,
                "valor": coincidencia_codigo.group(1)
            })

        # Detectar precio
        coincidencia_precio = re.search(
            r"\$\s*([\d.]+,\d{2})",
            texto
        )

        if coincidencia_precio:
            precio = float(
                coincidencia_precio.group(1)
                .replace(".", "")
                .replace(",", ".")
            )

            precios_caja.append({
                **linea,
                "valor": precio
            })

        # Detectar presentación CAJA X N
        coincidencia_presentacion = re.search(
            r"\bCAJA\s*X\s*(\d+)\b",
            texto,
            re.IGNORECASE
        )

        if coincidencia_presentacion:
            presentaciones_caja.append({
                **linea,
                "valor": f"CAJA X {coincidencia_presentacion.group(1)}"
            })

    # Validar que sea exactamente un producto individual
    if (
        len(codigos_caja) == 1
        and len(precios_caja) == 1
        and len(presentaciones_caja) == 1
        and len(imagenes) == 1
    ):

        # ------------------------------------------------------
        # EXTRAER NOMBRE Y DESCRIPCIÓN DESDE LOS BLOQUES DE TEXTO
        # ------------------------------------------------------

        fuente_descripciones = bloques_texto if bloques_texto else lineas

        descripciones = []

        for bloque in fuente_descripciones:

            texto = bloque.get("text", "").strip()

            if not texto:
                continue

            # Ignorar códigos, precios y presentaciones
            if re.search(r"\bCOD\.?\s*\d+", texto, re.IGNORECASE):
                continue

            if re.search(r"\$\s*[\d.]+,\d{2}", texto):
                continue

            if re.search(r"\bCAJA\s*X\s*\d+\b", texto, re.IGNORECASE):
                continue

            descripciones.append({
                **bloque,
                "texto_limpio": re.sub(r"\s+", " ", texto)
            })

        # Ordenar los textos por posición vertical y horizontal
        descripciones.sort(
            key=lambda bloque: (
                bloque.get("y0", 0),
                bloque.get("x0", 0)
            )
        )

        # Unir los textos descriptivos encontrados
        descripcion_producto = " ".join(
            bloque["texto_limpio"]
            for bloque in descripciones
        ).strip()

        # El bloque con mayor tamaño de fuente será el nombre
        nombre_producto = ""

        if descripciones:
            bloque_principal = max(
                descripciones,
                key=lambda bloque: bloque.get("font_size", 0)
            )

            nombre_producto = bloque_principal["texto_limpio"]

        productos = [{
            "nombre": nombre_producto,
            "descripcion": descripcion_producto,
            "x": imagenes[0]["x0"],
            "y": imagenes[0]["y0"],
            "presentacion": presentaciones_caja[0]["valor"],
            "codigo": codigos_caja[0]["valor"],
            "precio": precios_caja[0]["valor"],
            "oferta": None
        }]

        return productos



    # --------------------------------------------------
    # 3. Detectar productos dobles conocidos (Agree)
    # --------------------------------------------------

    for linea in lineas:

        texto = linea["text"].strip()
        texto_upper = texto.upper()

        if texto_upper in ("SHAMPOO", "ACONDICIONADOR"):

            productos.append({
                "nombre": texto,
                "descripcion": texto,
                "x": (linea["x0"] + linea["x1"]) / 2,
                "y": linea["y0"],
                "presentacion": None,
                "codigo": None,
                "precio": None,
                "oferta": None
            })

    # --------------------------------------------------
    # 4. Detectar productos individuales
    # --------------------------------------------------

    if not productos:

        for linea in lineas:

            texto = linea["text"].strip()
            texto_upper = texto.upper()

            if re.search(r"\bCOD\.?\s*\d+", texto_upper):
                continue

            if detectar_precio(texto) is not None:
                continue

            if re.search(r"\bOFERTA\b", texto_upper):
                continue

            if len(texto) >= 8:

                coincidencia_presentacion = re.search(
                    r"\b\d+(?:[.,]\d+)?\s*(?:ML|L|G|KG)\b",
                    texto_upper
                )

                descripcion = texto
                presentacion = None

                if coincidencia_presentacion:

                    presentacion = texto[
                        coincidencia_presentacion.start():
                        coincidencia_presentacion.end()
                    ].strip()

                    descripcion = (
                        texto[:coincidencia_presentacion.start()]
                        .strip()
                    )

                if not descripcion:
                    continue

                productos.append({
                    "nombre": descripcion,
                    "descripcion": descripcion,
                    "x": (linea["x0"] + linea["x1"]) / 2,
                    "y": linea["y0"],
                    "presentacion": presentacion,
                    "codigo": None,
                    "precio": None,
                    "oferta": None
                })

                break

    # --------------------------------------------------
    # 5. Asociar presentaciones
    # --------------------------------------------------

    for producto in productos:

        if producto["presentacion"]:
            continue

        for linea in lineas:

            texto = linea["text"].strip()

            coincidencia = re.search(
                r"\b\d+(?:[.,]\d+)?\s*(?:ML|L|G|KG)\b",
                texto,
                re.IGNORECASE
            )

            if coincidencia:

                centro_x = (linea["x0"] + linea["x1"]) / 2

                if (
                    abs(linea["y0"] - producto["y"]) < 120
                    and abs(centro_x - producto["x"]) < 180
                ):
                    producto["presentacion"] = (
                        coincidencia.group(0).strip()
                    )
                    break

    # --------------------------------------------------
    # 6. Asociar códigos por posición
    # --------------------------------------------------

    codigos = []

    for linea in lineas:

        coincidencia = re.search(
            r"\bCOD\.?\s*(\d{1,6})\b",
            linea["text"],
            re.IGNORECASE
        )

        if coincidencia:

            codigos.append({
                "codigo": coincidencia.group(1),
                "x": (linea["x0"] + linea["x1"]) / 2
            })

    for producto in productos:

        if len(productos) == 1 and len(codigos) == 1:
            producto["codigo"] = codigos[0]["codigo"]

        else:

            candidatos = sorted(
                codigos,
                key=lambda c: abs(c["x"] - producto["x"])
            )

            if candidatos and abs(
                candidatos[0]["x"] - producto["x"]
            ) < 180:

                producto["codigo"] = candidatos[0]["codigo"]

    # --------------------------------------------------
    # 7. Asociar precios
    # --------------------------------------------------

    precios = []

    for linea in lineas:

        precio = detectar_precio(linea["text"])

        if precio is not None:
            precios.append(precio)

    if len(productos) == 1 and len(precios) == 1:

        productos[0]["precio"] = precios[0]

    elif len(productos) == 2 and len(precios) == 1:

        for producto in productos:
            producto["precio"] = precios[0]

    elif len(productos) == len(precios):

        for producto, precio in zip(
            sorted(productos, key=lambda p: p["x"]),
            precios
        ):
            producto["precio"] = precio

    # --------------------------------------------------
    # 8. Detectar ofertas
    # --------------------------------------------------

    for linea in lineas:

        texto = linea["text"].strip()

        if re.search(r"\bOFERTA\b", texto, re.IGNORECASE):

            for producto in productos:
                producto["oferta"] = texto

    return sorted(productos, key=lambda p: p["x"])


def extraer_registros_bloque(texto):
    """
    Extrae varios registros de productos cuando código,
    presentación y precio aparecen dentro del mismo bloque.
    """
    registros = []

    patron = re.compile(
        r"C[oó]d\.?\s*(\d{1,6})"
        r"\s*([\s\S]*?)"
        r"(\d+(?:[.,]\d{3})*[.,]\d{2})",
        re.IGNORECASE
    )

    for coincidencia in patron.finditer(texto or ""):
        codigo = coincidencia.group(1)
        detalle = coincidencia.group(2).strip()
        precio_texto = coincidencia.group(3)

        precio = detectar_precio(precio_texto)

        if precio is None:
            continue

        # Intentamos identificar el peso o presentación.
        presentacion = re.search(
            r"(\d+(?:[.,]\d+)?\s*(?:K|KG|G|ML|L))",
            detalle,
            re.IGNORECASE
        )

        registros.append({
            "codigo": codigo,
            "presentacion": (
                presentacion.group(1).strip()
                if presentacion else None
            ),
            "detalle": detalle,
            "precio": precio
        })

    return registros



def guardar_pagina_visual(pdf_path, numero_pagina):
    documento = fitz.open(pdf_path)

    pagina = documento[numero_pagina - 1]

    pix = pagina.get_pixmap(
        matrix=fitz.Matrix(1.5, 1.5),
        alpha=False
    )

    salida = f"diagnostico_pagina_{numero_pagina}.png"
    pix.save(salida)

    documento.close()

    print(f"Imagen guardada: {salida}")




def main():
    if not PDF_PATH.exists():
        print(f"No se encontró el PDF: {PDF_PATH}")
        return

    guardar_pagina_visual(PDF_PATH, 18)

    print("Procesando PDF...")
    extraccion = extract_pdf(str(PDF_PATH))

    paginas = extraccion.get("pages", [])

    print(f"Total de páginas del PDF: {len(paginas)}")
    print(f"Analizando páginas {PAGINA_INICIAL} a {PAGINA_FINAL}.\n")

    encontradas = 0

    for pagina in paginas:

        numero = pagina.get("page")

        if not isinstance(numero, int):
            continue

        if not PAGINA_INICIAL <= numero <= PAGINA_FINAL:
            continue

        layout = pagina.get("layout_blocks", [])
        bloques_pdf = pagina.get("blocks", [])
        lineas = pagina.get("line_blocks", [])

        print("\n" + "=" * 65)
        print(f"REVISANDO PÁGINA {numero}")
        print("=" * 65)

        print("Método:", pagina.get("extraction_method"))
        print("Tiene texto:", pagina.get("has_text"))
        print("Bloques de layout:", len(layout))
        print("Bloques PDF:", len(bloques_pdf))
        print("Imágenes:", len(pagina.get("images", [])))

        # --------------------------------------------------
        # LÍNEAS INDIVIDUALES
        # --------------------------------------------------

        print("\n--- LÍNEAS INDIVIDUALES ---")

        for linea in lineas:
            print(
                f"X0={linea['x0']:.1f} | "
                f"Y0={linea['y0']:.1f} | "
                f"X1={linea['x1']:.1f} | "
                f"Y1={linea['y1']:.1f} | "
                f"TEXTO={linea['text']!r}"
            )

        # --------------------------------------------------
        # TEXTO COMPLETO
        # --------------------------------------------------

        print("\n--- TEXTO COMPLETO DE LA PÁGINA ---")
        print(pagina.get("text", "")[:2500])

        # --------------------------------------------------
        # BLOQUES DE LAYOUT
        # --------------------------------------------------

        print("\n--- BLOQUES DE LAYOUT ---")

        for bloque in layout[:30]:
            print(
                f"X0={bloque.get('x0', 0):.1f} | "
                f"Y0={bloque.get('y0', 0):.1f} | "
                f"X1={bloque.get('x1', 0):.1f} | "
                f"Y1={bloque.get('y1', 0):.1f} | "
                f"TEXTO={bloque.get('text', '')!r}"
            )

        # --------------------------------------------------
        # ANALIZAR PÁGINA
        # --------------------------------------------------

        resultado = analizar_pagina(pagina)

        # --------------------------------------------------
        # OCR COMPLEMENTARIO DE IMÁGENES
        # --------------------------------------------------

        pagina["ocr_lines"] = []

        if pagina.get("images"):

            documento_ocr = fitz.open(PDF_PATH)

            try:
                pagina_pdf = documento_ocr[numero - 1]

                pagina["ocr_lines"] = ocr_multipase_desde_pagina(
                    pagina_pdf
                )

            finally:
                documento_ocr.close()


        print("\n--- DATOS DE LAS IMÁGENES ---")

        for indice, imagen in enumerate(pagina.get("images", [])):
            print(f"Imagen {indice}:")
            print(imagen)
            
            
        # --------------------------------------------------
        # MOSTRAR OCR INCORPORADO
        # --------------------------------------------------

        print("\n--- OCR INCORPORADO A LA PÁGINA ---")

        if pagina["ocr_lines"]:

            for linea in pagina["ocr_lines"]:
                print({
                    "imagen": linea["imagen"],
                    "texto": linea["text"],
                    "x0": round(linea["x0"], 1),
                    "y0": round(linea["y0"], 1),
                    "conf": round(linea["conf"], 1)
                })

        else:
            print("No se obtuvo texto mediante OCR.")


        # --------------------------------------------------
        # PRUEBA DE DESCRIPCIONES OCR POR PRODUCTO
        # --------------------------------------------------

        print("\n--- PRUEBA DE DESCRIPCIONES OCR POR PRODUCTO ---")

        codigos_prueba = {
            31: [191, 540],
            32: [124, 570],
            33: [201, 550],
            34: [175, 560],
            35: [166, 592],
        }

        for x_codigo in codigos_prueba.get(numero, []):

            print("\n" + "-" * 55)
            print(f"CÓDIGO UBICADO EN X={x_codigo}")

            # Obtener descripción detectada
            descripcion = descripcion_ocr_por_posicion(
                pagina,
                x_codigo
            )

            print(f"DESCRIPCIÓN OCR: {descripcion}")

            # Buscar imagen correspondiente
            imagenes_validas = []

            for indice, img in enumerate(pagina.get("images", [])):

                ancho = img["x1"] - img["x0"]
                alto = img["y1"] - img["y0"]

                if ancho >= 50 and alto >= 50:

                    centro = (img["x0"] + img["x1"]) / 2

                    imagenes_validas.append({
                        "indice": indice,
                        "centro": centro
                    })

            if not imagenes_validas:
                print("No hay imágenes válidas en esta página.")
                continue

            imagen_cercana = min(
                imagenes_validas,
                key=lambda item: abs(item["centro"] - x_codigo)
            )

            distancia = abs(
                imagen_cercana["centro"] - x_codigo
            )

            print(f"IMAGEN ASIGNADA: {imagen_cercana['indice']}")
            print(f"CENTRO DE IMAGEN: {imagen_cercana['centro']:.1f}")
            print(f"DISTANCIA: {distancia:.1f}")

            if distancia > 120:
                print("No se asigna imagen: está demasiado lejos.")
                continue

            indice_imagen = imagen_cercana["indice"]

            # Mostrar TODAS las líneas OCR de esa imagen
            print("\n--- TODAS LAS LÍNEAS OCR DE ESTA IMAGEN ---")

            lineas_imagen = [
                linea
                for linea in pagina.get("ocr_lines", [])
                if linea.get("imagen") == indice_imagen
            ]

            lineas_imagen.sort(
                key=lambda linea: (linea["y0"], linea["x0"])
            )

            if not lineas_imagen:
                print("No hay líneas OCR para esta imagen.")

            for linea in lineas_imagen:
                print(
                    f"Y0={linea['y0']:.1f} | "
                    f"X0={linea['x0']:.1f} | "
                    f"CONF={linea['conf']:.1f} | "
                    f"TEXTO={linea['text']!r}"
                )



        # --------------------------------------------------
        # ASOCIAR PRODUCTOS
        # --------------------------------------------------

        print("\n--- PRODUCTOS ASOCIADOS ---")

        productos_asociados = asociar_productos_dobles(pagina)

        for producto in productos_asociados:
            print(producto)

        # --------------------------------------------------
        # EXTRAER REGISTROS DE LOS BLOQUES
        # --------------------------------------------------

        print("\nREGISTROS ENCONTRADOS DENTRO DE BLOQUES:")

        for bloque in layout:
            registros = extraer_registros_bloque(
                bloque.get("text", "")
            )

            for registro in registros:
                print(registro)

        # --------------------------------------------------
        # RESUMEN DE PRODUCTOS
        # --------------------------------------------------

        if not resultado["tiene_producto"]:
            continue

        encontradas += 1

        print("\n" + "=" * 65)
        print(f"PÁGINA {numero} — POSIBLE PRODUCTO")
        print("=" * 65)

        print("\nCÓDIGOS:")

        for bloque in resultado["codigos"]:
            print(
                f"  {bloque['text']} | "
                f"X: {bloque['x0']:.1f} | Y: {bloque['y0']:.1f}"
            )

        print("\nPRECIOS:")

        for bloque in resultado["precios"]:
            print(
                f"  {bloque['text']} = {bloque['valor']} | "
                f"X: {bloque['x0']:.1f} | Y: {bloque['y0']:.1f}"
            )

        print("\nPRESENTACIONES:")

        for bloque in resultado["presentaciones"]:
            print(
                f"  {bloque['text']} | "
                f"X: {bloque['x0']:.1f} | Y: {bloque['y0']:.1f}"
            )

        print(f"\nImágenes detectadas: {len(resultado['imagenes'])}")
        print()

    print("=" * 65)
    print(f"Páginas con posibles productos: {encontradas}")
    print("Diagnóstico finalizado.")


if __name__ == "__main__":
    main()