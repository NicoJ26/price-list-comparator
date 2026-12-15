from pathlib import Path

from app.services.document_service import clasificar_pagina
from app.extractors.pdf_extractor import extract_pdf
from app.extractors.ai_catalog_extractor import extraer_catalogo_completo_ia
from app.services.comparison_service import extraer_items
import pymupdf


PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)

NUMERO_PAGINA = 25


print("\n" + "=" * 70)
print("PRUEBA DE INTEGRACION - UNA SOLA PAGINA")
print("=" * 70)


# ------------------------------------------------------------
# 1. CLASIFICAR LA PAGINA
# ------------------------------------------------------------

with pymupdf.open(PDF_PATH) as documento:

    if NUMERO_PAGINA < 1 or NUMERO_PAGINA > len(documento):
        raise ValueError("Número de página fuera del PDF")

    pagina = documento[NUMERO_PAGINA - 1]

    clasificacion = clasificar_pagina(
        pagina,
        NUMERO_PAGINA
    )


print("\nCLASIFICACION:")
print(clasificacion)


# ------------------------------------------------------------
# 2. EXTRAER CON EL METODO CORRESPONDIENTE
# ------------------------------------------------------------

if clasificacion["clasificacion"] == "CATALOGO_CANDIDATO_IA":

    print("\nProcesando únicamente la página con IA...")

    resultado_ia = extraer_catalogo_completo_ia(
        str(PDF_PATH),
        paginas=[NUMERO_PAGINA]
    )

    extraccion = {
        "total_pages": 1,
        "pages": [],
        "tables": [],
        "full_text": ""
    }

    extraccion["productos"] = resultado_ia.get("productos", [])
    extraccion["errores_ia"] = resultado_ia.get("errores", [])

else:

    print("\nProcesando únicamente la página con extractor tradicional...")

    extraccion = extract_pdf(
        str(PDF_PATH),
        paginas=[NUMERO_PAGINA]
    )

    extraccion["productos"] = []


# ------------------------------------------------------------
# 3. INTEGRAR RESULTADOS
# ------------------------------------------------------------

print("\n" + "=" * 70)
print("RESULTADOS DE LOS EXTRACTORES")
print("=" * 70)

print("Productos IA:", len(extraccion.get("productos", [])))
print("Páginas tradicionales:", len(extraccion.get("pages", [])))


# ------------------------------------------------------------
# 4. PASAR POR EL MOTOR DE COMPARACION
# ------------------------------------------------------------

items, origen = extraer_items(extraccion)


print("\n" + "=" * 70)
print("RESULTADO FINAL DE LA INTEGRACION")
print("=" * 70)

print("Origen:", origen)
print("Total de productos:", len(items))

print("\nPRODUCTOS EXTRAIDOS:")

for indice, item in enumerate(items, start=1):

    print(f"\nProducto {indice}")
    print("Código:", item.get("codigo"))
    print("Descripción:", item.get("descripcion"))
    print("Presentación:", item.get("presentacion"))
    print("Precio:", item.get("precio"))
    print("Origen:", item.get("origen"))
    print("Confianza:", item.get("confianza"))
    print("Requiere revisión:", item.get("requiere_revision"))


print("\nERRORES IA:")
print(extraccion.get("errores_ia", []))

print("\nPRUEBA FINALIZADA")
