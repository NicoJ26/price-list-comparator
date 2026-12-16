
from pathlib import Path
from dotenv import load_dotenv
import base64
import json
import time
import pymupdf

load_dotenv(override=True)

from app.extractors.providers.provider_factory import crear_proveedor
from app.extractors.ai_catalog_extractor import PROMPT_CATALOGO


PDF_PATH = Path(__file__).parent / "lista6 03-08.pdf"
PAGINA = 2
ESCALA = 1.5


print("\n========== GEMINI: PAGINA COMPLETA ==========")

proveedor = crear_proveedor()

print("Proveedor:", type(proveedor).__name__)
print("Modelo:", proveedor.model)

if type(proveedor).__name__ != "GeminiProvider":
    raise RuntimeError("No se está utilizando Gemini.")

if not PDF_PATH.exists():
    raise FileNotFoundError(f"No existe el PDF: {PDF_PATH}")


# Renderizar la página completa, sin dividirla.
documento = pymupdf.open(str(PDF_PATH))

try:
    if PAGINA < 1 or PAGINA > len(documento):
        raise ValueError("Número de página inválido.")

    pagina = documento[PAGINA - 1]

    pixmap = pagina.get_pixmap(
        matrix=pymupdf.Matrix(ESCALA, ESCALA),
        alpha=False
    )

    imagen_bytes = pixmap.tobytes("png")

finally:
    documento.close()


imagen_base64 = base64.b64encode(
    imagen_bytes
).decode("utf-8")


print("Página renderizada correctamente.")
print("Tamaño de imagen:", len(imagen_bytes), "bytes")


# Consultar Gemini una sola vez.
inicio = time.perf_counter()

respuesta = proveedor.consultar(
    imagen_base64,
    PROMPT_CATALOGO
)

tiempo = time.perf_counter() - inicio


# Interpretar JSON.
resultado = json.loads(respuesta)

productos = resultado.get("productos", [])

if not isinstance(productos, list):
    raise ValueError("Gemini no devolvió una lista válida de productos.")


print("\n========== PRODUCTOS DETECTADOS ==========")
print("Total:", len(productos))

for i, producto in enumerate(productos, start=1):
    print(f"\nProducto {i}")
    print("Código:", producto.get("codigo"))
    print("Marca:", producto.get("marca"))
    print("Descripción:", producto.get("descripcion"))
    print("Variedad:", producto.get("variedad"))
    print("Precio:", producto.get("precio"))
    print("Presentación:", producto.get("presentacion"))
    print("Embalaje:", producto.get("embalaje"))


print("\n========== RESUMEN ==========")
print("Proveedor:", type(proveedor).__name__)
print("Modelo:", proveedor.model)
print("Página:", PAGINA)
print("Productos:", len(productos))
print(f"Tiempo: {tiempo:.2f} segundos")
print("\nPrueba finalizada.")
