import io
import boto3
import pandas as pd

BUCKET_PADRAO = "horizonte-tech-datalake-839937205416"
PREFIXO_RAW_PADRAO = "raw"
REGIAO_AWS = "us-east-1"


def carregar_corpus(
    bucket=BUCKET_PADRAO,
    prefixo_raw=PREFIXO_RAW_PADRAO,
    region_name=REGIAO_AWS,
):
    """
    Lê metadados.csv e os arquivos .md do corpus diretamente da zona raw/ no S3.
    """
    s3 = boto3.client("s3", region_name=region_name)

    chave_csv = f"{prefixo_raw}/metadados.csv"
    csv_bytes = s3.get_object(Bucket=bucket, Key=chave_csv)["Body"].read()
    df = pd.read_csv(io.BytesIO(csv_bytes), encoding="utf-8", dtype=str)

    for col in df.columns:
        df[col] = df[col].str.strip()

    textos = []
    num_palavras = []

    for _, linha in df.iterrows():
        nome_arquivo = linha["arquivo"]
        chave_md = f"{prefixo_raw}/{nome_arquivo}"
        conteudo_bytes = s3.get_object(Bucket=bucket, Key=chave_md)["Body"].read()
        texto = conteudo_bytes.decode("utf-8").replace("\r\n", "\n")

        textos.append(texto)
        num_palavras.append(len(texto.split()))

    df["texto"] = textos
    df["num_palavras"] = num_palavras

    return df


def validar_status(df):
    contagem = df["status"].value_counts()
    vigentes = contagem.get("vigente", 0)
    revogados = contagem.get("revogada", 0)

    print("\n--- Validação da carga do S3 ---")
    print(f"Total de documentos lidos do bucket: {len(df)}")
    print(f"Documentos vigentes: {vigentes} (Esperado: 11)")
    print(f"Documentos revogados: {revogados} (Esperado: 1)")