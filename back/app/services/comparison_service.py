import re
import unicodedata
from dataclasses import dataclass, asdict
from typing import Optional

from rapidfuzz import fuzz, process  # pip install rapidfuzz

UMBRAL_SIMILITUD = 80  # 0-100, para emparejar por descripción

# Palabras (prefijos) que identifican cada columna en los encabezados
ENCABEZADOS = {
    "precio": ["precio", "importe", "valor", "pvp", "costo", "lista"],
    "codigo": ["codigo", "cod", "sku", "articulo", "art", "ref", "item"],
    "descripcion": ["descripcion", "detalle", "producto", "nombre", "concepto", "denominacion"],
}


# ---------------------------------------------------------------- utilidades
def _normalizar_texto(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z0-9\s]", " ", texto.lower())
    return re.sub(r"\s+", " ", texto).strip()


def _normalizar_codigo(codigo) -> Optional[str]:
    if codigo is None:
        return None
    codigo = re.sub(r"\s+", "", str(codigo)).upper()
    return codigo or None



def parse_precio(valor) -> Optional[float]:
    """
    Convierte precios con formatos argentinos e internacionales.

    Ejemplos:
    398.70      -> 398.70
    42,073.00   -> 42073.00
    3,148.858   -> 3148.858
    239.083     -> 239.083
    269.999     -> 269.999
    1.250,50    -> 1250.50
    1,250.50    -> 1250.50
    """

    if valor is None:
        return None

    s = re.sub(
        r"(?i)\s|\$|ars|usd|u\$s|€",
        "",
        str(valor)
    )

    if not re.fullmatch(r"-?[\d.,]+", s):
        return None

    if not re.search(r"\d", s):
        return None

    if "," in s and "." in s:

        # El último separador determina el decimal.
        if s.rfind(",") > s.rfind("."):
            # Formato argentino: 1.250,50
            s = s.replace(".", "").replace(",", ".")
        else:
            # Formato internacional: 1,250.50
            s = s.replace(",", "")

    elif "," in s:

        # Una coma con 1 a 3 dígitos finales se interpreta
        # como decimal si no hay otros separadores.
        partes = s.rsplit(",", 1)

        if len(partes[1]) in (1, 2, 3):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")

    # Si solamente hay puntos, se conservan como decimales.

    try:
        return float(s)
    except ValueError:
        return None



def _celda(valor) -> str:
    return re.sub(r"\s+", " ", str(valor or "")).strip()


def extraer_presentacion(descripcion: str) -> Optional[str]:
    """
    Detecta presentaciones habituales dentro de la descripción.
    No modifica ni elimina información de la descripción original.
    """

    if not descripcion:
        return None

    texto = _celda(descripcion).upper()

    patrones = [
        # Ejemplos: X 500 ML, X 250 GR, X 1 KG
        r"\b(?:X\s*)?\d+(?:[.,]\d+)?\s*(?:ML|CC|L|LT|GR|G|KG|MG)\b",

        # Ejemplos: X 500, X 20, X 10V
        r"\bX\s*\d+(?:[.,]\d+)?\s*[A-Z]*\b",

        # Ejemplos: 10 X 10, 20 X 5
        r"\b\d+\s*X\s*\d+\b",

        # Ejemplos: PACK X 20, CAJA X 12
        r"\b(?:PACK|CAJA|BLISTER|TIRA|SET)\s*X?\s*\d+\b",
    ]

    encontrados = []

    for patron in patrones:
        for coincidencia in re.finditer(patron, texto):
            valor = coincidencia.group(0).strip()

            if valor not in encontrados:
                encontrados.append(valor)

    if not encontrados:
        return None

    return " / ".join(encontrados)



# ------------------------------------------- OCR: separación de columnas

# Posiciones horizontales aproximadas para esta primera prueba.
# Se ajustarán según los resultados obtenidos.
COLUMNAS_OCR = {
    "codigo": (140, 195),
    "descripcion": (195, 350),
    "presentacion": (350, 450),
    "precio": (450, 560),
}


def _clasificar_bloque_ocr(bloque: dict) -> Optional[str]:
    """Identifica a qué columna pertenece un bloque OCR según su posición X."""

    x0 = bloque.get("x0")

    if x0 is None:
        return None

    for columna, (inicio, fin) in COLUMNAS_OCR.items():
        if inicio <= x0 < fin:
            return columna

    return None


def _separar_fila_ocr(fila: dict) -> dict:
    """Separa los bloques de una fila OCR en columnas."""

    resultado = {
        "codigo": [],
        "descripcion": [],
        "presentacion": [],
        "precio": [],
    }

    bloques = fila.get("blocks", [])

    for bloque in bloques:
        columna = _clasificar_bloque_ocr(bloque)

        if columna:
            resultado[columna].append(bloque.get("text", ""))

    return {
        columna: " ".join(textos).strip()
        for columna, textos in resultado.items()
    }

# ------------------------------------------- NORMALIZACIÓN GENÉRICA OCR

def normalizar_descripcion(descripcion: str) -> str:
    """
    Normaliza una descripción sin depender de nombres de productos.
    Conserva palabras, números y unidades.
    """

    texto = str(descripcion or "").lower().strip()

    # Normalizar acentos.
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        caracter for caracter in texto
        if not unicodedata.combining(caracter)
    )

    # Unificar espacios.
    texto = re.sub(r"\s+", " ", texto)

    # Quitar espacios innecesarios alrededor de signos.
    texto = re.sub(r"\s+([.,/-])", r"\1", texto)
    texto = re.sub(r"([.,/-])\s+", r"\1", texto)

    return texto.strip()


def normalizar_presentacion(presentacion):
    """
    Normaliza presentaciones para poder compararlas.

    Ejemplos:
    500 ML  -> 500 ml
    500 CC  -> 500 ml
    1 L     -> 1000 ml
    1 LT    -> 1000 ml
    500 GR  -> 500 g
    500 G   -> 500 g
    1 KG    -> 1000 g
    1000 MG -> 1 g
    X 12    -> x 12
    """

    if not presentacion:
        return None

    texto = str(presentacion).upper().strip()
    texto = texto.replace(",", ".")
    texto = re.sub(r"\s+", " ", texto)

    # Normalizar volumen y peso.
    patron = (
        r"(?<![A-Z0-9])"
        r"(X\s*)?"
        r"(\d+(?:\.\d+)?)\s*"
        r"(ML|CC|LT|L|GR|G|KG|MG)"
        r"\b"
    )

    factores = {
        "ML": ("ml", 1),
        "CC": ("ml", 1),
        "L": ("ml", 1000),
        "LT": ("ml", 1000),
        "G": ("g", 1),
        "GR": ("g", 1),
        "KG": ("g", 1000),
        "MG": ("g", 0.001),
    }

    def reemplazar(match):
        prefijo = "x " if match.group(1) else ""
        cantidad = float(match.group(2))
        unidad_original = match.group(3)

        unidad_final, factor = factores[unidad_original]
        cantidad_final = cantidad * factor

        # Evitar decimales innecesarios.
        cantidad_texto = f"{cantidad_final:.10f}".rstrip("0").rstrip(".")

        return f"{prefijo}{cantidad_texto} {unidad_final}"

    texto = re.sub(patron, reemplazar, texto)

    # Normalizar espacios y formato de cantidades.
    texto = re.sub(r"\s+", " ", texto).strip().lower()

    return texto


def normalizar_precio_ocr(precio: str) -> Optional[float]:
    """
    Interpreta precios con formatos habituales.
    No intenta adivinar dígitos perdidos o agregados por el OCR.
    """

    return parse_precio(precio)


# ------------------------------------------- extracción: tablas -> ítems
def _detectar_columnas(fila: list) -> Optional[dict]:
    """Si la fila parece un encabezado, devuelve {'precio': i, 'codigo': j, 'descripcion': k}."""
    mapeo: dict[str, int] = {}
    for idx, celda in enumerate(fila):
        tokens = _normalizar_texto(_celda(celda)).split()
        for rol, claves in ENCABEZADOS.items():
            if rol in mapeo:
                continue
            if any(t.startswith(k) for t in tokens for k in claves):
                mapeo[rol] = idx
                break
    if "precio" in mapeo and ("descripcion" in mapeo or "codigo" in mapeo):
        return mapeo
    return None


def _items_desde_tablas(tablas: list[dict]) -> list[dict]:
    items: list[dict] = []
    ultimo_mapeo: Optional[dict] = None
    ultimo_ncols: Optional[int] = None

    for tabla in tablas:
        # PDF: {"page": n, "rows": [...]}  |  Word: directamente la lista de filas
        filas = tabla.get("rows") if isinstance(tabla, dict) else tabla
        if not filas:
            continue

        mapeo, inicio = None, 0
        for i, fila in enumerate(filas[:3]):          # buscar encabezado en las primeras filas
            mapeo = _detectar_columnas(fila)
            if mapeo:
                inicio = i + 1
                ultimo_mapeo, ultimo_ncols = mapeo, len(fila)
                break

        # Tabla que continúa en la página siguiente (sin encabezado): reusar el anterior
        if not mapeo and ultimo_mapeo and len(filas[0]) == ultimo_ncols:
            mapeo = ultimo_mapeo
        if not mapeo:
            continue

        for fila in filas[inicio:]:
            def col(rol):
                idx = mapeo.get(rol)
                return _celda(fila[idx]) if idx is not None and idx < len(fila) else ""

            precio = parse_precio(col("precio"))
            descripcion, codigo = col("descripcion"), col("codigo")
            if precio is None or not (descripcion or codigo):
                continue
            items.append({"codigo": codigo or None, "descripcion": descripcion or codigo, "precio": precio})
    return items


# ------------------------------------- extracción: texto plano (fallback)
_RE_LINEA = re.compile(r"^(?P<texto>.+?)\s+\$?\s*(?P<precio>\d[\d.,]*)\s*$")
# Código de producto: empieza con letras, ej. A001, ABC-123, SKU_45
_RE_CODIGO = re.compile(r"^[A-Za-z]{1,4}[-_]?\d+[A-Za-z]?$")


def _items_desde_texto(texto: str) -> list[dict]:
    """Líneas del estilo: CODIGO descripción ... precio (todo en una línea)."""
    items = []
    for linea in (texto or "").splitlines():
        m = _RE_LINEA.match(linea.strip())
        
        if "ACTRON" in linea.upper():
            print(
                "[DEBUG ACTRON TEXTO]",
                repr(linea),
                "| MATCH:",
                m.groupdict() if m else None,
                flush=True
            ) 
        
        if not m:
            continue
        precio = parse_precio(m.group("precio"))
        if precio is None:
            continue
        texto_item = m.group("texto").strip()
        codigo = None
        partes = texto_item.split(maxsplit=1)
        if len(partes) == 2 and _RE_CODIGO.match(partes[0]):
            codigo, texto_item = partes
        items.append({"codigo": codigo, "descripcion": texto_item, "precio": precio})
    return items





def _items_desde_bloques_pdf(extraccion: dict) -> list[dict]:
    """
    Extrae productos de bloques nativos de PyMuPDF.
    Separa las columnas y obtiene exclusivamente el precio de Lista 6.
    """

    items = []

    for pagina in extraccion.get("pages", []):
        bloques = pagina.get("blocks", [])

        if not bloques:
            continue

        columna_izquierda = []
        columna_derecha = []

        for bloque in bloques:
            x0 = bloque.get("x0", 0)

            if x0 < 300:
                columna_izquierda.append(bloque)
            else:
                columna_derecha.append(bloque)

        for columna in (columna_izquierda, columna_derecha):
            columna.sort(key=lambda b: b.get("y0", 0))

            for bloque in columna:

                lineas = [
                    linea.strip()
                    for linea in bloque.get("text", "").splitlines()
                    if linea.strip()
                ]

                if len(lineas) < 4:
                    continue

                codigo = lineas[0]

                if not re.fullmatch(r"\d{1,6}", codigo):
                    continue

                # Lista 6 y Lista 15.
                precio_texto = lineas[-2]
                precio_lista_6 = parse_precio(precio_texto)

                if precio_lista_6 is None:
                    continue

                descripcion = " ".join(lineas[1:-2]).strip()

                if not descripcion:
                    continue

                presentacion = extraer_presentacion(descripcion)

                items.append({
                    "codigo": codigo,
                    "descripcion": descripcion,
                    "presentacion": presentacion,
                    "precio": precio_lista_6,
                    "precio_original": precio_texto,
                    "pagina": pagina.get("page"),
                    "origen": "bloques_pdf",
                    "requiere_revision": False
                })

    return items



"""Funcion para asociar y reconocer productos por imagenes dando posibles candidatos"""

def _items_desde_catalogo(extraccion: dict) -> list[dict]:
    """
    Detecta posibles productos en catálogos con diseño editorial.
    Utiliza bloques visuales, coordenadas e imágenes.
    """

    candidatos = []

    for pagina in extraccion.get("pages", []):

        bloques = pagina.get("layout_blocks", [])
        imagenes = pagina.get("images", [])

        if not bloques:
            continue

        codigos = []
        precios = []
        descripciones = []

        for bloque in bloques:

            texto = bloque.get("text", "").strip()

            if not texto:
                continue

            # Detectar códigos numéricos independientes.
            if re.fullmatch(r"\d{1,6}", texto):
                codigos.append(bloque)
                continue

            # Detectar precios.
            precio = parse_precio(texto)

            if precio is not None:
                if re.search(r"\d", texto):
                    precios.append({
                        **bloque,
                        "valor": precio
                    })
                continue

            # Conservar textos que podrían ser descripciones.
            if len(texto) >= 3:
                descripciones.append(bloque)

        print(
            f"[CATALOGO] Página {pagina['page']} | "
            f"Códigos: {len(codigos)} | "
            f"Precios: {len(precios)} | "
            f"Descripciones: {len(descripciones)} | "
            f"Imágenes: {len(imagenes)}",
            flush=True
        )

        candidatos.append({
            "pagina": pagina["page"],
            "codigos": codigos,
            "precios": precios,
            "descripciones": descripciones,
            "imagenes": imagenes
        })

    return candidatos



def _asociar_productos_catalogo(extraccion: dict) -> list[dict]:
    """
    Asocia imágenes, descripciones y precios mediante proximidad
    espacial. No requiere códigos ni tablas.
    """

    productos = []

    for pagina in extraccion.get("pages", []):

        bloques = pagina.get("layout_blocks", [])
        imagenes = pagina.get("images", [])
        
        # Dimensiones de la página
        alto_pagina = pagina.get("page_height", 842)

        # Excluir encabezados y pies de página
        bloques = [
            bloque
            for bloque in bloques
            if bloque["y0"] >= 60
            and bloque["y1"] < alto_pagina - 40
        ]

        if not bloques or not imagenes:
            continue

        # Distancia entre dos rectángulos.
        def distancia(a, b):

            dx = max(
                b["x0"] - a["x1"],
                a["x0"] - b["x1"],
                0
            )

            dy = max(
                b["y0"] - a["y1"],
                a["y0"] - b["y1"],
                0
            )

            return (dx ** 2 + dy ** 2) ** 0.5

        print("\n[DEBUG DISTRIBUCION DE PAGINA]", flush=True)

        for bloque in bloques:
            print(
                f"Y0: {bloque['y0']:.2f} | "
                f"Y1: {bloque['y1']:.2f} | "
                f"X0: {bloque['x0']:.2f} | "
                f"X1: {bloque['x1']:.2f} | "
                f"TEXTO: {bloque['text']!r}",
                flush=True
            )

        # Detectar la primera posición vertical de los precios.
        bloques_precio = [
            bloque
            for bloque in bloques
            if parse_precio(bloque["text"]) is not None
        ]

        if bloques_precio:

            primer_precio_y = min(
                bloque["y0"]
                for bloque in bloques_precio
            )

            # Excluir textos ubicados por encima de la zona
            # donde comienzan los productos.
            bloques = [
                bloque
                for bloque in bloques
                if bloque["y0"] >= primer_precio_y
            ]

        # Asignar cada bloque a la imagen correspondiente
        # utilizando su posición horizontal y vertical.
        grupos = [[] for _ in imagenes]

        for bloque in bloques:

            candidatos = []

            for i, imagen in enumerate(imagenes):

                # Centro horizontal de ambos elementos.
                centro_bloque = (bloque["x0"] + bloque["x1"]) / 2
                centro_imagen = (imagen["x0"] + imagen["x1"]) / 2

                # Diferencia horizontal entre centros.
                diferencia_x = abs(centro_bloque - centro_imagen)

                # Distancia vertical entre los elementos.
                diferencia_y = distancia(bloque, imagen)

                # Ancho de la imagen.
                ancho_imagen = imagen["x1"] - imagen["x0"]

                # El bloque debe estar dentro de la región
                # horizontal aproximada de la imagen.
                if diferencia_x <= ancho_imagen * 0.85:
                    candidatos.append({
                        "indice": i,
                        "distancia": diferencia_y + diferencia_x * 0.5
                    })

            if candidatos:

                mejor = min(
                    candidatos,
                    key=lambda c: c["distancia"]
                )

                if mejor["distancia"] <= 250:
                    grupos[mejor["indice"]].append({
                        **bloque,
                        "_distancia": mejor["distancia"]
                    })

        # Reconstruir los productos.
        for imagen, grupo in zip(imagenes, grupos):

            if not grupo:
                continue

            precios = []
            descripciones = []

            for bloque in grupo:

                texto = bloque["text"].strip()
                precio = parse_precio(texto)

                if precio is not None:
                    precios.append({
                        **bloque,
                        "valor": precio
                    })

                elif re.search(r"[A-Za-zÁÉÍÓÚáéíóúÑñ]", texto):
                    descripciones.append(bloque)

            if not precios or not descripciones:
                continue

            # Elegir el precio más cercano a la imagen.
            precio_elegido = min(
                precios,
                key=lambda p: p["_distancia"]
            )

            # Ordenar los textos por su posición en la página.
            descripciones.sort(
                key=lambda b: (b["y0"], b["x0"])
            )

            descripcion = " ".join(
                bloque["text"].strip()
                for bloque in descripciones
            )

            productos.append({
                "codigo": None,
                "descripcion": descripcion,
                "precio": precio_elegido["valor"],
                "imagen": {
                    "x0": imagen["x0"],
                    "y0": imagen["y0"],
                    "x1": imagen["x1"],
                    "y1": imagen["y1"]
                },
                "pagina": pagina["page"]
            })

    return productos



def _items_desde_ocr(extraccion: dict) -> list[dict]:
    """Convierte las filas reconstruidas por OCR en productos."""

    print("[DEBUG] Se ejecuto _items_desde_ocr()", flush=True)
    
    print("[DEBUG] Cantidad de páginas:", len(extraccion.get("pages", [])), flush=True)

    for pagina in extraccion.get("pages", []):
        print(
            "[DEBUG] Página:",
            pagina.get("page"),
            "| Método:",
            pagina.get("extraction_method"),
            "| Filas:",
            len(pagina.get("rows", [])),
            flush=True
        )

    items = []

    for pagina in extraccion.get("pages", []):
        for fila in pagina.get("rows", []):

            columnas = {
                "codigo": [],
                "descripcion": [],
                "presentacion": [],
                "precio": []
            }

            bloques = fila.get("blocks", [])


            print(
                "[DEBUG BLOQUES COMPLETOS]",
                [
                    {
                        "x0": b.get("x0"),
                        "x1": b.get("x1"),
                        "text": b.get("text"),
                    }
                    for b in bloques
                ],
                flush=True
            )



            # Clasificar los bloques según su posición horizontal.
            for bloque in bloques:
                columna = _clasificar_bloque_ocr(bloque)

                if not columna:
                    continue

                texto = _celda(bloque.get("text", ""))

                if not texto:
                    continue

                # Ignorar símbolos sueltos, pero conservar palabras
                # aunque tengan confianza OCR baja.
                if not re.search(r"[A-Za-zÁÉÍÓÚáéíóúÑñ0-9]", texto):
                    continue

                columnas[columna].append(bloque)

            # Ordenar los bloques de izquierda a derecha.
            for columna in columnas:
                columnas[columna].sort(
                    key=lambda bloque: bloque.get("x0", 0)
                )

            # Reconstruir los textos.
            codigo = " ".join(
                _celda(b["text"]) for b in columnas["codigo"]
            ).strip()

            descripcion = " ".join(
                _celda(b["text"]) for b in columnas["descripcion"]
            ).strip()

            presentacion = " ".join(
                _celda(b["text"]) for b in columnas["presentacion"]
            ).strip()

            # Obtener los bloques del precio.
            bloques_precio = columnas["precio"]

            print(
                f"[DEBUG FILA] Descripcion: {descripcion} | "
                f"Bloques precio: {[b.get('text') for b in bloques_precio]}",
                flush=True
            )

            candidatos_precio = [
                bloque for bloque in bloques_precio
                if re.search(r"\d", str(bloque.get("text", "")))
            ]

            if not candidatos_precio:
                continue

            # Seleccionar el bloque con mayor cantidad de dígitos.
            candidatos_precio.sort(
                key=lambda bloque: (
                    len(re.sub(r"\D", "", str(bloque.get("text", "")))),
                    len(str(bloque.get("text", ""))),
                    bloque.get("x0", 0)
                ),
                reverse=True
            )

            bloque_principal = candidatos_precio[0]

            precio_texto = _celda(
                bloque_principal.get("text", "")
            )

            precio = normalizar_precio_ocr(precio_texto)

            print(
                f"[OCR PRECIO] Descripcion: {descripcion} | "
                f"Codigo: {codigo} | "
                f"Bloques: {[(b.get('text'), b.get('confidence')) for b in bloques_precio]} | "
                f"Seleccionado: {precio_texto} | "
                f"Resultado: {precio}",
                flush=True
            )

            if precio is None or not descripcion:
                continue

            precio_original = " ".join(
                _celda(b["text"]) for b in bloques_precio
            )

            confianzas = [
                b["confidence"]
                for b in bloques
                if isinstance(b.get("confidence"), (int, float))
            ]

            confianza_precio = bloque_principal.get("confidence")

            requiere_revision = (
                len(candidatos_precio) > 1
                or confianza_precio is None
                or confianza_precio < 85
            )

            items.append({
                "codigo": codigo or None,
                "descripcion": descripcion,
                "presentacion": presentacion,
                "precio": precio,
                "descripcion_original": descripcion,
                "presentacion_original": presentacion,
                "precio_original": precio_original,
                "origen": "ocr",
                "confianza": confianza_precio,
                "requiere_revision": requiere_revision
            })

    return items


def _items_desde_ia(extraccion: dict) -> list[dict]:
    """
    Recupera los productos detectados por IA desde la lista raíz
    extraccion["productos"].

    Admite productos con nombre, descripción, código,
    presentación y precio.
    """

    productos = extraccion.get("productos", [])

    if not isinstance(productos, list):
        return []

    items = []

    for producto in productos:

        if not isinstance(producto, dict):
            continue

        precio = parse_precio(producto.get("precio"))

        if precio is None:
            print(
                "[DEBUG CONSERVADO SIN PRECIO]",
                "pagina=", producto.get("pagina"),
                "codigo=", producto.get("codigo"),
                "descripcion=", producto.get("descripcion"),
                flush=True
            )

        codigo = producto.get("codigo")

        if str(codigo).strip() in {"77", "891"}:
            print("[DEBUG CODIGO]", producto, flush=True)

        descripcion = (
            producto.get("descripcion")
            or producto.get("nombre")
            or codigo
            or ""
        )

        descripcion = _celda(descripcion)

        presentacion = _celda(
            producto.get("presentacion", "")
        )

        if not codigo and precio is None:
            continue

        items.append({
            "codigo": codigo or None,
            "descripcion": descripcion,
            "nombre": _celda(producto.get("nombre", "")),
            "presentacion": presentacion or None,
            "precio": precio,
            "pagina": producto.get("pagina"),
            "origen": producto.get("origen") or "ia",
            "confianza": producto.get("confianza"),
            "requiere_revision": bool(
                producto.get("requiere_revision", False)
            )
        })

    return items


def _deduplicar_items(items: list[dict]) -> list[dict]:
    """
    Elimina registros exactamente repetidos sin fusionar
    productos diferentes que tengan el mismo código o precio.
    """

    resultado = []
    posiciones = {}

    for item in items:

        codigo = _normalizar_codigo(item.get("codigo"))
        descripcion = _normalizar_texto(
            item.get("descripcion") or item.get("nombre") or ""
        )
        presentacion = _normalizar_texto(
            item.get("presentacion") or ""
        )
        precio = parse_precio(item.get("precio"))
        pagina = item.get("pagina")

        # La página permite conservar apariciones legítimas
        # del mismo producto en distintas páginas.
        if codigo:
            clave = (
                pagina,
                codigo,
                precio,
                descripcion,
                presentacion
            )
        else:
            clave = (
                pagina,
                descripcion,
                presentacion,
                precio
            )

        if clave not in posiciones:
            posiciones[clave] = len(resultado)
            resultado.append(item)
            continue

        # Si el registro repetido aporta datos adicionales,
        # completar el primero sin sobrescribir información.
        existente = resultado[posiciones[clave]]

        for campo, valor in item.items():
            if valor not in (None, "") and existente.get(campo) in (None, ""):
                existente[campo] = valor

    return resultado



def extraer_items(extraccion: dict) -> tuple[list[dict], str]:

    print("[DEBUG] Se ejecuto extraer_items()", flush=True)

    # --------------------------------------------------------
    # 1. DOCUMENTOS PDF PROCESADOS POR EL FLUJO HIBRIDO
    # --------------------------------------------------------

    es_pdf_hibrido = (
        isinstance(extraccion.get("pages_to_process"), dict)
        and "productos" in extraccion
    )

    if es_pdf_hibrido:

        print(
            "[DEBUG] Documento PDF hibrido: recuperando productos existentes.",
            flush=True
        )

        items_finales = _items_desde_ia(extraccion)
        items_finales = _deduplicar_items(items_finales)

        origenes = {
            str(item.get("origen") or "").strip().lower()
            for item in items_finales
        }

        tiene_ia = bool(origenes.intersection({"ia", "gemini", "ai"}))

        tiene_tradicional = any(
            origen not in {"", "ia", "gemini", "ai"}
            for origen in origenes
        )

        if tiene_ia and tiene_tradicional:
            origen_final = "mixto"
        elif tiene_ia:
            origen_final = "ia"
        elif tiene_tradicional:
            origen_final = "tradicional"
        else:
            origen_final = "sin_resultados"

        print(
            f"[DEBUG] Productos recuperados: {len(items_finales)}",
            flush=True
        )

        print(
            f"[DEBUG] Origen de los productos: {origen_final}",
            flush=True
        )

        return items_finales, origen_final

    # --------------------------------------------------------
    # 2. DOCUMENTOS CON EXTRACCION TRADICIONAL
    # --------------------------------------------------------

    paginas = extraccion.get("pages", [])


    # --------------------------------------------------------
    # 1. EXTRAER RESULTADOS TRADICIONALES
    # --------------------------------------------------------

    items_tradicionales = []
    origen_tradicional = "sin_resultados"

    tiene_ocr = any(
        pagina.get("extraction_method") == "ocr"
        for pagina in paginas
    )

    if tiene_ocr:

        print("[DEBUG] Intentando extraer mediante OCR", flush=True)

        items_ocr = _items_desde_ocr(extraccion)

        if items_ocr:
            items_tradicionales = items_ocr
            origen_tradicional = "ocr"

    # Si OCR no produjo resultados, intentar tablas.
    if not items_tradicionales:

        print("[DEBUG] Intentando extraer mediante tablas", flush=True)

        items_tablas = _items_desde_tablas(
            extraccion.get("tables") or []
        )

        if items_tablas:
            items_tradicionales = items_tablas
            origen_tradicional = "tablas"

    # Si no hay resultados, intentar bloques PDF.
    if not items_tradicionales:

        print("[DEBUG] Intentando extraer mediante bloques PDF", flush=True)

        items_bloques = _items_desde_bloques_pdf(extraccion)

        if items_bloques:
            items_tradicionales = items_bloques
            origen_tradicional = "bloques_pdf"

    # Último recurso tradicional: asociación visual del catálogo.
    if not items_tradicionales:

        print("[DEBUG] Intentando extraer mediante catálogo tradicional", flush=True)

        candidatos_catalogo = _items_desde_catalogo(extraccion)

        print(
            "[DEBUG] Páginas analizadas como catálogo:",
            len(candidatos_catalogo),
            flush=True
        )

        productos_catalogo = _asociar_productos_catalogo(extraccion)

        print(
            "[DEBUG] Productos asociados:",
            len(productos_catalogo),
            flush=True
        )

        if productos_catalogo:
            items_tradicionales = productos_catalogo
            origen_tradicional = "catalogo"

    # --------------------------------------------------------
    # 2. RECUPERAR RESULTADOS DE IA
    # --------------------------------------------------------

    print("[DEBUG] Recuperando productos de IA", flush=True)

    items_ia = _items_desde_ia(extraccion)

    print(
        "[DEBUG] Productos tradicionales:",
        len(items_tradicionales),
        flush=True
    )

    print(
        "[DEBUG] Productos IA:",
        len(items_ia),
        flush=True
    )

    # --------------------------------------------------------
    # 3. UNIFICAR AMBOS EXTRACTORES
    # --------------------------------------------------------

    items_finales = (
        items_tradicionales
        + items_ia
    )

    items_finales = _deduplicar_items(items_finales)

    print(
        "[DEBUG] Productos totales después de unificar:",
        len(items_finales),
        flush=True
    )

    if items_tradicionales and items_ia:
        origen_final = "mixto"

    elif items_ia:
        origen_final = "ia"

    elif items_tradicionales:
        origen_final = origen_tradicional

    else:
        origen_final = "sin_resultados"

    return items_finales, origen_final



# ------------------------------------------------------------ comparación
@dataclass
class Item:
    codigo: Optional[str]
    descripcion: str
    precio: Optional[float]
    clave: str
    presentacion: Optional[str] = None
    origen: Optional[str] = None
    confianza: Optional[float] = None
    requiere_revision: bool = False


def _a_item(raw: dict) -> Optional[Item]:

    precio = parse_precio(raw.get("precio"))

    codigo = _normalizar_codigo(raw.get("codigo"))

    descripcion = (
        raw.get("descripcion")
        or raw.get("nombre")
        or codigo
        or ""
    )

    descripcion = _celda(descripcion)

    # No conservar registros sin código ni descripción.
    if not codigo and not descripcion:
        return None

    presentacion = _celda(
        raw.get("presentacion", "")
    )

    if not presentacion:
        presentacion = extraer_presentacion(descripcion) or ""

    return Item(
        codigo=codigo,
        descripcion=descripcion,
        precio=precio,
        clave=_normalizar_texto(descripcion),
        presentacion=presentacion or None,
        origen=raw.get("origen"),
        confianza=raw.get("confianza"),
        requiere_revision=bool(
            raw.get("requiere_revision", False)
        )
    )



def _presentaciones_compatibles(a: Item, b: Item) -> bool:
    """
    Dos productos son compatibles si sus presentaciones coinciden
    después de normalizar las unidades.

    Si uno tiene presentación y el otro no, no se consideran
    automáticamente el mismo producto.
    """

    presentacion_a = normalizar_presentacion(a.presentacion or "")
    presentacion_b = normalizar_presentacion(b.presentacion or "")

    # Ninguno tiene presentación: se permite comparar.
    if not presentacion_a and not presentacion_b:
        return True

    # Solo uno tiene presentación: no se emparejan.
    if not presentacion_a or not presentacion_b:
        return False

    return presentacion_a == presentacion_b



def _diferencia(a: Item, b: Item, criterio: str, similitud: float) -> dict:

    if a.precio is None or b.precio is None:
        dif = None
        pct = None
        estado = "sin_precio"
    else:
        dif = round(b.precio - a.precio, 2)
        pct = round(dif / a.precio * 100, 2) if a.precio else None

        estado = "igual" if dif == 0 else (
            "subio" if dif > 0 else "bajo"
        )

    revisar = (
        a.requiere_revision
        or b.requiere_revision
        or a.precio is None
        or b.precio is None
        or (criterio == "descripcion" and similitud < 95)
    )

    return {
        "codigo": a.codigo or b.codigo,
        "descripcion_a": a.descripcion,
        "descripcion_b": b.descripcion,
        "presentacion_a": a.presentacion,
        "presentacion_b": b.presentacion,
        "precio_a": a.precio,
        "precio_b": b.precio,
        "diferencia": dif,
        "variacion_pct": pct,
        "estado": estado,
        "emparejado_por": criterio,
        "similitud": round(similitud, 1),
        "revisar": revisar,
        "confianza_a": a.confianza,
        "confianza_b": b.confianza,
        "origen_a": a.origen,
        "origen_b": b.origen,
    }


def comparar_listas(lista_a: list[dict], lista_b: list[dict]) -> dict:
    """A = lista base; B = lista nueva."""

    items_a = [i for i in map(_a_item, lista_a) if i]
    items_b = [i for i in map(_a_item, lista_b) if i]

    usados_a: set[int] = set()
    usados_b: set[int] = set()
    coincidencias: list[dict] = []

    # 1) Buscar coincidencias por código y presentación.
    por_codigo_b: dict[str, list[int]] = {}

    for ib, item in enumerate(items_b):
        if item.codigo:
            por_codigo_b.setdefault(item.codigo, []).append(ib)

    for ia, a in enumerate(items_a):

        if not a.codigo:
            continue

        candidatos = por_codigo_b.get(a.codigo, [])

        for ib in candidatos:

            if ib in usados_b:
                continue

            b = items_b[ib]

            if not _presentaciones_compatibles(a, b):
                continue

            usados_a.add(ia)
            usados_b.add(ib)

            coincidencias.append(
                _diferencia(a, b, "codigo", 100)
            )

            break

    # 2) Buscar los productos restantes por descripción,
    # pero solamente entre presentaciones compatibles.
    for ia, a in enumerate(items_a):

        if ia in usados_a or not a.clave:
            continue

        pendientes_compatibles = {
            ib: b.clave
            for ib, b in enumerate(items_b)
            if ib not in usados_b
            and b.clave
            and _presentaciones_compatibles(a, b)
        }

        if not pendientes_compatibles:
            continue

        resultado = process.extractOne(
            a.clave,
            pendientes_compatibles,
            scorer=fuzz.token_sort_ratio,
            score_cutoff=UMBRAL_SIMILITUD
        )

        if resultado:

            _, score, ib = resultado

            b = items_b[ib]

            usados_a.add(ia)
            usados_b.add(ib)

            coincidencias.append(
                _diferencia(a, b, "descripcion", score)
            )

    def sin_clave(items, usados):
        return [
            {
                k: v
                for k, v in asdict(item).items()
                if k != "clave"
            }
            for i, item in enumerate(items)
            if i not in usados
        ]

    solo_a = sin_clave(items_a, usados_a)
    solo_b = sin_clave(items_b, usados_b)

    con_cambio = [
        c for c in coincidencias
        if c["estado"] in ("subio", "bajo")
    ]

    sin_precio = [
        c for c in coincidencias
        if c["estado"] == "sin_precio"
    ]

    sin_cambio = [
        c for c in coincidencias
        if c["estado"] == "igual"
    ]

    con_cambio.sort(
        key=lambda c: abs(c["variacion_pct"] or 0),
        reverse=True
    )

    return {
        "resumen": {
            "total_a": len(items_a),
            "total_b": len(items_b),
            "coincidencias": len(coincidencias),
            "con_cambio_de_precio": len(con_cambio),
            "suben": sum(
                1 for c in con_cambio
                if c["estado"] == "subio"
            ),
            "bajan": sum(
                1 for c in con_cambio
                if c["estado"] == "bajo"
            ),
            "sin_cambio": len(sin_cambio),
            "sin_precio": len(sin_precio),
            "solo_en_a": len(solo_a),
            "solo_en_b": len(solo_b),
        },
        "cambios": con_cambio,
        "coincidencias": coincidencias,
        "solo_en_a": solo_a,
        "solo_en_b": solo_b,
    }


def comparar_documentos(extraccion_a: dict, extraccion_b: dict) -> dict:
    """Punto de entrada: recibe la salida de process_document() de cada archivo."""
    items_a, origen_a = extraer_items(extraccion_a)
    items_b, origen_b = extraer_items(extraccion_b)

    advertencias = []
    for nombre, items, origen in (("A", items_a, origen_a), ("B", items_b, origen_b)):
        if not items:
            advertencias.append(f"No se detectaron precios en el documento {nombre}. "
                                "¿Es un PDF escaneado o una tabla sin encabezados?")
        elif origen == "texto":
            advertencias.append(f"Documento {nombre}: no se encontraron tablas, "
                                "se leyó desde texto plano (menos preciso).")

    resultado = comparar_listas(items_a, items_b)
    resultado["advertencias"] = advertencias
    return resultado