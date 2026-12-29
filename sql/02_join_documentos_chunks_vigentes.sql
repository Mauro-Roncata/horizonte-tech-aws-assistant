SELECT
    d.doc_id,
    d.titulo,
    d.area_responsavel,
    c.status,
    COUNT(c.secao) AS total_secoes
FROM horizonte_tech_db.chunks c
INNER JOIN horizonte_tech_db.documentos d
    ON c.doc_id = d.doc_id
WHERE c.status = 'vigente'
GROUP BY d.doc_id, d.titulo, d.area_responsavel, c.status
ORDER BY d.doc_id;