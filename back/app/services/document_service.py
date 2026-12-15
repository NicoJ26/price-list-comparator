import pymupdf

from app.extractors.pdf_extractor import extract_pdf
from app.extractors.ai_catalog_extractor import extraer_catalogo_completo_ia
from app.extractors.word_extractor import extract_word


def pdf_contiene_imagenes(file_path: str) -> bool:
    """
    Comprueba si el PDF contiene imágenes visibles en alguna página.
    """

    with pymupdf.open(file_path) as documento:
        for pagina in documento:
            if pagina.get_image_info():
                return True

    return False


def process_document(file_path: str, extension: str):

    if extension == ".pdf":

        if pdf_contiene_imagenes(file_path):
            print(
                "[DOCUMENT] PDF con imágenes. Utilizando extractor IA.",
                flush=True
            )

            return extraer_catalogo_completo_ia(file_path)

        print(
            "[DOCUMENT] PDF sin imágenes. Utilizando extractor tradicional.",
            flush=True
        )

        return extract_pdf(file_path)

    elif extension == ".docx":
        return extract_word(file_path)

    else:
        raise ValueError("Formato de archivo no soportado")