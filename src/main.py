import os
import pandas as pd
from core.chunking import criar_chunks
from core.data_loader import BUCKET_PADRAO, carregar_corpus, validar_status
from core.evaluation import executar_comparativo_parte4
from core.indexing import criar_indice_tfidf


def main():
    pasta_atual = os.path.dirname(os.path.abspath(__file__))
    pasta_raiz = os.path.dirname(pasta_atual)

    caminho_csv_perguntas = os.path.join(pasta_raiz, "perguntas_gabarito.csv")
    caminho_preview = os.path.join(pasta_raiz, "parte4_preview.md")

    print(f"1. Carregando corpus e metadados.csv do bucket S3 ({BUCKET_PADRAO}/raw/)...")
    df_corpus = carregar_corpus()
    validar_status(df_corpus)

    print("\n2. Gerando chunks por secao...")
    df_chunks = criar_chunks(df_corpus)
    print(f"Total de chunks gerados: {len(df_chunks)}")

    print("\n3. Criando indice TF-IDF...")
    vetorizador, matriz_tfidf = criar_indice_tfidf(df_chunks)
    print(f"Matriz TF-IDF: {matriz_tfidf.shape[0]} chunks x {matriz_tfidf.shape[1]} termos")

    print("\n4. Executando as 10 perguntas nas versoes extrativa e gerada (Bedrock)...")
    df_perguntas = pd.read_csv(caminho_csv_perguntas, encoding="utf-8")
    executar_comparativo_parte4(
        df_perguntas,
        df_chunks,
        vetorizador,
        matriz_tfidf,
        caminho_preview,
    )


if __name__ == "__main__":
    main()