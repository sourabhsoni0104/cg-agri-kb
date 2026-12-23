-- SPATIO-TEMPORAL. Kharif (June-October) rainfall per district in two years
-- and the change. :year_a, :year_b e.g. '2023', '2024'.
WITH k AS (
    SELECT l.district_code, l.district_name, strftime('%Y', w.observation_date) AS yr,
           SUM(w.precipitation_mm) AS rain_mm, COUNT(*) AS days
    FROM weather_observation w JOIN location l ON l.location_id = w.location_id
    WHERE strftime('%m', w.observation_date) BETWEEN '06' AND '10'
    GROUP BY 1, 2, 3 HAVING COUNT(*) >= 150)
SELECT a.district_name, ROUND(a.rain_mm, 0) AS rain_a_mm, ROUND(b.rain_mm, 0) AS rain_b_mm,
       ROUND(b.rain_mm - a.rain_mm, 0) AS change_mm,
       ROUND(100.0 * (b.rain_mm - a.rain_mm) / a.rain_mm, 1) AS change_pct
FROM k a JOIN k b ON b.district_code = a.district_code
WHERE a.yr = :year_a AND b.yr = :year_b
ORDER BY change_pct;
