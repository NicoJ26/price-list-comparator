import logging
import os
import tempfile

from dotenv import load_dotenv

# Cargar la configuración antes de importar los servicios.
load_dotenv(".env.development", override=False)

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.services.document_service import process_document
from app.services.comparison_service import comparar_documentos


logger = logging.getLogger("pricecompare")

app = FastAPI(
    title="PriceCompare API",
    description="API para comparar listas de precios",
    version="1.0.0"
)

FRONTEND_URL = os.getenv("FRONTEND_URL", "").strip().rstrip("/")

ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

if FRONTEND_URL:
    ALLOWED_ORIGINS.append(FRONTEND_URL)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def inicio():
    return {
        "mensaje": "PriceCompare API funcionando correctamente"
    }


@app.get("/api/health")
def health():
    return {
        "estado": "OK",
        "sistema": "PriceCompare"
    }


ALLOWED_EXTENSIONS = {".pdf", ".docx"}
MAX_SIZE = 20 * 1024 * 1024  # 20 MB


async def _procesar_upload(file: UploadFile) -> dict:
    """Valida el archivo subido, lo guarda en un temporal y devuelve la extracción."""
    extension = os.path.splitext(file.filename or "")[1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Utilizá PDF o DOCX."
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail=f"El archivo {file.filename} está vacío."
        )

    if len(content) > MAX_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"{file.filename} supera el límite de 20 MB."
        )

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=extension
        ) as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name

        return process_document(temp_path, extension)

    except Exception:
        logger.exception("Error al procesar %s", file.filename)
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo procesar {file.filename}."
        )

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


@app.post("/api/documents/extract")
async def extract_document(file: UploadFile = File(...)):
    result = await _procesar_upload(file)

    return {
        "filename": file.filename,
        "result": result
    }


@app.post("/api/compare")
async def compare_documents(
    file_a: UploadFile = File(...),
    file_b: UploadFile = File(...)
):
    extraccion_a = await _procesar_upload(file_a)
    extraccion_b = await _procesar_upload(file_b)

    try:
        comparacion = comparar_documentos(extraccion_a, extraccion_b)
    except Exception:
        logger.exception("Error al comparar %s y %s", file_a.filename, file_b.filename)
        raise HTTPException(
            status_code=500,
            detail="No se pudieron comparar los documentos."
        )

    return {
        "archivo_a": file_a.filename,
        "archivo_b": file_b.filename,
        "extraccion_a": extraccion_a,
        "extraccion_b": extraccion_b,
        **comparacion,
    }