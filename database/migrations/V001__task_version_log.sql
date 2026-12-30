-- PostgreSQL 16, ICT database. Pause writers and take a backup first.
-- Run as one batch. Review counts, then change ONLY the last ROLLBACK to COMMIT
-- and rerun. On error issue ROLLBACK. After commit use a coordinated restore
-- or forward repair, never truncate history to undo this change.
BEGIN;
SET LOCAL lock_timeout = '5s';
LOCK TABLE sobeys.fact_task IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE sobeys.platform_task_log IN ACCESS EXCLUSIVE MODE;

SELECT (SELECT count(*) FROM sobeys.fact_task) AS versions_before,
       (SELECT count(*) FROM sobeys.platform_task_log) AS logs_before;

DO $migration$
BEGIN
    IF EXISTS (
        SELECT FROM pg_trigger
        WHERE tgrelid IN ('sobeys.fact_task'::regclass, 'sobeys.platform_task_log'::regclass)
          AND NOT tgisinternal AND tgname <> 'replicate_task_insert'
    ) THEN
        RAISE EXCEPTION 'Unexpected task trigger. Review replication before continuing';
    END IF;

    IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema = 'sobeys'
               AND table_name = 'platform_task_log' AND column_name = 'assignes_user_id') THEN
        IF EXISTS (SELECT FROM sobeys.platform_task_log) THEN
            RAISE EXCEPTION 'Legacy log contains data. Reconcile before migration';
        END IF;
        ALTER TABLE sobeys.platform_task_log RENAME COLUMN assignes_user_id TO officer_user_id;
        ALTER TABLE sobeys.platform_task_log RENAME CONSTRAINT platform_task_log_assignes_user_id_fkey
            TO platform_task_log_officer_user_id_fkey;
        ALTER TABLE sobeys.platform_task_log
            ADD COLUMN buyer_user_id varchar(50) NOT NULL REFERENCES sobeys.platform_user(user_id),
            ADD COLUMN qty integer NOT NULL CHECK (qty >= 0),
            ADD COLUMN inventory_cost numeric(15,2) NOT NULL CHECK (inventory_cost >= 0),
            ALTER COLUMN rsc_number_article_id__po_id SET NOT NULL,
            ALTER COLUMN officer_user_id SET NOT NULL,
            ALTER COLUMN article_id SET NOT NULL,
            ALTER COLUMN rsc_number SET NOT NULL,
            ALTER COLUMN po_id SET NOT NULL,
            ALTER COLUMN alert_type SET NOT NULL,
            ALTER COLUMN due_date SET NOT NULL,
            ALTER COLUMN status SET NOT NULL,
            ADD CHECK (alert_type IN ('Low', 'Medium', 'High')),
            ADD CHECK (action_type IN ('Markdown', 'Vendor Return', 'Donate', 'Dump')),
            ADD CHECK (action_details BETWEEN 0 AND 100),
            ADD CONSTRAINT platform_task_log_version_key UNIQUE (task_id, updated_at);
    END IF;

    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid = 'sobeys.platform_task_log'::regclass
                   AND contype = 'p' AND pg_get_constraintdef(oid) = 'PRIMARY KEY (log_id)')
       OR NOT EXISTS (SELECT FROM information_schema.columns WHERE table_schema = 'sobeys'
                   AND table_name = 'platform_task_log' AND column_name = 'log_id'
                   AND data_type = 'character varying' AND character_maximum_length = 50)
       OR EXISTS (
           WITH columns AS (
               SELECT attrelid, attname, atttypid, atttypmod, attnotnull
               FROM pg_attribute WHERE attnum > 0 AND NOT attisdropped
                 AND attrelid IN ('sobeys.fact_task'::regclass, 'sobeys.platform_task_log'::regclass)
           )
           SELECT FROM (SELECT * FROM columns WHERE attrelid = 'sobeys.fact_task'::regclass) t
           FULL JOIN (SELECT * FROM columns WHERE attrelid = 'sobeys.platform_task_log'::regclass
                      AND attname <> 'log_id') l USING (attname)
           WHERE (t.atttypid, t.atttypmod, t.attnotnull) IS DISTINCT FROM
                 (l.atttypid, l.atttypmod, l.attnotnull)
       ) THEN
        RAISE EXCEPTION 'Task log column mismatch';
    END IF;
    IF EXISTS (
        -- Restored databases may cast each varchar literal to text instead of the whole array.
        WITH definitions AS (
            SELECT conrelid, pg_get_constraintdef(oid) AS expression
            FROM pg_constraint WHERE contype IN ('c','f') AND convalidated
              AND conrelid IN ('sobeys.fact_task'::regclass, 'sobeys.platform_task_log'::regclass)
        ), normalized AS (
            SELECT conrelid, CASE WHEN expression LIKE 'CHECK %ANY %' THEN
                translate(replace(replace(expression, '::text[]', ''), '::text', ''), '()', '')
                ELSE expression END AS definition
            FROM definitions
        )
        SELECT definition FROM normalized
        GROUP BY definition HAVING count(DISTINCT conrelid) <> 2
    ) THEN
        RAISE EXCEPTION 'Task log check or foreign key mismatch';
    END IF;
END
$migration$;

ALTER TABLE sobeys.platform_task_log ALTER COLUMN log_id SET DEFAULT ('LOG-' || gen_random_uuid()::text);

CREATE OR REPLACE FUNCTION sobeys.replicate_task_insert()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $trigger$
BEGIN
    INSERT INTO sobeys.platform_task_log (
        task_id, updated_at, rsc_number_article_id__po_id, buyer_user_id, officer_user_id,
        executed_user_id, article_id, rsc_number, po_id, alert_type, action_type,
        action_details, due_date, status, comment, qty, inventory_cost
    ) VALUES (
        NEW.task_id, NEW.updated_at, NEW.rsc_number_article_id__po_id, NEW.buyer_user_id, NEW.officer_user_id,
        NEW.executed_user_id, NEW.article_id, NEW.rsc_number, NEW.po_id, NEW.alert_type, NEW.action_type,
        NEW.action_details, NEW.due_date, NEW.status, NEW.comment, NEW.qty, NEW.inventory_cost
    );
    RETURN NEW;
END
$trigger$;

CREATE OR REPLACE TRIGGER replicate_task_insert
AFTER INSERT ON sobeys.fact_task
FOR EACH ROW EXECUTE FUNCTION sobeys.replicate_task_insert();

INSERT INTO sobeys.platform_task_log (
    task_id, updated_at, rsc_number_article_id__po_id, buyer_user_id, officer_user_id,
    executed_user_id, article_id, rsc_number, po_id, alert_type, action_type,
    action_details, due_date, status, comment, qty, inventory_cost
)
SELECT task_id, updated_at, rsc_number_article_id__po_id, buyer_user_id, officer_user_id,
       executed_user_id, article_id, rsc_number, po_id, alert_type, action_type,
       action_details, due_date, status, comment, qty, inventory_cost
FROM sobeys.fact_task
ON CONFLICT (task_id, updated_at) DO NOTHING;

-- A conflicting existing version must never be silently accepted.
DO $validation$
BEGIN
    IF EXISTS (
        SELECT FROM sobeys.fact_task t FULL JOIN sobeys.platform_task_log l USING (task_id, updated_at)
        WHERE to_jsonb(t) IS DISTINCT FROM (to_jsonb(l) - 'log_id')
    ) THEN
        RAISE EXCEPTION 'Missing, orphaned or mismatched task log version';
    END IF;
END
$validation$;

SELECT (SELECT count(*) FROM sobeys.fact_task) AS versions_after,
       count(*) AS logs_after, count(*) - count(DISTINCT (task_id, updated_at)) AS duplicates
FROM sobeys.platform_task_log;
ROLLBACK;
