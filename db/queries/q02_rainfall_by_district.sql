-- SPATIAL. Total rainfall and mean maximum temperature per district over a
-- date window, at each district headquarters' NASA POWER grid cell.
-- :start_date, :end_date ISO dates (e.g. kharif 2024: '2024-06-01' to '2024-10-31').
SELECT
    l.district_name,
    ROUND(SUM(w.precipitation_mm), 1)   AS rain_mm,
    ROUND(AVG(w.temp_max_c), 1)         AS mean_tmax_c,
    COUNT(*)                            AS days,
    MAX(l.latitude)                     AS latitude,
    MAX(l.longitude)                    AS longitude
FROM weather_observation w
JOIN location l ON l.location_id = w.location_id
WHERE w.observation_date BETWEEN :start_date AND :end_date
GROUP BY l.district_code, l.district_name
HAVING COUNT(*) >= 0.9 * (julianday(:end_date) - julianday(:start_date) + 1)
ORDER BY rain_mm DESC;
