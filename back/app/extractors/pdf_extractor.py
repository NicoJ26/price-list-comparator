import pymupdf as fitz
import pdfplumber
import pytesseract
import os
import statistics
import shutil
import re

from io import BytesIO
from PIL import Image, ImageOps, ImageEnhance
from pytesseract import Output


# Detectar automáticamente la ubicación de Tesseract
TESSERACT_PATH = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")

# Compatibilidad con Windows
if not TESSERACT_PATH:
    ruta_windows = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

    if os.path.exists(ruta_windows):
        TESSERACT_PATH = ruta_windows

# Configurar Tesseract si se encontró
if TESSERACT_PATH:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH


def extract_ocr(page):
    """
    Convierte una página PDF en imagen, mejora su calidad
    y recupera cada palabra con sus coordenadas y confianza.
    """

    scale = 500 / 72

    pixmap = page.get_pixmap(
        matrix=fitz.Matrix(scale, scale),
        alpha=False
    )

    image = Image.open(BytesIO(pixmap.tobytes("png")))

    # Preprocesamiento de imagen
    image = ImageOps.grayscale(image)
    image = ImageOps.autocontrast(image)
    image = ImageEnhance.Contrast(image).enhance(1.8)
    image = ImageEnhance.Sharpness(image).enhance(1.5)

    # Reconocimiento OCR
    data = pytesseract.image_to_data(
        image,
        lang="spa+eng",
        config="--oem 3 --psm 6 -c preserve_interword_spaces=1",
        output_type=Output.DICT
    )

    blocks = []

    for i, word in enumerate(data["text"]):

        word = word.strip()

        if not word:
            continue

        try:
            confidence = float(data["conf"][i])
        except (ValueError, TypeError):
            continue

        # No descartamos palabras por baja confianza.
        # Las conservamos para poder revisarlas posteriormente.
        if confidence < 0:
            continue

        left = data["left"][i]
        top = data["top"][i]

        right = left + data["width"][i]
        bottom = top + data["height"][i]

        blocks.append({
            "x0": round(left / scale, 2),
            "y0": round(top / scale, 2),
            "x1": round(right / scale, 2),
            "y1": round(bottom / scale, 2),
            "text": word,
            "confidence": round(confidence, 2)
        })

    blocks.sort(
        key=lambda item: (
            (item["y0"] + item["y1"]) / 2,
            item["x0"]
        )
    )

    return blocks


def reconstruct_rows(blocks, tolerance=None):
    """
    Agrupa los bloques OCR en filas utilizando sus centros
    verticales y una tolerancia adaptativa.
    """

    if not blocks:
        return []

    sorted_blocks = sorted(
        blocks,
        key=lambda item: (
            (item["y0"] + item["y1"]) / 2,
            item["x0"]
        )
    )

    # Calculamos la altura promedio de las palabras
    heights = [
        block["y1"] - block["y0"]
        for block in sorted_blocks
        if block["y1"] > block["y0"]
    ]

    median_height = statistics.median(heights) if heights else 10

    # Tolerancia adaptativa
    row_tolerance = (
        tolerance if tolerance is not None
        else max(3, median_height * 0.65)
    )

    grouped_rows = []

    for block in sorted_blocks:

        center_y = (block["y0"] + block["y1"]) / 2

        # Buscamos la fila existente más cercana
        best_row = None
        best_distance = float("inf")

        for row in grouped_rows:

            distance = abs(center_y - row["center_y"])

            if distance <= row_tolerance and distance < best_distance:
                best_row = row
                best_distance = distance

        if best_row is None:

            grouped_rows.append({
                "center_y": center_y,
                "blocks": [block]
            })

        else:

            best_row["blocks"].append(block)

            centers = [
                (item["y0"] + item["y1"]) / 2
                for item in best_row["blocks"]
            ]

            best_row["center_y"] = statistics.median(centers)

    # Ordenar filas verticalmente
    grouped_rows.sort(key=lambda row: row["center_y"])

    rows = []

    for index, row in enumerate(grouped_rows, start=1):

        row_blocks = sorted(
            row["blocks"],
            key=lambda item: item["x0"]
        )

        cells = [
            block["text"]
            for block in row_blocks
        ]

        rows.append({
            "row": index,
            "y": round(row["center_y"], 2),
            "cells": cells,
            "text": " ".join(cells),
            "blocks": row_blocks,
            "average_confidence": round(
                statistics.mean(
                    block["confidence"]
                    for block in row_blocks
                ),
                2
            )
        })

    return rows



def extract_page_layout(page):
    """
    Extrae la distribución visual de una página:
    bloques de texto, líneas individuales, tamaños de fuente e imágenes.
    """

    data = page.get_text("dict")

    text_blocks = []
    line_blocks = []
    images = []

    for block in data.get("blocks", []):

        bbox = block.get("bbox", (0, 0, 0, 0))

        # Bloques de texto
        if block.get("type") == 0:

            lines = []
            font_sizes = []

            for line in block.get("lines", []):

                line_text = ""
                line_font_sizes = []

                for span in line.get("spans", []):
                    line_text += span.get("text", "")

                    size = span.get("size", 0)
                    font_sizes.append(size)
                    line_font_sizes.append(size)

                if line_text.strip():
                    line_text = line_text.strip()
                    lines.append(line_text)

                    # Coordenadas individuales de cada línea
                    line_bbox = line.get("bbox", (0, 0, 0, 0))

                    line_blocks.append({
                        "x0": round(line_bbox[0], 2),
                        "y0": round(line_bbox[1], 2),
                        "x1": round(line_bbox[2], 2),
                        "y1": round(line_bbox[3], 2),
                        "text": line_text,
                        "font_size": round(
                            max(line_font_sizes)
                            if line_font_sizes else 0,
                            2
                        )
                    })

            text = "\n".join(lines).strip()

            if text:
                text_blocks.append({
                    "x0": round(bbox[0], 2),
                    "y0": round(bbox[1], 2),
                    "x1": round(bbox[2], 2),
                    "y1": round(bbox[3], 2),
                    "text": text,
                    "font_size": round(
                        max(font_sizes) if font_sizes else 0,
                        2
                    )
                })

        # Bloques de imágenes
        elif block.get("type") == 1:

            images.append({
                "x0": round(bbox[0], 2),
                "y0": round(bbox[1], 2),
                "x1": round(bbox[2], 2),
                "y1": round(bbox[3], 2),
                "width": block.get("width", 0),
                "height": block.get("height", 0),
                "extension": block.get("ext", "")
            })

    return {
        "text_blocks": text_blocks,
        "line_blocks": line_blocks,
        "images": images
    }



def classify_page(page_data, tables):
    """
    Determina qué extractor debe procesar una página.

    traditional:
        Tablas y listados estructurados con productos y precios.

    gemini:
        Folletos visuales, imágenes, códigos y precios dispersos.

    ignore:
        Portadas, páginas sin productos o sin información útil.
    """

    text = page_data.get("text", "")
    images = page_data.get("images", [])
    lines = page_data.get("line_blocks", [])

    width = page_data.get("page_width", 1)
    height = page_data.get("page_height", 1)

    text_lower = text.lower()

    # --------------------------------------------------------
    # 1. Detectar precios
    # --------------------------------------------------------

    price_pattern = re.compile(
        r"(?:\$|ars|usd)\s*\d[\d.,]*"
        r"|\b\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2,3})?\b"
        r"|\b\d+[.,]\d{2,3}\b",
        re.IGNORECASE
    )

    prices = price_pattern.findall(text_lower)
    price_count = len(prices)

    # --------------------------------------------------------
    # 2. Detectar códigos de productos
    # --------------------------------------------------------

    code_pattern = re.compile(
        r"\b(?:cod(?:igo)?\.?\s*[:#-]?\s*[a-z0-9-]+)",
        re.IGNORECASE
    )

    codes = code_pattern.findall(text)

    # --------------------------------------------------------
    # 3. Analizar tablas
    # --------------------------------------------------------

    valid_tables = []

    for table in tables:

        rows = [
            row for row in table
            if row and any(
                str(cell).strip()
                for cell in row
                if cell is not None
            )
        ]

        if len(rows) >= 2:
            valid_tables.append(rows)

    table_count = len(valid_tables)

    table_has_prices = any(
        price_pattern.search(
            " ".join(
                str(cell)
                for cell in row
                if cell is not None
            ).lower()
        )
        for table in valid_tables
        for row in table
    )

    # --------------------------------------------------------
    # 4. Calcular superficie ocupada por imágenes
    # --------------------------------------------------------

    page_area = max(width * height, 1)

    image_area = 0

    for image in images:

        image_width = max(0, image["x1"] - image["x0"])
        image_height = max(0, image["y1"] - image["y0"])

        image_area += image_width * image_height

    image_ratio = min(image_area / page_area, 1)

    # --------------------------------------------------------
    # 5. Analizar distribución del texto
    # --------------------------------------------------------

    line_count = len(lines)

    if len(lines) > 1:

        x_positions = [
            line["x0"] for line in lines
        ]

        y_positions = [
            line["y0"] for line in lines
        ]

        horizontal_spread = (
            max(x_positions) - min(x_positions)
        ) / max(width, 1)

        vertical_spread = (
            max(y_positions) - min(y_positions)
        ) / max(height, 1)

    else:
        horizontal_spread = 0
        vertical_spread = 0

    # --------------------------------------------------------
    # 6. Decisión
    # --------------------------------------------------------

    # Una tabla real con precios y contenido estructurado
    # tiene prioridad sobre la detección de imágenes.
    if table_count > 0 and table_has_prices:

        return {
            "extractor": "traditional",
            "reason": "Tabla estructurada con precios",
            "image_ratio": round(image_ratio, 3),
            "price_count": price_count,
            "code_count": len(codes),
            "table_count": table_count
        }

    # Sin información comercial suficiente
    if price_count == 0 and not valid_tables:

        return {
            "extractor": "ignore",
            "reason": "No se detectaron precios ni tablas útiles",
            "image_ratio": round(image_ratio, 3),
            "price_count": 0,
            "code_count": len(codes),
            "table_count": table_count
        }

    # Páginas visuales con imágenes y precios dispersos
    visual_page = image_ratio >= 0.06

    complex_products = (
        (price_count >= 2 and len(codes) >= 1)
        or price_count >= 4
    )

    if visual_page and complex_products:

        return {
            "extractor": "gemini",
            "reason": "Página visual con imágenes, códigos o precios dispersos",
            "image_ratio": round(image_ratio, 3),
            "price_count": price_count,
            "code_count": len(codes),
            "table_count": table_count
        }

    # Listados de productos con precios extraíbles
    if price_count >= 2 and line_count >= 2:

        return {
            "extractor": "traditional",
            "reason": "Listado textual con precios",
            "image_ratio": round(image_ratio, 3),
            "price_count": price_count,
            "code_count": len(codes),
            "table_count": table_count
        }

    # Última alternativa: interpretar visualmente
    if images and price_count > 0:

        return {
            "extractor": "gemini",
            "reason": "Contenido comercial asociado a imágenes",
            "image_ratio": round(image_ratio, 3),
            "price_count": price_count,
            "code_count": len(codes),
            "table_count": table_count
        }

    return {
        "extractor": "traditional",
        "reason": "Contenido textual procesable",
        "image_ratio": round(image_ratio, 3),
        "price_count": price_count,
        "code_count": len(codes),
        "table_count": table_count
    }



def extract_pdf(file_path: str, paginas: list[int] | None = None):

    document = fitz.open(file_path)
    total_pages = len(document)

    pages = []
    extracted_tables = []
    all_text = []
    ocr_pages = []
    ocr_errors = []

    try:
        # 1. Determinar las páginas que se van a procesar
        if paginas is None:
            paginas_a_procesar = set(range(1, total_pages + 1))

        else:
            if not isinstance(paginas, (list, tuple, set)):
                raise TypeError(
                    "paginas debe ser una lista, tupla o conjunto de enteros."
                )

            if not paginas:
                raise ValueError(
                    "La lista de páginas no puede estar vacía."
                )

            if any(type(numero) is not int for numero in paginas):
                raise ValueError(
                    "Todas las páginas deben ser números enteros."
                )

            paginas_a_procesar = set(paginas)

            paginas_invalidas = [
                numero
                for numero in paginas_a_procesar
                if numero < 1 or numero > total_pages
            ]

            if paginas_invalidas:
                raise ValueError(
                    f"Páginas fuera del rango del PDF: {paginas_invalidas}"
                )

        # 2. Procesar las páginas seleccionadas
        for page_number, page in enumerate(document, start=1):

            if page_number not in paginas_a_procesar:
                continue

            # Extraer texto nativo
            raw_blocks = page.get_text("blocks")

            blocks = []

            for block in raw_blocks:
                x0, y0, x1, y1, text = block[:5]

                if text.strip():
                    blocks.append({
                        "x0": round(x0, 2),
                        "y0": round(y0, 2),
                        "x1": round(x1, 2),
                        "y1": round(y1, 2),
                        "text": text.strip()
                    })

            blocks.sort(key=lambda item: (item["y0"], item["x0"]))

            # Extraer información de la distribución visual
            layout = extract_page_layout(page)

            layout_blocks = layout["text_blocks"]
            line_blocks = layout["line_blocks"]
            images = layout["images"]

            if page_number == 4:
                print("\n===== DEBUG LINE_BLOCKS =====")
                print("Claves de layout:", layout.keys())
                print("Cantidad de líneas:", len(line_blocks))

                for linea in line_blocks:
                    print(linea)

                print("===== FIN DEBUG LINE_BLOCKS =====\n")

            #if page_number == 1:
            #    print("\n========== DEBUG BLOQUES PDF ==========")

            #    for block in blocks[:100]:
            #        print(
            #            f"X0: {block['x0']:7.2f} | "
            #            f"Y0: {block['y0']:7.2f} | "
            #            f"X1: {block['x1']:7.2f} | "
            #            f"TEXTO: {block['text']!r}"
            #        )

            #    print("========== FIN DEBUG ==========\n")

            page_text = "\n".join(
                block["text"] for block in blocks
            )

            extraction_method = "text"

            # Aplicar OCR si no hay suficiente texto
            if len(page_text.strip()) <= 30:

                try:
                    blocks = extract_ocr(page)

                    page_text = "\n".join(
                        block["text"] for block in blocks
                    )

                    extraction_method = "ocr"
                    ocr_pages.append(page_number)

                except Exception as error:
                    ocr_errors.append({
                        "page": page_number,
                        "error": str(error)
                    })

                    extraction_method = "ocr_error"

            # Reconstruir filas cuando la página utiliza OCR
            rows = []

            if extraction_method == "ocr":
                rows = reconstruct_rows(blocks)

            all_text.append(page_text)

            pages.append({
                "page": page_number,
                "text": page_text,
                "blocks": blocks,
                "rows": rows,

                # Información visual
                "layout_blocks": layout_blocks,
                "line_blocks": line_blocks,
                "images": images,

                "page_width": round(page.rect.width, 2),
                "page_height": round(page.rect.height, 2),

                "has_text": bool(page_text.strip()),
                "needs_ocr": extraction_method == "ocr_error",
                "extraction_method": extraction_method
            })

    finally:
        document.close()

    # 3. Intentar detectar tablas únicamente en las páginas seleccionadas
    with pdfplumber.open(file_path) as pdf:

        for page_number, page in enumerate(pdf.pages, start=1):

            if page_number not in paginas_a_procesar:
                continue

            try:
                tables = page.extract_tables()

                for table in tables:
                    if table:
                        extracted_tables.append({
                            "page": page_number,
                            "rows": table
                        })

            except Exception:
                continue


    # 4. Clasificar cada página según su contenido

    tables_by_page = {}

    for table in extracted_tables:
        tables_by_page.setdefault(
            table["page"], []
        ).append(table["rows"])

    classification_summary = {
        "traditional": [],
        "gemini": [],
        "ignore": []
    }

    for page_data in pages:

        page_number = page_data["page"]

        classification = classify_page(
            page_data,
            tables_by_page.get(page_number, [])
        )

        page_data["classification"] = classification

        extractor = classification["extractor"]

        classification_summary[extractor].append(
            page_number
        )

        print(
            f"[CLASSIFIER] Página {page_number}: "
            f"{extractor.upper()} | "
            f"{classification['reason']} | "
            f"Precios: {classification['price_count']} | "
            f"Códigos: {classification['code_count']} | "
            f"Imágenes: {classification['image_ratio']}"
        )


    # 5. Separar las páginas según el extractor correspondiente

    traditional_pages = [
        page for page in pages
        if page["classification"]["extractor"] == "traditional"
    ]

    gemini_pages = [
        page for page in pages
        if page["classification"]["extractor"] == "gemini"
    ]

    ignored_pages = [
        page for page in pages
        if page["classification"]["extractor"] == "ignore"
    ]

    # Números de página para cada extractor
    traditional_page_numbers = [
        page["page"] for page in traditional_pages
    ]

    gemini_page_numbers = [
        page["page"] for page in gemini_pages
    ]

    ignored_page_numbers = [
        page["page"] for page in ignored_pages
    ]

    # Conservar solamente las tablas correspondientes
    # al extractor tradicional
    traditional_tables = [
        table for table in extracted_tables
        if table["page"] in traditional_page_numbers
    ]

    # Texto de las páginas que contienen información útil
    processable_text = "\n".join(
        page["text"]
        for page in pages
        if page["classification"]["extractor"] != "ignore"
    )

    # Mantener el texto completo para diagnóstico
    full_text = "\n".join(all_text)

    # 6. Construir resultado

    return {
        "type": "pdf",
        "total_pages": total_pages,

        # Todas las páginas, incluyendo las ignoradas
        "pages": pages,

        # Páginas separadas por extractor
        "traditional_pages": traditional_pages,
        "gemini_pages": gemini_pages,
        "ignored_pages": ignored_pages,

        # Números de página
        "pages_to_process": {
            "traditional": traditional_page_numbers,
            "gemini": gemini_page_numbers,
            "ignore": ignored_page_numbers
        },

        # Tablas para el extractor tradicional
        "tables": extracted_tables,
        "traditional_tables": traditional_tables,

        # Textos
        "full_text": full_text,
        "processable_text": processable_text,

        # Clasificación
        "classification": classification_summary,

        "extraction_info": {
            "method": "pymupdf + pdfplumber + tesseract",
            "tables_found": len(extracted_tables),
            "ocr_pages": ocr_pages,
            "ocr_errors": ocr_errors,
            "requires_ocr": len(ocr_errors) > 0,
            "classification": classification_summary
        }
    }


