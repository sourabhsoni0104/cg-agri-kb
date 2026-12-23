-- SPATIAL (demo). Godowns and warehouse branches listed in a district, with
-- capacity as published and the page each comes from. :district_code.
SELECT l.district_name, COALESCE(l.place_name, '') AS place, s.facility_name, s.capacity_value,
       s.capacity_unit, s.agency_type, so.source_key, s.page_number, s.row_index, s.confidence
FROM storage s JOIN location l USING(location_id) JOIN source so ON so.source_id = s.source_id
WHERE l.district_code = :district_code
ORDER BY so.source_key, s.page_number, s.row_index;
