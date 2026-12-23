-- TEMPORAL (demo). Advisories issued for a district, newest first, with the
-- bulletin page. :district_code ('' = all districts).
SELECT a.issue_date, l.district_name, a.advisory_type, c.commodity_name, a.summary_text,
       d.document_name, a.page_number, a.confidence
FROM advisories a JOIN location l USING(location_id)
LEFT JOIN commodity c ON c.commodity_id = a.commodity_id
LEFT JOIN document d ON d.document_id = a.document_id
WHERE (:district_code = '' OR l.district_code = :district_code)
ORDER BY a.issue_date DESC, l.district_name;
