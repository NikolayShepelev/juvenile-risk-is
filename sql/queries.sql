-- Q1: исходные наблюдения с источниками
SELECT r.code, i.code AS indicator, o.year, o.value, s.url
FROM observations o JOIN regions r ON r.id=o.region_id
JOIN indicators i ON i.id=o.indicator_id
JOIN imports b ON b.id=o.import_id JOIN sources s ON s.id=b.source_id
WHERE o.year BETWEEN :year_from AND :year_to AND r.id=:region_id;
-- Q2: состав подготовленной выборки
SELECT o.region_id, o.year, o.indicator_id, o.value
FROM dataset_values dv JOIN observations o ON o.id=dv.observation_id
WHERE dv.dataset_id=:dataset_id ORDER BY o.region_id,o.year,o.indicator_id;
-- Q3: результаты анализа
SELECT r.name, rr.year, rr.observed, rr.estimate, a.metrics
FROM risk_results rr JOIN regions r ON r.id=rr.region_id
JOIN analysis_runs a ON a.id=rr.run_id
WHERE rr.run_id=:run_id AND rr.year=:year ORDER BY r.name;
