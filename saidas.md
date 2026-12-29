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

---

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

---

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
| Segurança da Informação | vigente | 1 |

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
| POL-001 | Política de Onboarding | Pessoas e Cultura | vigente | 3 |
| POL-002 | Política de Férias | Pessoas e Cultura | vigente | 4 |
| POL-003 | Política de Benefícios | Pessoas e Cultura | vigente | 4 |
| POL-005 | Política de Trabalho Híbrido (versão 2) | Pessoas e Cultura | vigente | 3 |
| POL-006 | Política de Reembolso de Despesas | Financeiro | vigente | 4 |
| POL-007 | Política de Avaliação de Desempenho | Pessoas e Cultura | vigente | 4 |
| POL-008 | Política de Desligamento | Pessoas e Cultura | vigente | 4 |
| POL-009 | Política de Segurança da Informação | Segurança da Informação | vigente | 4 |
| POL-010 | Política de Treinamento e Desenvolvimento | Pessoas e Cultura | vigente | 3 |
| POL-011 | Código de Conduta e Canal de Denúncias | Compliance | vigente | 4 |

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
| POL-004 | Auxílio | revogada | 72 |
| POL-004 | Equipamento | revogada | 108 |
| POL-004 | Regra de trabalho remoto | revogada | 122 |

Amostra das primeiras linhas comuns retornadas em 3A e 3B (total de 43 secoes vigentes em 11 documentos):

| doc_id | secao | status | tamanho_caracteres |
| :--- | :--- | :--- | ---: |
| FAQ-001 | Como peço reembolso? | vigente | 65 |
| FAQ-001 | Posso trabalhar remoto todos os dias? | vigente | 75 |
| FAQ-001 | Posso usar ferramentas de inteligência artificial no trabalho? | vigente | 124 |
| FAQ-001 | Quando recebo meus acessos? | vigente | 52 |
| FAQ-001 | Quando recebo o vale-refeição? | vigente | 49 |
| FAQ-001 | Quem é o meu buddy? | vigente | 73 |
| POL-001 | Objetivo | vigente | 94 |
| POL-001 | Primeira semana | vigente | 357 |
| POL-001 | Primeiro mês | vigente | 278 |

### Justificativa da coluna de particao

A coluna `status` foi escolhida como chave de particao pelo padrao de consulta do dominio: o assistente e as consultas operacionais acessam prioritariamente documentos com `status = 'vigente'`, mantendo politicas revogadas (como `POL-004`) armazenadas para auditoria sem contamina-las no consumo padrao. Mesmo no corpus sintetico pequeno (12 documentos e 46 secoes), o filtro `WHERE status = 'vigente'` reduziu os dados varridos em `0.79 KB` (`13,76%`) ao evitar a leitura do arquivo da particao `status=revogada/`. Alem disso, `status` possui baixa cardinalidade (`vigente` e `revogada`), evitando o problema de excesso de pequenos arquivos que ocorreria ao particionar por uma coluna de alta cardinalidade como `doc_id`. Em um cenario com grande historico de politicas substituidas ao longo dos anos, a poda de particao tende a gerar economia proporcionalmente maior em bytes varridos e custo no Athena.

---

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