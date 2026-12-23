# ADR 0001 — Python para a leitura e validação de XML fiscal

- Estado: aceita pelo mantenedor para este componente em 2026-12-23
- Data: 2026-12-23

## Contexto
O ADR 0001 de `especificacoes` sugere avaliar Go para conectores, mas está pendente. O consumidor previsto deste componente é a conferência em lote de `reforma-tributaria`, em Python. A validação exige XSD 1.0 com importações.

## Alternativas
- **Python com lxml:** usa a libxml2, que valida os esquemas oficiais, e roda no mesmo processo do consumidor.
- **Go:** a biblioteca padrão lê XML com segurança, mas não valida XSD. Exigiria dependência em C e um processo ou serviço separado.
- **Usar a rota de validação da calculadora oficial:** evita copiar esquemas, mas exige a calculadora no ar para validar um arquivo local.

## Decisão
Python com lxml. O contrato de saída é um JSON Schema independente de linguagem, o que preserva a opção de trocar a implementação.

## Consequências
- Os esquemas são copiados com origem e hash e precisam ser atualizados quando a fonte mudar.
- A libxml2 processa entrada não confiável; por isso há recusa prévia de DOCTYPE, codificação e tamanho.
