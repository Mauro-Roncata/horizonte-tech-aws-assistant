SELECT
    area_responsavel,
    status,
    COUNT(*) AS total_documentos
FROM horizonte_tech_db.documentos
GROUP BY area_responsavel, status
ORDER BY total_documentos DESC, area_responsavel;