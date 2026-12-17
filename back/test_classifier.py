
from app.extractors.pdf_extractor import extract_pdf

PDF_PATH = "catalogo.pdf"

print("\n========== PRUEBA CLASIFICADOR ==========\n")

resultado = extract_pdf(PDF_PATH)

print("\n========== RESULTADOS ==========\n")

for pagina in resultado["pages"]:

    clasificacion = pagina["classification"]

    print(f"\nPágina: {pagina['page']}")
    print(f"Extractor: {clasificacion['extractor']}")
    print(f"Motivo: {clasificacion['reason']}")
    print(f"Precios: {clasificacion['price_count']}")
    print(f"Códigos: {clasificacion['code_count']}")
    print(f"Imágenes: {clasificacion['image_ratio']}")
    print(f"Tablas: {clasificacion['table_count']}")

print("\n========== RESUMEN ==========\n")

print("Tradicional:",
      resultado["classification"]["traditional"])

print("Gemini:",
      resultado["classification"]["gemini"])

print("Ignoradas:",
      resultado["classification"]["ignore"])

print("\n========== FIN DE PRUEBA ==========\n")
