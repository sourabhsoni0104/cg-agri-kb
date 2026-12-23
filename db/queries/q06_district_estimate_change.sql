-- TEMPORAL (and spatial). Change in each district's estimated paddy
-- procurement between two seasons. :from_year, :to_year e.g. '2023-24', '2024-25'.
WITH e AS (
    SELECT l.district_code, l.district_name, pr.kms_year, pr.quantity_mt
    FROM procurement pr JOIN location l ON l.location_id = pr.location_id
    JOIN commodity c ON c.commodity_id = pr.commodity_id
    WHERE pr.quantity_kind = 'estimated' AND c.commodity_key = 'paddy' AND l.district_code <> 'CG-ALL')
SELECT a.district_name,
       a.quantity_mt                                       AS from_t,
       b.quantity_mt                                       AS to_t,
       b.quantity_mt - a.quantity_mt                       AS change_t,
       ROUND(100.0 * (b.quantity_mt - a.quantity_mt) / a.quantity_mt, 1) AS change_pct
FROM e a JOIN e b ON b.district_code = a.district_code
WHERE a.kms_year = :from_year AND b.kms_year = :to_year
ORDER BY change_t DESC;
