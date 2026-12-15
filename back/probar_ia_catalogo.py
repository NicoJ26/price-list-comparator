#ollama ia
import base64
import json
import urllib.request
import time
import threading
import pymupdf


PDF_PATH = r"C:\Users\Usuario\Desktop\JOHNSON_Bolsas_Nivea_23-11-2026 (1).pdf"
PAGINA = 35  # Numeración humana: página 34
MODELO = "qwen2.5vl:3b"
OLLAMA_URL = "http://localhost:11434/api/chat"




def extraer_regiones_pagina(pdf_path, numero_pagina):
    documento = pymupdf.open(pdf_path)

    try:
        if numero_pagina < 1 or numero_pagina > len(documento):
            raise ValueError(
                f"El PDF tiene {len(documento)} páginas."
            )

        pagina = documento[numero_pagina - 1]
        rectangulo = pagina.rect

        ancho = rectangulo.width
        alto = rectangulo.height

        # Solapamiento central del 20%.
        limite_izquierdo = ancho * 0.60
        limite_derecho = ancho * 0.40

        rect_izquierda = pymupdf.Rect(
            0, 0, limite_izquierdo, alto
        )

        rect_derecha = pymupdf.Rect(
            limite_derecho, 0, ancho, alto
        )

        pixmap_izquierda = pagina.get_pixmap(
            matrix=pymupdf.Matrix(3, 3),
            colorspace=pymupdf.csRGB,
            alpha=False,
            clip=rect_izquierda
        )

        pixmap_derecha = pagina.get_pixmap(
            matrix=pymupdf.Matrix(3, 3),
            colorspace=pymupdf.csRGB,
            alpha=False,
            clip=rect_derecha
        )

        imagen_izquierda = base64.b64encode(
            pixmap_izquierda.tobytes("png")
        ).decode("utf-8")

        imagen_derecha = base64.b64encode(
            pixmap_derecha.tobytes("png")
        ).decode("utf-8")

        return imagen_izquierda, imagen_derecha

    finally:
        documento.close()



def consultar_ia(imagen_base64):
    instrucciones = """
Eres un sistema especializado en analizar visualmente páginas de
catálogos comerciales y extraer información estructurada de productos.

Debes analizar la página completa como una imagen, prestando atención
a la distribución espacial de los elementos.

Tu objetivo es identificar cada producto y relacionar correctamente
su código, descripción, precio, presentación y embalaje.

REGLAS GENERALES:

1. Analiza toda la página antes de comenzar a extraer los productos.
2. Identifica primero cuántos productos aparecen.
3. Determina visualmente qué elementos pertenecen a cada producto.
4. Utiliza la proximidad, alineación, columnas, recuadros y posición
   de los elementos para relacionar los datos.
5. No asumas que los datos de un producto siempre están alineados
   horizontalmente.
6. No inventes información ni completes datos utilizando productos
   cercanos.
7. Si un dato no aparece o no puede leerse con suficiente seguridad,
   devuelve null.
8. Devuelve todos los productos identificables, incluso cuando
   solamente tengan código, precio o embalaje.

CODIGOS:

1. Copia el código completo tal como aparece impreso.
2. Presta especial atención a los últimos dígitos.
3. No elimines ceros ni dígitos finales.
4. No agregues dígitos que no puedas distinguir.
5. Diferencia el código del producto de otros números presentes
   en la página, como precios, cantidades o medidas.
6. Si aparece el prefijo COD., puedes conservarlo en codigo.
7. Si no puedes determinar todos los dígitos con seguridad, devuelve
   null en lugar de inventar un código.

DESCRIPCIONES:

1. Extrae el nombre o descripción real del producto.
2. Conserva las características relevantes que aparezcan impresas.
3. No confundas marcas, nombres de líneas o textos publicitarios
   con la descripción del producto.
4. No utilices la descripción de otro producto para completar
   una descripción que no aparece.
5. Si un producto no tiene descripción visible, devuelve null.

PRECIOS:

1. Identifica los precios y relaciónalos con los productos utilizando
   su ubicación visual.
2. Conserva el texto del precio en precio_texto.
3. Devuelve también su valor numérico en precio.
4. Interpreta correctamente el formato argentino:
   por ejemplo, "$ 26.959,10" equivale a 26959.10.
5. Si un precio aparece ubicado entre dos productos o en una posición
   que indica claramente que corresponde a ambos, asígnalo a los dos.
6. Cuando un precio sea compartido, ambos productos deben tener
   el mismo precio_texto y el mismo precio numérico.
7. En ese caso, establece precio_compartido en true para ambos.
8. Si cada producto tiene su propio precio, establece
   precio_compartido en false.
9. No marques un precio como compartido solamente porque dos
   productos tengan el mismo importe.
10. Si no puedes determinar con seguridad a qué producto pertenece
    un precio, devuelve null para ese producto y no inventes
    una asociación.

PRESENTACIÓN:

La presentación representa el contenido, tamaño o cantidad
del producto individual.

Ejemplos:
- 40 ml
- 50 ml
- 200 ml
- 250 g
- 1 kg
- 25 piezas

Reglas:
1. Extrae únicamente la presentación que corresponda al producto.
2. No utilices el nombre o la categoría del producto como presentación.
3. No confundas la presentación individual con el embalaje.
4. Si no aparece una medida o cantidad identificable, devuelve null.

EMBALAJE:

El embalaje representa cómo se comercializa o agrupa el producto.

Ejemplos:
- CAJA X 12
- CAJA X 60
- PACK X 6
- SET X 3

Reglas:
1. Extrae el embalaje cuando aparezca expresamente indicado.
2. No confundas CAJA X 12 con una presentación de 12 ml o 12 g.
3. No copies la descripción del producto en este campo.
4. Si no aparece un embalaje identificable, devuelve null.

CONTROL FINAL:

Antes de devolver el resultado:

1. Comprueba que cada código esté asociado al producto correcto.
2. Revisa especialmente los últimos dígitos de cada código.
3. Comprueba que ningún producto haya heredado la descripción
   de otro producto.
4. Verifica que los precios compartidos estén asignados a ambos
   productos cuando corresponda.
5. Comprueba que presentación y embalaje sean campos diferentes.
6. No agregues productos duplicados.
7. No elimines productos porque tengan campos vacíos.
8. Utiliza null real de JSON para los datos desconocidos,
   nunca la cadena de texto "null".

FORMATO DE RESPUESTA:

Devuelve exclusivamente un JSON válido, sin explicaciones,
comentarios ni texto adicional.

Utiliza exactamente esta estructura:

{
    "productos": [
        {
            "codigo": null,
            "descripcion": null,
            "precio_texto": null,
            "precio": null,
            "precio_compartido": false,
            "presentacion": null,
            "embalaje": null
        }
    ]
}
"""



    payload = {
        "model": MODELO,
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "user",
                "content": instrucciones,
                "images": [imagen_base64]
            }
        ],
        "options": {
            "temperature": 0
        }
    }

    datos = json.dumps(payload).encode("utf-8")

    solicitud = urllib.request.Request(
        OLLAMA_URL,
        data=datos,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    inicio = time.perf_counter()
    detener_progreso = threading.Event()

    def informar_progreso():

        while not detener_progreso.wait(60):

            transcurrido = time.perf_counter() - inicio

            minutos = int(transcurrido // 60)
            segundos = int(transcurrido % 60)

            print(
                f"\n  [OLLAMA DIAGNOSTICO] "
                f"IA trabajando... "
                f"Tiempo transcurrido: "
                f"{minutos} min {segundos} seg.",
                flush=True
            )

    hilo_progreso = threading.Thread(
        target=informar_progreso,
        daemon=True
    )

    hilo_progreso.start()

    try:
        with urllib.request.urlopen(
            solicitud,
            timeout=600
        ) as respuesta:

            resultado = json.loads(
                respuesta.read().decode("utf-8")
            )

    finally:
        detener_progreso.set()
        hilo_progreso.join()

    tiempo_total = time.perf_counter() - inicio

    print(
        f"\n  [OLLAMA DIAGNOSTICO] "
        f"Respuesta recibida en "
        f"{tiempo_total / 60:.2f} minutos.",
        flush=True
    )

    return resultado["message"]["content"]



if __name__ == "__main__":
    print("=" * 70)
    print(f"PRUEBA DE IA - PAGINA {PAGINA}")
    print(f"MODELO: {MODELO}")
    print("=" * 70)

    imagen_izquierda, imagen_derecha = extraer_regiones_pagina(
        PDF_PATH,
        PAGINA
    )

    print("\nRegiones preparadas. Consultando a la IA...\n")

    print("\n--- PRODUCTO / REGION IZQUIERDA ---\n")
    resultado_izquierda = consultar_ia(imagen_izquierda)
    print(json.dumps(
        json.loads(resultado_izquierda),
        indent=4,
        ensure_ascii=False
    ))

    print("\n--- PRODUCTO / REGION DERECHA ---\n")
    resultado_derecha = consultar_ia(imagen_derecha)
    print(json.dumps(
        json.loads(resultado_derecha),
        indent=4,
        ensure_ascii=False
    ))

    print("\n" + "=" * 70)
    print("FIN DEL DIAGNOSTICO")
    print("=" * 70)
