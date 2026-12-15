import re
import json
import pymupdf
from pathlib import Path


# ============================================================
# CONFIGURACIÓN
# ============================================================

PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)

OUTPUT_PATH = Path("diagnostico_clasificador_pdf.json")


# ============================================================
# PATRONES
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
    r"\d+\s*(?:PIEZAS|UNIDADES|U)"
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
# ANÁLISIS DE PÁGINA
# ============================================================

def analizar_pagina(page, numero):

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

            imagenes.append({
                "area": ancho * alto,
                "width": ancho,
                "height": alto
            })

    texto_completo = " ".join(textos)
    texto_normalizado = re.sub(r"\s+", " ", texto_completo)

    ancho_pagina = page.rect.width
    alto_pagina = page.rect.height
    area_pagina = ancho_pagina * alto_pagina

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
    # PUNTUACIÓN DE CATÁLOGO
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
    # CLASIFICACIÓN PRELIMINAR
    # --------------------------------------------------------

    tiene_imagenes = bool(imagenes)

    if not tiene_imagenes:
        clasificacion = "TRADICIONAL_SIN_IMAGENES"

    elif (
        cantidad_codigos >= 2
        and cantidad_precios >= 2
        and puntaje >= 8
    ):
        clasificacion = "CATALOGO_CANDIDATO_IA"

    elif (
        cantidad_codigos >= 1
        and cantidad_precios >= 2
        and cantidad_presentaciones >= 1
        and proporcion_imagenes >= 0.08
    ):
        clasificacion = "CATALOGO_CANDIDATO_IA"

    elif (
        cantidad_precios == 0
        and cantidad_codigos == 0
        and cantidad_presentaciones == 0
        and cantidad_publicidad > 0
    ):
        clasificacion = "PUBLICIDAD_TRADICIONAL"

    elif (
        cantidad_codigos == 0
        and cantidad_presentaciones == 0
        and cantidad_precios <= 1
    ):
        clasificacion = "PUBLICIDAD_O_CONTENIDO_VISUAL"

    else:
        clasificacion = "DUDOSO_TRADICIONAL"

    return {
        "pagina": numero,
        "clasificacion": clasificacion,
        "puntaje_catalogo": puntaje,
        "cantidad_imagenes": len(imagenes),
        "superficie_imagenes_pct": round(
            proporcion_imagenes * 100, 2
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
# EJECUCIÓN
# ============================================================

def main():

    if not PDF_PATH.exists():
        raise FileNotFoundError(
            f"No se encontró el PDF: {PDF_PATH}"
        )

    resultados = []

    print("=" * 75)
    print("DIAGNÓSTICO DEL CLASIFICADOR DE PDF")
    print("=" * 75)
    print(f"Archivo: {PDF_PATH.name}")

    with pymupdf.open(PDF_PATH) as documento:

        total = len(documento)

        print(f"Total de páginas: {total}")
        print()

        for numero, pagina in enumerate(documento, start=1):

            resultado = analizar_pagina(pagina, numero)
            resultados.append(resultado)

            print(
                f"Página {numero:3} | "
                f"{resultado['clasificacion']:32} | "
                f"Imágenes: {resultado['cantidad_imagenes']:2} | "
                f"Códigos: {resultado['cantidad_codigos']:2} | "
                f"Precios: {resultado['cantidad_precios']:2} | "
                f"Presentaciones: "
                f"{resultado['cantidad_presentaciones']:2} | "
                f"Puntaje: {resultado['puntaje_catalogo']:2}",
                flush=True
            )

    resumen = {}

    for resultado in resultados:

        categoria = resultado["clasificacion"]

        resumen[categoria] = resumen.get(categoria, 0) + 1

    informe = {
        "archivo": PDF_PATH.name,
        "total_paginas": len(resultados),
        "resumen": resumen,
        "paginas": resultados
    }

    OUTPUT_PATH.write_text(
        json.dumps(
            informe,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print()
    print("=" * 75)
    print("RESUMEN")
    print("=" * 75)

    for categoria, cantidad in resumen.items():
        print(f"{categoria:35} {cantidad:4}")

    print()
    print(f"Informe guardado en: {OUTPUT_PATH.resolve()}")


if __name__ == "__main__":
    main()
