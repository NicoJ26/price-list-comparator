from docx import Document

def extract_word(file_path: str):
    document = Document(file_path)

    paragraphs = [
        paragraph.text
        for paragraph in document.paragraphs
        if paragraph.text.strip()
    ]

    tables = []

    for table in document.tables:
        rows = []

        for row in table.rows:
            rows.append([
                cell.text.strip()
                for cell in row.cells
            ])

        tables.append(rows)

    return {
        "type": "word",
        "paragraphs": paragraphs,
        "tables": tables,
        "full_text": "\n".join(paragraphs)
    }
