from pathlib import Path
from dotenv import load_dotenv
import time

# Cargar las variables del archivo .env
load_dotenv(override=True)

from app.extractors.providers.provider_factory import crear_proveedor
from app.extractors.ai_catalog_extractor import extraer_productos_pagina_ia


# ============================================================
# CONFIGURACIÓN
# ============================================================

PDF_PATH = Path(__file__).parent / "lista6 03-08.pdf"

# Procesaremos solamente una página.
PAGINA = 1


# ============================================================
# VERIFICAR PROVEEDOR
# ============================================================

print("\n========== PRUEBA DE GEMINI ==========")

proveedor = crear_proveedor()

print("Proveedor:", type(proveedor).__name__)
print("Modelo:", proveedor.model)

if type(proveedor).__name__ != "GeminiProvider":
    raise RuntimeError(
        "El proveedor seleccionado no es Gemini. "
        "Revisá AI_PROVIDER en el archivo .env."
    )


# ============================================================
# EXTRAER UNA PÁGINA
# ============================================================

print("\n========== INICIO DE EXTRACCIÓN ==========")
print("PDF:", PDF_PATH.name)
print("Página:", PAGINA)

inicio = time.perf_counter()

resultado = extraer_productos_pagina_ia(
    pdf_path=str(PDF_PATH),
    numero_pagina=PAGINA,
    proveedor=proveedor
)

tiempo_total = time.perf_counter() - inicio


# ============================================================
# MOSTRAR PRODUCTOS
# ============================================================

productos = resultado.get("productos", [])
errores = resultado.get("errores", [])


def obtener(item, campo):
    if isinstance(item, dict):
        return item.get(campo)

    return getattr(item, campo, None)


print("\n========== PRODUCTOS DETECTADOS ==========")
print("Total:", len(productos))

for i, producto in enumerate(productos, start=1):
    print(f"\nProducto {i}")
    print("Código:", obtener(producto, "codigo"))
    print("Nombre:", obtener(producto, "nombre"))
    print("Descripción:", obtener(producto, "descripcion"))
    print("Presentación:", obtener(producto, "presentacion"))
    print("Precio:", obtener(producto, "precio"))
    print("Región:", obtener(producto, "region_origen"))


# ============================================================
# ERRORES
# ============================================================

print("\n========== ERRORES ==========")

if errores:
    for error in errores:
        print(error)
else:
    print("Sin errores.")


# ============================================================
# RESUMEN
# ============================================================

print("\n========== RESUMEN ==========")
print("Proveedor:", type(proveedor).__name__)
print("Modelo:", proveedor.model)
print("Página procesada:", PAGINA)
print("Productos encontrados:", len(productos))
print("Errores:", len(errores))
print(f"Tiempo total: {tiempo_total:.2f} segundos")
print("\nPrueba finalizada.")
