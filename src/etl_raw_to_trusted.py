import io
import re
import boto3
import pandas as pd

BUCKET = "horizonte-tech-datalake-839937205416"
PREFIXO_RAW = "raw"
PREFIXO_TRUSTED_DOCS = "trusted/documentos"
PREFIXO_TRUSTED_CHUNKS = "trusted/chunks"

s3 = boto3.client("s3", region_name="us-east-1")


def ler_objeto_s3(chave: str) -> bytes:
    resposta = s3.get_object(Bucket=BUCKET, Key=chave)
    return resposta["Body"].read()


def extrair_secoes_markdown(conteudo_md: str) -> list[tuple[str, str]]:
    """
    Divide o documento Markdown pelas secoes de nivel 2 (## Titulo da secao),
    ignorando o cabecalho principal (# Titulo) antes da primeira secao.
    """
    padrao = re.compile(r"^##\s+(.+)$", re.MULTILINE)
    matches = list(padrao.finditer(conteudo_md))

    secoes = []
    for i, match in enumerate(matches):
        titulo_secao = match.group(1).strip()
        inicio_texto = match.end()
        fim_texto = matches[i + 1].start() if i + 1 < len(matches) else len(conteudo_md)
        texto_secao = conteudo_md[inicio_texto:fim_texto].strip()
        secoes.append((titulo_secao, texto_secao))

    return secoes


def gravar_parquet_s3(df: pd.DataFrame, chave: str) -> int:
    buffer = io.BytesIO()
    df.to_parquet(buffer, index=False, engine="pyarrow")
    dados = buffer.getvalue()
    s3.put_object(
        Bucket=BUCKET,
        Key=chave,
        Body=dados,
        ContentType="application/octet-stream",
    )
    return len(dados)


def main():
    print("1. Lendo raw/metadados.csv do S3...")
    csv_bytes = ler_objeto_s3(f"{PREFIXO_RAW}/metadados.csv")
    df_docs = pd.read_csv(io.BytesIO(csv_bytes), dtype=str)

    # Limpa espacos acidentais nas extremidades mantendo os valores originais
    for col in df_docs.columns:
        df_docs[col] = df_docs[col].str.strip()

    print(f"Colunas de documentos ({len(df_docs.columns)}): {list(df_docs.columns)}")
    print(f"Total de documentos: {len(df_docs)}")
    print("Valores unicos de status:", df_docs["status"].value_counts(dropna=False).to_dict())
    print("-" * 60)

    print("2. Lendo documentos .md da zona raw e extraindo chunks...")
    registros_chunks = []

    for _, row in df_docs.iterrows():
        doc_id = row["doc_id"]
        status = row["status"]
        nome_arquivo = row["arquivo"]
        chave_md = f"{PREFIXO_RAW}/{nome_arquivo}"

        conteudo = ler_objeto_s3(chave_md).decode("utf-8")
        secoes = extrair_secoes_markdown(conteudo)
        print(f"  - {doc_id} ({nome_arquivo}) [{status}]: {len(secoes)} secoes")

        for secao, texto in secoes:
            registros_chunks.append(
                {
                    "doc_id": doc_id,
                    "secao": secao,
                    "texto": texto,
                    "status": status,
                }
            )

    df_chunks = pd.DataFrame(registros_chunks, columns=["doc_id", "secao", "texto", "status"])
    print("-" * 60)
    print(f"Total geral de chunks extraidos: {len(df_chunks)}")
    print("Chunks por status:", df_chunks["status"].value_counts(dropna=False).to_dict())
    print("-" * 60)

    print("3. Gravando tabela documentos em Parquet na zona trusted...")
    chave_docs = f"{PREFIXO_TRUSTED_DOCS}/documentos.parquet"
    bytes_docs = gravar_parquet_s3(df_docs, chave_docs)
    print(f"  Gravado: s3://{BUCKET}/{chave_docs} ({bytes_docs} bytes)")

    print("4. Gravando tabela chunks particionada por status em Parquet na zona trusted...")
    for status_val, grupo in df_chunks.groupby("status", dropna=False):
        # Remove a coluna 'status' de dentro do Parquet pois ela vira chave de particao Hive
        df_particao = grupo.drop(columns=["status"]).reset_index(drop=True)
        chave_particao = f"{PREFIXO_TRUSTED_CHUNKS}/status={status_val}/chunks.parquet"
        bytes_part = gravar_parquet_s3(df_particao, chave_particao)
        print(
            f"  Gravado: s3://{BUCKET}/{chave_particao} "
            f"({len(df_particao)} linhas, {bytes_part} bytes)"
        )

    print("\nETL raw -> trusted concluido com sucesso.")


if __name__ == "__main__":
    main()