-- PROVENANCE. Where does a support price figure come from? :rate (Rs per
-- quintal), :kms_year.
SELECT
    pr.kms_year, c.commodity_name, pr.variety, pr.declared_rate_per_quintal,
    d.document_name, d.document_url, pr.page_number, pr.evidence_text,
    pr.agent, pr.extraction_method, pr.confidence, r.model_name, r.adapter_path
FROM procurement pr
JOIN commodity c ON c.commodity_id = pr.commodity_id
LEFT JOIN document d ON d.document_id = pr.document_id
JOIN extraction_run r ON r.run_id = pr.extraction_run_id
WHERE pr.declared_rate_per_quintal = :rate AND pr.kms_year = :kms_year;
