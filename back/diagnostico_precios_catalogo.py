import fitz
from pathlib import Path

from app.extractors.pdf_extractor import extract_page_layout
from app.extractors.catalog_extractor import ocr_multipase_desde_pagina

PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)

documento = fitz.open(PDF_PATH)

try:
    for numero in range(31, 36):
        pagina = documento[numero - 1]
        layout = extract_page_layout(pagina)

        lineas_nativas = layout.get("line_blocks", [])
        lineas_ocr = ocr_multipase_desde_pagina(pagina, layout=layout)

        print("\n" + "=" * 90)
        print(f"PAGINA {numero} - TEXTO NATIVO")
        print("=" * 90)

        for linea in lineas_nativas:
            texto = linea.get("text", "").strip()

            if any(c.isdigit() for c in texto) or "$" in texto:
                print(
                    f"X:{linea.get('x0', 0):.1f} "
                    f"Y:{linea.get('y0', 0):.1f} "
                    f"-> {texto}"
                )

        print("\n" + "-" * 90)
        print(f"PAGINA {numero} - OCR")
        print("-" * 90)

        for linea in lineas_ocr:
            texto = linea.get("text", "").strip()

            if any(c.isdigit() for c in texto) or "$" in texto:
                print(
                    f"X:{linea.get('x0', 0):.1f} "
                    f"Y:{linea.get('y0', 0):.1f} "
                    f"CONF:{linea.get('conf', 0)} "
                    f"-> {texto}"
                )

finally:
    documento.close()
