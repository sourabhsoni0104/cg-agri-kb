-- SPATIAL. Districts ranked by estimated paddy procurement for one season
-- (FCS policy appendix 3, scanned rotated table read by two OCR engines).
-- :kms_year e.g. '2024-25'; :descending 1 = largest first, 0 = smallest first.
SELECT
    l.district_name,
    l.predecessor_district_code               AS carved_from,
    pr.quantity_mt                            AS estimate_tonnes,
    RANK() OVER (ORDER BY CASE WHEN CAST(:descending AS INTEGER) = 1 THEN -pr.quantity_mt ELSE pr.quantity_mt END) AS rank,
    d.document_name,
    pr.page_number,
    pr.confidence
FROM procurement pr
JOIN location  l ON l.location_id  = pr.location_id
JOIN commodity c ON c.commodity_id = pr.commodity_id
LEFT JOIN document d ON d.document_id = pr.document_id
WHERE pr.quantity_kind = 'estimated' AND pr.kms_year = :kms_year
  AND c.commodity_key = 'paddy' AND l.district_code <> 'CG-ALL'
ORDER BY rank, l.district_name;
