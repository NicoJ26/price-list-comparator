import fitz
from pathlib import Path

from app.extractors.catalog_extractor import extraer_productos_pagina

PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)

documento = fitz.open(PDF_PATH)

try:
    pagina = documento[33]

    resultado = extraer_productos_pagina(pagina)

    print("\n" + "=" * 90)
    print("DESCRIPCIONES DETECTADAS - PAGINA 34")
    print("=" * 90)

    for i, descripcion in enumerate(resultado["descripciones"], 1):
        print(f"\nDESCRIPCION {i}")
        print("Texto:", descripcion.get("texto"))
        print("Coordenadas:", (
            descripcion.get("x0"),
            descripcion.get("y0"),
            descripcion.get("x1"),
            descripcion.get("y1")
        ))
        print("Imagen asociada:", descripcion.get("imagen"))

    print("\n" + "=" * 90)
    print("IMAGENES DETECTADAS")
    print("=" * 90)

    for imagen in resultado["imagenes"]:
        print(imagen)

finally:
    documento.close()
