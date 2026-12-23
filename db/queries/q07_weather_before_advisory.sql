-- TEMPORAL. For each advisory issued for a district, the rain and heat at the
-- district's weather point in the seven days up to the issue date: did rain
-- or heat precede the advice? :district_code optional ('' = all).
SELECT
    a.issue_date,
    l.district_name,
    a.advisory_type,
    substr(a.summary_text, 1, 120)       AS advice,
    ROUND(SUM(w.precipitation_mm), 1)    AS rain_7d_mm,
    ROUND(AVG(w.temp_max_c), 1)          AS mean_tmax_7d_c,
    COUNT(w.observation_id)              AS weather_days,
    a.page_number
FROM advisories a
JOIN location l  ON l.location_id = a.location_id
JOIN location wl ON wl.district_code = l.district_code AND wl.place_type = 'weather_point'
JOIN weather_observation w ON w.location_id = wl.location_id
     AND w.observation_date BETWEEN date(a.issue_date, '-6 day') AND a.issue_date
WHERE (:district_code = '' OR l.district_code = :district_code)
GROUP BY a.advisory_id
ORDER BY a.issue_date DESC, l.district_name;
