-- SPATIAL. Listed storage per district beside the season's estimated paddy
-- procurement. Units are kept apart: CGMFP godowns are in standard bags (no
-- mass conversion exists), CGSWC warehouse branches are counted.
WITH mfp AS (
    SELECT l.district_code, COUNT(*) AS mfp_godowns, SUM(s.capacity_value) AS mfp_capacity_bags
    FROM storage s JOIN location l ON l.location_id = s.location_id
    WHERE s.capacity_unit = 'standard_bag' GROUP BY l.district_code),
swc AS (
    SELECT l.district_code, COUNT(*) AS swc_branches
    FROM storage s JOIN location l ON l.location_id = s.location_id
    JOIN source so ON so.source_id = s.source_id
    WHERE so.source_key = 'cgswc' GROUP BY l.district_code),
pe AS (
    SELECT l.district_code, SUM(pr.quantity_mt) AS est_procurement_t
    FROM procurement pr JOIN location l ON l.location_id = pr.location_id
    JOIN commodity c ON c.commodity_id = pr.commodity_id
    WHERE pr.quantity_kind = 'estimated' AND pr.kms_year = :kms_year AND c.commodity_key = 'paddy'
      AND l.district_code <> 'CG-ALL'
    GROUP BY l.district_code)
SELECT d.district_name, pe.est_procurement_t, COALESCE(swc.swc_branches, 0) AS swc_branches,
       COALESCE(mfp.mfp_godowns, 0) AS mfp_godowns, mfp.mfp_capacity_bags,
       ROUND(1e5 * COALESCE(swc.swc_branches, 0) / pe.est_procurement_t, 2) AS swc_branches_per_lakh_t
FROM (SELECT DISTINCT district_code, district_name FROM location WHERE place_name IS NULL
      AND district_code <> 'CG-ALL') d
LEFT JOIN pe  ON pe.district_code  = d.district_code
LEFT JOIN swc ON swc.district_code = d.district_code
LEFT JOIN mfp ON mfp.district_code = d.district_code
WHERE pe.est_procurement_t IS NOT NULL
ORDER BY pe.est_procurement_t DESC;
