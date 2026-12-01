from app.extractors.pdf_extractor import extract_pdf
from app.extractors.word_extractor import extract_word

def process_document(file_path: str, extension: str):

    if extension == ".pdf":
        return extract_pdf(file_path)

    elif extension == ".docx":
        return extract_word(file_path)

    else:
        raise ValueError("Formato de archivo no soportado")
