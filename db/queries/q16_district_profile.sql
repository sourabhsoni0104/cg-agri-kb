-- SPATIAL (demo). What the knowledge base holds about one district, with the
-- document each figure comes from. :district_code e.g. 'CG-RAI'.
SELECT 'paddy estimate ' || pr.kms_year AS fact, printf('%,d t', CAST(pr.quantity_mt AS INT)) AS value,
       d.document_name AS source, pr.page_number AS page
FROM procurement pr JOIN location l USING(location_id) JOIN commodity c USING(commodity_id)
LEFT JOIN document d ON d.document_id = pr.document_id
WHERE l.district_code = :district_code AND pr.quantity_kind = 'estimated' AND c.commodity_key = 'paddy'
UNION ALL
SELECT 'storage: ' || so.source_key, COUNT(*) || ' facilities' ||
       COALESCE(', ' || printf('%,d', CAST(SUM(s.capacity_value) AS INT)) || ' ' || MAX(s.capacity_unit), ''),
       MAX(d.document_name), MIN(s.page_number)
FROM storage s JOIN location l USING(location_id) JOIN source so ON so.source_id = s.source_id
LEFT JOIN document d ON d.document_id = s.document_id
WHERE l.district_code = :district_code GROUP BY so.source_key
UNION ALL
SELECT 'advisories', COUNT(*) || ' (latest ' || MAX(a.issue_date) || ')', MAX(d.document_name), NULL
FROM advisories a JOIN location l USING(location_id) LEFT JOIN document d ON d.document_id = a.document_id
WHERE l.district_code = :district_code HAVING COUNT(*) > 0
UNION ALL
SELECT 'kharif rain ' || strftime('%Y', w.observation_date), printf('%.0f mm', SUM(w.precipitation_mm)),
       'NASA POWER', NULL
FROM weather_observation w JOIN location l USING(location_id)
WHERE l.district_code = :district_code AND strftime('%m', w.observation_date) BETWEEN '06' AND '10'
GROUP BY strftime('%Y', w.observation_date) HAVING COUNT(*) >= 150;
