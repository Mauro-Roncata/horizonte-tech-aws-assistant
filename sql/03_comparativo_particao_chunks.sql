-- 3A
SELECT
    doc_id,
    secao,
    status,
    LENGTH(texto) AS tamanho_caracteres
FROM horizonte_tech_db.chunks
ORDER BY doc_id, secao;

-- 3B
SELECT
    doc_id,
    secao,
    status,
    LENGTH(texto) AS tamanho_caracteres
FROM horizonte_tech_db.chunks
WHERE status = 'vigente'
ORDER BY doc_id, secao;