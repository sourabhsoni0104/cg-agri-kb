-- TEMPORAL. Declared minimum support price by season, commodity and variety
-- (FCS policy orders, page 1, OCR + model), with the change from the
-- previous season for the same commodity and variety.
SELECT
    pr.kms_year,
    c.commodity_name,
    COALESCE(pr.variety, '-')                 AS variety,
    pr.declared_rate_per_quintal              AS msp_rs_per_quintal,
    pr.declared_rate_per_quintal - LAG(pr.declared_rate_per_quintal) OVER (
        PARTITION BY c.commodity_name, COALESCE(pr.variety, '-') ORDER BY pr.kms_year) AS change_rs,
    d.document_name,
    pr.page_number
FROM procurement pr
JOIN commodity c ON c.commodity_id = pr.commodity_id
LEFT JOIN document d ON d.document_id = pr.document_id
WHERE pr.quantity_kind = 'policy' AND pr.declared_rate_per_quintal IS NOT NULL
ORDER BY c.commodity_name, variety, pr.kms_year;
