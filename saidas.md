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