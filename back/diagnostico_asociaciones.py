
import fitz
from pathlib import Path

from app.extractors.catalog_extractor import (
    extraer_productos_pagina,
    detectar_codigos,
    detectar_precios,
    ocr_multipase_desde_pagina
)

from app.extractors.pdf_extractor import extract_page_layout


PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)


def centro(elemento):
    x = (elemento.get("x0", 0) + elemento.get("x1", 0)) / 2
    y = (elemento.get("y0", 0) + elemento.get("y1", 0)) / 2
    return x, y


documento = fitz.open(PDF_PATH)

try:
    for numero in range(31, 36):

        pagina = documento[numero - 1]
        layout = extract_page_layout(pagina)

        lineas = layout.get("line_blocks", [])
        lineas_ocr = ocr_multipase_desde_pagina(
            pagina,
            layout=layout
        )

        datos = lineas + lineas_ocr

        codigos = detectar_codigos(datos)
        precios = detectar_precios(datos)

        resultado = extraer_productos_pagina(pagina)
        productos = resultado["productos"]

        #print("\n" + "=" * 90)
        #print(f"PAGINA {numero}")
        #print("=" * 90)

        for i, producto in enumerate(productos, 1):
            print(
                f"\nPRODUCTO {i}: {producto.get('nombre')}"
                f" | Centro: ({producto['x']:.1f}, {producto['y']:.1f})"
            )

        for titulo, elementos in [
            ("CODIGOS", codigos),
            ("PRECIOS", precios)
        ]:

            print(f"\n--- {titulo} ---")

            for elemento in elementos:
                x, y = centro(elemento)

                print(
                    f"\n{elemento.get('valor')} "
                    f"| Centro: ({x:.1f}, {y:.1f})"
                )

                distancias = []

                for i, producto in enumerate(productos, 1):
                    dx = abs(x - producto["x"])
                    dy = abs(y - producto["y"])

                    distancias.append(
                        (dx * 1.25 + dy, i, dx, dy)
                    )

                for puntuacion, indice, dx, dy in sorted(distancias):
                    print(
                        f"  Producto {indice}: "
                        f"dx={dx:.1f}, dy={dy:.1f}, "
                        f"puntuacion={puntuacion:.1f}"
                    )

finally:
    documento.close()
