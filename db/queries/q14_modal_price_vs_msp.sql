-- TEMPORAL (needs price data: data.gov.in key). Weekly mandi modal price
-- against the MSP for the same season (KMS runs November to January).
WITH msp AS (
    SELECT pr.kms_year, pr.commodity_id, MAX(pr.declared_rate_per_quintal) AS msp
    FROM procurement pr
    WHERE pr.quantity_kind = 'policy' AND (pr.variety = 'common' OR pr.variety IS NULL)
    GROUP BY 1, 2)
SELECT
    l.district_name,
    strftime('%Y-%W', p.price_date)          AS week,
    ROUND(AVG(p.price_modal), 0)             AS avg_modal_price,
    msp.msp,
    ROUND(AVG(p.price_modal) - msp.msp, 0)   AS gap_rs_per_quintal,
    COUNT(*)                                 AS quotes
FROM prices p
JOIN location  l ON l.location_id  = p.location_id
JOIN commodity c ON c.commodity_id = p.commodity_id
JOIN msp ON msp.commodity_id = p.commodity_id
       AND msp.kms_year = CASE WHEN CAST(strftime('%m', p.price_date) AS INT) >= 6
                               THEN strftime('%Y', p.price_date) || '-' || substr(CAST(strftime('%Y', p.price_date) AS INT) + 1, 3, 2)
                               ELSE (CAST(strftime('%Y', p.price_date) AS INT) - 1) || '-' || substr(strftime('%Y', p.price_date), 3, 2) END
WHERE c.commodity_key = :commodity
GROUP BY l.district_name, week, msp.msp
ORDER BY l.district_name, week;
