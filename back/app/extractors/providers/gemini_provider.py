
import base64
import os
import time

from google import genai
from google.genai import types

from .base_provider import BaseAIProvider


DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"

MAX_INTENTOS = 3
ESPERA_REINTENTO = 2


class GeminiProvider(BaseAIProvider):
    """
    Gestiona la comunicación con la API de Google Gemini.
    """

    estrategia_extraccion = "pagina_completa"

    def __init__(self, model=None, api_key=None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")

        if not self.api_key:
            raise ValueError(
                "No se encontró GEMINI_API_KEY en las variables de entorno."
            )

        self.model = model or os.getenv(
            "GEMINI_MODEL",
            DEFAULT_GEMINI_MODEL
        )

        self.client = genai.Client(api_key=self.api_key)

    def _es_error_reintentable(self, error):
        """
        Determina si el error permite realizar un nuevo intento.
        """

        mensaje = str(error).lower()

        codigos_reintentables = [
            "429",
            "500",
            "502",
            "503",
            "504",
            "unavailable",
            "resource_exhausted",
            "deadline_exceeded",
            "internal",
            "connectionerror",
            "timeout",
        ]

        return any(
            codigo in mensaje
            for codigo in codigos_reintentables
        )

    def consultar(self, imagen_base64, instrucciones):
        """
        Envía una imagen y las instrucciones a Gemini.
        Reintenta automáticamente ante errores temporales.
        """

        if not isinstance(imagen_base64, str) or not imagen_base64.strip():
            raise ValueError("La imagen Base64 está vacía o no es válida.")

        try:
            imagen_bytes = base64.b64decode(
                imagen_base64,
                validate=True
            )
        except Exception as error:
            raise ValueError(
                f"No se pudo decodificar la imagen Base64: {error}"
            ) from error

        if not imagen_bytes:
            raise ValueError("La imagen decodificada está vacía.")

        inicio = time.perf_counter()

        print(
            f"\n  [GEMINI] Consultando modelo {self.model}...",
            flush=True
        )

        for intento in range(1, MAX_INTENTOS + 1):

            try:
                respuesta = self.client.models.generate_content(
                    model=self.model,
                    contents=[
                        types.Part.from_bytes(
                            data=imagen_bytes,
                            mime_type="image/png"
                        ),
                        instrucciones
                    ],
                    config=types.GenerateContentConfig(
                        temperature=0,
                        response_mime_type="application/json"
                    )
                )

                contenido = respuesta.text

                if not isinstance(contenido, str) or not contenido.strip():
                    raise RuntimeError(
                        "Gemini no devolvió contenido de texto válido."
                    )

                tiempo_total = time.perf_counter() - inicio

                print(
                    f"\n  [GEMINI] Respuesta recibida. "
                    f"Tiempo total: {tiempo_total:.2f} segundos.",
                    flush=True
                )

                return contenido

            except Exception as error:

                if (
                    intento < MAX_INTENTOS
                    and self._es_error_reintentable(error)
                ):
                    espera = ESPERA_REINTENTO * intento

                    print(
                        f"\n  [GEMINI] Error temporal en el intento "
                        f"{intento}/{MAX_INTENTOS}: {error}",
                        flush=True
                    )

                    print(
                        f"  [GEMINI] Reintentando en {espera} segundos...",
                        flush=True
                    )

                    time.sleep(espera)

                    continue

                raise RuntimeError(
                    f"Error al consultar Gemini "
                    f"(intento {intento}/{MAX_INTENTOS}): {error}"
                ) from error
