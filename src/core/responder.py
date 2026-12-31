import time
import boto3
from core.search import buscar

# Threshold mantido da Fase 1 (Bootcamp)
THRESHOLD_ESCOLHIDO = 0.30

# Configuração do Amazon Bedrock (us-east-1)
MODELO_BEDROCK = "amazon.nova-micro-v1:0"
REGIAO_AWS = "us-east-1"

# Preços de referência On-Demand do Amazon Nova Micro em us-east-1 (US$ por 1 milhão de tokens)
PRECO_INPUT_POR_1M_USD = 0.035
PRECO_OUTPUT_POR_1M_USD = 0.140

_bedrock_client = None


def _obter_cliente_bedrock():
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = boto3.client("bedrock-runtime", region_name=REGIAO_AWS)
    return _bedrock_client


def _calcular_custo_usd(input_tokens, output_tokens):
    custo_in = (input_tokens / 1_000_000) * PRECO_INPUT_POR_1M_USD
    custo_out = (output_tokens / 1_000_000) * PRECO_OUTPUT_POR_1M_USD
    return custo_in + custo_out


def gerar_resposta_bedrock(pergunta, chunk, model_id=MODELO_BEDROCK):
    """
    Gera resposta em português usando exclusivamente o chunk recuperado.
    """
    client = _obter_cliente_bedrock()

    prompt_sistema = (
        "Você é o assistente interno de políticas da Horizonte Tech. "
        "Responda à pergunta do colaborador em português usando EXCLUSIVAMENTE as informações "
        "presentes no trecho de política fornecido. "
        "Regras obrigatórias: "
        "1) Não invente prazos, valores, procedimentos ou regras que não estejam no trecho. "
        "2) Se o trecho não responder totalmente à pergunta, informe apenas o que consta no trecho sem extrapolar. "
        "3) Responda de forma clara, direta e acessível em um único parágrafo de texto simples, sem markdown, listas ou emojis."
    )

    prompt_usuario = (
        f"Documento: {chunk['doc_id']} - {chunk['titulo']}\n"
        f"Seção: {chunk['secao']}\n"
        f"Trecho da política vigente:\n{chunk['texto']}\n\n"
        f"Pergunta do colaborador: {pergunta}"
    )

    resposta_api = client.converse(
        modelId=model_id,
        system=[{"text": prompt_sistema}],
        messages=[{"role": "user", "content": [{"text": prompt_usuario}]}],
        inferenceConfig={
            "temperature": 0.0,
            "maxTokens": 250,
        },
    )

    texto_gerado = resposta_api["output"]["message"]["content"][0]["text"]
    texto_limpo = " ".join(texto_gerado.split())
    usage = resposta_api.get("usage", {})

    return texto_limpo, {
        "input_tokens": int(usage.get("inputTokens", 0)),
        "output_tokens": int(usage.get("outputTokens", 0)),
        "total_tokens": int(usage.get("totalTokens", 0)),
    }


def montar_saida_acessivel(pergunta, chunk, score, resposta_customizada=None):
    texto_saida = f"PERGUNTA: {pergunta}\n"

    if chunk is not None:
        resposta = resposta_customizada if resposta_customizada is not None else chunk["texto"]
        texto_saida += f"RESPOSTA: {resposta}\n"
        texto_saida += f"FONTE: {chunk['doc_id']} | {chunk['titulo']} | Seção: {chunk['secao']}\n"
        texto_saida += f"SCORE: {score:.2f}\n"
        texto_saida += "STATUS: encontrado\n"
    else:
        texto_saida += "RESPOSTA: Não encontrei essa informação nas políticas vigentes. Procure a área de Pessoas e Cultura.\n"
        texto_saida += "FONTE: nenhuma\n"
        texto_saida += f"SCORE: {score:.2f}\n"
        texto_saida += "STATUS: nao_encontrado\n"

    return texto_saida


def responder(
    pergunta,
    df_chunks,
    vetorizador,
    matriz_tfidf,
    modo="gerada",
    model_id=MODELO_BEDROCK,
    retornar_metricas=False,
):
    """
    Recupera o melhor chunk via buscar() e retorna a resposta no formato acessível.
    - modo='extrativa': devolve o trecho recuperado sem chamar o Bedrock.
    - modo='gerada': gera a resposta via Amazon Bedrock a partir do trecho recuperado.
    Abaixo do threshold, não chama o modelo e devolve STATUS: nao_encontrado.
    """
    inicio = time.perf_counter()

    resultados = buscar(pergunta, df_chunks, vetorizador, matriz_tfidf, k=1)

    if not resultados:
        latencia_ms = (time.perf_counter() - inicio) * 1000
        saida = montar_saida_acessivel(pergunta, None, 0.0)
        metricas = {
            "modo": modo,
            "doc_id": "nenhum",
            "secao": "-",
            "score": 0.0,
            "status": "nao_encontrado",
            "chamou_modelo": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "custo_usd": 0.0,
            "latencia_ms": latencia_ms,
        }
        return (saida, metricas) if retornar_metricas else saida

    melhor_resultado = resultados[0]
    score = float(melhor_resultado["score"])

    if score < THRESHOLD_ESCOLHIDO:
        latencia_ms = (time.perf_counter() - inicio) * 1000
        saida = montar_saida_acessivel(pergunta, None, score)
        metricas = {
            "modo": modo,
            "doc_id": "nenhum",
            "secao": "-",
            "score": score,
            "status": "nao_encontrado",
            "chamou_modelo": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "custo_usd": 0.0,
            "latencia_ms": latencia_ms,
        }
        return (saida, metricas) if retornar_metricas else saida

    if modo == "extrativa":
        saida = montar_saida_acessivel(pergunta, melhor_resultado, score)
        latencia_ms = (time.perf_counter() - inicio) * 1000
        metricas = {
            "modo": modo,
            "doc_id": melhor_resultado["doc_id"],
            "secao": melhor_resultado["secao"],
            "score": score,
            "status": "encontrado",
            "chamou_modelo": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "custo_usd": 0.0,
            "latencia_ms": latencia_ms,
        }
        return (saida, metricas) if retornar_metricas else saida

    if modo == "gerada":
        texto_gerado, usage = gerar_resposta_bedrock(
            pergunta, melhor_resultado, model_id=model_id
        )
        saida = montar_saida_acessivel(
            pergunta, melhor_resultado, score, resposta_customizada=texto_gerado
        )
        latencia_ms = (time.perf_counter() - inicio) * 1000
        custo_usd = _calcular_custo_usd(usage["input_tokens"], usage["output_tokens"])
        metricas = {
            "modo": modo,
            "doc_id": melhor_resultado["doc_id"],
            "secao": melhor_resultado["secao"],
            "score": score,
            "status": "encontrado",
            "chamou_modelo": True,
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "total_tokens": usage["total_tokens"],
            "custo_usd": custo_usd,
            "latencia_ms": latencia_ms,
        }
        return (saida, metricas) if retornar_metricas else saida

    raise ValueError(f"Modo inválido: {modo}. Use 'extrativa' ou 'gerada'.")