import json
import re
import socket
import time
from importlib import resources
from pathlib import Path

import jsonschema
import pytest

from brasilstack.fiscal import LimitesLote, LoteRecusado, conferir_eventos, validar, validar_evento
from brasilstack.fiscal.cli import main

FIXTURES = Path(__file__).parent / "fixtures"
CONTRATOS = resources.files("brasilstack.fiscal").joinpath("contratos")
EVENTO = json.loads(CONTRATOS.joinpath("resultado-evento.v1.schema.json").read_text("utf-8"))
LOTE = json.loads(CONTRATOS.joinpath("conferencia-eventos.v1.schema.json").read_text("utf-8"))


def ler(nome):
    return (FIXTURES / f"{nome}.xml").read_text("utf-8")


NFE, NFSE = ler("nfe-ficticia"), ler("nfse-ficticia")
CANC, CARTA, CANC_NFSE = ler("nfe-cancelamento-ficticio"), ler("nfe-carta-correcao-ficticia"), ler("nfse-cancelamento-ficticio")
CHAVE = "43270300000000000000550010000000011000000010"
CHAVE_NFSE = "43149022200000000000000000000000000127030000000010"


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def proibido(*_, **__):
        raise AssertionError("tentativa de acesso à rede")

    monkeypatch.setattr(socket.socket, "connect", proibido)


def checar(texto):
    resultado = validar_evento(texto if isinstance(texto, bytes) else texto.encode())
    jsonschema.validate(resultado.como_dict(), EVENTO)
    return resultado


def lote(*textos):
    resultado = conferir_eventos([t.encode() for t in textos])
    jsonschema.validate(resultado.como_dict(), LOTE)
    posicoes = [x.posicao for x in (*resultado.notas, *resultado.eventos, *resultado.nao_reconhecidos)]
    assert sorted(posicoes) == list(range(1, len(textos) + 1))
    return resultado


def situacao(*textos):
    return lote(*textos).notas[0].situacao


def trocar(texto, antes, depois):
    assert antes in texto
    return texto.replace(antes, depois)


def nfse(codigo, corpo, versao="1.01"):
    texto = re.sub(r"<e101101>.*?</e101101>", f"<e{codigo}>{corpo}</e{codigo}>", CANC_NFSE)
    texto = texto.replace(CHAVE_NFSE + "101101", CHAVE_NFSE + codigo)
    return texto.replace('versao="1.01"', f'versao="{versao}"')


@pytest.mark.parametrize("texto, documento, evento", [
    (CANC, "nfe", "cancelamento"), (CARTA, "nfe", "carta_correcao"), (CANC_NFSE, "nfse", "cancelamento"),
])
def test_evento_ficticio_valido(texto, documento, evento):
    r = checar(texto)
    assert (r.situacao, r.documento, r.evento, r.registro) == ("valido", documento, evento, "registrado")


SUBST = "<cMotivo>01</cMotivo><chSubstituta>" + "1" * 50 + "</chSubstituta>"


@pytest.mark.parametrize("texto, evento", [
    (nfse("101101", "<xDesc>Cancelamento de NFS-e</xDesc><cMotivo>1</cMotivo><xMotivo>TESTE FICTICIO DE EVENTO</xMotivo>", "1.00"),
     "cancelamento"),
    (nfse("101101", "<xDesc>Cancelamento de NFS-e</xDesc><cMotivo>1</cMotivo><xMotivo>TESTE FICTICIO DE EVENTO</xMotivo>", "1.02"),
     "cancelamento"),
    (nfse("105102", "<xDesc>Cancelamento de NFS-e por Substituição</xDesc>" + SUBST), "cancelamento_por_substituicao"),
    (nfse("105102", "<xDesc>Cancelamento de NFS-e por Substituicao</xDesc>" + SUBST, "1.00"), "cancelamento_por_substituicao"),
    (nfse("105104", "<xDesc>Cancelamento de NFS-e Deferido por Análise Fiscal</xDesc><CPFAgTrib>00000000000</CPFAgTrib>"
                    "<cMotivo>1</cMotivo><xMotivo>TESTE FICTICIO DE EVENTO</xMotivo>"),
     "cancelamento_deferido_por_analise_fiscal"),
    (nfse("305101", "<xDesc>Cancelamento de NFS-e por Ofício</xDesc><CPFAgTrib>00000000000</CPFAgTrib>"
                    "<nProcAdm>1</nProcAdm><xProcAdm>TESTE FICTICIO DE EVENTO</xProcAdm>"), "cancelamento_por_oficio"),
])
def test_cancelamentos_da_nfse(texto, evento):
    r = checar(texto)
    assert (r.situacao, r.evento, r.problemas) == ("valido", evento, ())
    assert situacao(NFSE, texto) == "cancelamento_informado"


def test_cancelamento_e_ligado_so_a_propria_nota():
    outra = NFE.replace(CHAVE, CHAVE[:-1] + "9")
    r = lote(CANC, outra, NFE, CARTA, NFSE)
    assert [(n.posicao, n.situacao, n.eventos, n.cartas_correcao) for n in r.notas] == [
        (2, "sem_cancelamento_nos_arquivos", (), 0),
        (3, "cancelamento_informado", (1, 4), 1),
        (5, "sem_cancelamento_nos_arquivos", (), 0),
    ]
    assert [e.notas for e in r.eventos] == [(3,), (3,)]


def test_mesma_nota_repetida_recebe_o_evento_nas_duas():
    r = lote(NFE, NFE, CANC)
    assert [n.situacao for n in r.notas] == ["cancelamento_informado"] * 2 and r.eventos[0].notas == (1, 2)


def test_nota_invalida_no_esquema_tambem_e_ligada():
    assert situacao(trocar(NFE, "<vCBS>49.92", "<vCBS>x"), CANC) == "cancelamento_informado"


@pytest.mark.parametrize("status, registro, esperado", [
    ("135", "registrado", "cancelamento_informado"),
    ("155", "registrado", "cancelamento_informado"),
    ("136", "registrado_sem_vinculo", "cancelamento_nao_confirmado"),
    ("501", "nao_registrado", "sem_cancelamento_nos_arquivos"),
])
def test_retorno_da_sefaz_define_o_registro(status, registro, esperado):
    texto = trocar(CANC, "<cStat>135", f"<cStat>{status}")
    assert checar(texto).registro == registro
    assert situacao(NFE, texto) == esperado


def test_pedido_sem_retorno_nao_confirma():
    evento = re.search(r"<evento .*</evento>", CANC, re.S)[0].replace("<evento ", '<evento xmlns="http://www.portalfiscal.inf.br/nfe" ')
    pedido = re.search(r"<pedRegEvento .*</pedRegEvento>", CANC_NFSE, re.S)[0].replace(
        "<pedRegEvento ", '<pedRegEvento xmlns="http://www.sped.fazenda.gov.br/nfse" ')
    for nota, texto in ((NFE, evento), (NFSE, pedido)):
        r = checar(texto)
        assert (r.situacao, r.registro) == ("valido", "sem_confirmacao")
        assert situacao(nota, texto) == "cancelamento_nao_confirmado"


@pytest.mark.parametrize("antes, depois", [
    ("<cStat>135</cStat>", ""),
    ("<xJust>CANCELAMENTO FICTICIO PARA TESTE</xJust>", ""),
])
def test_evento_com_estrutura_invalida_nao_confirma(antes, depois):
    texto = trocar(CANC, antes, depois)
    assert checar(texto).situacao == "invalido"
    assert situacao(NFE, texto) == "cancelamento_nao_confirmado"


def test_rejeicao_em_evento_invalido_nao_descarta_o_cancelamento():
    texto = trocar(trocar(CANC, "<cStat>135", "<cStat>501"), "<cOrgao>43</cOrgao><tpAmb>", "<tpAmb>")
    assert situacao(NFE, texto) == "cancelamento_nao_confirmado"


@pytest.mark.parametrize("antes, depois", [
    ("<nSeqEvento>1</nSeqEvento>\n      <dhReg", "<nSeqEvento>2</nSeqEvento>\n      <dhReg"),
    ("<tpEvento>110111</tpEvento><xEvento>", "<tpEvento>110110</tpEvento><xEvento>"),
    (f"</xMotivo>\n      <chNFe>{CHAVE}", f"</xMotivo>\n      <chNFe>{CHAVE[:-1]}9"),
    ("<tpAmb>2</tpAmb><verAplic>", "<tpAmb>1</tpAmb><verAplic>"),
    (f'<infEvento Id="ID110111{CHAVE}01"', f'<infEvento Id="ID110111{CHAVE[:-1]}901"'),
])
def test_partes_que_nao_combinam(antes, depois):
    texto = trocar(CANC, antes, depois)
    assert [p.codigo for p in checar(texto).problemas] == ["EVENTO_INCOERENTE"]
    assert situacao(NFE, texto) == "cancelamento_nao_confirmado"


def test_nfse_com_chave_diferente_do_identificador():
    texto = trocar(CANC_NFSE, f"<chNFSe>{CHAVE_NFSE}", f"<chNFSe>{CHAVE_NFSE[:-1]}9")
    assert [p.codigo for p in checar(texto).problemas] == ["EVENTO_INCOERENTE"]


def test_retorno_sem_chave_nao_confirma():
    texto = trocar(CANC, f"</xMotivo>\n      <chNFe>{CHAVE}</chNFe>", "</xMotivo>")
    assert checar(texto).registro == "sem_confirmacao"
    assert situacao(NFE, texto) == "cancelamento_nao_confirmado"


def test_evento_de_homologacao_nao_cancela_nota_de_producao():
    producao = trocar(NFE, "<tpAmb>2</tpAmb>", "<tpAmb>1</tpAmb>")
    assert situacao(producao, CANC) == "cancelamento_nao_confirmado"


def test_cancelamento_confirmado_prevalece_em_qualquer_ordem():
    sem = trocar(CANC, "<cStat>135", "<cStat>136")
    assert situacao(NFE, sem, CANC) == situacao(NFE, CANC, sem) == "cancelamento_informado"


@pytest.mark.parametrize("nota, texto, codigo", [
    (NFE, CANC.replace("110111", "110112"), "110112"),
    (NFE, CANC.replace("110111", "210200"), "210200"),
    (NFSE, nfse("101103", "<xDesc>x</xDesc>"), "101103"),
    (NFSE, nfse("105105", "<xDesc>x</xDesc>"), "105105"),
    (NFSE, nfse("305102", "<xDesc>x</xDesc>"), "305102"),
])
def test_evento_nao_suportado_e_contado_e_nao_e_invalido(nota, texto, codigo):
    r = checar(texto)
    assert (r.situacao, r.codigo, r.evento) == ("nao_suportado", codigo, None)
    n = lote(nota, texto).notas[0]
    assert (n.situacao, n.eventos_nao_avaliados, n.eventos) == ("sem_cancelamento_nos_arquivos", 1, (2,))


def test_versao_nao_suportada():
    assert checar(CANC.replace('<procEventoNFe versao="1.00"', '<procEventoNFe versao="9.00"')).situacao == "nao_suportado"
    assert checar(CANC_NFSE.replace('versao="1.01"', 'versao="9.99"')).situacao == "nao_suportado"
    assert situacao(NFSE, CANC_NFSE.replace('versao="1.01"', 'versao="9.99"')) == "cancelamento_nao_confirmado"


@pytest.mark.parametrize("texto", [NFE, "<a/>", '<evento xmlns="urn:x"/>'])
def test_o_que_nao_e_evento(texto):
    assert checar(texto).situacao == "nao_suportado"


@pytest.mark.parametrize("texto", [
    '<evento xmlns="http://www.portalfiscal.inf.br/nfe"/>', '<procEventoNFe xmlns="http://www.portalfiscal.inf.br/nfe"/>',
    '<evento xmlns="http://www.sped.fazenda.gov.br/nfse"/>', '<pedRegEvento xmlns="http://www.sped.fazenda.gov.br/nfse"/>',
])
def test_evento_vazio_nao_quebra(texto):
    assert checar(texto).situacao == "nao_suportado"
    assert lote(texto).eventos[0].notas == ()


def test_entrada_hostil():
    bomba = '<!DOCTYPE a [<!ENTITY x "y">]>' + CANC.split("?>", 1)[1]
    assert checar(bomba).situacao == "recusado"
    r = lote(bomba, "<a", "<a/>", NFE.replace(f'Id="NFe{CHAVE}"', 'Id="x"'))
    assert [n.codigo for n in r.nao_reconhecidos] == ["DOCTYPE_PROIBIDO", "XML_MALFORMADO", "DOCUMENTO_NAO_SUPORTADO"]
    assert r.notas[0].situacao == "chave_ilegivel"
    with pytest.raises(LoteRecusado):
        conferir_eventos([b"<a/>"] * 3, LimitesLote(documentos=2))


def test_saida_nao_traz_chave_documento_nem_texto_do_evento():
    ruim = trocar(CANC, "<xJust>", "<SEGREDO123>x</SEGREDO123><xJust>")
    saida = json.dumps(lote(NFE, NFSE, CANC, CARTA, CANC_NFSE, ruim).como_dict(), ensure_ascii=False)
    for proibido in (CHAVE, CHAVE_NFSE, "00000000000000", "FICTICI", "000000000000001"):
        assert proibido not in saida
    assert CHAVE not in repr(conferir_eventos([NFE.encode(), CANC.encode()]))


def test_nota_continua_fora_do_validador_de_eventos_e_vice_versa():
    assert validar(CANC.encode()).situacao == "nao_suportado"


def test_chave_alfanumerica_da_nfse_1_02():
    chave = CHAVE_NFSE[:9] + "ABCDEFGHIJKL" + CHAVE_NFSE[21:]
    evento = CANC_NFSE.replace(CHAVE_NFSE, chave).replace('versao="1.01"', 'versao="1.02"')
    assert checar(evento).situacao == "valido"
    assert situacao(NFSE.replace(CHAVE_NFSE, chave), evento) == "cancelamento_informado"


def test_lote_grande_em_tempo_razoavel():
    textos = []
    for i in range(500):
        chave = CHAVE[:-6] + f"{i:06d}"
        textos += [NFE.replace(CHAVE, chave), CANC.replace(CHAVE, chave)]
    inicio = time.perf_counter()
    r = lote(*textos)
    assert {n.situacao for n in r.notas} == {"cancelamento_informado"}
    assert time.perf_counter() - inicio < 20


def test_cli(tmp_path, capsys):
    arquivos = [str(FIXTURES / f) for f in ("nfe-ficticia.xml", "nfe-cancelamento-ficticio.xml")]
    assert main(["--eventos", *arquivos]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert saida["arquivos"] == arquivos and saida["notas"][0]["situacao"] == "cancelamento_informado"
    (tmp_path / "x.xml").write_text("<a/>")
    assert main(["--eventos", arquivos[0], str(tmp_path / "x.xml")]) == 1
    assert main(["--eventos", str(tmp_path / "nao-existe.xml"), arquivos[0]]) == 2
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["arquivos"] == [arquivos[0]]
