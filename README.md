<!-- brasilstack-brand:start -->
<p align="center">
  <img src="assets/branding/header.svg" alt="Fiscal | BrasilStack" width="100%">
</p>
<p align="center">
  <img src="assets/branding/badge-projeto.svg" alt="Projeto: BrasilStack">
  <img src="assets/branding/badge-idioma.svg" alt="Idioma: PT-BR">
  <img src="assets/branding/badge-area.svg" alt="Domínio: Fiscal e tributário">
  <img src="assets/branding/badge-tipo.svg" alt="Tipo: Produto">
  <img src="assets/branding/badge-open-source.svg" alt="Open source: Apache-2.0">
</p>
<!-- brasilstack-brand:end -->

# fiscal

Validação local da estrutura de NF-e, NFC-e e NFS-e nacional contra os esquemas oficiais e extração dos dados de
IBS e CBS informados, sem acesso à rede.

**Experimental.** Confere só a estrutura do XML. Não verifica assinatura, autorização, regras de negócio da
SEFAZ nem o cálculo dos tributos, não transmite documentos e não atesta conformidade.

## Uso

```bash
pip install .
brasilstack-fiscal nota.xml
```

```python
from brasilstack.fiscal import validar

resultado = validar(open("nota.xml", "rb").read())
resultado.situacao  # valido, invalido, recusado ou nao_suportado
for problema in resultado.problemas:
    print(problema.codigo, problema.caminho, problema.linha)
```

| Situação | Significado |
|---|---|
| `valido` | A estrutura segue o esquema indicado em `esquema` |
| `invalido` | A estrutura diverge do esquema; veja `problemas` |
| `recusado` | XML malformado, fora de UTF-8, com DOCTYPE ou acima dos limites |
| `nao_suportado` | Outro documento, modelo ou versão. Para eventos, use `--eventos` |

Um erro de estrutura pode interromper a checagem dos elementos seguintes: corrija e valide de novo.

As mensagens trazem código, caminho e linha, mas **não repetem valores do documento**. O contrato está em
`src/brasilstack/fiscal/contratos/resultado-validacao.v1.schema.json`.

## Extração de IBS e CBS

```bash
brasilstack-fiscal --extrair nota.xml
```

```python
from brasilstack.fiscal import extrair

nota = extrair(open("nota.xml", "rb").read())
for item in nota.itens:
    cbs = item.campos.get("cbs_valor")   # valor, caminho e linha; None se não foi informado
    print(item.posicao, cbs and cbs.valor, item.ausentes)
```

Copia o que a nota informa, com os mesmos nomes para NF-e, NFC-e e NFS-e. **Não calcula, não arredonda e não
completa nada.** Cada campo esperado aparece em um só lugar:

| Lista | Significado |
|---|---|
| `campos` | Texto literal da nota, com caminho e linha |
| `ausentes` | Não informado; não significa zero nem erro, pois há campos opcionais |
| `ilegiveis` | Presente, mas com formato inválido ou repetido |

- `nao_mapeados` lista grupos de IBS, CBS ou Imposto Seletivo com dados que a extração não cobre, como o monofásico. Não
  conclua nada sobre um item sem olhar esse campo.
- Nota `invalido` também é extraída, porque o esquema empacotado pode ser mais antigo que ela. Confira `validacao`.
- Os municípios são copiados com o papel que têm na nota; a extração não decide qual rege o imposto.
- A saída não traz nome, endereço, CPF, CNPJ nem chave de acesso (que contém o CNPJ). Para identificar a nota, use
  `sha256`, série e número. Valores e municípios continuam sendo dados fiscais: proteja o resultado.
- `extrair_lote` aceita até 1.000 documentos e 200 MB; acima disso, recusa o lote inteiro.

Contrato 1.2: `src/brasilstack/fiscal/contratos/documento-extraido.v1.schema.json`. A versão 1.1 acrescentou, na NF-e e na
NFC-e, `data_saida_entrada`, `data_prevista_entrega` e `tipo_operacao`. A 1.2 acrescentou os valores que entram na base do IBS e da
CBS ou saem dela, como desconto, ICMS, FCP, ISS, PIS e Cofins.

## Cancelamentos e cartas de correção

```bash
brasilstack-fiscal --eventos notas/*.xml eventos/*.xml
```

```python
from brasilstack.fiscal import conferir_eventos

lote = conferir_eventos([open(a, "rb").read() for a in arquivos])
for nota in lote.notas:
    print(nota.posicao, nota.situacao, nota.eventos)   # posições na ordem de entrada, a partir de 1
```

A ligação usa a chave de acesso só em memória; ela não aparece no resultado. **Nomes de arquivo, que a linha de comando
repete, costumam conter a chave.**

| Situação da nota | Significado |
|---|---|
| `cancelamento_informado` | Há cancelamento válido, registrado e do mesmo ambiente da nota |
| `cancelamento_nao_confirmado` | Há cancelamento sem retorno, com estrutura inválida ou versão desconhecida, de outro ambiente ou registrado sem vínculo com a nota |
| `sem_cancelamento_nos_arquivos` | Nenhum cancelamento foi entregue. **Não prova que a nota está válida** |
| `chave_ilegivel` | Não foi possível ler a chave da nota |

- Aceita cancelamento (110111) e carta de correção (110110) da NF-e e da NFC-e; e, na NFS-e, cancelamento (101101), por
  substituição (105102), deferido por análise fiscal (105104) e por ofício (305101).
- Outros eventos saem como `nao_suportado`, nunca como inválidos, e são contados em `eventos_nao_avaliados`. Entre eles
  está o cancelamento por substituição da NFC-e (110112).
- Na NF-e, o registro é confirmado pelo retorno 135 ou 155 (MOC 7.0). Pedido rejeitado não altera a nota.
- `cartas_correcao` conta as cartas registradas; o texto delas não é lido nem mostrado.
- **A assinatura não é verificada**, então um arquivo adulterado pode ser aceito. A situação oficial está no órgão autorizador.

Contratos: `resultado-evento.v1.schema.json` e `conferencia-eventos.v1.schema.json`.

## Esquemas

| Documento | Esquema empacotado |
|---|---|
| NF-e e NFC-e 4.00 | PL 010i v1.02 (NT 2025.002 v1.60), em produção desde 14/12/2026 |
| NF-e e NFC-e 4.00, anterior | NT 2025.002 v1.36 |
| NFS-e nacional 1.01 | NT 004 v1.01.03 |
| Cancelamento da NF-e e NFC-e | PL v1.01 (NT 2018.004) |
| Carta de correção da NF-e | PL v1.01 |
| Eventos da NFS-e | 1.00, 1.01 e 1.02 |

A NF-e é testada no esquema mais novo e, se não couber, no anterior; `esquema` diz qual foi usado. Assim, notas emitidas
antes da troca continuam válidas. O resultado não verifica se a versão combina com a data de emissão.

Existem notas técnicas mais novas da NFS-e. **Um campo criado depois pode ser apontado como inválido mesmo estando correto**;
por isso cada resultado traz um aviso com a versão usada. Origem, licença e hash ficam em
`src/brasilstack/fiscal/esquemas/manifesto.json`.

## Desenvolvimento

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

Use somente documentos fictícios nos testes. Nunca inclua XML real de clientes.

## Licença

Código aberto sob a [Apache License 2.0](LICENSE). Os esquemas XSD vêm da Receita Federal, sob licença MIT, do Portal da NFS-e, sob Creative Commons BY-ND 3.0, e do portal da SVRS, sem licença indicada ([NOTICE](NOTICE)). A licença não concede direito de uso das marcas BrasilStack; materiais de terceiros seguem as próprias licenças.
