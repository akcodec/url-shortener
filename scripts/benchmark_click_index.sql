-- Run in one psql session. All benchmark writes use temporary storage.
\set ON_ERROR_STOP on
CREATE TEMP TABLE click_events (LIKE public.click_events INCLUDING DEFAULTS);
SELECT setseed(0.42);
-- 10% for LT00001, 70% for the next 99 codes, 20% for the remaining 9900.
INSERT INTO pg_temp.click_events
    (event_id, short_code, clicked_at, referrer_domain, user_agent, created_at)
SELECT gen_random_uuid(),
       'LT' || lpad((CASE WHEN i % 10 = 0 THEN 1
                          WHEN i % 10 <= 7 THEN 2 + floor(random()*99)::int
                          ELSE 101 + floor(random()*9900)::int END)::text, 5, '0'),
       ts, (ARRAY['google.com', 'github.com', NULL])[1 + i % 3], 'Benchmark browser', ts
FROM (SELECT i, now() - random() * interval '90 days' AS ts
      FROM generate_series(1, 1000000) AS g(i)) AS events;

ALTER TABLE pg_temp.click_events ADD PRIMARY KEY (event_id);
CREATE INDEX ix_click_events_short_code ON pg_temp.click_events (short_code);
VACUUM ANALYZE pg_temp.click_events;
BEGIN;
SELECT count(*) AS total, count(DISTINCT short_code) AS codes,
       count(*) FILTER (WHERE short_code = 'LT00001') AS hot_clicks
FROM pg_temp.click_events;

-- Transaction keeps NOW() fixed. First run warms up each plan.
\set query 'EXPLAIN (ANALYZE, BUFFERS) SELECT COUNT(*) FROM click_events WHERE short_code = ''LT00001'' AND clicked_at >= NOW() - INTERVAL ''7 days'';'
\echo BEFORE
:query
:query
:query
:query
:query
:query
CREATE INDEX idx_click_events_short_code_clicked_at
    ON pg_temp.click_events USING btree (short_code, clicked_at);
\echo AFTER
:query
:query
:query
:query
:query
:query
SELECT pg_size_pretty(pg_relation_size('pg_temp.ix_click_events_short_code')) AS single_size,
       pg_size_pretty(pg_relation_size('pg_temp.idx_click_events_short_code_clicked_at')) AS composite_size;
COMMIT;
SELECT count(*) AS real_clicks FROM public.click_events;
