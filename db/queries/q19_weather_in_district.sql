-- TEMPORAL (demo). Daily weather at a district's headquarters over a window.
-- :district_code, :start_date, :end_date.
SELECT l.district_name, w.observation_date, w.precipitation_mm, w.temp_max_c, w.temp_min_c,
       w.rel_humidity_pct
FROM weather_observation w JOIN location l USING(location_id)
WHERE l.district_code = :district_code AND w.observation_date BETWEEN :start_date AND :end_date
ORDER BY w.observation_date;
