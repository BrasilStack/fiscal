import json
import time
from importlib import resources
from pathlib import Path

import jsonschema
import pytest
from lxml import etree
from referencing import Registry, Resource

from brasilstack.fiscal import LimitesLote, LoteRecusado, extrair, extrair_lote
from brasilstack.fiscal.cli import main
from brasilstack.fiscal.extrator import CAMPOS

FIXTURES = Path(__file__).parent / "fixtures"
PACOTE = resources.files("brasilstack.fiscal")
CONTRATOS = [json.loads(PACOTE.joinpath(f"contratos/{n}.v1.schema.json").read_text("utf-8"))
             for n in ("documento-extraido", "resultado-validacao")]
VALIDADOR = jsonschema.Draft202012Validator(
    CONTRATOS[0], registry=Registry().with_resources((c["$id"], Resource.from_contents(c)) for c in CONTRATOS))


def ler(nome: str) -> str:
    return (FIXTURES / f"{nome}-ficticia.xml").read_text("utf-8")


def checar(texto):
    extracao = extrair(texto if isinstance(texto, bytes) else texto.encode())
    VALIDADOR.validate(json.loads(json.dumps(extracao.como_dict())))
    familia = "nfse" if extracao.validacao.tipo == "nfse" else "nfe"
    for trecho, chave in [(extracao.documento, "documento"), *((i, "item") for i in extracao.itens)]:
        if trecho is not None:
            # Todo campo esperado aparece uma única vez em alguma das três listas.
            vistos = [*trecho.campos, *trecho.ausentes, *trecho.ilegiveis]
            assert sorted(vistos) == sorted(CAMPOS[familia][chave])
    return extracao


def valores(trecho):
    return {nome: c.valor for nome, c in trecho.campos.items()}


def test_nfe_extrai_itens_com_valor_literal():
    e = checar(ler("nfe"))
    assert (e.validacao.situacao, len(e.itens)) == ("valido", 2)
    assert valores(e.itens[1]) == {
        "numero": "2", "ncm": "94036000", "cfop": "5102", "unidade": "UN", "quantidade": "1.0000",
        "valor_bruto": "1200.00", "compoe_total": "1", "icms_cst": "41", "cst": "200", "classificacao": "200028", "base": "1200.00",
        "ibs_uf_aliquota": "0.0500", "ibs_uf_reducao": "60.0000", "ibs_uf_aliquota_efetiva": "0.0200", "ibs_uf_valor": "0.24",
        "ibs_municipio_aliquota": "0.0500", "ibs_municipio_reducao": "60.0000",
        "ibs_municipio_aliquota_efetiva": "0.0200", "ibs_municipio_valor": "0.24", "ibs_valor": "0.48",
        "cbs_aliquota": "10.4000", "cbs_reducao": "60.0000", "cbs_aliquota_efetiva": "4.1600", "cbs_valor": "49.92",
    }
    assert {"cbs_reducao", "cbs_aliquota_efetiva"} <= set(e.itens[0].ausentes)
    assert valores(e.documento)["data_emissao"] == "2027-03-10T10:00:00-03:00"
    assert "total_cbs" in e.documento.ausentes
    assert not e.itens[0].nao_mapeados


def test_datas_do_fornecimento():
    ausentes = {"data_saida_entrada", "data_prevista_entrega"}
    assert ausentes <= set(checar(ler("nfe")).documento.ausentes)
    e = checar(ler("nfe").replace("<tpNF>1</tpNF>", "<dhSaiEnt>2027-03-11T08:00:00-03:00</dhSaiEnt>"
                                  "<dPrevEntrega>2027-03-12</dPrevEntrega><tpNF>1</tpNF>"))
    assert e.validacao.situacao == "valido"
    lidos = valores(e.documento)
    assert (lidos["data_saida_entrada"], lidos["data_prevista_entrega"], lidos["tipo_operacao"]) == (
        "2027-03-11T08:00:00-03:00", "2027-03-12", "1")


def test_componentes_da_base():
    icms = ("<ICMS00><orig>0</orig><CST>00</CST><modBC>3</modBC><vBC>1000.00</vBC><pICMS>17.00</pICMS><vICMS>170.00</vICMS>"
            "<pFCP>2.00</pFCP><vFCP>20.00</vFCP></ICMS00>")
    e = checar(ler("nfe").replace("<ICMS40><orig>0</orig><CST>41</CST></ICMS40>", icms, 1))
    assert e.validacao.situacao == "valido"
    lidos = valores(e.itens[0])
    assert (lidos["icms_cst"], lidos["icms_valor"], lidos["icms_fcp"]) == ("00", "170.00", "20.00")
    assert e.itens[0].campos["icms_valor"].caminho == "/NFe/infNFe/det[1]/imposto/ICMS/ICMS00/vICMS"
    assert "icms_valor" in e.itens[1].ausentes


def test_nfse_usa_os_mesmos_nomes():
    e = checar(ler("nfse"))
    lidos = valores(e.itens[0])
    esperado = {"cst": "200", "classificacao": "200028", "base": "1200.00", "cbs_aliquota": "10.40", "cbs_reducao": "60.00",
                "cbs_aliquota_efetiva": "4.16", "cbs_valor": "49.92", "ibs_uf_valor": "0.24", "ibs_valor": "0.48",
                "nbs": "122011200"}
    assert {k: lidos[k] for k in esperado} == esperado
    assert valores(e.documento)["municipio_incidencia_ibs"] == "4314902"
    assert not e.itens[0].nao_mapeados


@pytest.mark.parametrize("nome", ["nfe", "nfce", "nfse"])
def test_caminho_e_linha_levam_ao_valor(nome):
    texto = ler(nome)
    raiz = etree.fromstring(texto.encode())
    ns = {"n": etree.QName(raiz).namespace}
    e = checar(texto)
    for trecho in (e.documento, *e.itens):
        for campo in trecho.campos.values():
            xpath = "/".join(p if not p or p[0] == "@" else f"n:{p}" for p in campo.caminho.split("/"))
            achado, = raiz.getroottree().xpath(xpath, namespaces=ns)
            no = achado.getparent() if isinstance(achado, str) else achado
            assert (achado if isinstance(achado, str) else achado.text) == campo.valor
            assert no.sourceline == campo.linha


@pytest.mark.parametrize("pasta, tipo, originais", [
    ("nfe-010i", "TNFe", ("leiauteNFe_v4.00.xsd", "DFeTiposBasicos_v1.00.xsd", "tiposBasico_v4.00.xsd")),
    ("nfe", "TNFe", ("leiauteNFe_v4.00.xsd", "DFeTiposBasicos_v1.00.xsd", "tiposBasico_v4.00.xsd")),
    ("nfse", "TCNFSe", ("tiposComplexos_v1.01.xsd",)),
])
def test_todo_caminho_mapeado_existe_no_esquema_oficial(pasta, tipo, originais):
    familia = pasta.split("-")[0]
    xs = "{http://www.w3.org/2001/XMLSchema}"
    tipos = {}
    for nome in originais:
        raiz = etree.fromstring(PACOTE.joinpath(f"esquemas/{pasta}/originais/{nome}").read_bytes())
        tipos.update({t.get("name"): t for t in raiz.findall(f"{xs}complexType")})

    def filhos(no):
        """Elementos diretos do tipo, sem entrar nos elementos filhos."""
        achados, pilha = {}, list(no)
        while pilha:
            atual = pilha.pop()
            if atual.tag == f"{xs}element":
                achados[atual.get("name")] = atual
            elif atual.tag == f"{xs}attribute":
                achados["@" + atual.get("name")] = atual
            elif isinstance(atual.tag, str):
                pilha.extend(atual)
        return achados

    def descer(no, partes):
        for n, parte in enumerate(partes):
            if parte == "*":
                declarado = tipos.get(no.get("type"), no)
                return any(descer(filho, partes[n + 1:]) for filho in filhos(declarado).values())
            declarado = tipos.get(no.get("type"), no) if no.tag == f"{xs}element" else no
            no = filhos(declarado).get(parte)
            if no is None:
                return False
        return True

    base = ["infNFSe"] if familia == "nfse" else ["infNFe"]
    item = base if familia == "nfse" else [*base, "det"]
    assert not descer(tipos[tipo], [*base, "inexistente"])
    faltam = [c for c, _ in CAMPOS[familia]["documento"].values() if not descer(tipos[tipo], [*base, *c.split("/")])]
    faltam += [c for c, _ in CAMPOS[familia]["item"].values() if not descer(tipos[tipo], [*item, *c.split("/")])]
    faltam += [c for c in CAMPOS[familia]["tributos"] if not descer(tipos[tipo], [*item, *c.split("/")])]
    assert faltam == []


def test_grupo_ausente_e_reportado_e_nao_presumido():
    texto = ler("nfe")
    inicio, fim = texto.index("<IBSCBS>"), texto.index("</IBSCBS>") + len("</IBSCBS>")
    e = checar(texto[:inicio] + texto[fim:])
    assert {"cst", "base", "cbs_valor", "ibs_valor"} <= set(e.itens[0].ausentes)
    assert "cbs_valor" in e.itens[1].campos


def test_zero_informado_nao_e_ausente():
    e = checar(ler("nfe").replace("<vCBS>49.92</vCBS>", "<vCBS>0.00</vCBS>"))
    assert valores(e.itens[1])["cbs_valor"] == "0.00"


@pytest.mark.parametrize("ruim", ["SEGREDO", "1e3", "-1.00", "1,00", "", " 49.92", "NaN", "٤٩", "<x>49.92</x>"])
def test_valor_fora_do_formato_e_ilegivel(ruim):
    e = checar(ler("nfe").replace("<vCBS>49.92</vCBS>", f"<vCBS>{ruim}</vCBS>"))
    assert e.validacao.situacao == "invalido"
    assert e.itens[1].ilegiveis["cbs_valor"].motivo == "FORMATO_INVALIDO"
    assert "SEGREDO" not in json.dumps(e.como_dict())


def test_campo_repetido_nao_escolhe_um_dos_valores():
    e = checar(ler("nfe").replace("<vCBS>49.92</vCBS>", "<vCBS>49.92</vCBS><vCBS>1.00</vCBS>"))
    assert e.itens[1].ilegiveis["cbs_valor"].motivo == "REPETIDO"


@pytest.mark.parametrize("escrita", ["49<!-- x -->.92", "49<?x y?>.92", "<![CDATA[49.92]]>", "&#52;9.92"])
def test_valor_partido_e_lido_inteiro(escrita):
    e = checar(ler("nfe").replace("<vCBS>49.92</vCBS>", f"<vCBS>{escrita}</vCBS>"))
    assert e.validacao.situacao == "valido"
    assert valores(e.itens[1])["cbs_valor"] == "49.92"


def test_grupo_fora_do_contrato_e_avisado():
    mono = "<gIBSCBSMono><vTotIBSMonoItem>1.00</vTotIBSMonoItem><vTotCBSMonoItem>2.00</vTotCBSMonoItem></gIBSCBSMono>"
    texto = ler("nfe")
    inicio, fim = texto.index("<gIBSCBS>"), texto.index("</gIBSCBS>") + len("</gIBSCBS>")
    e = checar(texto[:inicio] + mono + texto[fim:])
    assert e.validacao.situacao == "valido"
    assert e.itens[0].nao_mapeados == ("/NFe/infNFe/det[1]/imposto/IBSCBS/gIBSCBSMono",)
    assert "base" in e.itens[0].ausentes


def test_diferimento_e_devolucao():
    grupos = "<gDif><pDif>10.0000</pDif><vDif>5.00</vDif></gDif><gDevTrib><vDevTrib>1.00</vDevTrib></gDevTrib>"
    e = checar(ler("nfe").replace("<pCBS>10.4000</pCBS>", "<pCBS>10.4000</pCBS>" + grupos))
    assert e.validacao.situacao == "valido"
    lidos = valores(e.itens[0])
    assert (lidos["cbs_diferimento_percentual"], lidos["cbs_diferimento_valor"], lidos["cbs_devolucao_valor"]) == ("10.0000", "5.00", "1.00")


def test_documento_com_campo_novo_ainda_e_extraido():
    e = checar(ler("nfe").replace("<vCBS>49.92</vCBS>", "<vCBS>49.92</vCBS><campoNovo>1</campoNovo>"))
    assert e.validacao.situacao == "invalido"
    assert valores(e.itens[1])["cbs_valor"] == "49.92"
    assert e.itens[1].nao_mapeados == ("/NFe/infNFe/det[2]/imposto/IBSCBS/gIBSCBS/gCBS",)


def test_nao_expoe_identificacao_das_partes():
    texto = ler("nfe").replace("00000000000000</CNPJ>", "11111111111111</CNPJ>")
    saida = json.dumps(checar(texto).como_dict(), ensure_ascii=False)
    assert not any(t in saida for t in ("11111111111111", "FICTICIO", "RUA", "43270300000000000000"))


@pytest.mark.parametrize("texto", ["<a>", "<a/>", '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'])
def test_sem_documento_reconhecido_nao_ha_extracao(texto):
    e = checar(texto)
    assert e.documento is None and e.itens == () and e.validacao.problemas


def test_nota_ambigua_sem_itens_e_acima_do_limite():
    texto = ler("nfe")
    duplicada = texto.replace("</infNFe>", '</infNFe><infNFe versao="4.00"/>')
    assert [p.codigo for p in checar(duplicada).problemas] == ["DOCUMENTO_AMBIGUO"]
    sem = texto[:texto.index("<det ")] + texto[texto.rindex("</det>") + 6:]
    assert [p.codigo for p in checar(sem).problemas] == ["SEM_ITENS"]
    muitos = texto.replace("<total>", "<det/>" * 990 + "<total>", 1)
    assert [p.codigo for p in checar(muitos).problemas] == ["LIMITE_EXCEDIDO"]


def test_nota_com_990_itens_em_tempo_razoavel():
    bloco = ler("nfe").split('<det nItem="2">', 1)[1].split("</det>", 1)[0]
    extras = "".join(f'<det nItem="{n}">{bloco}</det>' for n in range(3, 991))
    inicio = time.perf_counter()
    e = extrair(ler("nfe").replace("<total>", extras + "<total>", 1).encode())
    assert time.perf_counter() - inicio < 5
    assert [i.campos["numero"].valor for i in e.itens] == [str(n) for n in range(1, 991)]


def test_lote_mantem_ordem_e_isola_falhas():
    e = extrair_lote([ler("nfe").encode(), b"<a>", ler("nfse").encode()])
    assert [x.validacao.situacao for x in e] == ["valido", "recusado", "valido"]
    assert len({x.sha256 for x in e}) == 3


def test_lote_acima_do_limite_e_recusado_inteiro():
    with pytest.raises(LoteRecusado):
        extrair_lote([b"<a/>"] * 3, LimitesLote(documentos=2))
    with pytest.raises(LoteRecusado):
        extrair_lote([b"<a/>"] * 3, LimitesLote(bytes=11))


def test_cli_extrair(capsys):
    nota = str(FIXTURES / "nfe-ficticia.xml")
    assert main(["--extrair", nota]) == 0
    assert json.loads(capsys.readouterr().out)["itens"][0]["campos"]["cbs_valor"]["valor"] == "104.00"
    assert main([nota] * 1001) == 2
