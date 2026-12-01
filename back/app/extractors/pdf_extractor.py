import fitz
import pdfplumber

# 1° intento: tablas con bordes. 2° intento: tablas alineadas por texto (sin bordes)
TABLE_SETTINGS = [
    None,
    {
        "vertical_strategy": "text",
        "horizontal_strategy": "text",
        "snap_tolerance": 4,
        "intersection_tolerance": 5,
    },
]


def _tablas_de_pagina(page):
    for settings in TABLE_SETTINGS:
        tables = page.extract_tables(settings)
        tables = [t for t in tables if t and len(t) > 1 and len(t[0]) >= 3]
        if tables:
            return tables
    return []


def extract_pdf(file_path: str):
    document = fitz.open(file_path)
    pages = []
    for page_number, page in enumerate(document, start=1):
        pages.append({"page": page_number, "text": page.get_text("text")})
    document.close()

    extracted_tables = []
    with pdfplumber.open(file_path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            for table in _tablas_de_pagina(page):
                extracted_tables.append({"page": page_number, "rows": table})

    return {
        "type": "pdf",
        "pages": pages,
        "total_pages": len(pages),
        "tables": extracted_tables,
        "full_text": "\n".join(p["text"] for p in pages),
    }