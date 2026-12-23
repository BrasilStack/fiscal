"""BrasilStack Fiscal: validação e leitura local de documentos fiscais eletrônicos."""

__version__ = "0.2.0"

from .extrator import Extracao, LimitesLote, LoteRecusado, extrair, extrair_lote  # noqa: E402
from .leitura import Limites, XmlRecusado  # noqa: E402
from .validador import Problema, Resultado, validar  # noqa: E402

__all__ = [
    "Extracao", "Limites", "LimitesLote", "LoteRecusado", "Problema", "Resultado", "XmlRecusado",
    "extrair", "extrair_lote", "validar", "__version__",
]
