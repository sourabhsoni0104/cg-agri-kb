-- PROVENANCE (audit). Validation failures by source, agent and reason, as a
-- share of everything that agent produced for the source.
WITH q AS (
    SELECT s.source_key, q.agent, substr(q.failure_reason, 1, instr(q.failure_reason || ':', ':') - 1) AS reason,
           COUNT(*) AS n
    FROM quarantine q JOIN document d ON d.document_id = q.document_id
    JOIN source s ON s.source_id = d.source_id
    GROUP BY 1, 2, 3),
ok AS (
    SELECT s.source_key, COUNT(*) AS n FROM (
        SELECT source_id FROM procurement UNION ALL SELECT source_id FROM storage
        UNION ALL SELECT source_id FROM advisories UNION ALL SELECT source_id FROM prices
        UNION ALL SELECT source_id FROM weather_observation) f
    JOIN source s ON s.source_id = f.source_id GROUP BY 1)
SELECT q.source_key, q.agent, q.reason, q.n AS quarantined,
       ROUND(1.0 * q.n / (q.n + COALESCE(ok.n, 0) + 0.0), 3) AS share_of_source_rows
FROM q LEFT JOIN ok ON ok.source_key = q.source_key
ORDER BY q.n DESC;
