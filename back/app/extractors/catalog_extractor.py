import re
import fitz
import io
import unicodedata
import pytesseract

from PIL import Image, ImageOps

from app.extractors.pdf_extractor import extract_page_layout


def normalizar_ocr(texto):
    """
    Normaliza texto reconocido por OCR:
    minúsculas, sin acentos y espacios uniformes.
    """
    texto = str(texto or "").strip().lower()

    texto = unicodedata.normalize("NFD", texto)

    texto = "".join(
        caracter
        for caracter in texto
        if unicodedata.category(caracter) != "Mn"
    )

    return re.sub(r"\s+", " ", texto)



def detectar_precio(texto):
    """Detecta importes monetarios sin confundir cualquier número con un precio."""
    texto = str(texto or "").strip()

    # Exigir al menos dos dígitos.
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




def detectar_codigos(lineas, palabras_pdf=None):
    """Detecta códigos de producto usando las coordenadas del PDF."""

    codigos = []

    print(
        "[DEBUG DETECTAR CODIGOS]",
        "palabras_pdf:",
        len(palabras_pdf) if palabras_pdf else 0,
        "891:",
        [
            p[:5] for p in (palabras_pdf or [])
            if str(p[4]).strip() == "891"
        ]
    )

    if palabras_pdf:
        for palabra in palabras_pdf:

            x0, y0, x1, y1, texto = palabra[:5]

            texto = texto.strip()

            # Los códigos deben ser números de 2 a 6 dígitos.
            if not re.fullmatch(r"\d{1,6}", texto):
                continue

            # Columnas exclusivas de códigos.
            columna_izquierda = 40 <= x0 <= 60
            columna_derecha = 320 <= x0 <= 340

            if not (columna_izquierda or columna_derecha):
                continue

            if texto == "891":
                print("\n[DEBUG UBICACION 891]")
                for p in palabras_pdf:
                    if abs(p[1] - y0) <= 15:
                        print(
                            f"X={p[0]:.1f} Y={p[1]:.1f} "
                            f"X1={p[2]:.1f} TEXTO={p[4]}"
                        )

            # Evitar encabezados.
            if y0 < 150:
                continue

            codigos.append({
                "valor": texto,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "text": texto
            })

        return codigos

    # Mantener compatibilidad con otros documentos.
    for linea in lineas:
        texto = linea.get("text", "").strip()

        coincidencias = re.finditer(
            r"\bCOD\.?\s*(\d{1,6})\b",
            texto,
            re.IGNORECASE
        )

        for coincidencia in coincidencias:
            codigos.append({
                "valor": coincidencia.group(1),
                "x0": linea.get("x0", 0),
                "y0": linea.get("y0", 0),
                "x1": linea.get("x1", 0),
                "y1": linea.get("y1", 0),
                "text": texto
            })

    return codigos






def detectar_precios(lineas, palabras_pdf=None):
    """Detecta importes monetarios y conserva sus coordenadas exactas."""

    precios = []

    patron = re.compile(
        r"(?<!\w)"
        r"(?:\$\s*)?"
        r"(?:"
        r"\d{1,3}(?:[.,]\d{3})+[.,]\d{2,3}"
        r"|"
        r"\d{4,}[.,]\d{2,3}"
        r"|"
        r"\d{1,3}[.,]\d{2,3}"
        r")"
        r"(?!\w)"
    )

    for linea in lineas:

        texto = linea.get("text", "").strip()

        if not texto:
            continue

        for coincidencia in patron.finditer(texto):

            texto_precio = coincidencia.group(0).strip()

            precio = detectar_precio(texto_precio)

            if precio is None:
                continue

            antes = texto[:coincidencia.start()].strip()

            if re.search(
                r"(?:COD|CÓD|CODIGO|CÓDIGO)\s*\.?\s*$",
                antes,
                re.IGNORECASE
            ):
                continue

            coordenadas = None

            if palabras_pdf:
                for palabra in palabras_pdf:

                    x0, y0, x1, y1, texto_palabra = palabra[:5]

                    if texto_palabra.strip() == texto_precio:
                        if (
                            abs(y0 - linea.get("y0", 0)) < 2
                            and abs(x1 - linea.get("x1", 0)) < 2
                        ):
                            coordenadas = (x0, y0, x1, y1)
                            break

            if coordenadas:
                x0, y0, x1, y1 = coordenadas
            else:
                x0 = linea.get("x0", 0)
                y0 = linea.get("y0", 0)
                x1 = linea.get("x1", 0)
                y1 = linea.get("y1", 0)

            precios.append({
                "valor": precio,
                "texto_original": texto_precio,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "text": texto
            })

    return precios




def detectar_presentaciones(lineas):
    """Detecta presentaciones y conserva sus coordenadas."""
    presentaciones = []

    patron = re.compile(
        r"\b("
        r"CAJA\s*X\s*\d+"
        r"|PACK\s*X?\s*\d+"
        r"|SET\s*X?\s*\d+"
        r"|\d+(?:[.,]\d+)?\s*(?:ML|M[L1]|L|GR|G|KG|K)"
        r")\b",
        re.IGNORECASE
    )

    for linea in lineas:
        texto = linea.get("text", "").strip()

        if not texto:
            continue

        for coincidencia in patron.finditer(texto):
            valor = re.sub(
                r"\s+",
                " ",
                coincidencia.group(0)
            ).strip().upper()

            # Normalizar errores frecuentes del OCR.
            valor = re.sub(r"\bGR\b", "G", valor)
            valor = re.sub(r"\bM[L1]\b", "ML", valor)
            valor = re.sub(r"\bK\b", "KG", valor)

            presentaciones.append({
                "valor": valor,
                "x0": linea.get("x0", 0),
                "y0": linea.get("y0", 0),
                "x1": linea.get("x1", 0),
                "y1": linea.get("y1", 0),
                "text": texto
            })

    return presentaciones




def detectar_ofertas(lineas):
    """Detecta menciones de ofertas y conserva su ubicación."""
    ofertas = []

    for linea in lineas:
        texto = linea.get("text", "").strip()

        if not texto:
            continue

        coincidencias = re.finditer(
            r"\bOFERTA\b",
            texto,
            re.IGNORECASE
        )

        for coincidencia in coincidencias:
            ofertas.append({
                "valor": coincidencia.group(0).upper(),
                "x0": linea.get("x0", 0),
                "y0": linea.get("y0", 0),
                "x1": linea.get("x1", 0),
                "y1": linea.get("y1", 0),
                "text": texto
            })

    return ofertas




def detectar_regiones_verticales(imagen, ancho_minimo=20, alto_minimo=45):
    """
    Detecta regiones que podrían contener texto impreso verticalmente.

    Analiza proyecciones en X e Y para evitar recortar franjas
    que ocupen innecesariamente toda la imagen.

    Utiliza exclusivamente Pillow.
    """

    mascara = imagen.point(
        lambda pixel: 255 if pixel < 150 else 0
    )

    ancho, alto = imagen.size

    def agrupar_intervalos(valores, umbral, minimo, separacion=3):
        """
        Agrupa posiciones consecutivas que superan un umbral.
        También une pequeños espacios entre grupos.
        """

        intervalos = []
        inicio = None
        ultimo_activo = None

        for posicion, cantidad in enumerate(valores):

            if cantidad > umbral:

                if inicio is None:
                    inicio = posicion

                ultimo_activo = posicion

            elif inicio is not None:

                if posicion - ultimo_activo > separacion:
                    if ultimo_activo + 1 - inicio >= minimo:
                        intervalos.append((inicio, ultimo_activo + 1))

                    inicio = None
                    ultimo_activo = None

        if inicio is not None:
            if ultimo_activo + 1 - inicio >= minimo:
                intervalos.append((inicio, ultimo_activo + 1))

        return intervalos

    # ---------------------------------------------------------
    # 1. Proyección horizontal: detectar franjas candidatas X.
    # ---------------------------------------------------------

    proyeccion_x = []

    for x in range(ancho):

        columna = mascara.crop(
            (x, 0, x + 1, alto)
        )

        cantidad = columna.histogram()[255]
        proyeccion_x.append(cantidad)

    umbral_x = max(3, int(alto * 0.003))

    franjas = agrupar_intervalos(
        proyeccion_x,
        umbral_x,
        ancho_minimo,
        separacion=4
    )
    
    print(
        f"\n[VERTICAL] Imagen: {ancho}x{alto} | "
        f"Umbral X: {umbral_x} | "
        f"Franjas detectadas: {len(franjas)}"
    )

    for indice, (x0, x1) in enumerate(franjas):
        print(
            f"[VERTICAL] Franja {indice}: "
            f"X={x0}-{x1} | Ancho={x1 - x0}"
        )

    recortes = []

    # ---------------------------------------------------------
    # 2. Dentro de cada franja, detectar segmentos en Y.
    # ---------------------------------------------------------

    for x0, x1 in franjas:

        ancho_franja = x1 - x0

        # Evitar franjas excesivamente anchas.
        if ancho_franja > ancho * 0.40:
            continue

        franja = mascara.crop(
            (x0, 0, x1, alto)
        )

        proyeccion_y = []

        for y in range(alto):

            fila = franja.crop(
                (0, y, ancho_franja, y + 1)
            )

            cantidad = fila.histogram()[255]
            proyeccion_y.append(cantidad)

        umbral_y = max(
            2,
            int(ancho_franja * 0.025)
        )

        segmentos_y = agrupar_intervalos(
            proyeccion_y,
            umbral_y,
            alto_minimo,
            separacion=5
        )

        print(
            f"[VERTICAL] Franja X={x0}-{x1} | "
            f"Umbral Y={umbral_y} | "
            f"Segmentos: {len(segmentos_y)}"
        )

        for indice, (y0, y1) in enumerate(segmentos_y):
            print(
                f"[VERTICAL] Segmento {indice}: "
                f"Y={y0}-{y1} | "
                f"Ancho={ancho_franja} | "
                f"Alto={y1 - y0}"
            )

        for y0, y1 in segmentos_y:

            ancho_region = ancho_franja
            alto_region = y1 - y0

            if alto_region < alto_minimo:
                continue

            # El texto vertical debe tener mayor altura que ancho.
            if ancho_region >= alto_region:
                continue

            # Evitar regiones demasiado grandes.
            if ancho_region * alto_region > ancho * alto * 0.25:
                continue

            recorte = imagen.crop(
                (x0, y0, x1, y1)
            )

            recortes.append({
                "imagen": recorte,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1
            })

    return recortes



def ocr_imagenes_pagina(
    pagina,
    escala=3,
    conf_minima=40,
    psm=11,
    invertir=False,
    layout=None,
    rotaciones=(0,),
    detectar_vertical=True
):
    """
    Ejecuta OCR sobre las imágenes de una página PDF.

    Mantiene el OCR normal y agrega una pasada complementaria
    sobre regiones estrechas y altas, rotadas 90 y 270 grados.

    Todas las coordenadas se devuelven en el sistema original
    del PDF.
    """

    if layout is None:
        layout = extract_page_layout(pagina)

    resultados = []

    for indice, info in enumerate(layout.get("images", [])):

        ancho = info["x1"] - info["x0"]
        alto = info["y1"] - info["y0"]

        if ancho < 50 or alto < 50:
            continue

        rect = fitz.Rect(
            info["x0"],
            info["y0"],
            info["x1"],
            info["y1"]
        )

        pix = pagina.get_pixmap(
            matrix=fitz.Matrix(escala, escala),
            clip=rect,
            alpha=False
        )

        img_original = Image.open(
            io.BytesIO(pix.tobytes("png"))
        ).convert("L")

        img_original = ImageOps.autocontrast(img_original)

        if invertir:
            img_original = ImageOps.invert(img_original)

        ancho_original, alto_original = img_original.size


        def procesar_ocr(
            img,
            rotacion,
            origen_x=0,
            origen_y=0,
            ancho_base=None,
            alto_base=None,
            regional=False
        ):

            datos = pytesseract.image_to_data(
                img,
                lang="spa+eng",
                config=f"--oem 3 --psm {psm}",
                output_type=pytesseract.Output.DICT
            )

            # Dimensiones de la imagen ANTES de rotarla.
            # En OCR regional corresponden al recorte.
            if ancho_base is None:
                ancho_base = ancho_original

            if alto_base is None:
                alto_base = alto_original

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

                left = datos["left"][i]
                top = datos["top"][i]
                width = datos["width"][i]
                height = datos["height"][i]

                if rotacion == 0:
                    x0_px = left
                    y0_px = top
                    x1_px = left + width
                    y1_px = top + height

                elif rotacion == 90:
                    x0_px = ancho_base - (top + height)
                    y0_px = left
                    x1_px = ancho_base - top
                    y1_px = left + width

                elif rotacion == 270:
                    x0_px = top
                    y0_px = alto_base - (left + width)
                    x1_px = top + height
                    y1_px = alto_base - left

                else:
                    continue

                # Desplazar desde el recorte hasta la imagen original.
                x0_px += origen_x
                x1_px += origen_x
                y0_px += origen_y
                y1_px += origen_y

                x0 = info["x0"] + x0_px / escala
                y0 = info["y0"] + y0_px / escala
                x1 = info["x0"] + x1_px / escala
                y1 = info["y0"] + y1_px / escala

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
                    "conf": (
                        sum(linea["conf"]) /
                        len(linea["conf"])
                    ),
                    "imagen": indice,
                    "rotacion": rotacion,
                    "origen": "regional" if regional else "normal"
                })


        # --------------------------------------------------
        # 1. OCR NORMAL
        # --------------------------------------------------

        for rotacion in rotaciones:

            if rotacion == 0:
                img = img_original

            elif rotacion == 90:
                img = img_original.transpose(
                    Image.Transpose.ROTATE_90
                )

            elif rotacion == 270:
                img = img_original.transpose(
                    Image.Transpose.ROTATE_270
                )

            else:
                continue

            procesar_ocr(img, rotacion)

        # --------------------------------------------------
        # 2. OCR COMPLEMENTARIO DE REGIONES VERTICALES
        # --------------------------------------------------

        if detectar_vertical:

            regiones = detectar_regiones_verticales(
                img_original
            )

            print(f"\n[REGIONES VERTICALES] Imagen {indice}")
            print(f"Dimensiones originales: {img_original.size}")
            print(f"Regiones detectadas: {len(regiones)}")

            for numero, region in enumerate(regiones, start=1):
                recorte = region["imagen"]

                print(
                    f"  Región {numero}: "
                    f"X={region['x0']}-{region['x1']} "
                    f"Y={region['y0']}-{region['y1']} "
                    f"Ancho={recorte.width} "
                    f"Alto={recorte.height}"
                )

            for region in regiones:

                recorte = region["imagen"]

                for rotacion in (90, 270):

                    if rotacion == 90:
                        img_rotada = recorte.transpose(
                            Image.Transpose.ROTATE_90
                        )
                    else:
                        img_rotada = recorte.transpose(
                            Image.Transpose.ROTATE_270
                        )

                    # Las coordenadas del OCR regional
                    # se calculan sobre el recorte.
                    procesar_ocr(
                        img_rotada,
                        rotacion,
                        origen_x=region["x0"],
                        origen_y=region["y0"],
                        ancho_base=recorte.width,
                        alto_base=recorte.height,
                        regional=True
                    )

    return sorted(
        resultados,
        key=lambda r: (r["y0"], r["x0"])
    )



def _deduplicar_lineas_ocr(lineas):
    """
    Elimina lecturas repetidas entre distintas pasadas OCR.

    Nunca mezcla resultados pertenecientes a imágenes distintas.
    Prioriza las lecturas con mayor confianza.
    """

    lineas.sort(key=lambda r: -r["conf"])

    unicas = []

    for linea in lineas:

        cx = (linea["x0"] + linea["x1"]) / 2
        cy = (linea["y0"] + linea["y1"]) / 2

        duplicada = any(
            linea["imagen"] == unica["imagen"]
            and abs(
                cx - (unica["x0"] + unica["x1"]) / 2
            ) < 15
            and abs(
                cy - (unica["y0"] + unica["y1"]) / 2
            ) < 8
            for unica in unicas
        )

        if not duplicada:
            unicas.append(linea)

    return sorted(
        unicas,
        key=lambda r: (r["y0"], r["x0"])
    )



def ocr_multipase_desde_pagina(pagina, layout=None):
    """
    Ejecuta tres configuraciones OCR sobre las imágenes
    de una página PDF, reutilizando el layout cuando está disponible.
    """

    if layout is None:
        layout = extract_page_layout(pagina)

    pasadas = [
        dict(escala=3, psm=11, invertir=False),
        dict(escala=3, psm=11, invertir=True),
        dict(escala=2, psm=6, invertir=False),
    ]

    todas = []

    for configuracion in pasadas:

        resultados = ocr_imagenes_pagina(
            pagina,
            layout=layout,
            **configuracion
        )

        todas.extend(resultados)

    return _deduplicar_lineas_ocr(todas)



def extraer_presentaciones_ocr(lineas):
    """
    Detecta medidas como:
    - 50 ml
    - 50g
    - 1 kg
    - 250 seguido de ML en otra línea.
    """

    correccion = {
        "mi": "ml",
        "gr": "g"
    }

    resultado = []

    for linea in lineas:

        coincidencia = re.search(
            r"\b(\d{1,4}(?:[.,]\d+)?)\s*(ml|mi|gr|g|kg)\b",
            linea["text"],
            re.IGNORECASE
        )

        if coincidencia:

            unidad = coincidencia.group(2).lower()

            resultado.append({
                "valor": (
                    f"{coincidencia.group(1)} "
                    f"{correccion.get(unidad, unidad)}"
                ),
                "x": (linea["x0"] + linea["x1"]) / 2,
                "y": linea["y0"]
            })

    numeros = [
        linea for linea in lineas
        if re.fullmatch(r"\d{2,3}", linea["text"].strip())
    ]

    unidades = [
        linea for linea in lineas
        if re.fullmatch(
            r"(ml|mi)",
            linea["text"].strip(),
            re.IGNORECASE
        )
    ]

    for numero in numeros:

        for unidad in unidades:

            cx_numero = (
                numero["x0"] + numero["x1"]
            ) / 2

            cx_unidad = (
                unidad["x0"] + unidad["x1"]
            ) / 2

            if (
                abs(cx_numero - cx_unidad) < 30
                and 0 <= unidad["y0"] - numero["y1"] <= 20
            ):

                resultado.append({
                    "valor": f"{numero['text'].strip()} ml",
                    "x": cx_numero,
                    "y": numero["y0"]
                })

    # Eliminar presentaciones duplicadas.
    unicas = []

    for presentacion in resultado:

        duplicada = any(
            p["valor"] == presentacion["valor"]
            and abs(p["x"] - presentacion["x"]) < 10
            and abs(p["y"] - presentacion["y"]) < 10
            for p in unicas
        )

        if not duplicada:
            unicas.append(presentacion)

    return unicas


def lineas_ocr_utiles(lineas, conf_minima=80, largo_minimo=4):
    """
    Descarta ruido del OCR:
    - Confianza insuficiente.
    - Textos demasiado cortos.
    - Textos sin suficientes caracteres alfabéticos.
    """

    utiles = []

    for linea in lineas:

        texto = re.sub(
            r"\s+",
            " ",
            linea["text"]
        ).strip()

        if linea["conf"] < conf_minima:
            continue

        if len(texto) < largo_minimo:
            continue

        proporcion_letras = (
            sum(c.isalpha() for c in texto) / len(texto)
        )

        if proporcion_letras < 0.6:
            continue

        utiles.append({
            **linea,
            "text": texto
        })

    return utiles




def es_texto_publicitario(texto):
    """
    Identifica frases publicitarias y textos secundarios
    que no deberían considerarse nombres de productos.
    """

    texto_normalizado = normalizar_ocr(texto).upper()

    patrones = [
        r"\bBENEFICIOS CLAVE\b",
        r"\bTODO TIPO DE PIEL\b",
        r"\bCUIDA Y SUAVIZA TU PIEL\b",
        r"\bHIDRATACION INTENSIVA\b",
        r"\bLARGA DURACION\b",
        r"\bREMUEVE EL MAQUILLAJE\b",
        r"\bSIN RESIDUOS\b",
        r"\bA PRUEBA DE AGUA\b",
        r"\bCONTROLA LA OLEOSIDAD\b",
        r"\bINSTANTANEAMENTE\b",
    ]

    return any(
        re.search(patron, texto_normalizado)
        for patron in patrones
    )



def extraer_descripciones(pagina, conf_minima=40):
    """
    Extrae posibles descripciones de productos desde:
    - Texto nativo del PDF.
    - OCR de imágenes.

    Conserva las coordenadas para permitir asociaciones
    espaciales posteriores.
    """

    candidatas = []

    fuentes = [
        ("texto", pagina.get("line_blocks", [])),
        ("ocr", pagina.get("ocr_lines", []))
    ]

    for fuente, lineas in fuentes:

        for linea in lineas:

            texto = re.sub(
                r"\s+",
                " ",
                linea.get("text", "")
            ).strip()

            # Eliminar importes monetarios al final de la descripción.
            texto = re.sub(
                r"\s+\$?\s*"
                r"(?:"
                r"\d{1,3}(?:[.,]\d{3})+[.,]\d{2}"
                r"|"
                r"\d{4,}[.,]\d{2}"
                r"|"
                r"\d{1,3}[.,]\d{2}"
                r")$",
                "",
                texto
            ).strip()

            if len(texto) < 3:
                continue

            # Filtrar líneas OCR de baja confianza.
            if fuente == "ocr":
                if linea.get("conf", 0) < conf_minima:
                    continue

            texto_upper = texto.upper()

            # Descartar encabezados de columnas de precios.
            if re.fullmatch(r"LISTA\s+(?:6|15)", texto_upper):
                continue

            # Descartar frases publicitarias y beneficios.
            if es_texto_publicitario(texto):
                continue

            # Descartar códigos.
            if re.search(
                r"\bCOD\.?\s*\d{1,6}\b",
                texto_upper
            ):
                continue

            # Descartar ofertas aisladas.
            if re.fullmatch(
                r"OFERTA(?:\s+ESPECIAL)?",
                texto_upper
            ):
                continue

            # Descartar importes aislados.
            if re.fullmatch(
                r"\$?\s*[\d.,]+\s*(?:ARS)?",
                texto_upper
            ):
                continue

            # Descartar presentaciones aisladas.
            if re.fullmatch(
                r"(?:"
                r"CAJA\s*X\s*\d+"
                r"|PACK\s*X?\s*\d+"
                r"|SET\s*X?\s*\d+"
                r"|\d+(?:[.,]\d+)?\s*"
                r"(?:ML|M[L1]|L|GR|G|KG|K)"
                r")",
                texto_upper
            ):
                continue

            # Una descripción debe contener letras.
            letras = sum(
                caracter.isalpha()
                for caracter in texto
            )

            if letras < 3:
                continue

            # Separar la presentación si aparece junto al nombre.
            presentacion = None

            coincidencia = re.search(
                r"\b("
                r"\d+(?:[.,]\d+)?\s*"
                r"(?:ML|M[L1]|L|GR|G|KG|K)"
                r")\b",
                texto_upper
            )

            if coincidencia:
                presentacion = coincidencia.group(1)

                texto = (
                    texto[:coincidencia.start()]
                    + texto[coincidencia.end():]
                ).strip(" -–,;")

            if len(texto) < 3:
                continue

            candidatas.append({
                "texto": texto,
                "presentacion": presentacion,
                "x0": linea.get("x0", 0),
                "y0": linea.get("y0", 0),
                "x1": linea.get("x1", 0),
                "y1": linea.get("y1", 0),
                "fuente": fuente,
                "conf": linea.get("conf"),
                "imagen": linea.get("imagen")
            })


    # Eliminar duplicados de texto nativo y OCR
    # cuando corresponden prácticamente a la misma posición.
    candidatas.sort(
        key=lambda item: (
            item["y0"],
            item["x0"],
            0 if item["fuente"] == "texto" else 1
        )
    )

    resultado = []

    for candidata in candidatas:

        clave = normalizar_ocr(candidata["texto"])

        duplicada = False

        for existente in resultado:

            misma_descripcion = (
                clave == normalizar_ocr(existente["texto"])
            )

            misma_posicion = (
                abs(candidata["x0"] - existente["x0"]) < 25
                and abs(candidata["y0"] - existente["y0"]) < 15
            )

            if misma_descripcion and misma_posicion:
                duplicada = True
                break

        if not duplicada:
            resultado.append(candidata)

    return resultado




def detectar_imagenes_producto(pagina, ancho_minimo=50, alto_minimo=50):
    """
    Identifica imágenes candidatas a contener productos.

    Conserva el índice original de cada imagen para poder
    relacionarla con los resultados del OCR.
    """

    imagenes = []

    for indice, imagen in enumerate(pagina.get("images", [])):

        x0 = imagen.get("x0", 0)
        y0 = imagen.get("y0", 0)
        x1 = imagen.get("x1", 0)
        y1 = imagen.get("y1", 0)

        ancho = x1 - x0
        alto = y1 - y0

        if ancho < ancho_minimo or alto < alto_minimo:
            continue

        imagenes.append({
            "indice": indice,
            "x0": x0,
            "y0": y0,
            "x1": x1,
            "y1": y1,
            "ancho": ancho,
            "alto": alto,
            "centro_x": (x0 + x1) / 2,
            "centro_y": (y0 + y1) / 2,
            "area": ancho * alto
        })

    return imagenes




def asociar_descripciones_imagenes(
    descripciones,
    imagenes,
    distancia_x_maxima=180,
    distancia_y_maxima=220
):
    """
    Asocia descripciones con imágenes considerando X e Y.

    - El OCR se relaciona primero con su imagen de origen.
    - El texto nativo se relaciona por proximidad espacial.
    - Cada descripción se asigna como máximo a una imagen.
    - Las descripciones sin imagen cercana se conservan.
    """

    asociaciones = [
        {
            "imagen": imagen,
            "descripciones": []
        }
        for imagen in imagenes
    ]

    sin_imagen = []

    for descripcion in descripciones:

        # --------------------------------------------------
        # 1. OCR: utilizar la imagen de origen
        # --------------------------------------------------

        indice_ocr = descripcion.get("imagen")

        if descripcion.get("fuente") == "ocr" and indice_ocr is not None:

            asociacion_directa = next(
                (
                    asociacion
                    for asociacion in asociaciones
                    if asociacion["imagen"]["indice"] == indice_ocr
                ),
                None
            )

            if asociacion_directa is not None:
                asociacion_directa["descripciones"].append(
                    descripcion
                )
                continue

        # --------------------------------------------------
        # 2. TEXTO NATIVO: buscar imagen por coordenadas
        # --------------------------------------------------

        x0 = descripcion.get("x0", 0)
        y0 = descripcion.get("y0", 0)
        x1 = descripcion.get("x1", 0)
        y1 = descripcion.get("y1", 0)

        candidatos = []

        for asociacion in asociaciones:

            imagen = asociacion["imagen"]

            # Distancia horizontal entre centros.
            centro_texto_x = (x0 + x1) / 2

            distancia_x = abs(
                centro_texto_x - imagen["centro_x"]
            )

            # Distancia vertical entre rectángulos.
            if y1 < imagen["y0"]:
                distancia_y = imagen["y0"] - y1
            elif y0 > imagen["y1"]:
                distancia_y = y0 - imagen["y1"]
            else:
                distancia_y = 0

            if (
                distancia_x > distancia_x_maxima
                or distancia_y > distancia_y_maxima
            ):
                continue

            # Dar algo más de importancia a la alineación horizontal.
            puntuacion = (
                distancia_x * 1.25
                + distancia_y
            )

            candidatos.append({
                "asociacion": asociacion,
                "puntuacion": puntuacion
            })

        # --------------------------------------------------
        # 3. ASIGNAR SOLO SI LA RELACIÓN ES CLARA
        # --------------------------------------------------

        candidatos.sort(
            key=lambda candidato: candidato["puntuacion"]
        )

        if not candidatos:
            sin_imagen.append(descripcion)
            continue

        # Si dos imágenes son prácticamente igual de cercanas,
        # no asignar una descripción de manera arbitraria.
        if len(candidatos) > 1:

            diferencia = (
                candidatos[1]["puntuacion"]
                - candidatos[0]["puntuacion"]
            )

            if diferencia < 15:
                sin_imagen.append(descripcion)
                continue

        candidatos[0]["asociacion"]["descripciones"].append(
            descripcion
        )

    return {
        "asociaciones": asociaciones,
        "sin_imagen": sin_imagen
    }





def puntuar_nombre_producto(descripcion):
    """
    Prioriza nombres comerciales frente a marcas,
    ingredientes, beneficios y textos secundarios.
    """

    texto = descripcion.get("texto", "").strip()
    normalizado = normalizar_ocr(texto).upper()

    if not normalizado:
        return -100

    puntaje = 0

    # Categorías y términos característicos de productos.
    categorias = {
        r"\bCREMA\b": 6,
        r"\bGEL\b": 6,
        r"\bLECHE\b": 6,
        r"\bTONICO\b": 6,
        r"\bMASCARILLA\b": 7,
        r"\bTOALLIT(?:A|AS)?\b": 7,
        r"\bFLUIDO\b": 6,
        r"\bLOCION\b": 6,
        r"\bSERUM\b": 6,
        r"\bACEITE\b": 5,
        r"\bJABON\b": 5,
        r"\bSHAMPOO\b": 5,
        r"\bACONDICIONADOR\b": 5,
        r"\bDESMAQUILLANTE(?:S)?\b": 5,
        r"\bMICELAR(?:ES)?\b": 4,
        r"\bFACIAL\b": 3,
        r"\bEXFOLIANTE\b": 4,
        r"\bSKIN\b": 2,
        r"\bBREATHE\b": 2,
    }

    for patron, valor in categorias.items():
        if re.search(patron, normalizado):
            puntaje += valor

    # Premiar nombres con varias palabras.
    palabras = normalizado.split()
    puntaje += min(len(palabras), 6) * 0.5

    # Premiar textos OCR de buena confianza.
    confianza = descripcion.get("conf")

    if confianza is not None:
        puntaje += min(confianza, 100) / 25

    # Penalizar contenido, ingredientes y textos secundarios.
    secundarios = [
        "CONTIENE",
        "CONTENIDO",
        "APTO PARA",
        "TODO TIPO",
        "PIEZAS",
        "AYUDA A",
        "HIDRATACION",
        "BENEFICIOS",
        "AGUA DE ROSAS",
        "VITAMINA",
        "ARGAN",
        "CALCIO",
        "PARA ROSTRO",
        "PARA OJOS",
        "QUEDA SUAVE",
        "PIEL QUEDA",
    ]

    if any(palabra in normalizado for palabra in secundarios):
        puntaje -= 10

    # Penalizar números que suelen ser residuos de OCR.
    numeros = re.findall(r"\b\d+\b", normalizado)

    if numeros:
        puntaje -= len(numeros) * 2

    # Penalizar símbolos extraños.
    simbolos = sum(
        not caracter.isalnum() and not caracter.isspace()
        for caracter in texto
    )

    puntaje -= simbolos * 1.5

    # Penalizar textos demasiado cortos.
    if len(palabras) == 1 and len(normalizado) < 5:
        puntaje -= 2

    return puntaje




def limpiar_nombre_producto(texto):
    """
    Elimina conectores y residuos OCR al final del nombre.
    No modifica el texto original de la descripción.
    """

    if not texto:
        return ""

    texto = re.sub(r"\s+", " ", texto).strip()

    # Eliminar conectores incompletos al final.
    texto = re.sub(
        r"\s+(?:CO|CON)\s*[\W_]*$",
        "",
        texto,
        flags=re.IGNORECASE
    )

    # Eliminar símbolos residuales al final.
    texto = re.sub(r"[\s|)\]}]+$", "", texto)

    return texto.strip()




def reconstruir_nombre_producto(descripciones):
    """
    Reconstruye nombres comerciales a partir de fragmentos
    asociados a una misma imagen.
    """

    if not descripciones:
        return ""

    textos = [
        limpiar_nombre_producto(
            descripcion.get("texto", "")
        )
        for descripcion in descripciones
    ]

    textos = [
        texto for texto in textos
        if texto
    ]

    # Caso: TOALLIT + DESMAQUILLANTES.
    tiene_toallit = any(
        re.search(r"\bTOALLIT(?:A|AS)?\b", texto, re.IGNORECASE)
        for texto in textos
    )

    tiene_desmaquillantes = any(
        re.search(r"\bDESMAQUILLANTES\b", texto, re.IGNORECASE)
        for texto in textos
    )

    if tiene_toallit and tiene_desmaquillantes:
        return "TOALLITAS DESMAQUILLANTES"

    # Si no hay una combinación reconocida,
    # conservar la selección original.
    mejor = max(
        descripciones,
        key=puntuar_nombre_producto
    ).get("texto", "")

    return limpiar_nombre_producto(mejor)



def diagnosticar_puntuaciones(descripciones):
    """Muestra cómo se puntúa cada descripción de un producto."""

    ordenadas = sorted(
        descripciones,
        key=puntuar_nombre_producto,
        reverse=True
    )

    for descripcion in ordenadas:
        texto = descripcion.get("texto", "").strip()
        puntaje = puntuar_nombre_producto(descripcion)

        print(
            f"  {puntaje:6.2f} | "
            f"{descripcion.get('fuente', ''):5} | "
            f"{texto}"
        )



def construir_productos_iniciales(resultado_asociacion):
    """
    Construye registros iniciales a partir de las asociaciones
    entre imágenes y descripciones.

    Todavía no asigna códigos ni precios.
    """

    productos = []

    asociaciones = resultado_asociacion.get(
        "asociaciones",
        []
    )

    sin_imagen = resultado_asociacion.get(
        "sin_imagen",
        []
    )

    # --------------------------------------------------
    # 1. PRODUCTOS CON IMAGEN
    # --------------------------------------------------

    for asociacion in asociaciones:

        imagen = asociacion["imagen"]
        descripciones = asociacion["descripciones"]

        textos = []

        for descripcion in descripciones:

            texto = descripcion.get("texto", "").strip()

            if texto and texto not in textos:
                textos.append(texto)

        if not textos:
            continue
        
        print("\nPUNTUACIONES DEL PRODUCTO:")
        diagnosticar_puntuaciones(descripciones)

        # Elegir el texto que mejor representa el nombre comercial.
        nombre = reconstruir_nombre_producto(descripciones)

        productos.append({
            "nombre": nombre,
            "descripcion": " ".join(textos),
            "x": imagen["centro_x"],
            "y": imagen["centro_y"],
            "presentacion": next(
                (
                    descripcion["presentacion"]
                    for descripcion in descripciones
                    if descripcion.get("presentacion")
                ),
                None
            ),
            "codigo": None,
            "precio": None,
            "oferta": None,
            "imagen": imagen["indice"]
        })

    # --------------------------------------------------
    # 2. DESCRIPCIONES SIN IMAGEN
    # --------------------------------------------------

    descripciones_ordenadas = sorted(
        sin_imagen,
        key=lambda d: (
            d.get("y0", 0),
            d.get("x0", 0)
        )
    )

    descripciones_unidas = []

    for descripcion in descripciones_ordenadas:

        texto = descripcion.get("texto", "").strip()

        if not texto:
            continue

        if descripciones_unidas:
            anterior = next(
                (
                    d for d in reversed(descripciones_unidas)
                    if (
                        (
                            abs(descripcion.get("y0", 0) - d.get("y0", 0)) <= 2
                            and descripcion.get("x0", 0) >= d.get("x0", 0)
                            and descripcion.get("x0", 0) < d.get("x1", 0) + 20
                            and 0 <= descripcion.get("x0", 0) - d.get("x1", 0) <= 20
                        )
                        or (
                            2 < abs(descripcion.get("y0", 0) - d.get("y0", 0)) <= 9
                            and abs(descripcion.get("x0", 0) - d.get("x0", 0)) <= 15
                        )
                    )
                ),
                None
            )
            
            if anterior is not None:

                separacion_horizontal = (
                    descripcion.get("x0", 0)
                    - anterior.get("x1", 0)
                )

                misma_columna = (
                    descripcion.get("x0", 0) >= anterior.get("x0", 0)
                    and descripcion.get("x0", 0) < anterior.get("x1", 0) + 20
                )

                diferencia_y = abs(
                    descripcion.get("y0", 0)
                    - anterior.get("y0", 0)
                )

                continuacion_vertical = (
                    2 < diferencia_y <= 9
                    and abs(
                        descripcion.get("x0", 0)
                        - anterior.get("x0", 0)
                    ) <= 15
                )

            else:
                separacion_horizontal = float("inf")
                misma_columna = False
                diferencia_y = float("inf")
                continuacion_vertical = False

            if anterior is not None and (
                (
                    diferencia_y <= 2
                    and misma_columna
                    and 0 <= separacion_horizontal <= 20
                )
                or continuacion_vertical
            ):
                anterior["texto"] += " " + texto
                anterior["x1"] = descripcion.get("x1", anterior["x1"])
                anterior["y1"] = max(
                    anterior.get("y1", 0),
                    descripcion.get("y1", 0)
                )

                anterior["y0"] = (
                    anterior["y0"] + descripcion["y0"]
                ) / 2

                if not anterior.get("presentacion"):
                    anterior["presentacion"] = descripcion.get("presentacion")

                continue

        descripciones_unidas.append({
            **descripcion
        })

    for descripcion in descripciones_unidas:

        texto = descripcion.get("texto", "").strip()

        productos.append({
            "nombre": texto,
            "descripcion": texto,
            "x": (
                descripcion["x0"] + descripcion["x1"]
            ) / 2,
            "y": descripcion["y0"],
            "presentacion": descripcion.get("presentacion"),
            "codigo": None,
            "precio": None,
            "oferta": None,
            "imagen": None
        })
        
    return productos



def asociar_datos_productos(
    productos,
    codigos,
    precios,
    presentaciones,
    ofertas,
    distancia_x_maxima=220,
    distancia_y_maxima=300
):
    """
    Asocia códigos, precios, presentaciones y ofertas
    con productos utilizando sus coordenadas.

    Cada dato se asigna como máximo a un producto,
    excepto un único precio que puede compartirse
    entre exactamente dos productos.
    """

    def obtener_centro(elemento):
        x = (
            elemento.get("x0", 0)
            + elemento.get("x1", 0)
        ) / 2

        y = (
            elemento.get("y0", 0)
            + elemento.get("y1", 0)
        ) / 2

        return x, y

    def buscar_candidatos(elemento):
        centro_x, centro_y = obtener_centro(elemento)

        candidatos = []

        for indice, producto in enumerate(productos):

            dx = abs(centro_x - producto["x"])
            dy = abs(centro_y - producto["y"])

            if (
                dx > distancia_x_maxima
                or dy > distancia_y_maxima
            ):
                continue

            puntuacion = dx * 1.25 + dy

            candidatos.append({
                "indice": indice,
                "puntuacion": puntuacion
            })

        return sorted(
            candidatos,
            key=lambda candidato: candidato["puntuacion"]
        )

    def asociar_elementos(elementos, campo):
        utilizados = set()

        for elemento in elementos:

            candidatos = buscar_candidatos(elemento)

            if not candidatos:
                continue

            mejor = candidatos[0]

            # Evitar asociaciones ambiguas.
            if len(candidatos) > 1:

                diferencia = (
                    candidatos[1]["puntuacion"]
                    - mejor["puntuacion"]
                )

                if diferencia < 15:
                    continue

            indice = mejor["indice"]

            if indice in utilizados:
                continue

            if productos[indice].get(campo) is not None:
                continue

            productos[indice][campo] = elemento["valor"]
            utilizados.add(indice)

    # --------------------------------------------------
    # 1. ASOCIAR CÓDIGOS
    # --------------------------------------------------

    # Asociar códigos priorizando la misma fila del producto.
    for codigo in codigos:

        centro_x, centro_y = obtener_centro(codigo)

        candidatos = []

        for indice, producto in enumerate(productos):

            if producto.get("codigo") is not None:
                continue

            dy = abs(centro_y - producto["y"])

            # El código debe estar prácticamente alineado
            # con la descripción del producto.
            if dy > 4:
                continue

            dx = producto["x"] - centro_x

            # El código debe estar a la izquierda
            # de la descripción.
            if dx < 0 or dx > 150:
                continue

            candidatos.append({
                "indice": indice,
                "puntuacion": dy * 10 + dx
            })

        if not candidatos:
            continue

        candidatos.sort(
            key=lambda candidato: candidato["puntuacion"]
        )

        mejor = candidatos[0]

        if len(candidatos) > 1:
            diferencia = (
                candidatos[1]["puntuacion"]
                - mejor["puntuacion"]
            )

            if diferencia < 15:
                continue

        indice = mejor["indice"]
        productos[indice]["codigo"] = codigo["valor"]

    # --------------------------------------------------
    # 2. ASOCIAR PRECIOS
    # --------------------------------------------------

    for precio in precios:

        centro_x, centro_y = obtener_centro(precio)

        candidatos = []

        for indice, producto in enumerate(productos):

            if producto.get("precio") is not None:
                continue

            # Priorizar productos del mismo renglón.
            dy = abs(centro_y - producto["y"])

            if dy > 4:
                continue

            # El precio debe estar a la derecha
            # de la descripción y dentro de su columna.
            dx = centro_x - producto["x"]

            if dx < 0 or dx > 150:
                continue

            candidatos.append({
                "indice": indice,
                "puntuacion": dy * 10 + abs(dx)
            })

        if not candidatos:
            continue

        candidatos.sort(
            key=lambda candidato: candidato["puntuacion"]
        )

        mejor = candidatos[0]

        indice = mejor["indice"]

        productos[indice]["precio"] = precio["valor"]

    # --------------------------------------------------
    # 3. ASOCIAR PRESENTACIONES
    # --------------------------------------------------

    for producto in productos:

        if producto.get("presentacion") is not None:
            continue

        #candidatos = buscar_candidatos(presentaciones)

        # Se evalúa cada presentación individualmente.
        opciones = []

        for presentacion in presentaciones:

            x, y = obtener_centro(presentacion)

            dx = abs(x - producto["x"])
            dy = abs(y - producto["y"])

            if dx <= 180 and dy <= 220:
                opciones.append({
                    "elemento": presentacion,
                    "puntuacion": dx * 1.25 + dy
                })

        opciones.sort(
            key=lambda opcion: opcion["puntuacion"]
        )

        if not opciones:
            continue

        if (
            len(opciones) > 1
            and opciones[1]["puntuacion"]
            - opciones[0]["puntuacion"] < 15
        ):
            continue

        producto["presentacion"] = opciones[0]["elemento"]["valor"]

        presentaciones.remove(opciones[0]["elemento"])

    # --------------------------------------------------
    # 4. ASOCIAR OFERTAS
    # --------------------------------------------------

    asociar_elementos(ofertas, "oferta")

    return productos



def descripcion_ocr_por_posicion(pagina, x_codigo):
    imagenes = pagina.get("images", [])
    lineas_ocr = pagina.get("ocr_lines", [])

    if not imagenes or not lineas_ocr:
        return None

    # --------------------------------------------------
    # 1. IDENTIFICAR LA IMAGEN MÁS CERCANA AL CÓDIGO
    # --------------------------------------------------

    imagenes_validas = []

    for indice, imagen in enumerate(imagenes):
        ancho = imagen["x1"] - imagen["x0"]
        alto = imagen["y1"] - imagen["y0"]

        if ancho < 50 or alto < 50:
            continue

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
    # 2. RECOPILAR OCR DE ESA IMAGEN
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

        # Descartar textos que sean únicamente códigos.
        if re.fullmatch(r"(cod\.?\s*)?\d{1,8}", texto_normalizado):
            continue

        # Descartar precios.
        if re.fullmatch(
            r"[\$]?\s*\d+(?:[.,]\d+)*",
            texto_normalizado
        ):
            continue

        # Descartar líneas sin contenido alfabético suficiente.
        letras = sum(caracter.isalpha() for caracter in texto)
        if letras < 3:
            continue

        proporcion_letras = letras / max(len(texto), 1)

        if proporcion_letras < 0.40:
            continue

        lineas_candidatas.append(linea)

    if not lineas_candidatas:
        return None

    # --------------------------------------------------
    # 3. ORDENAR Y UNIFICAR LAS LÍNEAS
    # --------------------------------------------------

    lineas_candidatas.sort(
        key=lambda linea: (
            linea.get("y0", 0),
            linea.get("x0", 0),
            -linea.get("conf", 0)
        )
    )

    textos = []
    vistos = set()

    for linea in lineas_candidatas:
        texto = re.sub(r"\s+", " ", linea["text"]).strip()
        clave = normalizar_ocr(texto)

        if not texto or clave in vistos:
            continue

        vistos.add(clave)
        textos.append(texto)

    if not textos:
        return None

    return " ".join(textos)




def completar_productos_sin_imagen(
    productos,
    codigos,
    precios,
    presentaciones,
    distancia_x_maxima=120
):
    """
    Crea productos independientes a partir de códigos
    que no pudieron asociarse a productos existentes.

    Recupera precios y presentaciones pendientes
    utilizando la alineación horizontal de las columnas.
    """

    # --------------------------------------------------
    # 1. IDENTIFICAR CÓDIGOS YA ASIGNADOS
    # --------------------------------------------------

    codigos_asignados = {
        producto.get("codigo")
        for producto in productos
        if producto.get("codigo") is not None
    }

    codigos_pendientes = [
        codigo
        for codigo in codigos
        if codigo["valor"] not in codigos_asignados
    ]

    # --------------------------------------------------
    # 2. IDENTIFICAR PRECIOS PENDIENTES
    # --------------------------------------------------

    precios_asignados = {
        producto.get("precio")
        for producto in productos
        if producto.get("precio") is not None
    }

    precios_pendientes = [
        precio
        for precio in precios
        if precio["valor"] not in precios_asignados
    ]

    # --------------------------------------------------
    # 3. CREAR PRODUCTOS SIN IMAGEN
    # --------------------------------------------------

    for codigo in codigos_pendientes:

        x = (
            codigo["x0"] + codigo["x1"]
        ) / 2

        y = (
            codigo["y0"] + codigo["y1"]
        ) / 2

        producto = {
            "nombre": "",
            "descripcion": "",
            "x": x,
            "y": y,
            "presentacion": None,
            "codigo": codigo["valor"],
            "precio": None,
            "oferta": None,
            "imagen": None
        }

        # Buscar un precio pendiente en la misma columna.
        opciones = []

        for precio in precios_pendientes:

            centro_x = (
                precio["x0"] + precio["x1"]
            ) / 2

            dx = abs(centro_x - x)

            if dx <= distancia_x_maxima:
                opciones.append({
                    "elemento": precio,
                    "distancia": dx
                })

        opciones.sort(
            key=lambda opcion: opcion["distancia"]
        )

        if opciones:

            if (
                len(opciones) == 1
                or opciones[1]["distancia"]
                - opciones[0]["distancia"] >= 15
            ):
                precio_elegido = opciones[0]["elemento"]

                producto["precio"] = precio_elegido["valor"]

                precios_pendientes.remove(precio_elegido)

        productos.append(producto)

    # --------------------------------------------------
    # 4. RECUPERAR PRESENTACIONES PENDIENTES
    # --------------------------------------------------

    productos_sin_presentacion = [
        producto
        for producto in productos
        if producto.get("presentacion") is None
    ]

    opciones_globales = []

    for producto in productos_sin_presentacion:

        for presentacion in presentaciones:

            centro_x = (
                presentacion["x0"] + presentacion["x1"]
            ) / 2

            dx = abs(centro_x - producto["x"])

            if dx <= distancia_x_maxima:

                opciones_globales.append({
                    "producto": producto,
                    "presentacion": presentacion,
                    "distancia": dx
                })

    # Priorizar las asociaciones horizontalmente más cercanas.
    opciones_globales.sort(
        key=lambda opcion: opcion["distancia"]
    )

    productos_utilizados = set()
    presentaciones_utilizadas = set()

    for opcion in opciones_globales:

        producto_id = id(opcion["producto"])
        presentacion_id = id(opcion["presentacion"])

        if producto_id in productos_utilizados:
            continue

        if presentacion_id in presentaciones_utilizadas:
            continue

        producto = opcion["producto"]

        if producto.get("presentacion") is not None:
            continue

        producto["presentacion"] = opcion["presentacion"]["valor"]

        productos_utilizados.add(producto_id)
        presentaciones_utilizadas.add(presentacion_id)

    # --------------------------------------------------
    # 5. PRESENTACIÓN COMPARTIDA ENTRE DOS PRODUCTOS
    # --------------------------------------------------

    productos_sin_presentacion = [
        producto
        for producto in productos
        if producto.get("presentacion") is None
    ]

    # Caso especial: una única presentación ubicada
    # entre exactamente dos productos.
    if (
        len(presentaciones) == 1
        and len(productos_sin_presentacion) == 2
    ):
        presentacion = presentaciones[0]

        centro_x = (
            presentacion["x0"] + presentacion["x1"]
        ) / 2

        producto_izquierdo, producto_derecho = sorted(
            productos_sin_presentacion,
            key=lambda producto: producto["x"]
        )

        punto_medio = (
            producto_izquierdo["x"]
            + producto_derecho["x"]
        ) / 2

        distancia_izquierda = abs(
            centro_x - producto_izquierdo["x"]
        )

        distancia_derecha = abs(
            centro_x - producto_derecho["x"]
        )

        distancia_medio = abs(
            centro_x - punto_medio
        )

        if (
            distancia_izquierda <= 220
            and distancia_derecha <= 220
            and distancia_medio <= 35
            and abs(
                distancia_izquierda - distancia_derecha
            ) <= 35
        ):
            producto_izquierdo["presentacion"] = presentacion["valor"]
            producto_derecho["presentacion"] = presentacion["valor"]

    return productos



def extraer_productos_pagina(pagina):
    """
    Coordina la extracción de productos de una página PDF.

    Recibe un objeto fitz.Page y devuelve:
    - Productos detectados.
    - Imágenes candidatas.
    - Descripciones encontradas.
    - Líneas OCR.
    - Indicador de imágenes candidatas.
    """

    # --------------------------------------------------
    # 1. OBTENER LAYOUT Y EJECUTAR OCR
    # --------------------------------------------------

    layout = extract_page_layout(pagina)
    palabras_pdf = pagina.get_text("words")

    #if pagina.number == 3:
    #    print("\n========== TEXTO COMPLETO PAGINA 4 ==========")

    #    for bloque in pagina.get_text("dict")["blocks"]:
    #        if bloque.get("type") != 0:
    #            continue

    #        for linea in bloque.get("lines", []):
    #             for span in linea.get("spans", []):
    #                print({
    #                    "texto": span.get("text"),
    #                    "bbox": span.get("bbox"),
    #                   "font": span.get("font"),
    #                    "size": span.get("size")
    #                })

    #    print("=============================================")

    lineas_nativas = layout.get("line_blocks", [])

    lineas_ocr = ocr_multipase_desde_pagina(
        pagina,
        layout=layout
    )

    # --------------------------------------------------
    # 2. UNIFICAR LÍNEAS NATIVAS Y OCR
    # --------------------------------------------------

    lineas_datos = list(lineas_nativas)

    for linea_ocr in lineas_ocr:

        texto_ocr = normalizar_ocr(
            linea_ocr.get("text", "")
        )

        centro_x_ocr = (
            linea_ocr["x0"] + linea_ocr["x1"]
        ) / 2

        centro_y_ocr = (
            linea_ocr["y0"] + linea_ocr["y1"]
        ) / 2

        duplicada = False

        for linea_nativa in lineas_nativas:

            texto_nativo = normalizar_ocr(
                linea_nativa.get("text", "")
            )

            centro_x_nativo = (
                linea_nativa["x0"] + linea_nativa["x1"]
            ) / 2

            centro_y_nativo = (
                linea_nativa["y0"] + linea_nativa["y1"]
            ) / 2

            if (
                texto_ocr == texto_nativo
                and abs(centro_x_ocr - centro_x_nativo) < 25
                and abs(centro_y_ocr - centro_y_nativo) < 15
            ):
                duplicada = True
                break

        if not duplicada:
            lineas_datos.append(linea_ocr)

    # --------------------------------------------------
    # 3. PREPARAR DATOS DE LA PÁGINA
    # --------------------------------------------------
    print(
        f"\n[DEBUG PAGINA] "
        f"Primera línea: {lineas_nativas[0].get('text', '') if lineas_nativas else 'SIN LINEAS'}"
    )
    
    pagina_datos = {
        "line_blocks": lineas_nativas,
        "images": layout.get("images", []),
        "ocr_lines": lineas_ocr
    }

    imagenes = detectar_imagenes_producto(
        pagina_datos
    )

    print(
        f"[DEBUG] Cantidad de líneas nativas: {len(lineas_nativas)}"
    )

    descripciones = extraer_descripciones(
        pagina_datos
    )



    # --------------------------------------------------
    # 4. ASOCIAR DESCRIPCIONES E IMÁGENES
    # --------------------------------------------------

    resultado_asociacion = asociar_descripciones_imagenes(
        descripciones,
        imagenes
    )
    
    print(
        f"[DEBUG ASOCIACION] "
        f"Descripciones: {len(descripciones)} | "
        f"Imágenes: {len(imagenes)} | "
        f"Asociaciones: {len(resultado_asociacion['asociaciones'])} | "
        f"Sin imagen: {len(resultado_asociacion['sin_imagen'])}"
    )
    
    productos = construir_productos_iniciales(
        resultado_asociacion
    )

    # --------------------------------------------------
    # 5. DETECTAR CÓDIGOS, PRECIOS Y OTROS DATOS
    # --------------------------------------------------

    codigos = detectar_codigos(
        lineas_datos,
        palabras_pdf
    )

    precios = detectar_precios(
        lineas_datos,
        palabras_pdf
    )

    #print("\n========== TODOS LOS PRECIOS DETECTADOS ==========")

    #for precio in precios:
    #    centro_x = (precio["x0"] + precio["x1"]) / 2

    #    print(
    #        f"Valor: {precio['valor']:>12} | "
    #        f"X: {centro_x:7.2f} | "
    #        f"Y: {precio['y0']:7.2f} | "
    #        f"Texto: {precio['text']}"
    #    )
        
    # Conservar exclusivamente precios de Lista 6.
    # Se excluyen los importes ubicados en la columna Lista 15
    # y los registros con precio igual a cero.
    precios = [
        precio
        for precio in precios
        if precio.get("valor", 0) > 0
        and (
            210 <= (precio["x0"] + precio["x1"]) / 2 <= 255
            or
            505 <= (precio["x0"] + precio["x1"]) / 2 <= 535
        )
    ]

    print(
        f"[DEBUG] Precios válidos de Lista 6: {len(precios)}"
    )

    for precio in precios:
        if 260 <= precio.get("y0", 0) <= 290:
            print("PRECIO CERCA DE ALIKATE:", precio)

    #print("\n========== PRECIOS COLUMNA DERECHA ==========")

    #for precio in detectar_precios(lineas_datos):
    #    centro_x = (precio["x0"] + precio["x1"]) / 2

    #    if 350 <= centro_x <= 580 and 260 <= precio["y0"] <= 290:
    #        print("PRECIO COLUMNA DERECHA:", precio)


    #print("\n========== DEBUG PRECIOS DETECTADOS ==========")

    #for precio in precios[:30]:
    #    print({
    #        "valor": precio.get("valor"),
    #        "texto": precio.get("text"),
    #        "texto_original": precio.get("texto_original"),
    #        "x0": precio.get("x0"),
    #        "y0": precio.get("y0"),
    #        "x1": precio.get("x1"),
    #        "y1": precio.get("y1")
    #    })

    #print("Total precios detectados:", len(precios))

    presentaciones = detectar_presentaciones(
        lineas_datos
    )

    ofertas = detectar_ofertas(lineas_datos)

    # --------------------------------------------------
    # 6. INCORPORAR PRESENTACIONES DETECTADAS POR OCR
    # --------------------------------------------------

    presentaciones_ocr = extraer_presentaciones_ocr(
        lineas_ocr
    )

    for presentacion in presentaciones_ocr:

        x = presentacion["x"]
        y = presentacion["y"]

        presentaciones.append({
            "valor": presentacion["valor"],
            "x0": x,
            "y0": y,
            "x1": x,
            "y1": y,
            "text": presentacion["valor"]
        })

    # --------------------------------------------------
    # 7. ELIMINAR DATOS DETECTADOS DOS VECES
    # --------------------------------------------------

    def deduplicar_elementos(elementos):

        unicos = []

        for elemento in elementos:

            x = (
                elemento["x0"] + elemento["x1"]
            ) / 2

            y = (
                elemento["y0"] + elemento["y1"]
            ) / 2

            clave = normalizar_ocr(
                str(elemento["valor"])
            )

            duplicado = False

            for existente in unicos:

                x_existente = (
                    existente["x0"] + existente["x1"]
                ) / 2

                y_existente = (
                    existente["y0"] + existente["y1"]
                ) / 2

                clave_existente = normalizar_ocr(
                    str(existente["valor"])
                )

                if (
                    clave == clave_existente
                    and abs(x - x_existente) < 20
                    and abs(y - y_existente) < 12
                ):
                    duplicado = True
                    break

            if not duplicado:
                unicos.append(elemento)

        return unicos

    codigos = deduplicar_elementos(codigos)
    precios = deduplicar_elementos(precios)
    presentaciones = deduplicar_elementos(presentaciones)
    ofertas = deduplicar_elementos(ofertas)

    # --------------------------------------------------
    # 8. ASOCIAR LOS DATOS A LOS PRODUCTOS
    # --------------------------------------------------

    productos = asociar_datos_productos(
        productos,
        codigos,
        precios,
        presentaciones,
        ofertas
    )

    print("\n========== DEBUG ASOCIACION PRECIOS ==========")

    for producto in productos:
        descripcion = producto.get("descripcion", "")

        if any(
            nombre in descripcion.upper()
            for nombre in ["BUSCAPINA", "MANTECA DE CACAO"]
        ):
            print({
                "descripcion": descripcion,
                "x": producto.get("x"),
                "y": producto.get("y"),
                "precio": producto.get("precio")
            })

    print("==============================================")

    productos = completar_productos_sin_imagen(
        productos,
        codigos,
        precios,
        presentaciones
    )


    # --------------------------------------------------
    # 9. DEVOLVER RESULTADO
    # --------------------------------------------------

    productos.sort(
        key=lambda producto: (
            producto["y"],
            producto["x"]
        )
    )

    return {
        "productos": productos,
        "tiene_imagenes_candidatas": bool(imagenes),
        "imagenes": imagenes,
        "descripciones": descripciones,
        "ocr_lines": lineas_ocr
    }
