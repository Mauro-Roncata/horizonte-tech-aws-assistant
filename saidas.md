# Evidencias - Desafio 1 (Fase 2)

## Parte 0: Setup

### Bucket S3 e prefixos (zonas)
- Conta AWS: `839937205416`
- Regiao: `us-east-1` (Estados Unidos - Norte da Virginia)
- Bucket: `horizonte-tech-datalake-839937205416`
- Prefixos criados: `raw/`, `trusted/`, `refined/`
- Configuracoes do bucket: tipo General purpose (Global namespace), ACLs desabilitadas (Object Ownership), Block all public access ativado, versionamento desabilitado, criptografia padrao SSE-S3 e classe de armazenamento Standard.

### Role e politica IAM minima
- Role IAM: `horizonte-role-lambda-ingestao`
- Entidade confiavel (Trust Policy): servico `lambda.amazonaws.com`
- Politica gerenciada pelo cliente anexada: `horizonte-policy-lambda-ingestao`
- Arquivo no repositorio: `infra/iam-policy-lambda-ingestao.json`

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
- `logs:CreateLogGroup` em `arn:aws:logs:us-east-1:839937205416:log-group:/aws/lambda/horizonte-ingestao-raw`: permite a funcao Lambda criar exclusivamente o seu proprio grupo de logs no CloudWatch na primeira execucao.
- `logs:CreateLogStream` e `logs:PutLogEvents` em `arn:aws:logs:us-east-1:839937205416:log-group:/aws/lambda/horizonte-ingestao-raw:*`: permitem criar streams e gravar os registros de metadados e status de execucao apenas dentro do log group da funcao.
- `s3:GetObject` em `arn:aws:s3:::horizonte-tech-datalake-839937205416/raw/*`: concede somente leitura dos objetos enviados a zona `raw/`, sem autorizar escrita, listagem ampla do bucket ou exclusao.
- `s3:GetObject` e `s3:PutObject` em `arn:aws:s3:::horizonte-tech-datalake-839937205416/trusted/controle_ingestao/*`: permitem consultar e gravar o manifesto de controle de idempotencia em um prefixo isolado da zona `trusted/`, sem permitir escrita em `raw/` ou `refined/` e sem conceder `s3:DeleteObject`.

### Resultado do teste de acesso negado
- Funcao executada: `horizonte-ingestao-raw` (runtime Python 3.15, role `horizonte-role-lambda-ingestao`).
- Acoes fora da politica testadas:
  1. `s3:PutObject` em `refined/teste-acesso-negado.txt`
  2. `s3:DeleteObject` em `raw/teste-acesso-negado.txt`
- Estado obtido: ambas as tentativas foram bloqueadas pela AWS com erro `AccessDenied` (HTTP `403`), confirmando que a politica impede escrita fora do prefixo autorizado e qualquer exclusao de objetos.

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
- Bucket de origem: `horizonte-tech-datalake-839937205416` (`us-east-1`)
- Tipo de evento configurado: `s3:ObjectCreated:*` (`All object create events`)
- Filtro de prefixo: `raw/` (sem filtro de sufixo, para capturar `.csv` e `.md`)
- Destino: funcao AWS Lambda `horizonte-ingestao-raw` (runtime Python 3.15, memoria 128 MB, timeout 15 s, role `horizonte-role-lambda-ingestao`)
- Estrategia de idempotencia: escrita condicional atomica no S3 (`IfNoneMatch="*"`) de um manifesto JSON por arquivo em `trusted/controle_ingestao/` com hash `SHA-256` do conteudo. Em caso de `PreconditionFailed`, a funcao compara o hash atual com o manifesto ja salvo e ignora o reprocessamento sem duplicar nem sobrescrever registros.
- Log group no CloudWatch: `/aws/lambda/horizonte-ingestao-raw`
- Arquivos no repositorio: `src/lambda_ingestao_raw.py` e `infra/s3-trigger-config.json`

### Carga inicial dos 13 arquivos na zona raw/
- Arquivos enviados: `metadados.csv` e os 12 documentos `.md` do corpus da Horizonte Tech (incluindo `POL-004_home_office_v1_REVOGADA.md`, preservando a zona `raw/` fiel a origem).
- Periodo da execucao no CloudWatch: `2026-12-28T19:17:09.030Z` a `2026-12-28T19:17:13.180Z` (`16:17:09` a `16:17:14` em `UTC-03:00`).
- Resultado observado: 13 registros com `"status_processamento": "INGESTAO_NOVA"` e `"duplicado": false`, gerando exatamente 13 manifestos `.json` em `trusted/controle_ingestao/`.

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
- Acao executada: reenvio dos 13 arquivos originais para `raw/` em `2026-12-28T19:32:58Z` a `2026-12-28T19:33:03Z` (`16:32:58` a `16:33:03` em `UTC-03:00`), com o mesmo nome e conteudo.
- Resultado observado no CloudWatch: todos os 13 arquivos retornaram `"status_processamento": "REPROCESSAMENTO_IDEMPOTENTE_IGNORADO"` e `"duplicado": true`, preservando o campo `ingestao_original_utc` da primeira carga.
- Confirmacao no S3: a pasta `trusted/controle_ingestao/` manteve exatamente 13 objetos `.json` e preservou os horarios de `Last modified` da carga original (`16:17:09` a `16:17:14` em `UTC-03:00`), comprovando que o reenvio nao duplicou nem sobrescreveu os manifestos.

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