-- UTC interval [2026-12-15 14:25, 2026-12-17 02:25).
-- Run against study.sqlite. Each block should contain 144 settled ETH markets.
WITH observations AS (
  SELECT (start - 1797344700) / 43200 AS period, account, both,
         (side = winner) - price AS score
  FROM entries JOIN markets USING (symbol, start)
  WHERE symbol = 'ETH' AND start >= 1797344700 AND start < 1797474300
), original AS (
  SELECT account FROM observations WHERE period = 0
  GROUP BY account HAVING count(*) >= 25
  ORDER BY sum(score) DESC, count(*) DESC, account LIMIT 10
), filtered AS (
  SELECT account FROM observations WHERE period = 0 AND both = 0
  GROUP BY account HAVING count(*) >= 25
  ORDER BY sum(score) DESC, count(*) DESC, account LIMIT 10
), comparisons AS (
  SELECT 'Original ten' AS cohort, * FROM observations JOIN original USING (account)
  UNION ALL
  SELECT 'Filtered ten, single side only', * FROM observations JOIN filtered USING (account) WHERE both = 0
  UNION ALL
  SELECT 'Filtered ten, all first buys', * FROM observations JOIN filtered USING (account)
)
SELECT cohort, period + 1 AS block, count(DISTINCT account) AS active,
       count(*) AS entries, round(sum(score), 2) AS net,
       round(sum(CASE WHEN both THEN score ELSE 0 END), 2) AS two_sided
FROM comparisons GROUP BY cohort, period ORDER BY cohort, period;
