"""Extração dos dados de IBS e CBS informados em NF-e, NFC-e e NFS-e.

Copia o que está escrito no documento, com caminho e linha. Não calcula, não
arredonda, não completa campo ausente e não decide qual município rege o imposto.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from lxml import etree

from .leitura import Limites
from .validador import NFE, NFSE, Problema, Resultado, analisar, nome_seguro

VERSAO_CONTRATO = "1.2"
MAXIMO_ITENS = 990  # maxOccurs de det no leiaute 4.00

_DECIMAL = re.compile(r"[0-9]{1,15}(\.[0-9]{1,10})?")
_CODIGO = re.compile(r"[A-Za-z0-9]{1,20}")
_DATA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(T[0-9]{2}:[0-9]{2}:[0-9]{2}([+-][0-9]{2}:[0-9]{2}|Z))?")
_UNIDADE = re.compile(r"[^\x00-\x1f]{1,20}")


def _d(caminho: str):
    return caminho, _DECIMAL


def _c(caminho: str):
    return caminho, _CODIGO


def _esfera_nfe(nome: str, grupo: str, sufixo: str) -> dict[str, tuple[str, re.Pattern[str]]]:
    base = f"imposto/IBSCBS/gIBSCBS/{grupo}"
    return {
        f"{nome}_aliquota": _d(f"{base}/p{sufixo}"),
        f"{nome}_reducao": _d(f"{base}/gRed/pRedAliq"),
        f"{nome}_aliquota_efetiva": _d(f"{base}/gRed/pAliqEfet"),
        f"{nome}_diferimento_percentual": _d(f"{base}/gDif/pDif"),
        f"{nome}_diferimento_valor": _d(f"{base}/gDif/vDif"),
        f"{nome}_devolucao_valor": _d(f"{base}/gDevTrib/vDevTrib"),
        f"{nome}_valor": _d(f"{base}/v{sufixo}"),
    }


def _esfera_nfse(nome: str, grupo: str, sufixo: str, curto: str, total: str) -> dict[str, tuple[str, re.Pattern[str]]]:
    return {
        f"{nome}_aliquota": _d(f"IBSCBS/valores/{grupo}/p{sufixo}"),
        f"{nome}_reducao": _d(f"IBSCBS/valores/{grupo}/pRedAliq{curto}"),
        f"{nome}_aliquota_efetiva": _d(f"IBSCBS/valores/{grupo}/pAliqEfet{curto}"),
        f"{nome}_diferimento_percentual": _d(f"DPS/infDPS/IBSCBS/valores/trib/gIBSCBS/gDif/pDif{curto}"),
        f"{nome}_diferimento_valor": _d(f"IBSCBS/totCIBS/{total}/vDif{curto}"),
        f"{nome}_valor": _d(f"IBSCBS/totCIBS/{total}/v{sufixo}"),
    }


_TOT = "total/IBSCBSTot"
CAMPOS = {
    "nfe": {
        "documento": {
            "modelo": _c("ide/mod"),
            "serie": _c("ide/serie"),
            "numero": _c("ide/nNF"),
            "data_emissao": ("ide/dhEmi", _DATA),
            "data_saida_entrada": ("ide/dhSaiEnt", _DATA),
            "data_prevista_entrega": ("ide/dPrevEntrega", _DATA),
            "tipo_operacao": _c("ide/tpNF"),
            "ambiente": _c("ide/tpAmb"),
            "finalidade": _c("ide/finNFe"),
            "tipo_debito": _c("ide/tpNFDebito"),
            "tipo_credito": _c("ide/tpNFCredito"),
            "regime_emitente": _c("emit/CRT"),
            "municipio_fato_gerador": _c("ide/cMunFG"),
            "municipio_fato_gerador_ibs": _c("ide/cMunFGIBS"),
            "municipio_emitente": _c("emit/enderEmit/cMun"),
            "uf_emitente": _c("emit/enderEmit/UF"),
            "municipio_destinatario": _c("dest/enderDest/cMun"),
            "uf_destinatario": _c("dest/enderDest/UF"),
            "municipio_entrega": _c("entrega/cMun"),
            "uf_entrega": _c("entrega/UF"),
            "compra_publica_ente": _c("ide/gCompraGov/tpEnteGov"),
            "compra_publica_redutor": _d("ide/gCompraGov/pRedutor"),
            "compra_publica_operacao": _c("ide/gCompraGov/tpOperGov"),
            "total_base": _d(f"{_TOT}/vBCIBSCBS"),
            "total_ibs_uf": _d(f"{_TOT}/gIBS/gIBSUF/vIBSUF"),
            "total_ibs_municipio": _d(f"{_TOT}/gIBS/gIBSMun/vIBSMun"),
            "total_ibs": _d(f"{_TOT}/gIBS/vIBS"),
            "total_cbs": _d(f"{_TOT}/gCBS/vCBS"),
        },
        "item": {
            "numero": _c("@nItem"),
            "ncm": _c("prod/NCM"),
            "cfop": _c("prod/CFOP"),
            "unidade": ("prod/uTrib", _UNIDADE),
            "quantidade": _d("prod/qTrib"),
            "valor_bruto": _d("prod/vProd"),
            "valor_frete": _d("prod/vFrete"),
            "valor_seguro": _d("prod/vSeg"),
            "valor_desconto": _d("prod/vDesc"),
            "valor_outros": _d("prod/vOutro"),
            "compoe_total": _c("prod/indTot"),
            "bem_usado": _c("prod/indBemMovelUsado"),
            # O asterisco vale um nível: o grupo do ICMS, do PIS e da Cofins muda de nome conforme o CST.
            "icms_cst": _c("imposto/ICMS/*/CST"),
            "icms_valor": _d("imposto/ICMS/*/vICMS"),
            "icms_fcp": _d("imposto/ICMS/*/vFCP"),
            "icms_monofasico": _d("imposto/ICMS/*/vICMSMono"),
            "icms_monofasico_retencao": _d("imposto/ICMS/*/vICMSMonoReten"),
            "icms_monofasico_retido": _d("imposto/ICMS/*/vICMSMonoRet"),
            "icms_st": _d("imposto/ICMS/*/vICMSST"),
            "icms_st_fcp": _d("imposto/ICMS/*/vFCPST"),
            "icms_st_retido": _d("imposto/ICMS/*/vICMSSTRet"),
            "icms_efetivo": _d("imposto/ICMS/*/vICMSEfet"),
            "icms_desonerado": _d("imposto/ICMS/*/vICMSDeson"),
            "icms_desonerado_deduz": _c("imposto/ICMS/*/indDeduzDeson"),
            "icms_uf_destino": _d("imposto/ICMSUFDest/vICMSUFDest"),
            "icms_uf_destino_fcp": _d("imposto/ICMSUFDest/vFCPUFDest"),
            "importacao_valor": _d("imposto/II/vII"),
            "issqn_valor": _d("imposto/ISSQN/vISSQN"),
            "pis_valor": _d("imposto/PIS/*/vPIS"),
            "cofins_valor": _d("imposto/COFINS/*/vCOFINS"),
            "cst": _c("imposto/IBSCBS/CST"),
            "classificacao": _c("imposto/IBSCBS/cClassTrib"),
            "base": _d("imposto/IBSCBS/gIBSCBS/vBC"),
            **_esfera_nfe("ibs_uf", "gIBSUF", "IBSUF"),
            **_esfera_nfe("ibs_municipio", "gIBSMun", "IBSMun"),
            "ibs_valor": _d("imposto/IBSCBS/gIBSCBS/vIBS"),
            **_esfera_nfe("cbs", "gCBS", "CBS"),
        },
        "tributos": ("imposto/IBSCBS", "imposto/IS"),
    },
    "nfse": {
        "documento": {
            "serie": _c("DPS/infDPS/serie"),
            "numero": _c("nNFSe"),
            "data_emissao": ("DPS/infDPS/dhEmi", _DATA),
            "competencia": ("DPS/infDPS/dCompet", _DATA),
            "ambiente": _c("DPS/infDPS/tpAmb"),
            "finalidade": _c("DPS/infDPS/IBSCBS/finNFSe"),
            "situacao_simples": _c("DPS/infDPS/prest/regTrib/opSimpNac"),
            "municipio_incidencia_issqn": _c("cLocIncid"),
            "municipio_incidencia_ibs": _c("IBSCBS/cLocalidadeIncid"),
            "municipio_emitente": _c("emit/enderNac/cMun"),
            "uf_emitente": _c("emit/enderNac/UF"),
            "municipio_prestacao": _c("DPS/infDPS/serv/locPrest/cLocPrestacao"),
            "compra_publica_ente": _c("DPS/infDPS/IBSCBS/tpEnteGov"),
            "compra_publica_redutor": _d("IBSCBS/pRedutor"),
        },
        "item": {
            "nbs": _c("DPS/infDPS/serv/cServ/cNBS"),
            "servico_nacional": _c("DPS/infDPS/serv/cServ/cTribNac"),
            "indicador_operacao": _c("DPS/infDPS/IBSCBS/cIndOp"),
            "valor_bruto": _d("DPS/infDPS/valores/vServPrest/vServ"),
            "valor_total": _d("IBSCBS/totCIBS/vTotNF"),
            "valor_desconto": _d("DPS/infDPS/valores/vDescCondIncond/vDescIncond"),
            "issqn_valor": _d("valores/vISSQN"),
            "pis_valor": _d("DPS/infDPS/valores/trib/tribFed/piscofins/vPis"),
            "cofins_valor": _d("DPS/infDPS/valores/trib/tribFed/piscofins/vCofins"),
            "cst": _c("DPS/infDPS/IBSCBS/valores/trib/gIBSCBS/CST"),
            "classificacao": _c("DPS/infDPS/IBSCBS/valores/trib/gIBSCBS/cClassTrib"),
            "base": _d("IBSCBS/valores/vBC"),
            **_esfera_nfse("ibs_uf", "uf", "IBSUF", "UF", "gIBS/gIBSUFTot"),
            **_esfera_nfse("ibs_municipio", "mun", "IBSMun", "Mun", "gIBS/gIBSMunTot"),
            "ibs_valor": _d("IBSCBS/totCIBS/gIBS/vIBSTot"),
            **_esfera_nfse("cbs", "fed", "CBS", "CBS", "gCBS"),
        },
        "tributos": ("IBSCBS/valores", "IBSCBS/totCIBS", "DPS/infDPS/IBSCBS/valores"),
    },
}


@dataclass(frozen=True)
class Informado:
    """Texto exatamente como está no documento."""

    valor: str
    caminho: str
    linha: int | None


@dataclass(frozen=True)
class Ilegivel:
    """Campo presente que não pode ser usado: ``FORMATO_INVALIDO`` ou ``REPETIDO``."""

    motivo: str
    caminho: str
    linha: int | None


@dataclass(frozen=True)
class Trecho:
    caminho: str
    linha: int | None
    campos: dict[str, Informado]
    ausentes: tuple[str, ...]
    ilegiveis: dict[str, Ilegivel]


@dataclass(frozen=True)
class Item(Trecho):
    posicao: int
    #: Grupos de IBS, CBS ou IS com campo que este contrato não extrai.
    nao_mapeados: tuple[str, ...]


@dataclass(frozen=True)
class Extracao:
    sha256: str
    validacao: Resultado
    documento: Trecho | None = None
    itens: tuple[Item, ...] = ()
    problemas: tuple[Problema, ...] = ()
    moeda: str = "BRL"
    contrato: str = field(default=VERSAO_CONTRATO)

    def como_dict(self) -> dict[str, Any]:
        dados = _listas(asdict(self))
        dados["validacao"] = self.validacao.como_dict()
        return dados


@dataclass(frozen=True)
class LimitesLote:
    documentos: int = 1000
    bytes: int = 200 * 1024 * 1024


class LoteRecusado(ValueError):
    """Lote acima dos limites. Nada é processado, para nenhum documento sumir em silêncio."""


def conferir_lote(tamanhos: Iterable[int], limites: LimitesLote = LimitesLote()) -> None:
    tamanhos = list(tamanhos)
    if len(tamanhos) > limites.documentos:
        raise LoteRecusado(f"Lote com mais de {limites.documentos} documentos.")
    if sum(tamanhos) > limites.bytes:
        raise LoteRecusado(f"Lote maior que {limites.bytes} bytes.")


def extrair_lote(documentos: Sequence[bytes], limites: LimitesLote = LimitesLote()) -> list[Extracao]:
    """Um resultado por documento, na mesma ordem; a falha de um não afeta os demais."""
    conferir_lote(map(len, documentos), limites)
    return [extrair(conteudo) for conteudo in documentos]


def extrair(conteudo: bytes, limites: Limites = Limites()) -> Extracao:
    """Extrai os dados informados.

    Documento ``invalido`` também é extraído: o esquema empacotado pode ser mais
    antigo que a nota. Quem consome deve olhar ``validacao.situacao``.
    """
    sha256 = hashlib.sha256(conteudo).hexdigest()
    validacao, raiz = analisar(conteudo, limites)
    if raiz is None:
        return Extracao(sha256, validacao)
    familia = "nfse" if validacao.tipo == "nfse" else "nfe"
    uri = NFSE if familia == "nfse" else NFE
    mapa = CAMPOS[familia]
    prefixo = "/" + etree.QName(raiz).localname
    if prefixo == "/nfeProc":
        raiz = raiz.find(f"{{{uri}}}NFe")
        prefixo += "/NFe"
    grupo = "infNFSe" if familia == "nfse" else "infNFe"
    notas = raiz.findall(f"{{{uri}}}{grupo}")
    if len(notas) != 1:
        return Extracao(sha256, validacao, problemas=(Problema("DOCUMENTO_AMBIGUO", f"Esperado um único {grupo}."),))
    nota, caminho = notas[0], f"{prefixo}/{grupo}"

    if familia == "nfse":
        nos = [(nota, caminho)]
    else:
        dets = nota.findall(f"{{{uri}}}det")
        if len(dets) > MAXIMO_ITENS:
            return Extracao(sha256, validacao,
                            problemas=(Problema("LIMITE_EXCEDIDO", f"Documento com mais de {MAXIMO_ITENS} itens."),))
        nos = [(d, f"{caminho}/det" + (f"[{i}]" if len(dets) > 1 else "")) for i, d in enumerate(dets, 1)]
    itens = []
    for posicao, (no, base) in enumerate(nos, 1):
        lidos, usados = _ler_campos(no, base, mapa["item"], uri)
        itens.append(Item(*lidos, posicao, _nao_mapeados(no, base, mapa["tributos"], usados, uri)))
    documento, _ = _ler_campos(nota, caminho, mapa["documento"], uri)
    problemas = () if itens else (Problema("SEM_ITENS", "Nenhum item encontrado.", caminho),)
    return Extracao(sha256, validacao, Trecho(*documento), tuple(itens), problemas)


def _ler_campos(no, base, mapa, uri):
    campos, ausentes, ilegiveis, usados = {}, [], {}, set()
    for nome, (relativo, formato) in mapa.items():
        caminho = f"{base}/{relativo}"
        if relativo.startswith("@"):
            texto, linha = no.get(relativo[1:]), no.sourceline
            if texto is None:
                ausentes.append(nome)
                continue
        else:
            achados = no.findall("/".join(parte if parte == "*" else f"{{{uri}}}{parte}" for parte in relativo.split("/")))
            if not achados:
                ausentes.append(nome)
                continue
            usados.update(achados)
            if "/*/" in relativo:
                caminho = caminho.replace("*", nome_seguro(achados[0].getparent()))
            linha = achados[0].sourceline
            if len(achados) > 1:
                ilegiveis[nome] = Ilegivel("REPETIDO", caminho, linha)
                continue
            # string() junta o texto em volta de comentários; .text pararia no primeiro.
            texto = achados[0].xpath("string()")
            if len(achados[0].xpath("*")):
                texto = ""
        if formato.fullmatch(texto):
            campos[nome] = Informado(texto, caminho, linha)
        else:
            ilegiveis[nome] = Ilegivel("FORMATO_INVALIDO", caminho, linha)
    return (base, no.sourceline, campos, tuple(ausentes), ilegiveis), usados


def _nao_mapeados(no, base, tributos, usados, uri) -> tuple[str, ...]:
    grupos: dict[str, None] = {}
    for relativo in tributos:
        for grupo in no.findall("/".join(f"{{{uri}}}{parte}" for parte in relativo.split("/"))):
            pilha = [(grupo, f"{base}/{relativo}")]
            while pilha:
                atual, caminho = pilha.pop()
                filhos = list(atual.iterchildren(etree.Element))
                if any(not len(f) and f not in usados for f in filhos):
                    grupos[caminho] = None
                pilha.extend((f, f"{caminho}/{nome_seguro(f)}") for f in filhos if len(f))
    return tuple(sorted(grupos))


def _listas(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {chave: _listas(v) for chave, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_listas(v) for v in valor]
    return valor
