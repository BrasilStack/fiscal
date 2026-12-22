# Contexto BrasilStack

Repo: fiscal
Escopo: Documentos e eventos fiscais eletrônicos
Dependências: nucleo, dados, especificacoes
Onda: 1

# Visão
BrasilStack é infraestrutura de software reutilizável para quem desenvolve soluções empresariais no Brasil. Não é órgão governamental, ERP completo, escritório jurídico ou contábil.
Missão: reduzir implementação duplicada de obrigações e integrações por meio de especificações abertas, testes e componentes auditáveis.
Modelo proposto: começar com LTDA + Open Core; componentes de interesse geral abertos (licença proposta Apache-2.0, sujeita à confirmação do mantenedor), soluções gerenciadas e suporte como produto. Uma associação independente poderá existir no futuro; não pressupor sua constituição.
Público: software houses, ERPs, contabilidade, fintechs, bancos, especialistas e desenvolvedores. Primeira entrega: contrato aberto e motor parametrizado demonstrável; não prometer conformidade sem validação.

# Arquitetura de referência (proposta)
## Princípios
Contratos independentes de linguagem; bibliotecas antes de serviços; deploy e mensageria apenas quando necessidade demonstrada. Separar fontes normativas, regras, classificação, execução e adapters. Domínio não depende de HTTP/banco. APIs opcionais, OpenAPI/JSON Schema versionados.
Estratégia de stack inicial a validar em BS-001: Go para núcleo, motor e conectores; TypeScript para portal e SDK; outras linguagens só mediante ADR. JSON Schema como contrato de intercâmbio; dinheiro decimal exato ou unidade mínima com escala explícita; datas de vigência com timezone/jurisdição quando aplicável. Não acoplar repositórios via diretórios relativos em produção; releases com versões e testes de contrato.
## Fluxo
Sistema cliente -> contrato -> validação -> resolução da regra por vigência/jurisdição -> execução determinística -> resultado + explicação + referências -> adapter opcional.
Legislação fornece catálogo de fontes; Dados fornece classificações versionadas; Regras avalia expressões seguras; Tributário compõe regras; Reforma tributária contém pacote de regras comprovadas; Fiscal trata documentos; Obrigações planeja dependências; Governo fornece transporte autenticado.
## Segurança e falhas
Credenciais injetadas fora do código, mTLS quando exigido pela especificação verificada, limites de timeout, idempotência, circuit breaker, logs sem CPF/CNPJ identificáveis ou XML real, menor privilégio. Nunca submeter documentos em produção automaticamente. Falha em dados, vigência ou conflito deve ser explícita; não estimar taxas.
## Estrutura recomendada por repositório
README, AGENTS, docs/, src/ ou package Go idiomático, tests/, fixtures/, exemplos/, CHANGELOG, licença, SECURITY. CI sem tokens de escrita por padrão. ADR para breaking changes, dependências e publicação. Sem microserviços obrigatórios; Temporal, Kafka e PostgreSQL só depois de requisitos de coordenação, volume ou persistência.

# Qualidade e conformidade
## Definição de pronto
1. Critérios de aceite mapeados para testes e evidências; build/lint/test executados ou bloqueio explícito.
2. Revisão independente; sem regressões, segredos, PII ou dependência crítica não justificada.
3. Contratos versionados, changelog, documentação em PT-BR, exemplos reproduzíveis.
4. Fonte regulatória primária registrada e revisão humana qualificada antes de uso real. Análise jurídica/contábil não substituída pela IA. 
5. Sem publicar/mesclar sem mantenedor. Para fixtures: nomes, números e regras sintéticos; nunca dados reais.
## Testes
Unitários, propriedade (invariantes monetárias), golden fixtures, contratos, integração offline, fronteiras temporais, regressão e segurança (XML, injeção, secrets, dependências). Simuladores devem cobrir replays, indisponibilidade e duplicidade. Compare fontes oficiais verificadas antes de homologação.
## Estados de regra
rascunho -> revisao_especialista -> validada -> publicada (com aprovação humana); revogada preserva histórico. Regras sintéticas não avançam para validada automaticamente. Resposta deve conter id e versão de regra, vigência, jurisdição, entradas normalizadas, premissas, arredondamento, evidências e avisos.

# Governança proposta
Mantenedor humano aprova licenciamento, publicação, mudanças de contratos e rulesets regulatórios. Comitê técnico proposto e revisores externos quando disponíveis; não alegar que já existem.
Licenciamento: Apache-2.0 como opção, somente após confirmação explícita; dados/documentação de terceiros exigem avaliação separada. Nenhuma licença presumida para schemas governamentais, marcas ou material de terceiros.
Propostas estruturais via RFC com problema, alternativas, riscos, compatibilidade, evidência e decisão. PR pequeno, testes reproduzíveis e aprovação por pessoa autorizada. Branch main protegida após criação via configuração manual de GitHub. Não publicar segredos nem informações de empregadores.
Marcas: BrasilStack como nome proposto; validar titularidade/disponibilidade e registrar se apropriado. Não se apresentar como órgão oficial.

# Diretório inicial de fontes (pontos de partida, não prova normativa)
- https://www.planalto.gov.br/ — legislação federal; confirme redação e vigência.
- https://www.gov.br/receitafederal/ — Receita Federal.
- https://www.gov.br/sped/ — SPED.
- https://www.nfe.fazenda.gov.br/ — NF-e.
- https://www.gov.br/nfse/ — NFS-e nacional.
- https://www.gov.br/esocial/ — eSocial.
- https://www.ibge.gov.br/ e https://concla.ibge.gov.br/ — referências e classificações.
- https://www.bcb.gov.br/ — regulação financeira.
- https://www.gov.br/anpd/ — proteção de dados.
- https://www.gov.br/siscomex/ — comércio exterior.
- https://pncp.gov.br/ — contratações públicas.
Pesquise fontes oficiais de estados e municípios para cada jurisdição. Validar links, autenticidade, condições de uso, atualização e schemas no momento da tarefa. Não baixar/redistribuir arquivos privados. Guardar metadados e URL exata; hash do artefato permitido; evidência auditável. Se fonte divergir, bloquear publicação e solicitar especialista.
