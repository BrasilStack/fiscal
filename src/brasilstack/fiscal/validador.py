"""Validação estrutural de NF-e, NFC-e e NFS-e contra os esquemas oficiais empacotados.

Confere só a estrutura. Não verifica assinatura, autorização, regras de negócio da
SEFAZ nem o cálculo dos tributos, e nunca acessa a rede.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import asdict, dataclass, field
from importlib import resources
from typing import Any

from lxml import etree

from .leitura import Limites, XmlRecusado, ler

VERSAO_CONTRATO = "1.0"
NFE = "http://www.portalfiscal.inf.br/nfe"
NFSE = "http://www.sped.fazenda.gov.br/nfse"
_RAIZES = {
    f"{{{NFE}}}NFe": "nfe",
    f"{{{NFE}}}nfeProc": "nfe",
    f"{{{NFSE}}}NFSe": "nfse",
}
_VERSAO_LEIAUTE = {"nfe": ("4.00",), "nfse": ("1.00", "1.01")}
# Do mais novo para o mais antigo: nota emitida antes da troca pode só caber no anterior.
_VERSOES_ESQUEMA = {"nfe": ("nfe-010i", "nfe"), "nfse": ("nfse",)}
_MODELOS = {"55": "nfe", "65": "nfce"}
_MAXIMO_PROBLEMAS = 100
_CODIGOS = {
    "SCHEMAV_ELEMENT_CONTENT": ("ESTRUTURA_INVALIDA", "Elemento inesperado, ausente ou fora de ordem."),
    "SCHEMAV_CVC_COMPLEX_TYPE_4": ("ATRIBUTO_AUSENTE", "Atributo obrigatório ausente."),
    "SCHEMAV_CVC_COMPLEX_TYPE_3_2_1": ("ATRIBUTO_INESPERADO", "Atributo não previsto no esquema."),
}
_VALOR_INVALIDO = ("VALOR_INVALIDO", "Valor fora do formato previsto no esquema.")
_esquemas = threading.local()


@dataclass(frozen=True)
class Problema:
    codigo: str
    mensagem: str
    caminho: str | None = None
    linha: int | None = None


@dataclass(frozen=True)
class Resultado:
    """``situacao``: ``valido``, ``invalido``, ``recusado`` ou ``nao_suportado``."""

    situacao: str
    tipo: str | None = None
    esquema: str | None = None
    problemas: tuple[Problema, ...] = ()
    problemas_omitidos: int = 0
    avisos: tuple[str, ...] = ()
    contrato: str = field(default=VERSAO_CONTRATO)

    def como_dict(self) -> dict[str, Any]:
        dados = asdict(self)
        dados["problemas"] = list(dados["problemas"])
        dados["avisos"] = list(dados["avisos"])
        return dados


def validar(conteudo: bytes, limites: Limites = Limites()) -> Resultado:
    """Valida um documento. Mensagens e caminhos nunca trazem valores do documento."""
    return analisar(conteudo, limites)[0]


def analisar(conteudo: bytes, limites: Limites = Limites()) -> tuple[Resultado, etree._Element | None]:
    """Como ``validar``, mas devolve também a raiz quando o tipo do documento é conhecido."""
    try:
        raiz = ler(conteudo, limites)
    except XmlRecusado as exc:
        return Resultado("recusado", problemas=(Problema(exc.codigo, exc.mensagem, linha=exc.linha),)), None

    familia = _RAIZES.get(raiz.tag)
    if familia is None:
        return _nao_suportado("DOCUMENTO_NAO_SUPORTADO", "Aceitos: NFe, nfeProc e NFSe, no namespace oficial."), None
    tipo, versao = _identificar(raiz, familia)
    if tipo is None:
        return _nao_suportado("MODELO_NAO_SUPORTADO", "Modelo de documento ausente ou diferente de 55 e 65."), None
    if versao not in _VERSAO_LEIAUTE[familia]:
        aceitas = ", ".join(_VERSAO_LEIAUTE[familia])
        return _nao_suportado("VERSAO_NAO_SUPORTADA", f"Versão do leiaute não suportada. Aceitas: {aceitas}.", tipo), None

    infos = manifesto()["esquemas"]
    tentativas = []
    for nome in _VERSOES_ESQUEMA[familia]:
        esquema, info = carregar_esquema(nome), infos[nome]
        if esquema.validate(raiz):
            return Resultado("valido", tipo, info["identificacao"], avisos=(info["aviso"],)), raiz
        tentativas.append((list(esquema.error_log), info))
    # Relata a versão que mais se aproxima da nota; no empate, a mais nova.
    erros, info = min(tentativas, key=lambda t: len(t[0]))
    problemas, omitidos = listar_problemas(raiz, erros)
    return Resultado("invalido", tipo, info["identificacao"], problemas, omitidos, (info["aviso"],)), raiz


def listar_problemas(raiz: etree._Element, erros: list[Any]) -> tuple[tuple[Problema, ...], int]:
    """Problemas sem repetição, até o máximo, e quantos erros ficaram de fora."""
    problemas: dict[Problema, None] = {}
    vistos = 0
    for erro in erros:
        if len(problemas) == _MAXIMO_PROBLEMAS:
            break
        problemas[_problema(raiz, erro)] = None
        vistos += 1
    return tuple(problemas), len(erros) - vistos


def manifesto() -> dict[str, Any]:
    """Origem, licença, versão e hash dos esquemas empacotados."""
    return json.loads(resources.files(__package__).joinpath("esquemas/manifesto.json").read_text("utf-8"))


def _nao_suportado(codigo: str, mensagem: str, tipo: str | None = None) -> Resultado:
    return Resultado("nao_suportado", tipo, problemas=(Problema(codigo, mensagem),))


def _identificar(raiz: etree._Element, familia: str) -> tuple[str | None, str | None]:
    if familia == "nfse":
        return "nfse", raiz.get("versao")
    ns = {"n": NFE}
    prefixo = "n:NFe/" if raiz.tag.endswith("nfeProc") else ""
    modelo = raiz.findtext(f"{prefixo}n:infNFe/n:ide/n:mod", namespaces=ns)
    info = raiz.find(f"{prefixo}n:infNFe", ns)
    return _MODELOS.get(modelo or ""), info.get("versao") if info is not None else None


def carregar_esquema(nome: str) -> etree.XMLSchema:
    # Um por thread: XMLSchema guarda o registro de erros da última validação.
    if not hasattr(_esquemas, nome):
        with resources.as_file(resources.files(__package__).joinpath("esquemas")) as pasta:
            analisador = etree.XMLParser(no_network=True, resolve_entities=False)
            arvore = etree.parse(str(pasta / nome / "nota.xsd"), analisador)
            setattr(_esquemas, nome, etree.XMLSchema(arvore))
    return getattr(_esquemas, nome)


def _problema(raiz: etree._Element, erro: Any) -> Problema:
    codigo, mensagem = _CODIGOS.get(erro.type_name, _VALOR_INVALIDO)
    return Problema(codigo, mensagem, _caminho(raiz, erro.path), erro.line or None)


def _caminho(raiz: etree._Element, caminho: str | None) -> str | None:
    """Troca o XPath com curingas da libxml2 por nomes de elementos: /NFe/infNFe/det[2]/prod."""
    if not caminho:
        return None
    try:
        alvo = raiz.getroottree().xpath(caminho)
    except etree.XPathError:
        return None
    if not alvo or not isinstance(alvo[0], etree._Element):
        return None
    partes = []
    no = alvo[0]
    while no is not None:
        nome = nome_seguro(no)
        pai = no.getparent()
        if pai is not None:
            irmaos = pai.findall(no.tag)
            if len(irmaos) > 1:
                nome += f"[{irmaos.index(no) + 1}]"
        partes.append(nome)
        no = pai
    return "/" + "/".join(reversed(partes))


def nome_seguro(no: etree._Element) -> str:
    """Nome de elemento também é entrada do usuário: só repete o que parece nome do leiaute."""
    nome = etree.QName(no).localname
    return nome if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,40}", nome) else "?"
