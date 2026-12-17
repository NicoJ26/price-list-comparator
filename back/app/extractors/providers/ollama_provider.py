
import json
import os
import time
import threading
import urllib.error
import urllib.request

from .base_provider import BaseAIProvider


DEFAULT_MODEL = "qwen2.5vl:3b"
DEFAULT_OLLAMA_URL = "http://localhost:11434/api/chat"
REQUEST_TIMEOUT = 600


class OllamaProvider(BaseAIProvider):
    """
    Gestiona la comunicación con Ollama.
    """
    estrategia_extraccion = "regiones"

    def __init__(
        self,
        model=None,
        url=None,
        timeout=REQUEST_TIMEOUT
    ):
        self.model = model or os.getenv(
            "OLLAMA_MODEL",
            DEFAULT_MODEL
        )

        self.url = url or os.getenv(
            "OLLAMA_URL",
            DEFAULT_OLLAMA_URL
        )

        self.timeout = timeout

    def consultar(self, imagen_base64, instrucciones):
        """
        Envía una imagen y las instrucciones al modelo Ollama.

        Muestra mensajes periódicos mientras procesa
        la solicitud, sin interrumpir la consulta.
        """

        payload = {
            "model": self.model,
            "keep_alive": "30m",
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
            self.url,
            data=datos,
            headers={
                "Content-Type": "application/json"
            },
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
                    f"\n  [OLLAMA] IA trabajando... "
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
            try:
                with urllib.request.urlopen(
                    solicitud,
                    timeout=self.timeout
                ) as respuesta:

                    resultado = json.loads(
                        respuesta.read().decode("utf-8")
                    )

            except urllib.error.HTTPError as error:
                detalle = error.read().decode(
                    "utf-8",
                    errors="replace"
                )

                raise RuntimeError(
                    f"Error HTTP de Ollama ({error.code}): {detalle}"
                ) from error

            except urllib.error.URLError as error:
                raise RuntimeError(
                    f"No se pudo conectar con Ollama: {error.reason}"
                ) from error

            except json.JSONDecodeError as error:
                raise RuntimeError(
                    "Ollama devolvió una respuesta que no es JSON válido."
                ) from error

        finally:
            detener_progreso.set()
            hilo_progreso.join()

        tiempo_total = time.perf_counter() - inicio

        print(
            f"\n  [OLLAMA] Respuesta recibida. "
            f"Tiempo total: {tiempo_total / 60:.2f} minutos.",
            flush=True
        )

        print("\n--- RENDIMIENTO OLLAMA ---", flush=True)

        for campo in [
            "total_duration",
            "load_duration",
            "prompt_eval_duration",
            "eval_duration",
            "prompt_eval_count",
            "eval_count"
        ]:

            valor = resultado.get(campo)

            if valor is not None:

                if campo.endswith("_duration"):
                    valor = round(
                        valor / 1_000_000_000,
                        2
                    )

                    print(
                        f"{campo}: {valor} segundos",
                        flush=True
                    )

                else:
                    print(
                        f"{campo}: {valor}",
                        flush=True
                    )

        print("--------------------------\n", flush=True)

        contenido = resultado.get(
            "message", {}
        ).get("content")

        if not isinstance(contenido, str):
            raise RuntimeError(
                "La respuesta de Ollama no contiene texto válido."
            )

        return contenido
