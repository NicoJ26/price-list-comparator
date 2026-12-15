import pymupdf
from pathlib import Path
from app.services.document_service import clasificar_pagina

PDF_PATH = Path(__file__).parent / "lista6 03-08.pdf"

doc = pymupdf.open(PDF_PATH)

print("\n========== CLASIFICACION DEL PDF ==========")
print("Total de paginas:", len(doc))

for numero, pagina in enumerate(doc, start=1):
    resultado = clasificar_pagina(pagina, numero)

    print(f"\n--- PAGINA {numero} ---")
    print("Clasificacion:", resultado)

doc.close()
