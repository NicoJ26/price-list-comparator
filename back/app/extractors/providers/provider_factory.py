
import os


def crear_proveedor():
    """
    Crea el proveedor de IA según AI_PROVIDER.

    Proveedores disponibles:
    - gemini: procesamiento mediante Google Gemini.
    - ollama: procesamiento local mediante Ollama.
    """

    proveedor = os.getenv(
        "AI_PROVIDER",
        "gemini"
    ).strip().lower()

    if proveedor == "gemini":
        from .gemini_provider import GeminiProvider
        return GeminiProvider()

    if proveedor == "ollama":
        from .ollama_provider import OllamaProvider
        return OllamaProvider()

    raise ValueError(
        f"Proveedor de IA no reconocido: {proveedor}. "
        "Valores permitidos: gemini, ollama."
    )
