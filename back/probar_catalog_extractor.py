
import fitz
from pathlib import Path

from app.extractors.catalog_extractor import (
    extraer_productos_pagina,
    extract_page_layout,
    ocr_multipase_desde_pagina,
    ocr_imagenes_pagina,
    detectar_imagenes_producto,
    extraer_descripciones,
    asociar_descripciones_imagenes
)


PDF_PATH = Path(
    r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
)

PAGINAS = [36, 37, 38, 39, 40]


def main():
    if not PDF_PATH.exists():
        print(f"No se encontro el PDF: {PDF_PATH}")
        return

    documento = fitz.open(PDF_PATH)

    try:
        for numero in PAGINAS:
            print("\n" + "=" * 100)
            print(f"DIAGNOSTICO - PAGINA {numero}")
            print("=" * 100)

            pagina = documento[numero - 1]

            # Extracción principal.
            resultado = extraer_productos_pagina(pagina)
            
            if numero == 34:
                banda = pagina.get_pixmap(
                    matrix=fitz.Matrix(3, 3),
                    clip=fitz.Rect(300, 60, 390, 290),
                    alpha=False
                )

                banda.save("pagina34_banda_dorada.png")
                print("Banda dorada guardada.")

            # Reconstruir los datos para inspeccionar las asociaciones.
            layout = extract_page_layout(pagina)
            lineas_ocr = ocr_multipase_desde_pagina(
                pagina,
                layout=layout
            )
            
            #if numero == 34:
                #print("\n" + "=" * 80)
                #print("OCR EXPERIMENTAL - ESCALA 5 - PSM 6")
                #print("=" * 80)

                #lineas_experimentales = ocr_imagenes_pagina(
                    #pagina,
                    #escala=5,
                    #conf_minima=20,
                    #psm=6,
                    #invertir=False,
                    #layout=layout
                #)

                #for linea in sorted(
                    #lineas_experimentales,
                    #key=lambda item: (
                        #item.get("y0", 0),
                        #item.get("x0", 0)
                    #)
                #):
                    #print(
                        #f"\nTexto: {linea.get('text')}"
                        #f"\nConfianza: {linea.get('conf')}"
                        #f"\nCoordenadas: "
                        #f"X={linea.get('x0', 0):.1f}-"
                        #f"{linea.get('x1', 0):.1f} "
                        #f"Y={linea.get('y0', 0):.1f}-"
                        #f"{linea.get('y1', 0):.1f}"
                    #)
            
            
            
            if numero == 34:
                print("\n" + "=" * 80)
                print("OCR ROTADO - ESCALA 5 - PSM 6")
                print("=" * 80)

                lineas_rotadas = ocr_imagenes_pagina(
                    pagina,
                    escala=5,
                    conf_minima=20,
                    psm=6,
                    invertir=False,
                    layout=layout,
                    rotaciones=(90, 270)
                )

                for linea in sorted(
                    [
                        item for item in lineas_rotadas
                        if item.get("imagen") == 0
                    ],
                    key=lambda item: (
                        item.get("rotacion", 0),
                        item.get("y0", 0),
                        item.get("x0", 0)
                    )
                ):
                    print(
                        f"\nTexto: {linea.get('text')}"
                        f"\nConfianza: {linea.get('conf'):.1f}"
                        f"\nRotación: {linea.get('rotacion')}"
                        f"\nCoordenadas: "
                        f"X={linea.get('x0', 0):.1f}-"
                        f"{linea.get('x1', 0):.1f} "
                        f"Y={linea.get('y0', 0):.1f}-"
                        f"{linea.get('y1', 0):.1f}"
                    )
            
            
            
            pagina_datos = {
                "line_blocks": layout.get("line_blocks", []),
                "images": layout.get("images", []),
                "ocr_lines": lineas_ocr
            }

            imagenes = detectar_imagenes_producto(pagina_datos)
            descripciones = extraer_descripciones(pagina_datos)

            asociaciones = asociar_descripciones_imagenes(
                descripciones,
                imagenes
            )

            print(
                f"\nProductos detectados: "
                f"{len(resultado.get('productos', []))}"
            )
            
            for producto in resultado.get("productos", []):
                print(f"\n  Nombre elegido: {producto['nombre']}")
                print(f"  Descripción: {producto['descripcion']}")

            for indice, asociacion in enumerate(
                asociaciones.get("asociaciones", []),
                start=1
            ):
                imagen = asociacion["imagen"]

                print("\n" + "-" * 80)
                print(f"IMAGEN {indice}")
                print(f"Índice: {imagen['indice']}")
                print(
                    f"Centro: "
                    f"X={imagen['centro_x']:.2f} "
                    f"Y={imagen['centro_y']:.2f}"
                )

                descripciones_imagen = asociacion["descripciones"]

                print(
                    f"Descripciones asociadas: "
                    f"{len(descripciones_imagen)}"
                )

                for descripcion in descripciones_imagen:
                    print(
                        f"\n  Texto: {descripcion['texto']}"
                        f"\n  Fuente: {descripcion.get('fuente')}"
                        f"\n  Confianza: {descripcion.get('conf')}"
                        f"\n  Coordenadas: "
                        f"X={descripcion['x0']:.1f}-"
                        f"{descripcion['x1']:.1f} "
                        f"Y={descripcion['y0']:.1f}-"
                        f"{descripcion['y1']:.1f}"
                    )

            print("\n" + "-" * 80)
            print("DESCRIPCIONES SIN IMAGEN")

            for descripcion in asociaciones.get("sin_imagen", []):
                print(
                    f"\n  {descripcion['texto']}"
                    f"\n  Fuente: {descripcion.get('fuente')}"
                    f"\n  Coordenadas: "
                    f"X={descripcion['x0']:.1f}-"
                    f"{descripcion['x1']:.1f} "
                    f"Y={descripcion['y0']:.1f}-"
                    f"{descripcion['y1']:.1f}"
                )

            print("\n" + "=" * 80)
            print("TODAS LAS LINEAS OCR")
            print("=" * 80)

            for linea in sorted(
                lineas_ocr,
                key=lambda item: (item.get("y0", 0), item.get("x0", 0))
            ):
                print(
                    f"\n  Texto: {linea.get('text', linea.get('texto', ''))}"
                    f"\n  Confianza: {linea.get('conf')}"
                    f"\n  Coordenadas: "
                    f"X={linea.get('x0', 0):.1f}-"
                    f"{linea.get('x1', 0):.1f} "
                    f"Y={linea.get('y0', 0):.1f}-"
                    f"{linea.get('y1', 0):.1f}"
                )

    finally:
        documento.close()


if __name__ == "__main__":
    main()
