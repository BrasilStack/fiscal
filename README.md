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

Validação local da estrutura de NF-e, NFC-e e NFS-e nacional contra os esquemas oficiais, sem acesso à rede.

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
| `nao_suportado` | Outro documento, modelo ou versão, inclusive eventos |

Um erro de estrutura pode interromper a checagem dos elementos seguintes: corrija e valide de novo.

As mensagens trazem código, caminho e linha, mas **não repetem valores do documento**. O contrato está em
`src/brasilstack/fiscal/contratos/resultado-validacao.v1.schema.json`.

## Esquemas

| Documento | Esquema empacotado |
|---|---|
| NF-e e NFC-e 4.00 | NT 2025.002 v1.36 |
| NFS-e nacional 1.01 | NT 004 v1.01.03 |

Existem notas técnicas mais novas. **Um campo criado depois pode ser apontado como inválido mesmo estando correto**;
por isso cada resultado traz um aviso com a versão usada. Origem, licença e hash ficam em
`src/brasilstack/fiscal/esquemas/manifesto.json`.

## Desenvolvimento

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

Use somente documentos fictícios nos testes. Nunca inclua XML real de clientes.

## Licença

Código aberto sob a [Apache License 2.0](LICENSE). Os esquemas XSD vêm da Receita Federal, sob licença MIT ([NOTICE](NOTICE)). A licença não concede direito de uso das marcas BrasilStack; materiais de terceiros seguem as próprias licenças.
