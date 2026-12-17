
from abc import ABC, abstractmethod


class BaseAIProvider(ABC):
    """
    Interfaz común para todos los proveedores de IA.
    """

    estrategia_extraccion = "regiones"

    @abstractmethod
    def consultar(self, imagen_base64: str, instrucciones: str) -> str:
        raise NotImplementedError
