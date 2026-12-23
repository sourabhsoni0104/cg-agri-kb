-- PROVENANCE. Which source, document, page and table row did this figure come
-- from, which agent read it, how (OCR engines agreeing, model), in which run
-- and with which model? :district_code, :kms_year, :quantity_kind.
SELECT
    l.district_name,
    pr.kms_year,
    COALESCE(pr.quantity_mt, pr.declared_rate_per_quintal) AS value,
    COALESCE(pr.quantity_unit, pr.declared_rate_unit)      AS unit,
    s.source_name,
    d.document_name,
    d.document_url,
    d.sha256,
    pr.page_number,
    pr.row_index,
    pr.record_ref,
    pr.evidence_text,
    pr.agent,
    pr.extraction_method,
    pr.confidence,
    r.run_id,
    r.model_name,
    r.adapter_path,
    r.git_commit,
    d.collected_on
FROM procurement pr
JOIN location  l ON l.location_id  = pr.location_id
JOIN source    s ON s.source_id    = pr.source_id
LEFT JOIN document d ON d.document_id = pr.document_id
JOIN extraction_run r ON r.run_id = pr.extraction_run_id
WHERE l.district_code = :district_code AND pr.kms_year = :kms_year
  AND pr.quantity_kind = :quantity_kind;
