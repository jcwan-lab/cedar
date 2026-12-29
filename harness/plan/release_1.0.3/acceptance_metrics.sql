-- Local, disposable acceptance database only. No message or provider payloads.
SELECT state, stage, fallback, navigation, feedback,
       count(*) AS requests,
       count(*) FILTER (WHERE stage = 'querying' AND state = 'failed') AS query_failures,
       count(*) FILTER (WHERE budget #>> '{local,compacted}' = 'true') AS compacted,
       count(*) FILTER (WHERE budget ->> 'pressure' = 'true') AS global_pressure
FROM navigator_run
GROUP BY state, stage, fallback, navigation, feedback
ORDER BY state, stage, fallback, navigation, feedback
