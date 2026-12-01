import re
import unicodedata
from dataclasses import dataclass, asdict
from typing import Optional

from rapidfuzz import fuzz, process  # pip install rapidfuzz

UMBRAL_SIMILITUD = 85  # 0-100, para emparejar por descripción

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


def _items_desde_texto_vertical(texto: str) -> list[dict]:
    """Para PDFs donde cada campo sale en una línea: CODIGO / descripción / presentación / precio."""
    lineas = [l.strip() for l in (texto or "").splitlines() if l.strip()]
    registros, actual = [], None
    for l in lineas:
        if len(l) <= 12 and _RE_CODIGO.match(l):
            actual = {"codigo": l, "lineas": []}
            registros.append(actual)
        elif actual is not None:
            actual["lineas"].append(l)

    items = []
    for r in registros:
        grupo = r["lineas"][:4]  # evita arrastrar pies de página al último ítem
        idx_precio, precio = None, None
        for i in range(len(grupo) - 1, -1, -1):
            p = parse_precio(grupo[i])
            if p is not None:
                idx_precio, precio = i, p
                break
        resto = [l for i, l in enumerate(grupo) if i != idx_precio]
        if precio is None or not resto:
            continue
        items.append({"codigo": r["codigo"], "descripcion": resto[0], "precio": precio})
    return items


def extraer_items(extraccion: dict) -> tuple[list[dict], str]:
    """Convierte la salida de extract_pdf / extract_word en una lista de ítems."""
    items = _items_desde_tablas(extraccion.get("tables") or [])
    if items:
        return items, "tablas"

    texto = extraccion.get("full_text") or ""
    candidatos = [_items_desde_texto_vertical(texto), _items_desde_texto(texto)]
    return max(candidatos, key=len), "texto"


# ------------------------------------------------------------ comparación
@dataclass
class Item:
    codigo: Optional[str]
    descripcion: str
    precio: float
    clave: str


def _a_item(raw: dict) -> Optional[Item]:
    precio = raw.get("precio")
    if precio is None:
        return None
    descripcion = str(raw.get("descripcion", "")).strip()
    return Item(_normalizar_codigo(raw.get("codigo")), descripcion, float(precio), _normalizar_texto(descripcion))


def _diferencia(a: Item, b: Item, criterio: str, similitud: float) -> dict:
    dif = round(b.precio - a.precio, 2)
    pct = round(dif / a.precio * 100, 2) if a.precio else None
    estado = "igual" if dif == 0 else ("subio" if dif > 0 else "bajo")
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
        # emparejado por descripción con similitud baja: conviene revisarlo a mano
        "revisar": criterio == "descripcion" and similitud < 95,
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