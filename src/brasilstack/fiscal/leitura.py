"""Leitura defensiva de XML recebido de terceiros.

O documento passa primeiro pelo expat, só para recusar o que não deve chegar à
libxml2: DOCTYPE (e, com ele, toda entidade própria, interna ou externa), outra
codificação que não UTF-8 e tamanho, profundidade ou quantidade fora do limite.
"""

from __future__ import annotations

from dataclasses import dataclass
from xml.parsers import expat

from lxml import etree


@dataclass(frozen=True)
class Limites:
    bytes: int = 5 * 1024 * 1024
    profundidade: int = 64
    elementos: int = 300_000


class XmlRecusado(ValueError):
    """XML recusado antes da validação. ``codigo`` é estável; a mensagem não repete a entrada."""

    def __init__(self, codigo: str, mensagem: str, linha: int | None = None):
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem
        self.linha = linha


def ler(conteudo: bytes, limites: Limites = Limites()) -> etree._Element:
    if len(conteudo) > limites.bytes:
        raise XmlRecusado("LIMITE_EXCEDIDO", f"Documento maior que {limites.bytes} bytes.")
    try:
        texto = conteudo.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise XmlRecusado("CODIFICACAO_INVALIDA", "O documento deve estar em UTF-8.") from exc
    if "\x00" in texto:
        raise XmlRecusado("CODIFICACAO_INVALIDA", "O documento deve estar em UTF-8.")
    _inspecionar(conteudo, limites)
    analisador = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False, huge_tree=False
    )
    try:
        return etree.fromstring(conteudo, analisador)
    except etree.XMLSyntaxError as exc:
        raise XmlRecusado("XML_MALFORMADO", "XML malformado.", exc.lineno) from None


def _inspecionar(conteudo: bytes, limites: Limites) -> None:
    analisador = expat.ParserCreate()
    profundidade = elementos = 0

    def declaracao(_versao, codificacao, _autonomo):
        if codificacao and codificacao.lower() not in ("utf-8", "utf8"):
            raise XmlRecusado("CODIFICACAO_INVALIDA", "O documento deve estar em UTF-8.", 1)

    def doctype(*_):
        raise XmlRecusado("DOCTYPE_PROIBIDO", "DOCTYPE e entidades não são aceitos.", analisador.CurrentLineNumber)

    def inicio(*_):
        nonlocal profundidade, elementos
        profundidade += 1
        elementos += 1
        if profundidade > limites.profundidade or elementos > limites.elementos:
            raise XmlRecusado("LIMITE_EXCEDIDO", "Documento com estrutura maior que o permitido.",
                              analisador.CurrentLineNumber)

    def fim(_):
        nonlocal profundidade
        profundidade -= 1

    analisador.XmlDeclHandler = declaracao
    analisador.StartDoctypeDeclHandler = doctype
    analisador.StartElementHandler = inicio
    analisador.EndElementHandler = fim
    try:
        analisador.Parse(conteudo, True)
    except expat.ExpatError as exc:
        raise XmlRecusado("XML_MALFORMADO", "XML malformado.", exc.lineno) from None
