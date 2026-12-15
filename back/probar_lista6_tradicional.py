
from pathlib import Path

from app.extractors.pdf_extractor import extract_pdf
from app.services.comparison_service import extraer_items


PDF_PATH = Path(__file__).parent / "lista6 03-08.pdf"
PAGINAS = [1, 2, 3, 4]

print("\n========== EXTRACCION TRADICIONAL ==========")

extraccion = extract_pdf(str(PDF_PATH), paginas=PAGINAS)

resultado = extraer_items(extraccion)

# Identificar el formato real devuelto
print("\nTipo de resultado:", type(resultado))

if isinstance(resultado, tuple):
    print("Elementos de la tupla:", len(resultado))

    items = resultado[0]
    origen = resultado[1] if len(resultado) > 1 else None
else:
    items = resultado
    origen = None

print("Tipo de items:", type(items))
print("Tipo del primer producto:", type(items[0]) if items else "Sin productos")

def obtener(item, campo):
    if isinstance(item, dict):
        return item.get(campo)
    return getattr(item, campo, None)


print("\n========== RESULTADO ==========")
print("Origen:", origen)
print("Total de productos:", len(items))

print("\n========== MUESTRA DE PRODUCTOS ==========")

for i, item in enumerate(items[:20], start=1):
    print(f"\nProducto {i}")
    print("Codigo:", obtener(item, "codigo"))
    print("Descripcion:", obtener(item, "descripcion"))
    print("Presentacion:", obtener(item, "presentacion"))
    print("Precio:", obtener(item, "precio"))

print("\n========== RESUMEN ==========")
print("Paginas solicitadas:", len(PAGINAS))
print("Productos extraidos:", len(items))
print("Prueba finalizada.")
