import hashlib
import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import resources
from pathlib import Path

import jsonschema
import pytest

from brasilstack.fiscal import Limites, validar
from brasilstack.fiscal.cli import main
from brasilstack.fiscal.validador import manifesto

FIXTURES = Path(__file__).parent / "fixtures"
PACOTE = resources.files("brasilstack.fiscal")
CONTRATO = json.loads(PACOTE.joinpath("contratos/resultado-validacao.v1.schema.json").read_text("utf-8"))


def ler(nome: str) -> str:
    return (FIXTURES / f"{nome}-ficticia.xml").read_text("utf-8")


def checar(texto, **kwargs):
    resultado = validar(texto if isinstance(texto, bytes) else texto.encode(), **kwargs)
    jsonschema.validate(resultado.como_dict(), CONTRATO)
    return resultado


def codigos(resultado):
    return [p.codigo for p in resultado.problemas]


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def proibido(*_, **__):
        raise AssertionError("tentativa de acesso à rede")

    monkeypatch.setattr(socket.socket, "connect", proibido)


@pytest.mark.parametrize("tipo", ["nfe", "nfce", "nfse"])
def test_documento_ficticio_valido(tipo):
    resultado = checar(ler(tipo))
    assert (resultado.situacao, resultado.tipo) == ("valido", tipo)
    assert resultado.esquema and resultado.avisos


def test_nota_e_testada_no_esquema_novo_e_no_anterior():
    novo = checar(ler("nfe").replace("<vBC>1200.00</vBC>", "<vBC>1200.00</vBC><gRedBC><vRedBCCBS>1.00</vRedBCCBS></gRedBC>"))
    assert (novo.situacao, "010i" in novo.esquema) == ("valido", True)

    # A competência da transferência de crédito só passou a ser exigida no PL 010i.
    inicio, fim = ler("nfe").split("<gIBSCBS>", 1)
    transferencia = "<gTransfCred><vIBS>1.00</vIBS><vCBS>1.00</vCBS></gTransfCred>"
    antigo = checar(inicio + transferencia + fim.split("</gIBSCBS>", 1)[1])
    assert (antigo.situacao, "v1.36" in antigo.esquema) == ("valido", True)


def test_nfe_dentro_de_nfeproc():
    nota = ler("nfe").split("-->\n", 1)[1]
    chave = nota.split('Id="NFe', 1)[1][:44]
    texto = (f'<nfeProc versao="4.00" xmlns="http://www.portalfiscal.inf.br/nfe">{nota}<protNFe versao="4.00"><infProt>'
             f"<tpAmb>2</tpAmb><verAplic>FICTICIO</verAplic><chNFe>{chave}</chNFe>"
             "<dhRecbto>2027-03-10T10:00:00-03:00</dhRecbto><cStat>100</cStat><xMotivo>FICTICIO</xMotivo>"
             "</infProt></protNFe></nfeProc>")
    assert checar(texto).situacao == "valido"


def test_problema_aponta_item_e_nao_revela_valor():
    texto = ler("nfe").replace("<vCBS>49.92</vCBS>", "<vCBS>SEGREDO-123</vCBS>")
    resultado = checar(texto)
    assert resultado.situacao == "invalido"
    assert codigos(resultado) == ["VALOR_INVALIDO"]
    assert resultado.problemas[0].caminho == "/NFe/infNFe/det[2]/imposto/IBSCBS/gIBSCBS/gCBS/vCBS"
    assert resultado.problemas[0].linha
    assert "SEGREDO" not in json.dumps(resultado.como_dict())


def test_elemento_ausente_e_nome_estranho_nao_vazam():
    assert "ESTRUTURA_INVALIDA" in codigos(checar(ler("nfe").replace("<cClassTrib>000001</cClassTrib>", "")))
    longo = "SEGREDO" * 10
    resultado = checar(ler("nfe").replace("<natOp>", f"<{longo}/><natOp>"))
    assert resultado.situacao == "invalido"
    assert "SEGREDO" not in json.dumps(resultado.como_dict())


def test_atributo_obrigatorio_ausente():
    resultado = checar(ler("nfe").replace('<det nItem="1">', "<det>"))
    assert "ATRIBUTO_AUSENTE" in codigos(resultado)


def test_erros_de_tipos_diferentes_aparecem_juntos():
    texto = ler("nfe").replace("<vCBS>49.92</vCBS>", "<vCBS>x</vCBS>").replace('<det nItem="1">', "<det>")
    assert {"VALOR_INVALIDO", "ATRIBUTO_AUSENTE"} <= set(codigos(checar(texto)))


def test_muitos_problemas_sao_limitados_e_contados():
    bloco = ler("nfe").split('<det nItem="2">', 1)[1].split("</det>", 1)[0].replace("49.92", "x")
    extras = "".join(f'<det nItem="{n}">{bloco}</det>' for n in range(3, 200))
    resultado = checar(ler("nfe").replace("<total>", extras + "<total>", 1))
    assert len(resultado.problemas) == 100
    assert resultado.problemas_omitidos > 0


@pytest.mark.parametrize("prologo", [
    '<!DOCTYPE NFe [<!ENTITY x SYSTEM "file:///etc/passwd">]>',
    '<!DOCTYPE NFe SYSTEM "http://127.0.0.1:9/x.dtd">',
    '<!DOCTYPE NFe [<!ENTITY % p SYSTEM "http://127.0.0.1:9/x"> %p;]>',
    '<!DOCTYPE NFe [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;">]>',
    "<!DOCTYPE NFe>",
], ids=["xxe-arquivo", "dtd-externa", "entidade-parametro", "bomba", "doctype-simples"])
def test_doctype_e_entidades_sao_recusados(prologo):
    texto = ler("nfe").replace("<NFe ", prologo + "<NFe ", 1).replace("VENDA FICTICIA", "&x;" if "ENTITY x" in prologo else "V")
    resultado = checar(texto)
    assert resultado.situacao == "recusado"
    assert codigos(resultado) == ["DOCTYPE_PROIBIDO"]


def test_schema_location_do_documento_e_ignorado():
    # O bloqueio de socket do Python não alcança a libxml2; aqui um servidor local acusaria a conexão.
    with socket.create_server(("127.0.0.1", 0)) as servidor:
        servidor.settimeout(0.2)
        url = f"http://127.0.0.1:{servidor.getsockname()[1]}/x.xsd"
        texto = ler("nfe").replace("<NFe ", '<NFe xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
                                   f'xsi:schemaLocation="urn:x {url}" ', 1)
        assert checar(texto).situacao == "valido"
        with pytest.raises(TimeoutError):
            servidor.accept()


@pytest.mark.parametrize("conteudo, codigo", [
    (b"", "XML_MALFORMADO"),
    (b"isto nao e xml", "XML_MALFORMADO"),
    (b"<NFe>", "XML_MALFORMADO"),
    (b"<a>&indefinida;</a>", "XML_MALFORMADO"),
    ("<a>ç</a>".encode("latin-1"), "CODIFICACAO_INVALIDA"),
    ("<a/>".encode("utf-16"), "CODIFICACAO_INVALIDA"),
    ("<a/>".encode("utf-16-le"), "CODIFICACAO_INVALIDA"),
    (b'<?xml version="1.0" encoding="UTF-7"?><a/>', "CODIFICACAO_INVALIDA"),
    (b'<?xml version="1.0" encoding="ISO-8859-1"?><a/>', "CODIFICACAO_INVALIDA"),
])
def test_entrada_ilegivel_e_recusada(conteudo, codigo):
    resultado = checar(conteudo)
    assert resultado.situacao == "recusado" and codigos(resultado) == [codigo]


def test_utf8_com_bom_e_aceito():
    assert checar(b"\xef\xbb\xbf" + ler("nfse").encode()).situacao == "valido"


@pytest.mark.parametrize("texto, limites", [
    ("<a>" + "x" * 100 + "</a>", Limites(bytes=50)),
    ("<a>" * 10 + "</a>" * 10, Limites(profundidade=9)),
    ("<a>" + "<b/>" * 10 + "</a>", Limites(elementos=10)),
])
def test_limites(texto, limites):
    assert codigos(checar(texto, limites=limites)) == ["LIMITE_EXCEDIDO"]


@pytest.mark.parametrize("texto, codigo", [
    ('<procEventoNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.00"/>', "DOCUMENTO_NAO_SUPORTADO"),
    ("<NFe/>", "DOCUMENTO_NAO_SUPORTADO"),
    ('<NFe xmlns="http://www.portalfiscal.inf.br/nfe"/>', "MODELO_NAO_SUPORTADO"),
    (ler("nfe").replace("<mod>55</mod>", "<mod>57</mod>"), "MODELO_NAO_SUPORTADO"),
    (ler("nfe").replace('versao="4.00"', 'versao="5.00"'), "VERSAO_NAO_SUPORTADA"),
    (ler("nfse").replace('<NFSe versao="1.01"', '<NFSe versao="9.99"'), "VERSAO_NAO_SUPORTADA"),
])
def test_documento_fora_do_escopo_nao_e_chamado_de_invalido(texto, codigo):
    resultado = checar(texto)
    assert resultado.situacao == "nao_suportado" and codigos(resultado) == [codigo]


def test_esquemas_conferem_com_o_manifesto():
    raiz = PACOTE.joinpath("esquemas")
    declarados = {c: h for e in manifesto()["esquemas"].values() for c, h in e["arquivos"].items()}
    with resources.as_file(raiz) as pasta:
        presentes = {str(a.relative_to(pasta)): hashlib.sha256(a.read_bytes()).hexdigest() for a in pasta.rglob("*.xsd")}
    assert presentes == declarados


def test_uso_concorrente_nao_mistura_resultados():
    bom, ruim = ler("nfe").encode(), ler("nfe").replace("<vCBS>49.92", "<vCBS>x").encode()
    with ThreadPoolExecutor(8) as grupo:
        situacoes = [r.situacao for r in grupo.map(validar, [bom, ruim] * 40)]
    assert situacoes == ["valido", "invalido"] * 40


def test_nota_no_limite_de_itens_valida_em_tempo_razoavel():
    bloco = ler("nfe").split('<det nItem="2">', 1)[1].split("</det>", 1)[0]
    extras = "".join(f'<det nItem="{n}">{bloco}</det>' for n in range(3, 991))
    inicio = time.perf_counter()
    assert checar(ler("nfe").replace("<total>", extras + "<total>", 1)).situacao == "valido"
    assert time.perf_counter() - inicio < 5


def test_cli(tmp_path, capsys):
    assert main([str(FIXTURES / "nfe-ficticia.xml")]) == 0
    assert json.loads(capsys.readouterr().out)["situacao"] == "valido"
    ruim = tmp_path / "ruim.xml"
    ruim.write_text("<a>")
    assert main([str(ruim), str(FIXTURES / "nfe-ficticia.xml")]) == 1
    assert len(capsys.readouterr().out.splitlines()) == 2
    assert main([str(tmp_path / "nao-existe.xml"), str(ruim)]) == 2
