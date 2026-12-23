-- TEMPORAL. Statewide paddy procurement estimate per season: the sum of the
-- district rows of appendix 3, the number of districts reporting, and the
-- statewide figure stated in the policy text where it was extracted.
SELECT
    pr.kms_year,
    SUM(CASE WHEN l.district_code <> 'CG-ALL' THEN pr.quantity_mt END)   AS district_sum_t,
    COUNT(CASE WHEN l.district_code <> 'CG-ALL' THEN 1 END)              AS districts,
    MAX(CASE WHEN l.district_code = 'CG-ALL' THEN pr.quantity_mt END)    AS stated_statewide_t
FROM procurement pr
JOIN location  l ON l.location_id  = pr.location_id
JOIN commodity c ON c.commodity_id = pr.commodity_id
WHERE pr.quantity_kind = 'estimated' AND c.commodity_key = 'paddy'
GROUP BY pr.kms_year
ORDER BY pr.kms_year;
