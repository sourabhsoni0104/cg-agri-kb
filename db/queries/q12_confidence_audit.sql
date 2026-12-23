-- PROVENANCE (audit). Rows by fact table, confidence, method and source, so an
-- analysis can be re-run without the OCR / model rows and the difference reported.
SELECT t.fact_table, t.confidence, t.extraction_method, s.source_name, COUNT(*) AS row_count
FROM (
    SELECT 'procurement' AS fact_table, confidence, extraction_method, source_id FROM procurement
    UNION ALL SELECT 'storage', confidence, extraction_method, source_id FROM storage
    UNION ALL SELECT 'advisories', confidence, extraction_method, source_id FROM advisories
    UNION ALL SELECT 'prices', confidence, extraction_method, source_id FROM prices
    UNION ALL SELECT 'weather_observation', confidence, extraction_method, source_id FROM weather_observation
) t JOIN source s ON s.source_id = t.source_id
GROUP BY t.fact_table, t.confidence, t.extraction_method, s.source_name
ORDER BY t.fact_table, t.confidence;
