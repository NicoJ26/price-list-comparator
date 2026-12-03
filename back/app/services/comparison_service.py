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
    """Acepta '$ 1.250,50', '1250.5', '1,250.50', 'ARS 980', etc. Devuelve None si no es un precio."""
    if valor is None:
        return None
    s = re.sub(r"(?i)\s|\$|ars|usd|u\$s|€", "", str(valor))
    if not re.fullmatch(r"-?[\d.,]+", s) or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):          # 1.250,50
            s = s.replace(".", "").replace(",", ".")
        else:                                     # 1,250.50
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if re.search(r",\d{1,2}$", s) else s.replace(",", "")
    elif "." in s and not re.search(r"\.\d{1,2}$", s):   # 1.250
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def _celda(valor) -> str:
    return re.sub(r"\s+", " ", str(valor or "")).strip()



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


def normalizar_presentacion(presentacion: str) -> str:
    """Normaliza el formato de presentación sin cambiar su significado."""

    texto = normalizar_descripcion(presentacion)

    # Unificar espacios entre cantidad y unidad.
    texto = re.sub(r"(\d)\s+(ml|kg|mg|g|l)\b", r"\1 \2", texto)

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

        # Separar las dos columnas por su coordenada horizontal.
        columna_izquierda = []
        columna_derecha = []

        for bloque in bloques:
            x0 = bloque.get("x0", 0)

            if x0 < 300:
                columna_izquierda.append(bloque)
            else:
                columna_derecha.append(bloque)

        # Procesar cada columna independientemente.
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

                # El primer renglón debe ser un código numérico.
                codigo = lineas[0]

                if not re.fullmatch(r"\d{1,6}", codigo):
                    continue

                # Los dos últimos renglones son Lista 6 y Lista 15.
                precio_lista_6 = parse_precio(lineas[-2])

                if precio_lista_6 is None:
                    continue

                # La descripción puede ocupar varias líneas.
                descripcion = " ".join(lineas[1:-2]).strip()

                if not descripcion:
                    continue

                items.append({
                    "codigo": codigo,
                    "descripcion": descripcion,
                    "precio": precio_lista_6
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


def extraer_items(extraccion: dict) -> tuple[list[dict], str]:
    print("[DEBUG] Se ejecuto extraer_items()", flush=True)

    paginas = extraccion.get("pages", [])

    tiene_ocr = any(
        pagina.get("extraction_method") == "ocr"
        for pagina in paginas
    )

    if tiene_ocr:
        items_ocr = _items_desde_ocr(extraccion)
        if items_ocr:
            return items_ocr, "ocr"

    print("[DEBUG] Intentando extraer mediante tablas", flush=True)

    items_tablas = _items_desde_tablas(
        extraccion.get("tables") or []
    )

    print("[DEBUG] Analizando estructura de catálogo", flush=True)

    candidatos_catalogo = _items_desde_catalogo(extraccion)

    print(
        "[DEBUG] Páginas analizadas como catálogo:",
        len(candidatos_catalogo),
        flush=True
    )

    print("[DEBUG] Asociando productos del catálogo", flush=True)

    productos_catalogo = _asociar_productos_catalogo(extraccion)

    print(
        "[DEBUG] Productos asociados:",
        len(productos_catalogo),
        flush=True
    )

    for producto in productos_catalogo:
        print(
            "[PRODUCTO CATALOGO]",
            producto["descripcion"],
            "| Precio:",
            producto["precio"],
            "| Página:",
            producto["pagina"],
            flush=True
        )

    print("[DEBUG] Productos tablas:", len(items_tablas), flush=True)

    if items_tablas:
        return items_tablas, "tablas"

    print("[DEBUG] Intentando extraer mediante bloques PDF", flush=True)

    items = _items_desde_bloques_pdf(extraccion)


    print("[DEBUG] Productos bloques PDF:", len(items), flush=True)

    for item in items:
        if "ACTRON" in item["descripcion"].upper():
            print("[DEBUG ACTRON]", item, flush=True)

    # Si se encontraron productos mediante bloques PDF,
    # conservar el método tradicional.
    if items:
        return items, "bloques_pdf"

    # Si no hay productos tradicionales, utilizar el catálogo.
    if productos_catalogo:
        print(
            "[DEBUG] Utilizando productos del catálogo:",
            len(productos_catalogo),
            flush=True
        )

        return productos_catalogo, "catalogo"

    return [], "sin_resultados"



# ------------------------------------------------------------ comparación
@dataclass
class Item:
    codigo: Optional[str]
    descripcion: str
    precio: float
    clave: str
    origen: Optional[str] = None
    confianza: Optional[float] = None
    requiere_revision: bool = False



def _a_item(raw: dict) -> Optional[Item]:
    precio = raw.get("precio")

    if precio is None:
        return None

    descripcion = str(raw.get("descripcion", "")).strip()

    return Item(
        codigo=_normalizar_codigo(raw.get("codigo")),
        descripcion=descripcion,
        precio=float(precio),
        clave=_normalizar_texto(descripcion),
        origen=raw.get("origen"),
        confianza=raw.get("confianza"),
        requiere_revision=bool(raw.get("requiere_revision", False))
    )



def _diferencia(a: Item, b: Item, criterio: str, similitud: float) -> dict:
    dif = round(b.precio - a.precio, 2)
    pct = round(dif / a.precio * 100, 2) if a.precio else None

    estado = "igual" if dif == 0 else ("subio" if dif > 0 else "bajo")

    revisar = (
        a.requiere_revision
        or b.requiere_revision
        or (criterio == "descripcion" and similitud < 95)
    )

    return {
        "codigo": a.codigo or b.codigo,
        "descripcion_a": a.descripcion,
        "descripcion_b": b.descripcion,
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
    """A = lista base (la anterior / un proveedor), B = lista nueva (la otra)."""
    items_a = [i for i in map(_a_item, lista_a) if i]
    items_b = [i for i in map(_a_item, lista_b) if i]

    usados_a: set[int] = set()
    usados_b: set[int] = set()
    coincidencias: list[dict] = []

    # 1) Por código exacto
    por_codigo_b: dict[str, int] = {}
    for ib, it in enumerate(items_b):
        if it.codigo and it.codigo not in por_codigo_b:
            por_codigo_b[it.codigo] = ib

    for ia, a in enumerate(items_a):
        ib = por_codigo_b.get(a.codigo) if a.codigo else None
        if ib is not None and ib not in usados_b:
            usados_a.add(ia)
            usados_b.add(ib)
            coincidencias.append(_diferencia(a, items_b[ib], "codigo", 100))

    # 2) El resto, por similitud de descripción
    pendientes_b = {i: it.clave for i, it in enumerate(items_b) if i not in usados_b and it.clave}
    for ia, a in enumerate(items_a):
        if ia in usados_a or not a.clave or not pendientes_b:
            continue
        
        res = process.extractOne(a.clave, pendientes_b, scorer=fuzz.token_sort_ratio,
                                 score_cutoff=UMBRAL_SIMILITUD)
        if res:
            _, score, ib = res
            usados_a.add(ia)
            usados_b.add(ib)
            del pendientes_b[ib]
            coincidencias.append(_diferencia(a, items_b[ib], "descripcion", score))

    def sin_clave(items, usados):
        return [{k: v for k, v in asdict(it).items() if k != "clave"}
                for i, it in enumerate(items) if i not in usados]

    solo_a, solo_b = sin_clave(items_a, usados_a), sin_clave(items_b, usados_b)

    con_cambio = [c for c in coincidencias if c["estado"] != "igual"]
    con_cambio.sort(key=lambda c: abs(c["variacion_pct"] or 0), reverse=True)

    return {
        "resumen": {
            "total_a": len(items_a),
            "total_b": len(items_b),
            "coincidencias": len(coincidencias),
            "con_cambio_de_precio": len(con_cambio),
            "suben": sum(1 for c in con_cambio if c["estado"] == "subio"),
            "bajan": sum(1 for c in con_cambio if c["estado"] == "bajo"),
            "sin_cambio": len(coincidencias) - len(con_cambio),
            "solo_en_a": len(solo_a),
            "solo_en_b": len(solo_b),
        },
        "cambios": con_cambio,          # solo los que cambiaron, de mayor a menor variación
        "coincidencias": coincidencias, # todos los emparejados (incluye los iguales)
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