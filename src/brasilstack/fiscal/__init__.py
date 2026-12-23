"""BrasilStack Fiscal: validação local de documentos fiscais eletrônicos."""

__version__ = "0.1.0"

from .leitura import Limites, XmlRecusado  # noqa: E402
from .validador import Problema, Resultado, validar  # noqa: E402

__all__ = ["Limites", "Problema", "Resultado", "XmlRecusado", "validar", "__version__"]
