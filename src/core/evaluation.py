from core.responder import (
    MODELO_BEDROCK,
    PRECO_INPUT_POR_1M_USD,
    PRECO_OUTPUT_POR_1M_USD,
    THRESHOLD_ESCOLHIDO,
    responder,
)


def executar_comparativo_parte4(
    df_perguntas,
    df_chunks,
    vetorizador,
    matriz_tfidf,
    caminho_preview,
):
    saidas_extrativas = []
    saidas_geradas = []
    linhas_tabela = []

    total_lat_ext = 0.0
    total_lat_ger = 0.0
    total_in_tokens = 0
    total_out_tokens = 0
    total_custo_usd = 0.0
    chamadas_bedrock = 0
    p10_ok = False

    for _, linha in df_perguntas.iterrows():
        p_id = str(linha["pergunta_id"]).strip()
        pergunta = str(linha["pergunta"]).strip()
        doc_esperado = str(linha["doc_esperado"]).strip()

        print(f"Executando {p_id}: {pergunta}")

        saida_ext, m_ext = responder(
            pergunta,
            df_chunks,
            vetorizador,
            matriz_tfidf,
            modo="extrativa",
            retornar_metricas=True,
        )

        saida_ger, m_ger = responder(
            pergunta,
            df_chunks,
            vetorizador,
            matriz_tfidf,
            modo="gerada",
            retornar_metricas=True,
        )

        saidas_extrativas.append((p_id, saida_ext))
        saidas_geradas.append((p_id, saida_ger))

        total_lat_ext += m_ext["latencia_ms"]
        total_lat_ger += m_ger["latencia_ms"]
        total_in_tokens += m_ger["input_tokens"]
        total_out_tokens += m_ger["output_tokens"]
        total_custo_usd += m_ger["custo_usd"]
        if m_ger["chamou_modelo"]:
            chamadas_bedrock += 1

        if p_id == "P10":
            p10_ok = (m_ger["status"] == "nao_encontrado") and (not m_ger["chamou_modelo"])

        linhas_tabela.append(
            {
                "pergunta_id": p_id,
                "doc_esperado": doc_esperado,
                "doc_retornado": m_ger["doc_id"],
                "score": f"{m_ger['score']:.2f}",
                "status_extrativa": m_ext["status"],
                "status_gerada": m_ger["status"],
                "chamou_bedrock": "Sim" if m_ger["chamou_modelo"] else "Nao",
                "latencia_ext_ms": f"{m_ext['latencia_ms']:.2f}",
                "latencia_ger_ms": f"{m_ger['latencia_ms']:.2f}",
                "tokens_in": m_ger["input_tokens"],
                "tokens_out": m_ger["output_tokens"],
                "custo_usd": f"{m_ger['custo_usd']:.6f}",
            }
        )

    qtd = len(linhas_tabela)
    media_lat_ext = total_lat_ext / qtd if qtd else 0.0
    media_lat_ger = total_lat_ger / qtd if qtd else 0.0

    # Monta arquivo de prévia para revisão da fidelidade antes de consolidar no saidas.md
    partes = []
    partes.append("# Previa Parte 4: Assistente no Amazon Bedrock\n\n")
    partes.append(f"- Modelo Bedrock: `{MODELO_BEDROCK}` (`us-east-1`)\n")
    partes.append(f"- Threshold mantido: `{THRESHOLD_ESCOLHIDO}`\n")
    partes.append(
        f"- Preco de referencia: US$ {PRECO_INPUT_POR_1M_USD}/1M tokens entrada | "
        f"US$ {PRECO_OUTPUT_POR_1M_USD}/1M tokens saida\n"
    )
    partes.append(f"- Chamadas ao Bedrock realizadas: `{chamadas_bedrock}` de `{qtd}` perguntas\n")
    partes.append(
        f"- Tokens acumulados (gerada): `{total_in_tokens}` entrada + "
        f"`{total_out_tokens}` saida = `{total_in_tokens + total_out_tokens}` total\n"
    )
    partes.append(f"- Custo total estimado (gerada): `US$ {total_custo_usd:.6f}`\n")
    partes.append(
        f"- Latencia media: `{media_lat_ext:.2f} ms` (extrativa) vs `{media_lat_ger:.2f} ms` (gerada)\n"
    )
    partes.append(
        f"- Validacao P10 (STATUS nao_encontrado sem chamar Bedrock): "
        f"`{'APROVADA' if p10_ok else 'FALHOU'}`\n\n"
    )

    partes.append("## Tabela comparativa preliminar (revisar fidelidade)\n\n")
    partes.append(
        "| pergunta_id | doc_esperado | doc_retornado | score | status_ext | status_ger | "
        "chamou_bedrock | lat_ext_ms | lat_ger_ms | tokens_in | tokens_out | custo_usd |\n"
    )
    partes.append("| :--- | :--- | :--- | ---: | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |\n")
    for r in linhas_tabela:
        partes.append(
            f"| {r['pergunta_id']} | {r['doc_esperado']} | {r['doc_retornado']} | "
            f"{r['score']} | {r['status_extrativa']} | {r['status_gerada']} | "
            f"{r['chamou_bedrock']} | {r['latencia_ext_ms']} | {r['latencia_ger_ms']} | "
            f"{r['tokens_in']} | {r['tokens_out']} | {r['custo_usd']} |\n"
        )

    partes.append("\n## Saidas das 10 perguntas - Versao Extrativa\n\n")
    for p_id, texto in saidas_extrativas:
        partes.append(f"### {p_id} (Extrativa)\n```text\n{texto}```\n\n")

    partes.append("## Saidas das 10 perguntas - Versao Gerada (Bedrock)\n\n")
    for p_id, texto in saidas_geradas:
        partes.append(f"### {p_id} (Gerada)\n```text\n{texto}```\n\n")

    with open(caminho_preview, "w", encoding="utf-8") as arq:
        arq.write("".join(partes))

    print("\n--- Resumo Parte 4 ---")
    print(f"Chamadas ao Bedrock: {chamadas_bedrock}/{qtd}")
    print(f"Tokens totais: {total_in_tokens} in / {total_out_tokens} out")
    print(f"Custo total estimado: US$ {total_custo_usd:.6f}")
    print(f"Latencia media -> Extrativa: {media_lat_ext:.2f} ms | Gerada: {media_lat_ger:.2f} ms")
    print(f"Validacao P10 (nao_encontrado sem chamar modelo): {'APROVADA' if p10_ok else 'FALHOU'}")
    print(f"Previa salva em: {caminho_preview} (saidas.md nao foi alterado)")