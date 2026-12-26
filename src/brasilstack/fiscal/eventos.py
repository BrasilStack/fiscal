"""Validação de eventos (cancelamento e carta de correção) e ligação deles às notas.

Confere só a estrutura e o que o próprio arquivo diz. Não verifica assinatura nem
consulta o órgão autorizador: a falta de evento nos arquivos não prova que a nota vale.
A chave de acesso é usada só em memória, para ligar evento e nota, e nunca sai no resultado.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from lxml import etree

from .extrator import LimitesLote, _listas, conferir_lote
from .leitura import Limites, XmlRecusado, ler
from .validador import NFE, NFSE, Problema, carregar_esquema, listar_problemas, manifesto

VERSAO_CONTRATO = "1.0"
_N = {"n": NFE}
_S = {"s": NFSE}
CANCELAMENTOS = {
    "nfe": {"110111": "cancelamento"},
    "nfse": {
        "101101": "cancelamento",
        "105102": "cancelamento_por_substituicao",
        "105104": "cancelamento_deferido_por_analise_fiscal",
        "305101": "cancelamento_por_oficio",
    },
}
CARTA = {"110110": "carta_correcao"}
_ESQUEMAS_NFE = {"110111": "evento-nfe-cancelamento", "110110": "evento-nfe-carta-correcao"}
_ESQUEMAS_NFSE = {
    "1.00": ("evento-nfse-1.00", "evento-nfse-1.01"),
    "1.01": ("evento-nfse-1.01",),
    "1.02": ("evento-nfse-1.02",),
}
# MOC 7.0, Visão Geral, itens 5.9.4 e 5.14.4. O 136 registra o evento sem achar a nota.
_REGISTRO = {"135": "registrado", "155": "registrado", "136": "registrado_sem_vinculo"}
_CHAVE = {"nfe": re.compile(r"[0-9A-Z]{44}"), "nfse": re.compile(r"[0-9A-Z]{50}")}
_RAIZES_EVENTO = {
    f"{{{NFE}}}procEventoNFe": "nfe", f"{{{NFE}}}evento": "nfe",
    f"{{{NFSE}}}evento": "nfse", f"{{{NFSE}}}pedRegEvento": "nfse",
}
_RAIZES_NOTA = {f"{{{NFE}}}NFe": "nfe", f"{{{NFE}}}nfeProc": "nfe", f"{{{NFSE}}}NFSe": "nfse"}


@dataclass(frozen=True)
class ResultadoEvento:
    """``registro`` repete o que o arquivo informa; não é consulta ao órgão autorizador."""

    situacao: str
    documento: str | None = None
    codigo: str | None = None
    evento: str | None = None
    registro: str | None = None
    esquema: str | None = None
    problemas: tuple[Problema, ...] = ()
    problemas_omitidos: int = 0
    avisos: tuple[str, ...] = ()
    contrato: str = field(default=VERSAO_CONTRATO)

    def como_dict(self) -> dict[str, Any]:
        return _listas(asdict(self))


@dataclass(frozen=True)
class NotaNoLote:
    """``situacao``: ``cancelamento_informado``, ``cancelamento_nao_confirmado``,
    ``sem_cancelamento_nos_arquivos`` ou ``chave_ilegivel``."""

    posicao: int
    sha256: str
    documento: str
    situacao: str
    eventos: tuple[int, ...] = ()
    cartas_correcao: int = 0
    eventos_nao_avaliados: int = 0


@dataclass(frozen=True)
class EventoNoLote:
    posicao: int
    sha256: str
    resultado: ResultadoEvento
    notas: tuple[int, ...] = ()


@dataclass(frozen=True)
class NaoReconhecido:
    posicao: int
    sha256: str
    codigo: str


@dataclass(frozen=True)
class ConferenciaEventos:
    """Todo arquivo aparece em exatamente uma das três listas, pela posição de entrada (a partir de 1)."""

    notas: tuple[NotaNoLote, ...]
    eventos: tuple[EventoNoLote, ...]
    nao_reconhecidos: tuple[NaoReconhecido, ...]
    contrato: str = field(default=VERSAO_CONTRATO)

    def como_dict(self) -> dict[str, Any]:
        return _listas(asdict(self))


@dataclass(frozen=True)
class _Ligacao:
    familia: str
    chave: str
    ambiente: str | None


def validar_evento(conteudo: bytes, limites: Limites = Limites()) -> ResultadoEvento:
    """Valida um evento. Mensagens nunca trazem chave, CPF, CNPJ nem o texto do evento."""
    try:
        raiz = ler(conteudo, limites)
    except XmlRecusado as exc:
        return ResultadoEvento("recusado", problemas=(Problema(exc.codigo, exc.mensagem, linha=exc.linha),))
    if raiz.tag not in _RAIZES_EVENTO:
        return _nao_suportado("DOCUMENTO_NAO_SUPORTADO",
                              "Aceitos: procEventoNFe e evento da NF-e; evento e pedRegEvento da NFS-e.")
    return _analisar(raiz)[0]


def conferir_eventos(
    arquivos: Sequence[bytes], limites_lote: LimitesLote = LimitesLote(), limites: Limites = Limites()
) -> ConferenciaEventos:
    """Liga eventos e notas do mesmo lote pela chave de acesso."""
    conferir_lote(map(len, arquivos), limites_lote)
    notas: list[tuple[int, str, str, _Ligacao | None]] = []
    eventos: list[tuple[int, str, ResultadoEvento, _Ligacao | None]] = []
    outros = []
    for posicao, conteudo in enumerate(arquivos, 1):
        sha256 = hashlib.sha256(conteudo).hexdigest()
        try:
            raiz = ler(conteudo, limites)
        except XmlRecusado as exc:
            outros.append(NaoReconhecido(posicao, sha256, exc.codigo))
            continue
        if raiz.tag in _RAIZES_EVENTO:
            eventos.append((posicao, sha256, *_analisar(raiz)))
        elif raiz.tag in _RAIZES_NOTA:
            notas.append((posicao, sha256, *_ligacao_nota(raiz)))
        else:
            outros.append(NaoReconhecido(posicao, sha256, "DOCUMENTO_NAO_SUPORTADO"))

    por_chave: dict[tuple[str, str], list[tuple[int, ResultadoEvento, str | None]]] = {}
    for posicao, _, resultado, ligacao in eventos:
        if ligacao:
            por_chave.setdefault((ligacao.familia, ligacao.chave), []).append((posicao, resultado, ligacao.ambiente))
    notas_da_chave: dict[tuple[str, str], list[int]] = {}
    saida_notas = []
    for posicao, sha256, documento, ligacao in notas:
        if ligacao is None:
            saida_notas.append(NotaNoLote(posicao, sha256, documento, "chave_ilegivel"))
            continue
        chave = (ligacao.familia, ligacao.chave)
        notas_da_chave.setdefault(chave, []).append(posicao)
        saida_notas.append(_situacao(posicao, sha256, documento, ligacao, por_chave.get(chave, [])))
    saida_eventos = tuple(
        EventoNoLote(p, h, r, tuple(notas_da_chave.get((lig.familia, lig.chave), ())) if lig else ())
        for p, h, r, lig in eventos
    )
    return ConferenciaEventos(tuple(saida_notas), saida_eventos, tuple(outros))


def _situacao(posicao, sha256, documento, nota: _Ligacao, eventos) -> NotaNoLote:
    situacao, cartas, nao_avaliados = "sem_cancelamento_nos_arquivos", 0, 0
    for _, evento, ambiente in eventos:
        confirmado = (evento.situacao == "valido" and evento.registro == "registrado"
                      and ambiente is not None and ambiente == nota.ambiente)
        if evento.situacao == "nao_suportado" and evento.evento in (None, "carta_correcao"):
            nao_avaliados += 1
        elif evento.evento == "carta_correcao":
            cartas += confirmado
        elif evento.situacao == "valido" and evento.registro == "nao_registrado":
            continue  # pedido rejeitado não altera a nota
        elif confirmado:
            situacao = "cancelamento_informado"
        elif situacao != "cancelamento_informado":
            situacao = "cancelamento_nao_confirmado"
    return NotaNoLote(posicao, sha256, documento, situacao, tuple(p for p, _, _ in eventos), cartas, nao_avaliados)


def _analisar(raiz: etree._Element) -> tuple[ResultadoEvento, _Ligacao | None]:
    familia = _RAIZES_EVENTO[raiz.tag]
    return _analisar_nfe(raiz) if familia == "nfe" else _analisar_nfse(raiz)


def _analisar_nfe(raiz):
    completo = raiz.tag.endswith("procEventoNFe")
    prefixo = "n:evento/n:infEvento/" if completo else "n:infEvento/"
    codigo = _codigo(raiz.findtext(prefixo + "n:tpEvento", namespaces=_N))
    ligacao = _ligar("nfe", raiz.findtext(prefixo + "n:chNFe", namespaces=_N),
                     raiz.findtext(prefixo + "n:tpAmb", namespaces=_N))
    documento = _modelo(ligacao)
    nome = (CANCELAMENTOS["nfe"] | CARTA).get(codigo or "")
    if nome is None:
        return _nao_suportado("EVENTO_NAO_SUPORTADO", "Aceitos: cancelamento (110111) e carta de correção (110110).",
                              documento, codigo), ligacao
    if raiz.get("versao") != "1.00":
        return _nao_suportado("VERSAO_NAO_SUPORTADA", "Versão do evento não suportada. Aceita: 1.00.",
                              documento, codigo, nome), ligacao
    registro = "sem_confirmacao"
    incoerente = False
    if completo:
        retorno = raiz.find("n:retEvento/n:infEvento", _N)
        if retorno is not None:
            status = retorno.findtext("n:cStat", namespaces=_N)
            registro = _REGISTRO.get(status, "nao_registrado") if status else "sem_confirmacao"
            for campo in ("chNFe", "tpEvento", "nSeqEvento", "tpAmb"):
                devolvido = retorno.findtext(f"n:{campo}", namespaces=_N)
                if devolvido is None:
                    if registro != "nao_registrado":
                        registro = "sem_confirmacao"
                elif devolvido != raiz.findtext(f"{prefixo}n:{campo}", namespaces=_N):
                    incoerente = True
    info = raiz.find(prefixo.rstrip("/"), _N)
    sequencia = (info.findtext("n:nSeqEvento", namespaces=_N) or "").zfill(2)
    chave = ligacao.chave if ligacao else ""
    incoerente |= info.get("Id") != f"ID{codigo}{chave}{sequencia}"
    return _validar(raiz, (_ESQUEMAS_NFE[codigo],), documento, codigo, nome, registro, incoerente), ligacao


def _analisar_nfse(raiz):
    completo = raiz.tag.endswith("}evento")
    pedido = raiz.find("s:infEvento/s:pedRegEvento/s:infPedReg" if completo else "s:infPedReg", _S)
    codigo = ligacao = None
    if pedido is not None:
        tipos = [m[1] for f in pedido.iterchildren(etree.Element)
                 if (m := re.fullmatch(r"e(\d{6})", etree.QName(f).localname))]
        codigo = tipos[0] if len(tipos) == 1 else None
        ligacao = _ligar("nfse", pedido.findtext("s:chNFSe", namespaces=_S), pedido.findtext("s:tpAmb", namespaces=_S))
    nome = CANCELAMENTOS["nfse"].get(codigo or "")
    if nome is None:
        aceitos = ", ".join(CANCELAMENTOS["nfse"])
        return _nao_suportado("EVENTO_NAO_SUPORTADO", f"Aceitos: cancelamentos ({aceitos}).", "nfse", codigo), ligacao
    esquemas = _ESQUEMAS_NFSE.get(raiz.get("versao") or "")
    if esquemas is None:
        return _nao_suportado("VERSAO_NAO_SUPORTADA",
                              f"Versão do evento não suportada. Aceitas: {', '.join(_ESQUEMAS_NFSE)}.",
                              "nfse", codigo, nome), ligacao
    # O elemento evento só é gerado no registro; pedRegEvento é apenas o pedido.
    registro = "registrado" if completo else "sem_confirmacao"
    esperado = (ligacao.chave if ligacao else "") + codigo
    incoerente = not (pedido.get("Id") or "").startswith("PRE" + esperado)
    if completo:
        incoerente |= not (raiz.find("s:infEvento", _S).get("Id") or "").startswith("EVT" + esperado)
    return _validar(raiz, esquemas, "nfse", codigo, nome, registro, incoerente), ligacao


def _validar(raiz, esquemas, documento, codigo, nome, registro, incoerente) -> ResultadoEvento:
    infos = manifesto()["esquemas"]
    tentativas = []
    for chave_esquema in esquemas:
        esquema, info = carregar_esquema(chave_esquema), infos[chave_esquema]
        erros = [] if esquema.validate(raiz) else list(esquema.error_log)
        tentativas.append((erros, info))
        if not erros:
            break
    erros, info = min(tentativas, key=lambda t: len(t[0]))
    problemas, omitidos = listar_problemas(raiz, erros)
    if not erros and incoerente:
        problemas = (Problema("EVENTO_INCOERENTE",
                              "Identificador, chave, tipo, sequência ou ambiente não combinam dentro do evento."),)
    return ResultadoEvento("invalido" if problemas else "valido", documento, codigo, nome, registro,
                           info["identificacao"], problemas, omitidos, (info["aviso"],))


def _ligacao_nota(raiz) -> tuple[str, _Ligacao | None]:
    if _RAIZES_NOTA[raiz.tag] == "nfse":
        infos = raiz.findall("s:infNFSe", _S)
        ambientes = raiz.findall("s:infNFSe/s:DPS/s:infDPS/s:tpAmb", _S)
        familia, prefixo = "nfse", "NFS"
    else:
        base = "n:NFe/" if raiz.tag.endswith("nfeProc") else ""
        infos = raiz.findall(f"{base}n:infNFe", _N)
        ambientes = raiz.findall(f"{base}n:infNFe/n:ide/n:tpAmb", _N)
        familia, prefixo = "nfe", "NFe"
    identificador = (infos[0].get("Id") or "") if len(infos) == 1 else ""
    chave = identificador[3:] if identificador.startswith(prefixo) else None
    ligacao = _ligar(familia, chave, ambientes[0].text if len(ambientes) == 1 else None)
    return ("nfse" if familia == "nfse" else _modelo(ligacao) or "nfe"), ligacao


def _ligar(familia: str, chave: str | None, ambiente: str | None) -> _Ligacao | None:
    if not chave or not _CHAVE[familia].fullmatch(chave):
        return None
    return _Ligacao(familia, chave, ambiente)


def _modelo(ligacao: _Ligacao | None) -> str | None:
    """Modelo do documento, nas posições 21 e 22 da chave da NF-e."""
    return {"55": "nfe", "65": "nfce"}.get(ligacao.chave[20:22]) if ligacao else None


def _codigo(texto: str | None) -> str | None:
    return texto if texto and re.fullmatch(r"[0-9]{6}", texto) else None


def _nao_suportado(problema, mensagem, documento=None, codigo=None, nome=None) -> ResultadoEvento:
    return ResultadoEvento("nao_suportado", documento, codigo, nome, problemas=(Problema(problema, mensagem),))
