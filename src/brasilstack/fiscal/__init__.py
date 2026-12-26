"""BrasilStack Fiscal: validação e leitura local de documentos fiscais eletrônicos."""

__version__ = "0.3.0"

from .eventos import ConferenciaEventos, ResultadoEvento, conferir_eventos, validar_evento  # noqa: E402
from .extrator import Extracao, LimitesLote, LoteRecusado, extrair, extrair_lote  # noqa: E402
from .leitura import Limites, XmlRecusado  # noqa: E402
from .validador import Problema, Resultado, validar  # noqa: E402

__all__ = [
    "ConferenciaEventos", "Extracao", "Limites", "LimitesLote", "LoteRecusado", "Problema", "Resultado",
    "ResultadoEvento", "XmlRecusado", "conferir_eventos", "extrair", "extrair_lote", "validar", "validar_evento",
    "__version__",
]
