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




def detectar_codigos(lineas):
    """Detecta códigos de producto conservando su ubicación en la página."""
    codigos = []

    for linea in lineas:
        texto = linea.get("text", "").strip()

        if not texto:
            continue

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





def detectar_precios(lineas):
    """Detecta importes monetarios explícitos y conserva su ubicación."""
    precios = []


    patron = re.compile(
        r"(?<!\w)"
        r"(?:\$\s*)?"
        r"(?:\d{1,3}(?:\.\d{3})+|\d{4,})"
        r",\d{2}"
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

            # Evitar números que formen parte de códigos o identificadores.
            antes = texto[:coincidencia.start()].strip()
            despues = texto[coincidencia.end():].strip()

            if re.search(r"(?:COD|CÓD|CODIGO|CÓDIGO)\s*\.?\s*$", antes, re.IGNORECASE):
                continue

            precios.append({
                "valor": precio,
                "texto_original": texto_precio,
                "x0": linea.get("x0", 0),
                "y0": linea.get("y0", 0),
                "x1": linea.get("x1", 0),
                "y1": linea.get("y1", 0),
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



def ocr_imagenes_pagina(
    pagina,
    escala=3,
    conf_minima=40,
    psm=11,
    invertir=False,
    layout=None
):
    """
    Ejecuta OCR sobre las imágenes de una página PDF.

    Recibe opcionalmente el layout para evitar extraerlo
    nuevamente en cada pasada OCR.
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
            output_type=pytesseract.Output.DICT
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

            if len(texto) < 4:
                continue

            # Filtrar líneas OCR de baja confianza.
            if fuente == "ocr":
                if linea.get("conf", 0) < conf_minima:
                    continue

            texto_upper = texto.upper()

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

        # El texto más largo será el nombre inicial.
        nombre = max(textos, key=len)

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

    for descripcion in sin_imagen:

        texto = descripcion.get("texto", "").strip()

        if not texto:
            continue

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

    return sorted(
        productos,
        key=lambda producto: (
            producto["y"],
            producto["x"]
        )
    )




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

    asociar_elementos(codigos, "codigo")

    # --------------------------------------------------
    # 2. ASOCIAR PRECIOS
    # --------------------------------------------------

    for precio in precios:

        candidatos = buscar_candidatos(precio)

        # Si el precio está ubicado entre exactamente
        # dos productos, puede corresponder a ambos.
        if len(candidatos) == 2:

            indices = [
                candidato["indice"]
                for candidato in candidatos
            ]

            if all(
                productos[indice].get("precio") is None
                for indice in indices
            ):
                for indice in indices:
                    productos[indice]["precio"] = precio["valor"]

                continue

        # Si no hay dos candidatos claros,
        # se intenta una asociación individual.
        asociar_elementos([precio], "precio")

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

    pagina_datos = {
        "line_blocks": lineas_nativas,
        "images": layout.get("images", []),
        "ocr_lines": lineas_ocr
    }

    imagenes = detectar_imagenes_producto(
        pagina_datos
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

    productos = construir_productos_iniciales(
        resultado_asociacion
    )

    # --------------------------------------------------
    # 5. DETECTAR CÓDIGOS, PRECIOS Y OTROS DATOS
    # --------------------------------------------------

    codigos = detectar_codigos(lineas_datos)

    precios = detectar_precios(lineas_datos)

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
