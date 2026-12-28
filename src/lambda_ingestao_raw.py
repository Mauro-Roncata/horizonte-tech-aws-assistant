import hashlib
import json
import os
import urllib.parse
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

s3 = boto3.client("s3")
PREFIXO_CONTROLE = "trusted/controle_ingestao"


def gerar_chave_manifesto(chave_origem: str) -> str:
    chave_relativa = (
        chave_origem[len("raw/"):] if chave_origem.startswith("raw/") else chave_origem
    )
    id_seguro = chave_relativa.replace("/", "__")
    return f"{PREFIXO_CONTROLE}/{id_seguro}.json"


def processar_registro(record: dict) -> dict:
    bucket = record["s3"]["bucket"]["name"]
    chave_origem = urllib.parse.unquote_plus(record["s3"]["object"]["key"])

    # Ignora eventos gerados pela criacao de pastas vazias no console
    if chave_origem.endswith("/"):
        return {
            "status_processamento": "IGNORADO_PREFIXO",
            "chave_origem": chave_origem,
        }

    objeto = s3.get_object(Bucket=bucket, Key=chave_origem)
    conteudo = objeto["Body"].read()
    tamanho_bytes = len(conteudo)
    sha256 = hashlib.sha256(conteudo).hexdigest()

    etag = record["s3"]["object"].get("eTag", "").strip('"')
    data_hora_evento = record.get("eventTime", "")
    data_hora_execucao = datetime.now(timezone.utc).isoformat()
    nome_arquivo = os.path.basename(chave_origem)
    chave_manifesto = gerar_chave_manifesto(chave_origem)

    manifesto = {
        "bucket": bucket,
        "chave_origem": chave_origem,
        "nome_arquivo": nome_arquivo,
        "tamanho_bytes": tamanho_bytes,
        "etag": etag,
        "sha256": sha256,
        "data_hora_evento": data_hora_evento,
        "data_hora_ingestao_utc": data_hora_execucao,
    }

    try:
        # Escrita condicional atomica: cria apenas se o manifesto ainda nao existir
        s3.put_object(
            Bucket=bucket,
            Key=chave_manifesto,
            Body=json.dumps(manifesto, ensure_ascii=False, indent=2).encode("utf-8"),
            ContentType="application/json",
            IfNoneMatch="*",
        )
        return {
            "status_processamento": "INGESTAO_NOVA",
            "duplicado": False,
            "arquivo": nome_arquivo,
            "chave_origem": chave_origem,
            "tamanho_bytes": tamanho_bytes,
            "sha256": sha256,
            "data_hora_evento": data_hora_evento,
            "manifesto": chave_manifesto,
        }

    except ClientError as erro:
        if erro.response["Error"]["Code"] != "PreconditionFailed":
            raise

        manifesto_existente = json.loads(
            s3.get_object(Bucket=bucket, Key=chave_manifesto)["Body"]
            .read()
            .decode("utf-8")
        )

        if manifesto_existente.get("sha256") == sha256:
            return {
                "status_processamento": "REPROCESSAMENTO_IDEMPOTENTE_IGNORADO",
                "duplicado": True,
                "arquivo": nome_arquivo,
                "chave_origem": chave_origem,
                "tamanho_bytes": tamanho_bytes,
                "sha256": sha256,
                "data_hora_evento": data_hora_evento,
                "ingestao_original_utc": manifesto_existente.get(
                    "data_hora_ingestao_utc"
                ),
                "manifesto": chave_manifesto,
            }

        s3.put_object(
            Bucket=bucket,
            Key=chave_manifesto,
            Body=json.dumps(manifesto, ensure_ascii=False, indent=2).encode("utf-8"),
            ContentType="application/json",
        )
        return {
            "status_processamento": "CONTEUDO_ATUALIZADO",
            "duplicado": False,
            "arquivo": nome_arquivo,
            "chave_origem": chave_origem,
            "tamanho_bytes": tamanho_bytes,
            "sha256_anterior": manifesto_existente.get("sha256"),
            "sha256_novo": sha256,
            "data_hora_evento": data_hora_evento,
            "manifesto": chave_manifesto,
        }


def lambda_handler(event, context):
    resultados = []
    for record in event.get("Records", []):
        resultado = processar_registro(record)
        print(json.dumps(resultado, ensure_ascii=False))
        resultados.append(resultado)

    return {"statusCode": 200, "body": resultados}