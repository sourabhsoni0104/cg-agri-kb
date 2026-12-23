-- PROVENANCE (demo). Everything extracted from one document, with the page,
-- row and evidence of each value. :doc = a manifest doc_id prefix (e.g.
-- 'adhoc_my_file'), or '' for the most recently loaded document.
WITH d AS (
    SELECT document_id, document_name FROM document
    WHERE (:doc = '' AND document_id = (SELECT MAX(document_id) FROM document))
       OR (:doc <> '' AND manifest_doc_id LIKE :doc || '%')),
f AS (
    SELECT 'procurement' AS fact, pr.document_id, pr.page_number, pr.row_index, l.district_name,
           c.commodity_name AS item, pr.kms_year AS period,
           COALESCE(pr.quantity_value, pr.declared_rate, pr.centre_count) AS value,
           COALESCE(pr.quantity_unit, pr.declared_rate_unit, CASE WHEN pr.centre_count IS NOT NULL THEN 'centres' END) AS unit,
           pr.quantity_kind AS kind, pr.confidence, pr.agent, pr.evidence_text
    FROM procurement pr JOIN location l USING(location_id) JOIN commodity c USING(commodity_id)
    UNION ALL
    SELECT 'storage', s.document_id, s.page_number, s.row_index, l.district_name, s.facility_name,
           s.reference_year, s.capacity_value, s.capacity_unit, s.agency_type, s.confidence, s.agent, s.evidence_text
    FROM storage s JOIN location l USING(location_id)
    UNION ALL
    SELECT 'advisories', a.document_id, a.page_number, a.row_index, l.district_name, a.advisory_type,
           a.issue_date, NULL, NULL, substr(a.summary_text, 1, 80), a.confidence, a.agent, a.evidence_text
    FROM advisories a JOIN location l USING(location_id)
    UNION ALL
    SELECT 'prices', p.document_id, p.page_number, p.row_index, l.district_name, c.commodity_name,
           p.price_date, p.price_modal, p.price_unit, NULL, p.confidence, p.agent, p.evidence_text
    FROM prices p JOIN location l USING(location_id) JOIN commodity c USING(commodity_id))
SELECT d.document_name, f.fact, f.page_number, f.row_index, f.district_name, f.item, f.period,
       f.value, f.unit, f.kind, f.confidence, f.agent, substr(f.evidence_text, 1, 120) AS evidence
FROM f JOIN d USING(document_id)
ORDER BY f.fact, f.page_number, f.row_index;
