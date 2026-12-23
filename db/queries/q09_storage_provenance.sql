-- PROVENANCE. A godown's capacity traced to its scanned page and table row,
-- with the confidence the pipeline gave it. :district_code; first row of the
-- district in document order.
SELECT
    l.district_name, l.place_name, st.facility_name,
    st.capacity_value, st.capacity_unit, st.reference_year,
    d.document_name, d.document_url, st.page_number, st.row_index, st.record_ref,
    st.evidence_text, st.agent, st.extraction_method, st.confidence, st.extraction_run_id
FROM storage st
JOIN location l ON l.location_id = st.location_id
JOIN document d ON d.document_id = st.document_id
WHERE l.district_code = :district_code AND st.capacity_unit = 'standard_bag'
ORDER BY st.page_number, st.row_index
LIMIT 1;
