# Horizonte Tech - Do Dado ao Assistente na Nuvem (AWS)

Migracao do pipeline de politicas internas e do assistente de perguntas e respostas da empresa ficticia **Horizonte Tech** para uma arquitetura serverless na AWS (regiao `us-east-1`), com Data Lake em zonas (`raw/`, `trusted/`, `refined/`), ingestao idempotente por evento, catalogo no AWS Glue, consultas no Amazon Athena, auditoria de qualidade e geracao de respostas via Amazon Bedrock.

Todas as evidencias em texto das Partes 0 a 5 estao documentadas em `saidas.md`.

## Estrutura do repositorio

```text
.
├── README.md                              # Decisoes tecnicas,custos e uso de IA
├── saidas.md                              # Evidencias em texto das Partes 0 a 5
├── reflexao.md                            # Reflexao por escrito sobre o desafio
├── perguntas_gabarito.csv                 # 10 perguntas do gabarito para avaliacao
├── infra/
│   ├── iam-policy-lambda-ingestao.json    # Politica IAM minima da funcao Lambda
│   └── s3-trigger-config.json             # Configuracao do evento S3 em raw/
├── sql/
│   ├── 01_documentos_por_area_status.sql  # Contagem por area responsavel e status
│   ├── 02_join_documentos_chunks_vigentes.sql # JOIN documentos + chunks vigentes
│   └── 03_comparativo_particao_chunks.sql # Comparativo sem filtro vs WHERE status='vigente'
└── src/
    ├── lambda_ingestao_raw.py             # Funcao Lambda de ingestao idempotente
    ├── etl_raw_to_trusted.py              # ETL raw -> trusted em Parquet particionado
    ├── qualidade_reconciliacao.py         # Auditoria de qualidade e reconciliacao raw x trusted
    ├── main.py                            # Orquestrador do assistente (leitura S3 + comparativo)
    └── core/
        ├── data_loader.py                 # Leitura de metadados.csv e corpus direto do S3
        ├── chunking.py                    # Fatiamento por secoes Markdown
        ├── indexing.py                    # Indice TF-IDF
        ├── search.py                      # Funcao buscar() e regra de vigencia 
        ├── responder.py                   # Modos extrativo e gerado (Amazon Bedrock)
        └── evaluation.py                  # Comparativo das 10 perguntas (latencia, tokens, custo)
```

## Decisoes de arquitetura e trade-offs

1. **Menor privilegio na politica IAM (`infra/iam-policy-lambda-ingestao.json`):**
   * *Decisao:* restringir a role `horizonte-role-lambda-ingestao` a `s3:GetObject` apenas em `raw/*`, `s3:GetObject`/`s3:PutObject` apenas em `trusted/controle_ingestao/*` e escrita de logs apenas no log group da propria funcao, sem `s3:DeleteObject` nem `s3:ListBucket` amplo.
   * *Trade-off:* exige mais cuidado na configuracao inicial e na separacao de prefixos, mas reduz drasticamente a superficie de impacto em caso de erro de codigo ou comprometimento da funcao (validado com teste real de `AccessDenied` HTTP 403).

2. **Idempotencia por escrita condicional atomica no S3 (`IfNoneMatch="*"`):**
   * *Decisao:* gravar um manifesto JSON com hash `SHA-256` por arquivo em `trusted/controle_ingestao/` usando condicao atomica `IfNoneMatch="*"`.
   * *Trade-off:* evita provisionar e pagar por um banco de controle separado (como DynamoDB) para um volume pequeno de documentos, mantendo garantia forte contra duplicacao em reenvios ou entregas repetidas de eventos S3.

3. **ETL `raw -> trusted` em Python local (`src/etl_raw_to_trusted.py`) em vez de AWS Glue Job:**
   * *Decisao:* transformar `metadados.csv` e os 12 arquivos `.md` em Parquet (`pyarrow`) via script Python local conectado ao S3, usando o AWS Glue apenas para catalogacao (1 execucao de Crawler sob demanda).
   * *Trade-off:* economiza o custo minimo de DPUs de um Glue Job e acelera o desenvolvimento para 12 documentos. Em contrapartida, perde execucao distribuida e orquestracao nativa na nuvem, o que precisaria ser migrado para Glue Job ou Lambda caso o volume crescesse para gigabytes.

4. **Particionamento da tabela `chunks` pela coluna `status`:**
   * *Decisao:* gravar `chunks.parquet` nos prefixos Hive `status=vigente/` e `status=revogada/`, removendo a coluna `status` de dentro do arquivo Parquet para evitar duplicidade no catalogo.
   * *Trade-off:* alinha o layout fisico ao padrao de consulta dominante (`WHERE status = 'vigente'`), reduzindo os dados varridos no Athena mesmo em um corpus pequeno, e evita excesso de pequenos arquivos por ter baixa cardinalidade. Nao acelera consultas filtradas exclusivamente por `area_responsavel` ou `doc_id`.

5. **Correcao de schema (`vigencia_inicio`) direto no Glue Data Catalog sem reexecutar Crawler:**
   * *Decisao:* apos a auditoria de qualidade detectar `vigencia_inicio` como `string`, o ETL passou a gravar `pa.date32()` e o tipo da coluna foi atualizado manualmente no catalogo.
   * *Trade-off:* custo zero de Crawler, mas exige disciplina operacional para manter o schema fisico Parquet sincronizado com o catalogo.

6. **Modelo `amazon.nova-micro-v1:0` no Amazon Bedrock com preservacao do threshold `0.30`:**
   * *Decisao:* usar a API `converse` com `amazon.nova-micro-v1:0` (`temperature=0.0`, `maxTokens=250`), mantendo `buscar()` intacta e bloqueando chamadas ao modelo quando `score < 0.30`.
   * *Trade-off:* oferece excelente relacao custo-beneficio (`US$ 0,000112` para 9 perguntas) e 100% de fidelidade ao trecho recuperado, ao custo de elevar a latencia media de `4.51 ms` (extrativa) para `472.56 ms` (gerada). Bloquear perguntas abaixo do threshold (`P10`) zera custo e latencia de LLM em consultas fora de escopo e elimina risco de alucinacao.

## Custo estimado e controle operacional

* **Estimativa mensal (regiao `us-east-1`, sem Free Tier):** **US$ 0,70/mes** (~US$ 8,45/ano), cobrindo S3 Standard (`US$ 0,032`), Lambda (`US$ 0,001`), Glue Crawler sob demanda 4x/mes (`US$ 0,587`), Athena (`US$ 0,005`), Bedrock Nova Micro para 2.000 perguntas/mes (`US$ 0,027`) e CloudWatch Logs (`US$ 0,053`).
* **Principal ofensor de custo:** o Glue Crawler representa `83,3%` do valor estimado, justificando sua execucao estritamente sob demanda.
* **Gasto real no laboratorio:** `US$ 0,54` no mes no painel AWS Cost Management (`US$ 0,42` de AWS Config da conta-matriz, `US$ 0,06` de impostos, `US$ 0,05` de AWS Glue e `< US$ 0,01` entre S3, Athena e Bedrock).
* **Limpeza:** todos os recursos criados para o desafio (Glue, S3, Lambda, IAM e CloudWatch Logs) foram removidos ao final da Parte 5.

## Como executar (ambiente reproduzivel)

Com credenciais AWS validas em `us-east-1` e o bucket `raw/` populado:

```bash
python -m venv .venv
source .venv/bin/activate
pip install boto3 pandas pyarrow scikit-learn
python src/etl_raw_to_trusted.py
python src/qualidade_reconciliacao.py
python src/main.py
```

## Como usei IA

Ferramenta utilizada: assistente de IA, atuando como apoio tecnico na revisao de arquitetura, geracao de rascunhos de scripts e organizacao das evidencias.

* **Parte 0 (Setup e IAM):** pedi apoio para estruturar a politica IAM minima e o script de teste de `AccessDenied`. Validei implantando a politica real no IAM, executando a funcao Lambda na AWS e conferindo os retornos HTTP `403` no CloudWatch.
* **Parte 1 (Ingestao por evento):** pedi apoio para implementar a idempotencia com `IfNoneMatch="*"` e `SHA-256`. Validei enviando os 13 arquivos duas vezes para `raw/` e verificando no CloudWatch os status `INGESTAO_NOVA` e `REPROCESSAMENTO_IDEMPOTENTE_IGNORADO`, alem da preservacao dos timestamps em `trusted/controle_ingestao/`.
* **Parte 2 (Catalogo e consultas):** pedi apoio para escrever o ETL Parquet particionado por `status` e as 3 consultas SQL. Validei executando o script, rodando o Glue Crawler, conferindo o `DESCRIBE` das tabelas e executando todas as queries no Amazon Athena v3.
* **Parte 3 (Qualidade e reconciliacao):** pedi apoio para montar o script de auditoria das 4 verificacoes e reconciliacao `raw` x `trusted`. Validei executando o script antes e depois da correcao de `vigencia_inicio` e testando filtro `DATE` diretamente no Athena.
* **Parte 4 (Assistente no Bedrock):** pedi apoio para adaptar `data_loader.py`, `responder.py`, `evaluation.py` e `main.py` mantendo `search.py` intacto. Validei testando primeiro a disponibilidade do modelo `amazon.nova-micro-v1:0`, executando as 10 perguntas do gabarito e comparando manualmente a fidelidade de cada resposta gerada contra a fonte.
* **Parte 5 (Custo e encerramento):** pedi apoio para consolidar as premissas de custo mensal com base nas tarifas oficiais em `us-east-1`, revisar a aderencia a rubrica e estruturar o passo a passo de limpeza segura dos recursos. Validei conferindo o painel real de custos da conta (`US$ 0,54`) e executando manualmente a exclusao de cada recurso criado no console AWS.

### Sugestao da IA aceita

* **Executar o ETL `raw -> trusted` em Python local (`src/etl_raw_to_trusted.py`) e corrigir o tipo de `vigencia_inicio` direto no Glue Data Catalog sem rodar o Crawler novamente:** aceitei porque eliminou custos desnecessarios de Glue Job e de reexecucao de Crawler, mantendo o gasto direto do laboratorio em poucos centavos e preservando a integridade do schema validada no Athena.

### Sugestoes da IA rejeitadas

Na transição para a Parte 4, a IA assumiu que o assistente deveria consumir os arquivos Parquet da zona trusted/ e sugeriu criar um script novo do zero (src/assistente_datalake.py). Rejeitei essa abordagem porque ela divergia dos requisitos do desafio, que exigiam migrar o assistente original do Bootcamp mantendo a função buscar(), ler o metadados.csv e o corpus em Markdown direto do bucket S3 e alterar apenas a responder() para gerar respostas com o Amazon Bedrock.