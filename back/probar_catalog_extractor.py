import fitz
from pathlib import Path

from app.extractors.catalog_extractor import extraer_productos_pagina

PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)

PAGINAS = range(31, 36)


def main():
    if not PDF_PATH.exists():
        print(f"No se encontro el PDF: {PDF_PATH}")
        return

    documento = fitz.open(PDF_PATH)

    try:
        for numero in PAGINAS:
            print("\n" + "=" * 80)
            print(f"RESULTADOS - PAGINA {numero}")
            print("=" * 80)

            pagina = documento[numero - 1]
            resultado = extraer_productos_pagina(pagina)

            productos = resultado.get("productos", [])

            print(f"Imagenes candidatas: {len(resultado.get('imagenes', []))}")
            print(f"Descripciones detectadas: {len(resultado.get('descripciones', []))}")
            print(f"Lineas OCR: {len(resultado.get('ocr_lines', []))}")
            print(f"Productos detectados: {len(productos)}")

            for indice, producto in enumerate(productos, start=1):
                print(f"\nProducto {indice}:")
                for campo, valor in producto.items():
                    print(f"  {campo}: {valor}")

    finally:
        documento.close()


if __name__ == "__main__":
    main()
