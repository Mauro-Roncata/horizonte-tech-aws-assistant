# Evidencias - Desafio 1 (Fase 2)

## Parte 0: Setup

### Bucket S3 e prefixos (zonas)

* Conta AWS: `839937205416`
* Regiao: `us-east-1` (Estados Unidos - Norte da Virginia)
* Bucket: `horizonte-tech-datalake-839937205416`
* Prefixos criados: `raw/`, `trusted/`, `refined/`
* Configuracoes do bucket: tipo General purpose (Global namespace), ACLs desabilitadas (Object Ownership), Block all public access ativado, versionamento desabilitado, criptografia padrao SSE-S3 e classe de armazenamento Standard.

### Role e politica IAM minima

* Role IAM: `horizonte-role-lambda-ingestao`
* Entidade confiavel (Trust Policy): servico `lambda.amazonaws.com`
* Politica gerenciada pelo cliente anexada: `horizonte-policy-lambda-ingestao`
* Arquivo no repositorio: `infra/iam-policy-lambda-ingestao.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "CriarGrupoLogsCloudWatch",
      "Effect": "Allow",
      "Action": "logs:CreateLogGroup",
      "Resource": "arn:aws:logs:us-east-1:839937205416:log-group:/aws/lambda/horizonte-ingestao-raw"
    },
    {
      "Sid": "EscreverEventosLogsCloudWatch",
      "Effect": "Allow",
      "Action": [
        "logs:CreateLogStream",
        "logs:PutLogEvents"
      ],
      "Resource": "arn:aws:logs:us-east-1:839937205416:log-group:/aws/lambda/horizonte-ingestao-raw:*"
    },
    {
      "Sid": "LerObjetosZonaRaw",
      "Effect": "Allow",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::horizonte-tech-datalake-839937205416/raw/*"
    },
    {
      "Sid": "GerenciarManifestoIdempotencia",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject"
      ],
      "Resource": "arn:aws:s3:::horizonte-tech-datalake-839937205416/trusted/controle_ingestao/*"
    }
  ]
}
```

### Justificativa de cada permissao

* `logs:CreateLogGroup` em `arn:aws:logs:us-east-1:839937205416:log-group:/aws/lambda/horizonte-ingestao-raw`: permite a funcao Lambda criar exclusivamente o seu proprio grupo de logs no CloudWatch na primeira execucao.
* `logs:CreateLogStream` e `logs:PutLogEvents` em `arn:aws:logs:us-east-1:839937205416:log-group:/aws/lambda/horizonte-ingestao-raw:*`: permitem criar streams e gravar os registros de metadados e status de execucao apenas dentro do log group da funcao.
* `s3:GetObject` em `arn:aws:s3:::horizonte-tech-datalake-839937205416/raw/*`: concede somente leitura dos objetos enviados a zona `raw/`, sem autorizar escrita, listagem ampla do bucket ou exclusao.
* `s3:GetObject` e `s3:PutObject` em `arn:aws:s3:::horizonte-tech-datalake-839937205416/trusted/controle_ingestao/*`: permitem consultar e gravar o manifesto de controle de idempotencia em um prefixo isolado da zona `trusted/`, sem permitir escrita em `raw/` ou `refined/` e sem conceder `s3:DeleteObject`.

### Resultado do teste de acesso negado

* Funcao executada: `horizonte-ingestao-raw` (runtime Python 3.15, role `horizonte-role-lambda-ingestao`).
* Acoes fora da politica testadas:
  1. `s3:PutObject` em `refined/teste-acesso-negado.txt`
  2. `s3:DeleteObject` em `raw/teste-acesso-negado.txt`
* Estado obtido: ambas as tentativas foram bloqueadas pela AWS com erro `AccessDenied` (HTTP `403`), confirmando que a politica impede escrita fora do prefixo autorizado e qualquer exclusao de objetos.

Resposta retornada pela execucao:

```json
{
  "statusCode": 200,
  "body": [
    {
      "acao": "s3:PutObject em refined/teste-acesso-negado.txt",
      "resultado": "NEGADO (ESPERADO)",
      "codigo_erro": "AccessDenied",
      "mensagem": "User: arn:aws:sts::839937205416:assumed-role/horizonte-role-lambda-ingestao/horizonte-ingestao-raw is not authorized to perform: s3:PutObject on resource: \"arn:aws:s3:::horizonte-tech-datalake-839937205416/refined/teste-acesso-negado.txt\" because no identity-based policy allows the s3:PutObject action",
      "http_status": 403
    },
    {
      "acao": "s3:DeleteObject em raw/teste-acesso-negado.txt",
      "resultado": "NEGADO (ESPERADO)",
      "codigo_erro": "AccessDenied",
      "mensagem": "User: arn:aws:sts::839937205416:assumed-role/horizonte-role-lambda-ingestao/horizonte-ingestao-raw is not authorized to perform: s3:DeleteObject on resource: \"arn:aws:s3:::horizonte-tech-datalake-839937205416/raw/teste-acesso-negado.txt\" because no identity-based policy allows the s3:DeleteObject action",
      "http_status": 403
    }
  ]
}
```

Trecho do log no CloudWatch:

```text
START RequestId: 8a8a33b3-8b1a-4479-b048-33bc2d25a135 Version: $LATEST
END RequestId: 8a8a33b3-8b1a-4479-b048-33bc2d25a135
REPORT RequestId: 8a8a33b3-8b1a-4479-b048-33bc2d25a135 Duration: 591.14 ms Billed Duration: 1228 ms Memory Size: 128 MB Max Memory Used: 97 MB Init Duration: 636.56 ms
```

## Parte 1: Ingestao por evento

### Configuracao do evento S3 e da funcao Lambda

* Bucket de origem: `horizonte-tech-datalake-839937205416` (`us-east-1`)
* Tipo de evento configurado: `s3:ObjectCreated:*` (`All object create events`)
* Filtro de prefixo: `raw/` (sem filtro de sufixo, para capturar `.csv` e `.md`)
* Destino: funcao AWS Lambda `horizonte-ingestao-raw` (runtime Python 3.15, memoria 128 MB, timeout 15 s, role `horizonte-role-lambda-ingestao`)
* Estrategia de idempotencia: escrita condicional atomica no S3 (`IfNoneMatch="*"`) de um manifesto JSON por arquivo em `trusted/controle_ingestao/` com hash `SHA-256` do conteudo. Em caso de `PreconditionFailed`, a funcao compara o hash atual com o manifesto ja salvo e ignora o reprocessamento sem duplicar nem sobrescrever registros.
* Log group no CloudWatch: `/aws/lambda/horizonte-ingestao-raw`
* Arquivos no repositorio: `src/lambda_ingestao_raw.py` e `infra/s3-trigger-config.json`

### Carga inicial dos 13 arquivos na zona raw/

* Arquivos enviados: `metadados.csv` e os 12 documentos `.md` do corpus da Horizonte Tech (incluindo `POL-004_home_office_v1_REVOGADA.md`, preservando a zona `raw/` fiel a origem).
* Periodo da execucao no CloudWatch: `2026-12-28T19:17:09.030Z` a `2026-12-28T19:17:13.180Z` (`16:17:09` a `16:17:14` em `UTC-03:00`).
* Resultado observado: 13 registros com `"status_processamento": "INGESTAO_NOVA"` e `"duplicado": false`, gerando exatamente 13 manifestos `.json` em `trusted/controle_ingestao/`.

Lista dos 13 arquivos ingeridos em `raw/` e respectivos manifestos criados em `trusted/controle_ingestao/`:

1. `FAQ-001_perguntas_frequentes.md` -> `FAQ-001_perguntas_frequentes.md.json`
2. `metadados.csv` -> `metadados.csv.json`
3. `POL-001_onboarding.md` -> `POL-001_onboarding.md.json`
4. `POL-002_ferias.md` -> `POL-002_ferias.md.json`
5. `POL-003_beneficios.md` -> `POL-003_beneficios.md.json`
6. `POL-004_home_office_v1_REVOGADA.md` -> `POL-004_home_office_v1_REVOGADA.md.json`
7. `POL-005_trabalho_hibrido_v2.md` -> `POL-005_trabalho_hibrido_v2.md.json`
8. `POL-006_reembolso.md` -> `POL-006_reembolso.md.json`
9. `POL-007_avaliacao_desempenho.md` -> `POL-007_avaliacao_desempenho.md.json`
10. `POL-008_desligamento.md` -> `POL-008_desligamento.md.json`
11. `POL-009_seguranca_informacao.md` -> `POL-009_seguranca_informacao.md.json`
12. `POL-010_treinamento.md` -> `POL-010_treinamento.md.json`
13. `POL-011_codigo_conduta.md` -> `POL-011_codigo_conduta.md.json`

Amostra dos logs de execucao no CloudWatch (carga inicial):

```json
[
  {
    "status_processamento": "INGESTAO_NOVA",
    "duplicado": false,
    "arquivo": "metadados.csv",
    "chave_origem": "raw/metadados.csv",
    "tamanho_bytes": 1402,
    "sha256": "38688085a6e4c6f0cc0abdc906e2a3f6a3a470620f345fa69c53fc6b9ae094bc",
    "data_hora_evento": "2026-12-28T19:17:12.553Z",
    "manifesto": "trusted/controle_ingestao/metadados.csv.json"
  },
  {
    "status_processamento": "INGESTAO_NOVA",
    "duplicado": false,
    "arquivo": "FAQ-001_perguntas_frequentes.md",
    "chave_origem": "raw/FAQ-001_perguntas_frequentes.md",
    "tamanho_bytes": 893,
    "sha256": "33af67386f64ad4b8746d529d4a8ec7128e4caba887df4829a0af073f0d93470",
    "data_hora_evento": "2026-12-28T19:17:07.633Z",
    "manifesto": "trusted/controle_ingestao/FAQ-001_perguntas_frequentes.md.json"
  },
  {
    "status_processamento": "INGESTAO_NOVA",
    "duplicado": false,
    "arquivo": "POL-010_treinamento.md",
    "chave_origem": "raw/POL-010_treinamento.md",
    "tamanho_bytes": 617,
    "sha256": "0c0a9bc06bf98d28a47b49a12084e80a6a12731f9c8ea60c79c8cb80ebe7b0fb",
    "data_hora_evento": "2026-12-28T19:17:08.608Z",
    "manifesto": "trusted/controle_ingestao/POL-010_treinamento.md.json"
  }
]
```

### Teste de reprocessamento e prova de idempotencia

* Acao executada: reenvio dos 13 arquivos originais para `raw/` em `2026-12-28T19:32:58Z` a `2026-12-28T19:33:03Z` (`16:32:58` a `16:33:03` em `UTC-03:00`), com o mesmo nome e conteudo.
* Resultado observado no CloudWatch: todos os 13 arquivos retornaram `"status_processamento": "REPROCESSAMENTO_IDEMPOTENTE_IGNORADO"` e `"duplicado": true`, preservando o campo `ingestao_original_utc` da primeira carga.
* Confirmacao no S3: a pasta `trusted/controle_ingestao/` manteve exatamente 13 objetos `.json` e preservou os horarios de `Last modified` da carga original (`16:17:09` a `16:17:14` em `UTC-03:00`), comprovando que o reenvio nao duplicou nem sobrescreveu os manifestos.

Amostra dos logs de execucao no CloudWatch (reprocessamento):

```json
[
  {
    "status_processamento": "REPROCESSAMENTO_IDEMPOTENTE_IGNORADO",
    "duplicado": true,
    "arquivo": "metadados.csv",
    "chave_origem": "raw/metadados.csv",
    "tamanho_bytes": 1402,
    "sha256": "38688085a6e4c6f0cc0abdc906e2a3f6a3a470620f345fa69c53fc6b9ae094bc",
    "data_hora_evento": "2026-12-28T19:32:57.402Z",
    "ingestao_original_utc": "2026-12-28T19:17:13.104832+00:00",
    "manifesto": "trusted/controle_ingestao/metadados.csv.json"
  },
  {
    "status_processamento": "REPROCESSAMENTO_IDEMPOTENTE_IGNORADO",
    "duplicado": true,
    "arquivo": "FAQ-001_perguntas_frequentes.md",
    "chave_origem": "raw/FAQ-001_perguntas_frequentes.md",
    "tamanho_bytes": 893,
    "sha256": "33af67386f64ad4b8746d529d4a8ec7128e4caba887df4829a0af073f0d93470",
    "data_hora_evento": "2026-12-28T19:32:58.976Z",
    "ingestao_original_utc": "2026-12-28T19:17:09.778354+00:00",
    "manifesto": "trusted/controle_ingestao/FAQ-001_perguntas_frequentes.md.json"
  },
  {
    "status_processamento": "REPROCESSAMENTO_IDEMPOTENTE_IGNORADO",
    "duplicado": true,
    "arquivo": "POL-010_treinamento.md",
    "chave_origem": "raw/POL-010_treinamento.md",
    "tamanho_bytes": 617,
    "sha256": "0c0a9bc06bf98d28a47b49a12084e80a6a12731f9c8ea60c79c8cb80ebe7b0fb",
    "data_hora_evento": "2026-12-28T19:32:59.913Z",
    "ingestao_original_utc": "2026-12-28T19:17:09.780145+00:00",
    "manifesto": "trusted/controle_ingestao/POL-010_treinamento.md.json"
  }
]
```

## Parte 2: Catalogo e consultas

### Pipeline raw -> trusted e AWS Glue Data Catalog

* Script ETL local (trade-off de custo zero frente a um AWS Glue Job): `src/etl_raw_to_trusted.py`
* Arquivos Parquet gerados na zona `trusted/`:
  * `s3://horizonte-tech-datalake-839937205416/trusted/documentos/documentos.parquet` (12 linhas, 5.382 bytes)
  * `s3://horizonte-tech-datalake-839937205416/trusted/chunks/status=vigente/chunks.parquet` (43 linhas, 7.346 bytes)
  * `s3://horizonte-tech-datalake-839937205416/trusted/chunks/status=revogada/chunks.parquet` (3 linhas, 2.932 bytes)
* Database no Glue Data Catalog: `horizonte_tech_db` (`us-east-1`)
* Crawler utilizado: `horizonte-crawler-trusted` (agendamento On demand, executado uma unica vez para catalogar `trusted/documentos/` e `trusted/chunks/`, mantendo `trusted/controle_ingestao/` fora do catalogo)
* Destino de resultados do Athena: `s3://horizonte-tech-datalake-839937205416/refined/athena-results/`
* Nota sobre a coluna de particao: ao gravar os arquivos Parquet de `chunks`, a coluna `status` foi removida de dentro do arquivo para ser inferida exclusivamente pelo prefixo Hive (`status=vigente/` e `status=revogada/`), evitando duplicidade de coluna no Glue e no Athena.

### Esquemas das tabelas catalogadas (`DESCRIBE`)

Tabela `horizonte_tech_db.documentos`:

```text
doc_id           string
titulo           string
area_responsavel string
vigencia_inicio  string
versao           string
status           string
arquivo          string
```

Tabela `horizonte_tech_db.chunks`:

```text
doc_id  string
secao   string
texto   string
status  string

# Partition Information
# col_name  data_type  comment
status      string
```

### Consulta 1: distribuicao de documentos por area e status (`sql/01_documentos_por_area_status.sql`)

```sql
SELECT
    area_responsavel,
    status,
    COUNT(*) AS total_documentos
FROM horizonte_tech_db.documentos
GROUP BY area_responsavel, status
ORDER BY total_documentos DESC, area_responsavel;
```

* Engine: Athena v3 | Time in queue: `104 ms` | Run time: `443 ms` | Data scanned: `0.26 KB` | Linhas retornadas: `5` (soma: `12` documentos)

| area_responsavel | status | total_documentos |
| :--- | :--- | ---: |
| Pessoas e Cultura | vigente | 8 |
| Compliance | vigente | 1 |
| Financeiro | vigente | 1 |
| Pessoas e Cultura | revogada | 1 |
| Seguranca da Informacao | vigente | 1 |

### Consulta 2: JOIN entre documentos e chunks vigentes (`sql/02_join_documentos_chunks_vigentes.sql`)

```sql
SELECT
    d.doc_id,
    d.titulo,
    d.area_responsavel,
    c.status,
    COUNT(c.secao) AS total_secoes
FROM horizonte_tech_db.chunks c
INNER JOIN horizonte_tech_db.documentos d
    ON c.doc_id = d.doc_id
WHERE c.status = 'vigente'
GROUP BY d.doc_id, d.titulo, d.area_responsavel, c.status
ORDER BY d.doc_id;
```

* Engine: Athena v3 | Time in queue: `94 ms` | Run time: `893 ms` | Data scanned: `1.80 KB` | Linhas retornadas: `11` (soma: `43` secoes vigentes; `POL-004` excluido)

| doc_id | titulo | area_responsavel | status | total_secoes |
| :--- | :--- | :--- | :--- | ---: |
| FAQ-001 | Perguntas Frequentes de Novos Colaboradores | Pessoas e Cultura | vigente | 6 |
| POL-001 | Politica de Onboarding | Pessoas e Cultura | vigente | 3 |
| POL-002 | Politica de Ferias | Pessoas e Cultura | vigente | 4 |
| POL-003 | Politica de Beneficios | Pessoas e Cultura | vigente | 4 |
| POL-005 | Politica de Trabalho Hibrido (versao 2) | Pessoas e Cultura | vigente | 3 |
| POL-006 | Politica de Reembolso de Despesas | Financeiro | vigente | 4 |
| POL-007 | Politica de Avaliacao de Desempenho | Pessoas e Cultura | vigente | 4 |
| POL-008 | Politica de Desligamento | Pessoas e Cultura | vigente | 4 |
| POL-009 | Politica de Seguranca da Informacao | Seguranca da Informacao | vigente | 4 |
| POL-010 | Politica de Treinamento e Desenvolvimento | Pessoas e Cultura | vigente | 3 |
| POL-011 | Codigo de Conduta e Canal de Denuncias | Compliance | vigente | 4 |

### Consulta 3: comparativo sem e com filtro de particao (`sql/03_comparativo_particao_chunks.sql`)

Versao 3A (sem filtro de particao):

```sql
SELECT
    doc_id,
    secao,
    status,
    LENGTH(texto) AS tamanho_caracteres
FROM horizonte_tech_db.chunks
ORDER BY doc_id, secao;
```

Versao 3B (com filtro de particao `status = 'vigente'`):

```sql
SELECT
    doc_id,
    secao,
    status,
    LENGTH(texto) AS tamanho_caracteres
FROM horizonte_tech_db.chunks
WHERE status = 'vigente'
ORDER BY doc_id, secao;
```

Medicao comparativa no Athena v3:

| Execucao | Filtro aplicado | Linhas retornadas | Caracteres somados | Time in queue | Run time | Data scanned |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| 3A (sem filtro) | nenhum | 46 | 5655 | 99 ms | 679 ms | 5.74 KB |
| 3B (com filtro) | `status = 'vigente'` | 43 | 5353 | 98 ms | 482 ms | 4.95 KB |
| Diferenca (3A - 3B) | poda da particao `revogada` | -3 (-6,52%) | -302 (-5,34%) | -1 ms | -197 ms (-29,01%) | -0.79 KB (-13,76%) |

Amostra das 3 secoes presentes apenas na execucao 3A (excluidas pela poda de particao na 3B):

| doc_id | secao | status | tamanho_caracteres |
| :--- | :--- | :--- | ---: |
| POL-004 | Auxilio | revogada | 72 |
| POL-004 | Equipamento | revogada | 108 |
| POL-004 | Regra de trabalho remoto | revogada | 122 |

Amostra das primeiras linhas comuns retornadas em 3A e 3B (total de 43 secoes vigentes em 11 documentos):

| doc_id | secao | status | tamanho_caracteres |
| :--- | :--- | :--- | ---: |
| FAQ-001 | Como peco reembolso? | vigente | 65 |
| FAQ-001 | Posso trabalhar remoto todos os dias? | vigente | 75 |
| FAQ-001 | Posso usar ferramentas de inteligencia artificial no trabalho? | vigente | 124 |
| FAQ-001 | Quando recebo meus acessos? | vigente | 52 |
| FAQ-001 | Quando recebo o vale-refeicao? | vigente | 49 |
| FAQ-001 | Quem e o meu buddy? | vigente | 73 |
| POL-001 | Objetivo | vigente | 94 |
| POL-001 | Primeira semana | vigente | 357 |
| POL-001 | Primeiro mes | vigente | 278 |

### Justificativa da coluna de particao

A coluna `status` foi escolhida como chave de particao pelo padrao de consulta do dominio: o assistente e as consultas operacionais acessam prioritariamente documentos com `status = 'vigente'`, mantendo politicas revogadas (como `POL-004`) armazenadas para auditoria sem contamina-las no consumo padrao. Mesmo no corpus sintetico pequeno (12 documentos e 46 secoes), o filtro `WHERE status = 'vigente'` reduziu os dados varridos em `0.79 KB` (`13,76%`) ao evitar a leitura do arquivo da particao `status=revogada/`. Alem disso, `status` possui baixa cardinalidade (`vigente` e `revogada`), evitando o problema de excesso de pequenos arquivos que ocorreria ao particionar por uma coluna de alta cardinalidade como `doc_id`. Em um cenario com grande historico de politicas substituidas ao longo dos anos, a poda de particao tende a gerar economia proporcionalmente maior em bytes varridos e custo no Athena.

## Parte 3: Qualidade e reconciliacao

### Script de auditoria automatizada

* Arquivo no repositorio: `src/qualidade_reconciliacao.py`
* Escopo verificado: zona `raw/` (origem: `metadados.csv` e 12 documentos `.md`), zona `trusted/` (arquivos Parquet `documentos` e `chunks`) e metadados do AWS Glue Data Catalog (`horizonte_tech_db`).
* Dimensoes de qualidade checadas:
  1. Contagem de registros (esperado: `12` documentos e `46` chunks).
  2. Valores nulos e strings vazias em todas as colunas de `documentos` e `chunks`.
  3. Duplicidade (`doc_id` em `documentos`; chave composta `(doc_id, secao)` e `texto` em `chunks`), integridade referencial (chunks orfaos ou documentos sem chunks) e dominio valido de `status` (`vigente`, `revogada`).
  4. Conformidade de schema (colunas e tipos) no Glue Data Catalog e no schema fisico Parquet.

### Falha de qualidade detectada, tratada e revalidada

* **Deteccao (1a execucao de `src/qualidade_reconciliacao.py`):** as verificacoes de contagem, nulos/vazios e duplicidade passaram sem erros, mas a Verificacao 4 (Schema) acusou `1` falha real:
  * `documentos.vigencia_inicio: tipo esperado 'date', encontrado 'string'` (tanto no Glue Data Catalog quanto no arquivo `documentos.parquet`).
* **Causa-raiz:** na carga inicial da Parte 2, `src/etl_raw_to_trusted.py` leu `metadados.csv` com `dtype=str` para preservar strings sem conversao implicita, fazendo com que datas no padrao ISO (`YYYY-MM-DD`, como `2026-02-01` e `2024-03-01`) fossem persistidas como `string`, impedindo filtros e ordenacoes temporais nativas no Athena.
* **Tratamento aplicado:**
  1. Atualizacao de `src/etl_raw_to_trusted.py` para validar e converter `vigencia_inicio` com `pd.to_datetime(..., format="%Y-%m-%d", errors="raise").dt.date` e gravar `documentos.parquet` com schema fisico explicito do PyArrow (`pa.date32()`). A coluna `versao` foi mantida intencionalmente como `string` por representar versionamento semantico.
  2. Atualizacao do tipo de `vigencia_inicio` para `date` diretamente no AWS Glue Data Catalog (`horizonte_tech_db.documentos`), sem custo adicional de reexecucao do Glue Crawler.
  3. Validacao de leitura temporal nativa no Amazon Athena v3 com filtro `WHERE vigencia_inicio >= DATE '2026-01-01'`: `11` linhas retornadas (todos os documentos vigentes; `POL-004` de `2024-03-01` filtrado corretamente), Time in queue `109 ms`, Run time `390 ms`, Data scanned `0.79 KB`.
* **Revalidacao (2a execucao de `src/qualidade_reconciliacao.py`):** `RESULTADO FINAL: TODAS AS VERIFICACOES APROVADAS (0 FALHAS)`, com `vigencia_inicio` confirmada como `date` no Glue Data Catalog e `date32[day]` no Parquet.

### Resumo das 4 verificacoes de qualidade (pos-tratamento)

| Verificacao | Tabela | Regra validada | Resultado |
| :--- | :--- | :--- | :--- |
| 1. Contagem | `documentos` | `12` registros (`11` vigentes, `1` revogada) | OK (`12`) |
| 1. Contagem | `chunks` | `46` registros (`43` vigentes, `3` revogadas) | OK (`46`) |
| 2. Nulos e vazios | `documentos` e `chunks` | `0` nulos e `0` strings vazias em todas as colunas | OK (`0`) |
| 3. Duplicidade e integridade | `documentos` e `chunks` | `0` duplicados (`doc_id`, `(doc_id, secao)`, `texto`), `0` orfaos, `0` status invalidos | OK (`0`) |
| 4. Schema (Glue + Parquet) | `documentos` | 7 colunas conformes, com `vigencia_inicio` em `date` / `date32[day]` | OK |
| 4. Schema (Glue + Parquet) | `chunks` | 4 colunas conformes (`string`), particionada por `status` | OK |

### Reconciliacao raw x trusted (por documento)

| doc_id | status | secoes_raw | secoes_trusted | diferenca |
| :--- | :--- | ---: | ---: | ---: |
| POL-001 | vigente | 3 | 3 | 0 |
| POL-002 | vigente | 4 | 4 | 0 |
| POL-003 | vigente | 4 | 4 | 0 |
| POL-004 | revogada | 3 | 3 | 0 |
| POL-005 | vigente | 3 | 3 | 0 |
| POL-006 | vigente | 4 | 4 | 0 |
| POL-007 | vigente | 4 | 4 | 0 |
| POL-008 | vigente | 4 | 4 | 0 |
| POL-009 | vigente | 4 | 4 | 0 |
| POL-010 | vigente | 3 | 3 | 0 |
| POL-011 | vigente | 4 | 4 | 0 |
| FAQ-001 | vigente | 6 | 6 | 0 |
| **Total** | **12 documentos** | **46** | **46** | **0** |

* **Conclusao da reconciliacao:** nao houve perda, truncamento ou duplicacao de registros entre a origem (`raw/`) e o destino (`trusted/`). A diferenca e `0` tanto no total de documentos (`12` x `12`) quanto no total de secoes (`46` x `46`).

## Parte 4: Assistente no Amazon Bedrock

### Configuracao da migracao

* Origem dos dados: leitura direta de `raw/metadados.csv` e dos 12 arquivos `.md` no bucket `horizonte-tech-datalake-839937205416` (`us-east-1`), sem copia local do corpus (`src/core/data_loader.py`).
* Preservacao da busca: `src/core/search.py` (`buscar()`), `src/core/chunking.py` (46 chunks) e `src/core/indexing.py` (matriz TF-IDF `46 x 328`) mantidos inalterados em relacao ao Bootcamp, preservando a regra de vigencia que exclui `POL-004` do ranqueamento.
* Modelo generativo no Amazon Bedrock: `amazon.nova-micro-v1:0` (API `converse`, `temperature=0.0`, `maxTokens=250`, regiao `us-east-1`).
* Regra de corte e acessibilidade: `THRESHOLD_ESCOLHIDO = 0.30` mantido em `src/core/responder.py`; abaixo do limiar, o modelo nao e invocado e o assistente devolve `STATUS: nao_encontrado` no formato acessivel de 5 campos (`PERGUNTA`, `RESPOSTA`, `FONTE`, `SCORE`, `STATUS`).
* Preco de referencia On-Demand (`us-east-1`): `US$ 0.035` por 1 milhao de tokens de entrada e `US$ 0.140` por 1 milhao de tokens de saida.

### Resumo de metricas e validacoes

* Perguntas executadas: `10` (`perguntas_gabarito.csv`) nas versoes `extrativa` e `gerada` (`src/main.py` e `src/core/evaluation.py`).
* Chamadas ao Amazon Bedrock: `9` de `10` perguntas (`P10` bloqueada pelo threshold sem invocar o modelo).
* Tokens consumidos (versao gerada): `1.939` entrada + `318` saida = `2.257` tokens totais.
* Custo total estimado (versao gerada): `US$ 0.000112` (media de `US$ 0.000012` por chamada ao Bedrock).
* Latencia media (10 perguntas): `4.51 ms` (extrativa) vs `472.56 ms` (gerada; `524.79 ms` considerando apenas as 9 chamadas ao Bedrock, com `P01` em `1045.67 ms` devido a abertura inicial da conexao TLS).
* Regra de vigencia (`POL-004`): confirmada — `P02` recuperou `POL-005` (`score 0.53`), ignorando `POL-004`.
* Validacao `P10`: **APROVADA** — `score 0.21` (< `0.30`), `chamou_bedrock = Nao`, `0` tokens, custo `US$ 0.000000`, latencia `2.56 ms`, `STATUS: nao_encontrado`.

### Tabela comparativa por pergunta (extrativa vs gerada)

| pergunta_id | doc_esperado | doc_retornado | score | status_ext | status_ger | chamou_bedrock | lat_ext_ms | lat_ger_ms | tokens_in | tokens_out | custo_usd | fidelidade_ao_documento |
| :--- | :--- | :--- | ---: | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| P01 | POL-002 | POL-002 | 0.41 | encontrado | encontrado | Sim | 5.96 | 1045.67 | 222 | 40 | 0.000013 | Fiel (preservou 30 dias e portal de Pessoas e Cultura; omitiu prazo do gestor por nao ter sido perguntado) |
| P02 | POL-005 | POL-005 | 0.53 | encontrado | encontrado | Sim | 4.41 | 468.81 | 214 | 43 | 0.000014 | Fiel (ate 3 dias remotos e presenciais terca e quinta; POL-004 ignorada) |
| P03 | POL-003 | POL-003 | 0.54 | encontrado | encontrado | Sim | 5.33 | 478.35 | 209 | 20 | 0.000010 | Fiel (40 reais por dia util trabalhado; direta ao ponto) |
| P04 | POL-006 | POL-006 | 0.38 | encontrado | encontrado | Sim | 4.33 | 480.02 | 222 | 41 | 0.000014 | Fiel (ate 15 dias corridos apos a despesa; fora do prazo nao reembolsa) |
| P05 | POL-009 | POL-009 | 0.38 | encontrado | encontrado | Sim | 1.52 | 488.68 | 211 | 34 | 0.000012 | Fiel (minimo de 12 caracteres com letras, numeros e simbolos) |
| P06 | POL-007 | POL-007 | 0.54 | encontrado | encontrado | Sim | 4.76 | 438.10 | 192 | 23 | 0.000010 | Fiel (duas vezes por ano, em junho e dezembro) |
| P07 | POL-008 | POL-008 | 0.38 | encontrado | encontrado | Sim | 4.75 | 383.66 | 219 | 20 | 0.000010 | Fiel (devolucao do notebook em ate 5 dias uteis apos o ultimo dia) |
| P08 | POL-009 | POL-009 | 0.49 | encontrado | encontrado | Sim | 4.30 | 494.06 | 242 | 65 | 0.000018 | Fiel (proibicao sem aprovacao previa de Seguranca da Informacao; leve redundancia de frase, sem alucinacao) |
| P09 | POL-010 | POL-010 | 0.36 | encontrado | encontrado | Sim | 4.76 | 445.72 | 208 | 32 | 0.000012 | Fiel (orcamento anual de 2000 reais e saldo nao transferivel) |
| P10 | nao_encontrado | nenhum | 0.21 | nao_encontrado | nao_encontrado | Nao | 4.93 | 2.56 | 0 | 0 | 0.000000 | N/A (corretamente barrada pelo threshold sem chamar o modelo) |

### Saidas das 10 perguntas - Versao Extrativa

#### P01 (Extrativa)

```text
PERGUNTA: Com quantos dias de antecedência devo solicitar minhas férias?
RESPOSTA: A solicitação é feita no portal de Pessoas e Cultura com antecedência mínima de 30 dias em relação ao início das férias. O gestor direto aprova ou recusa em até 5 dias úteis.
FONTE: POL-002 | Política de Férias | Seção: Como solicitar
SCORE: 0.41
STATUS: encontrado
```

#### P02 (Extrativa)

```text
PERGUNTA: Quantos dias por semana posso trabalhar de forma remota?
RESPOSTA: O colaborador pode trabalhar de forma remota em até 3 dias por semana. Os dias presenciais obrigatórios são terça-feira e quinta-feira.
FONTE: POL-005 | Política de Trabalho Híbrido (versão 2) | Seção: Regra de trabalho remoto
SCORE: 0.53
STATUS: encontrado
```

#### P03 (Extrativa)

```text
PERGUNTA: Qual é o valor do vale-refeição por dia?
RESPOSTA: O valor do vale-refeição é de 40 reais por dia útil trabalhado. O crédito é feito no primeiro dia útil de cada mês.
FONTE: POL-003 | Política de Benefícios | Seção: Vale-refeição
SCORE: 0.54
STATUS: encontrado
```

#### P04 (Extrativa)

```text
PERGUNTA: Qual é o prazo para enviar uma nota fiscal de reembolso?
RESPOSTA: A nota fiscal deve ser enviada no portal Financeiro em até 15 dias corridos após a data da despesa. Notas enviadas fora do prazo não são reembolsadas.
FONTE: POL-006 | Política de Reembolso de Despesas | Seção: Prazo para envio
SCORE: 0.38
STATUS: encontrado
```

#### P05 (Extrativa)

```text
PERGUNTA: Qual é o tamanho mínimo da senha corporativa?
RESPOSTA: As senhas devem ter no mínimo 12 caracteres, com letras, números e símbolos. A troca de senha é obrigatória a cada 180 dias.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Senhas
SCORE: 0.38
STATUS: encontrado
```

#### P06 (Extrativa)

```text
PERGUNTA: Em quais meses acontece a avaliação de desempenho?
RESPOSTA: A avaliação de desempenho ocorre duas vezes por ano, nos meses de junho e dezembro.
FONTE: POL-007 | Política de Avaliação de Desempenho | Seção: Ciclo
SCORE: 0.54
STATUS: encontrado
```

#### P07 (Extrativa)

```text
PERGUNTA: Em quantos dias devo devolver o notebook após o desligamento?
RESPOSTA: O colaborador deve devolver notebook, monitor, cadeira e crachá em até 5 dias úteis após o último dia de trabalho. A devolução é agendada com o time de TI.
FONTE: POL-008 | Política de Desligamento | Seção: Devolução de equipamentos
SCORE: 0.38
STATUS: encontrado
```

#### P08 (Extrativa)

```text
PERGUNTA: Posso colocar dados de clientes em uma ferramenta de inteligência artificial externa?
RESPOSTA: É proibido inserir dados de clientes, dados pessoais ou código-fonte proprietário em ferramentas de inteligência artificial externas sem aprovação prévia da área de Segurança da Informação. O pedido de aprovação é feito por chamado no portal de TI.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Uso de ferramentas de inteligência artificial externas
SCORE: 0.49
STATUS: encontrado
```

#### P09 (Extrativa)

```text
PERGUNTA: Qual é o orçamento anual de treinamento por colaborador?
RESPOSTA: Cada colaborador tem um orçamento anual de 2000 reais para treinamentos. O saldo não utilizado não é transferido para o ano seguinte.
FONTE: POL-010 | Política de Treinamento e Desenvolvimento | Seção: Orçamento
SCORE: 0.36
STATUS: encontrado
```

#### P10 (Extrativa)

```text
PERGUNTA: Qual é a política de estacionamento da empresa?
RESPOSTA: Não encontrei essa informação nas políticas vigentes. Procure a área de Pessoas e Cultura.
FONTE: nenhuma
SCORE: 0.21
STATUS: nao_encontrado
```

### Saidas das 10 perguntas - Versao Gerada (Amazon Bedrock)

#### P01 (Gerada)

```text
PERGUNTA: Com quantos dias de antecedência devo solicitar minhas férias?
RESPOSTA: De acordo com a política de férias, você deve solicitar suas férias no portal de Pessoas e Cultura com uma antecedência mínima de 30 dias em relação ao início das férias.
FONTE: POL-002 | Política de Férias | Seção: Como solicitar
SCORE: 0.41
STATUS: encontrado
```

#### P02 (Gerada)

```text
PERGUNTA: Quantos dias por semana posso trabalhar de forma remota?
RESPOSTA: De acordo com a política de trabalho híbrido vigente, você pode trabalhar de forma remota em até 3 dias por semana, sendo obrigatórios os dias presenciais na terça-feira e na quinta-feira.
FONTE: POL-005 | Política de Trabalho Híbrido (versão 2) | Seção: Regra de trabalho remoto
SCORE: 0.53
STATUS: encontrado
```

#### P03 (Gerada)

```text
PERGUNTA: Qual é o valor do vale-refeição por dia?
RESPOSTA: O valor do vale-refeição é de 40 reais por dia útil trabalhado.
FONTE: POL-003 | Política de Benefícios | Seção: Vale-refeição
SCORE: 0.54
STATUS: encontrado
```

#### P04 (Gerada)

```text
PERGUNTA: Qual é o prazo para enviar uma nota fiscal de reembolso?
RESPOSTA: O prazo para enviar uma nota fiscal de reembolso é de até 15 dias corridos após a data da despesa. Notas enviadas fora desse prazo não são reembolsadas.
FONTE: POL-006 | Política de Reembolso de Despesas | Seção: Prazo para envio
SCORE: 0.38
STATUS: encontrado
```

#### P05 (Gerada)

```text
PERGUNTA: Qual é o tamanho mínimo da senha corporativa?
RESPOSTA: De acordo com a política de segurança da informação vigente, as senhas devem ter no mínimo 12 caracteres, contendo letras, números e símbolos.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Senhas
SCORE: 0.38
STATUS: encontrado
```

#### P06 (Gerada)

```text
PERGUNTA: Em quais meses acontece a avaliação de desempenho?
RESPOSTA: A avaliação de desempenho na Horizonte Tech é realizada duas vezes por ano, nos meses de junho e dezembro.
FONTE: POL-007 | Política de Avaliação de Desempenho | Seção: Ciclo
SCORE: 0.54
STATUS: encontrado
```

#### P07 (Gerada)

```text
PERGUNTA: Em quantos dias devo devolver o notebook após o desligamento?
RESPOSTA: O colaborador deve devolver o notebook em até 5 dias úteis após o último dia de trabalho.
FONTE: POL-008 | Política de Desligamento | Seção: Devolução de equipamentos
SCORE: 0.38
STATUS: encontrado
```

#### P08 (Gerada)

```text
PERGUNTA: Posso colocar dados de clientes em uma ferramenta de inteligência artificial externa?
RESPOSTA: De acordo com a política vigente, é proibido inserir dados de clientes em ferramentas de inteligência artificial externas sem aprovação prévia da área de Segurança da Informação. Portanto, você não pode colocar dados de clientes em uma ferramenta de inteligência artificial externa sem obter a aprovação necessária.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Uso de ferramentas de inteligência artificial externas
SCORE: 0.49
STATUS: encontrado
```

#### P09 (Gerada)

```text
PERGUNTA: Qual é o orçamento anual de treinamento por colaborador?
RESPOSTA: Cada colaborador tem um orçamento anual de treinamento de 2000 reais, e o saldo não utilizado não é transferido para o ano seguinte.
FONTE: POL-010 | Política de Treinamento e Desenvolvimento | Seção: Orçamento
SCORE: 0.36
STATUS: encontrado
```

#### P10 (Gerada)

```text
PERGUNTA: Qual é a política de estacionamento da empresa?
RESPOSTA: Não encontrei essa informação nas políticas vigentes. Procure a área de Pessoas e Cultura.
FONTE: nenhuma
SCORE: 0.21
STATUS: nao_encontrado
```

## Parte 5: Custo e operacao

### Estimativa de custo mensal (regiao `us-east-1`, sem Free Tier)

* **Premissas de uso adotadas (cenario operacional mensal da Horizonte Tech):**
  * **Amazon S3 (Standard):** `1 GB` armazenado entre `raw/`, `trusted/` e `refined/`, `1.000` requisicoes `PUT/COPY/POST/LIST` e `10.000` requisicoes `GET` por mes.
  * **AWS Lambda:** arquitetura `x86_64`, `128 MB` de memoria (`0,125 GB`), `500` invocacoes/mes com duracao media de `600 ms` (`37,50 GB-segundos`, calibrado pela duracao real medida de `591 ms`).
  * **AWS Glue (Crawler + Data Catalog):** `1` Crawler com `2 DPUs`, executado sob demanda `4` vezes/mes (1 vez por semana apenas quando houver mudanca estrutural), considerando o minimo faturavel de `10 min` por execucao (`1,3333 DPU-horas/mes`); Data Catalog dentro da faixa gratuita (ate 1 milhao de objetos e requisicoes).
  * **Amazon Athena:** `100` consultas SQL/mes com minimo faturavel de `10 MB` por consulta (`1.000 MB` = `0,001 TB` faturados/mes).
  * **Amazon Bedrock (`amazon.nova-micro-v1:0` On-Demand):** `2.000` perguntas validas/mes (perguntas abaixo do threshold `0.30` nao invocam o modelo), com media medida arredondada de `220` tokens de entrada e `40` tokens de saida (`440.000` tokens in + `80.000` tokens out).
  * **Amazon CloudWatch Logs:** `0,10 GB/mes` de ingestao de logs (Lambda + Glue Crawler) e `0,10 GB` armazenados.

| Servico AWS (`us-east-1`) | Tarifa de referencia | Volume mensal estimado | Custo mensal (USD) |
| :--- | :--- | :--- | ---: |
| Amazon S3 (Standard) | US$ 0,023/GB + US$ 0,005/1k PUT + US$ 0,0004/1k GET | 1 GB + 1.000 PUT + 10.000 GET | US$ 0,0320 |
| AWS Lambda | US$ 0,20/1M req + US$ 0,0000166667/GB-s | 500 req + 37,50 GB-s | US$ 0,0007 |
| AWS Glue (Crawler) | US$ 0,44/DPU-hora (min. 10 min/execucao) | 4 execucoes x 2 DPUs x 10 min (1,3333 DPU-h) | US$ 0,5867 |
| Amazon Athena | US$ 5,00/TB varrido (min. 10 MB/consulta) | 100 consultas x 10 MB (1.000 MB) | US$ 0,0050 |
| Amazon Bedrock (Nova Micro) | US$ 0,035/1M in + US$ 0,14/1M out | 440.000 in + 80.000 out | US$ 0,0266 |
| Amazon CloudWatch Logs | US$ 0,50/GB ingestao + US$ 0,03/GB armaz. | 0,10 GB in + 0,10 GB armaz. | US$ 0,0530 |
| **Total mensal estimado** | **Cenario conservador (sem Free Tier)** | — | **US$ 0,7040 (~US$ 0,70/mes)** |

* **Analise de custo:** a estimativa mensal de **US$ 0,70/mes** (~US$ 8,45/ano) fica **85,9% abaixo** do limite mensal de US$ 5,00 da conta do programa. O **AWS Glue Crawler** concentra **83,3%** do custo estimado (`US$ 0,59/mes`), reforçando a decisao de executa-lo apenas sob demanda quando o schema mudar.
* **Gasto real observado no painel AWS Cost Management antes da limpeza:** `US$ 0,54` acumulados no mes (`US$ 0,42` de AWS Config gerenciado pela conta-matriz, `US$ 0,06` de impostos/Tax, `US$ 0,05` de AWS Glue e `< US$ 0,01` combinados entre S3, Athena e Bedrock).

### Localizacao dos logs de cada componente

* **AWS Lambda (`horizonte-ingestao-raw`):** Amazon CloudWatch Logs, log group `/aws/lambda/horizonte-ingestao-raw` (eventos de ingestao, hash SHA-256, status de idempotencia, duracao e memoria).
* **AWS Glue Crawler (`horizonte-crawler-trusted`):** Amazon CloudWatch Logs, log group `/aws-glue/crawlers`, stream `horizonte-crawler-trusted` (descoberta de tabelas/particoes e eventuais erros de leitura).
* **Amazon Athena:** historico de execucoes no console do Athena (**Recent queries**, com estado, tempo de execucao e dados varridos) e arquivos `.csv`/`.metadata` gravados em `s3://horizonte-tech-datalake-839937205416/refined/athena-results/`.
* **Amazon S3:** operacoes de plano de controle registradas no AWS CloudTrail da conta; Server Access Logging e Data Events mantidos desativados para evitar custo extra de armazenamento e ingestao de logs.
* **Amazon Bedrock:** Model Invocation Logging no CloudWatch/S3 mantido desativado por padrao para evitar custo adicional; metricas operacionais (`inputTokens`, `outputTokens`, custo estimado e latencia em ms) registradas diretamente pela aplicacao (`src/core/responder.py` e `src/core/evaluation.py`).

### Lista de recursos removidos na AWS (`us-east-1`)

Todos os recursos criados exclusivamente para este desafio foram removidos apos a validacao e coleta das evidencias, preservando intactos os recursos administrativos da conta-matriz (`AlunoAdmin` e AWS Config):

1. **AWS Glue:** crawler `horizonte-crawler-trusted`, tabelas `documentos` e `chunks` e database `horizonte_tech_db`.
2. **Amazon S3:** notificacao de evento em `raw/`, todos os objetos das zonas `raw/`, `trusted/` e `refined/` (esvaziamento completo) e o bucket `horizonte-tech-datalake-839937205416`.
3. **AWS Lambda:** funcao `horizonte-ingestao-raw`.
4. **AWS IAM:** role `horizonte-role-lambda-ingestao`, politica gerenciada pelo cliente `horizonte-policy-lambda-ingestao` e role criada para o Glue Crawler (`AWSGlueServiceRole-...`).
5. **Amazon CloudWatch Logs:** log group `/aws/lambda/horizonte-ingestao-raw` (e registros do crawler em `/aws-glue/crawlers`).
6. **Amazon Athena e Amazon Bedrock:** servicos sob demanda sem recursos provisionados parados; resultados persistidos do Athena removidos junto com o bucket S3.