import os

from .ollama_provider import OllamaProvider
from .gemini_provider import GeminiProvider

def crear_proveedor():
    """
    Crea el proveedor de IA según la variable de entorno AI_PROVIDER.

    Proveedores disponibles:
    - ollama: procesamiento local mediante Ollama.
    - gemini: se incorporará en la siguiente etapa.
    """

    proveedor = os.getenv(
        "AI_PROVIDER",
        "ollama"
    ).strip().lower()

    if proveedor == "ollama":
        return OllamaProvider()

    if proveedor == "gemini":
        raise NotImplementedError(
            "Gemini todavía no está implementado."
        )

    raise ValueError(
        f"Proveedor de IA no reconocido: {proveedor}. "
        "Valores permitidos: ollama, gemini."
    )
