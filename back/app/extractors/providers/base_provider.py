
from abc import ABC, abstractmethod


class BaseAIProvider(ABC):
    """
    Interfaz común para todos los proveedores de IA.
    """

    @abstractmethod
    def consultar(self, imagen_base64: str, instrucciones: str) -> str:
        """
        Envía una imagen y un conjunto de instrucciones al modelo.

        Args:
            imagen_base64: Imagen codificada en Base64.
            instrucciones: Prompt que debe seguir el modelo.

        Returns:
            Respuesta de texto generada por el modelo.
        """
        raise NotImplementedError
