-- Manual pgAdmin repair only. Run the entire file, including the final ROLLBACK.
-- Preview is returned by FETCH and repeated in Messages. No tables are created.
-- Frozen policy: Asia/Kolkata, 100 - 5 per late day, floor 0, four equal weights.
BEGIN ISOLATION LEVEL REPEATABLE READ;
SET LOCAL TIME ZONE 'Asia/Kolkata';
SET LOCAL lock_timeout = '5s';
SELECT pg_advisory_xact_lock(hashtext('sobeys.refresh_reporting'));

DECLARE vendor_plan SCROLL CURSOR FOR
WITH targets AS (
    SELECT * FROM sobeys.fact_vendor_performance WHERE date = DATE '2026-12-26'
), baseline AS (
    SELECT DISTINCT ON (vendor_id, rsc_number) *
    FROM sobeys.fact_vendor_performance
    WHERE date >= DATE '2026-12-01' AND date < DATE '2026-12-26'
    ORDER BY vendor_id, rsc_number, date DESC
), deliveries AS (
    SELECT b.vendor_id, b.rsc_number, count(p.po_date_received) AS new_lines,
           coalesce(sum(greatest(0, 100 - 5 * greatest(0, p.po_date_received - p.po_scheduled_date)))
                    FILTER (WHERE p.po_date_received IS NOT NULL), 0) AS points
    FROM baseline b
    LEFT JOIN sobeys.fact_purchase_order p
      ON p.vendor_id = b.vendor_id AND p.rsc_number = b.rsc_number
     AND p.po_date_received > b.date AND p.po_date_received <= DATE '2026-12-26'
    GROUP BY b.vendor_id, b.rsc_number
), history AS (
    SELECT t.*, lag(status) OVER (PARTITION BY task_id ORDER BY updated_at) AS prior_status
    FROM sobeys.fact_task t
    WHERE updated_at < TIMESTAMPTZ '2026-12-27 00:00:00+05:30'
), latest AS (
    SELECT DISTINCT ON (task_id) h.*,
           max(updated_at) FILTER (WHERE status = 'Completed' AND prior_status IS DISTINCT FROM 'Completed')
               OVER (PARTITION BY task_id) AS completed_at
    FROM history h ORDER BY task_id, updated_at DESC
), shares AS (
    SELECT p.vendor_id, p.rsc_number, t.action_type,
           t.qty * 100::numeric(50,30) / nullif(p.qty_received, 0) AS share,
           (p.qty_received <= 0 OR t.qty < 0 OR t.qty > p.qty_received
            OR p.po_date_received > t.completed_at::date OR t.action_type IS NULL
            OR t.action_type NOT IN ('Vendor Return','Markdown','Donate','Dump')) AS invalid
    FROM latest t
    JOIN sobeys.fact_purchase_order p USING (rsc_number_article_id__po_id)
    WHERE t.status = 'Completed' AND t.completed_at >= TIMESTAMPTZ '2026-12-01 00:00:00+05:30'
      AND p.po_date_received <= DATE '2026-12-26' AND t.qty <> 0
), actions AS (
    SELECT vendor_id, rsc_number, count(*) AS tasks, bool_or(invalid) AS invalid,
           avg(CASE WHEN action_type = 'Dump' THEN share ELSE 0 END) AS dump,
           avg(CASE WHEN action_type = 'Donate' THEN share ELSE 0 END) AS donate,
           avg(CASE WHEN action_type = 'Vendor Return' THEN share ELSE 0 END) AS returned
    FROM shares GROUP BY vendor_id, rsc_number
), metrics AS (
    SELECT t.vendor_id, t.rsc_number, b.date AS prior_date, d.new_lines, a.tasks, a.invalid,
           ARRAY[b.total_po,b.on_time_delivery_pct,b.dump_pct,b.donate_pct,b.vendor_return_pct,b.performance_score] AS prior,
           ARRAY[t.total_po,t.on_time_delivery_pct,t.dump_pct,t.donate_pct,t.vendor_return_pct,t.performance_score] AS original,
           b.total_po + d.new_lines AS total,
           CASE WHEN d.new_lines = 0 THEN b.on_time_delivery_pct
                ELSE (b.total_po::numeric * b.on_time_delivery_pct + d.points) /
                     nullif(b.total_po + d.new_lines, 0) END AS delivery,
           a.dump, a.donate, a.returned
    FROM targets t
    LEFT JOIN baseline b USING (vendor_id, rsc_number)
    LEFT JOIN deliveries d USING (vendor_id, rsc_number)
    LEFT JOIN actions a USING (vendor_id, rsc_number)
)
SELECT vendor_id, rsc_number, prior_date, new_lines, tasks, invalid, prior, original,
       ARRAY[total::integer, round(delivery)::integer, round(dump)::integer,
             round(donate)::integer, round(returned)::integer,
             round((delivery + 300 - dump - donate - returned) / 4)::integer] AS corrected
FROM metrics ORDER BY rsc_number, vendor_id;

-- Each array contains PO count, delivery, Dump, Donate, Return, score.
FETCH ALL FROM vendor_plan;
MOVE ABSOLUTE 0 IN vendor_plan;

DO $repair$
DECLARE
    plan refcursor := 'vendor_plan';
    item record;
    actual integer[];
    groups_checked integer := 0;
    network integer := 0;
    examples integer := 0;
BEGIN
    RAISE NOTICE 'PO count, delivery, Dump, Donate, Return, score';
    LOOP
        FETCH plan INTO item;
        EXIT WHEN NOT FOUND;
        IF item.prior_date IS NULL OR item.invalid IS DISTINCT FROM false
           OR array_position(item.corrected, NULL) IS NOT NULL
           OR item.corrected[1] <> item.prior[1] + item.new_lines
           OR item.corrected[3:5] IS DISTINCT FROM item.original[3:5] THEN
            RAISE EXCEPTION 'Missing inputs or unexpected action changes for % %', item.vendor_id, item.rsc_number;
        END IF;
        RAISE NOTICE '% % baseline % % original % corrected %', item.vendor_id, item.rsc_number,
                     item.prior_date, item.prior, item.original, item.corrected;
        groups_checked := groups_checked + 1;
        network := network + item.corrected[1];
        IF item.rsc_number = 'RSC-01' AND (item.vendor_id, item.corrected[1]) IN
            (('VEN001',31),('VEN010',35),('VEN011',10),('VEN008',16)) THEN
            examples := examples + 1;
        END IF;
    END LOOP;
    IF groups_checked <> 120 OR network <> 2779 OR examples <> 4 THEN
        RAISE EXCEPTION 'Unexpected input: % groups, % POs, % matching examples', groups_checked, network, examples;
    END IF;

    MOVE ABSOLUTE 0 FROM plan;
    LOOP
        FETCH plan INTO item;
        EXIT WHEN NOT FOUND;
        UPDATE sobeys.fact_vendor_performance
        SET total_po = item.corrected[1], on_time_delivery_pct = item.corrected[2],
            dump_pct = item.corrected[3], donate_pct = item.corrected[4],
            vendor_return_pct = item.corrected[5], performance_score = item.corrected[6]
        WHERE date = DATE '2026-12-26' AND vendor_id = item.vendor_id AND rsc_number = item.rsc_number
        RETURNING ARRAY[total_po,on_time_delivery_pct,dump_pct,donate_pct,vendor_return_pct,performance_score]
        INTO STRICT actual;
        IF actual IS DISTINCT FROM item.corrected THEN
            RAISE EXCEPTION 'Validation failed for % %', item.vendor_id, item.rsc_number;
        END IF;
    END LOOP;
    IF (SELECT count(*) <> 120 OR sum(total_po) <> 2779
        FROM sobeys.fact_vendor_performance WHERE date = DATE '2026-12-26') THEN
        RAISE EXCEPTION 'Post-update reconciliation failed';
    END IF;
    RAISE NOTICE 'Validated 120 rows, 2779 POs and all four RSC-01 examples.';
END;
$repair$;
CLOSE vendor_plan;
ROLLBACK;
