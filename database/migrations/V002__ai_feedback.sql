-- PostgreSQL 16. Back up the ICT database first. Run the entire batch in pgAdmin.
-- Check the new table, constraints and indexes. To apply, rerun with only the
-- final ROLLBACK changed to COMMIT. On error issue ROLLBACK and investigate.
BEGIN;
SET LOCAL lock_timeout = '5s';

DO $migration$
BEGIN
    IF current_database() <> 'sobeys_ict_db' THEN
        RAISE EXCEPTION 'Select sobeys_ict_db before running V002';
    END IF;
    IF to_regclass('sobeys.ai_feedback') IS NOT NULL THEN
        RAISE EXCEPTION 'ai_feedback already exists. Check migration history';
    END IF;
END;
$migration$;

CREATE TABLE sobeys.ai_feedback (
    feedback_id uuid PRIMARY KEY,
    buyer_user_id varchar(50) NOT NULL REFERENCES sobeys.platform_user(user_id),
    task_id varchar(50) NOT NULL,
    task_updated_at timestamptz NOT NULL,
    category_id varchar(50) NOT NULL REFERENCES sobeys.dim_category(category_id),
    action_type varchar(50) NOT NULL,
    original_explanation text NOT NULL,
    feedback_text text NOT NULL,
    created_at timestamptz NOT NULL,
    CONSTRAINT fk_ai_feedback_task_version FOREIGN KEY (task_id, task_updated_at)
        REFERENCES sobeys.fact_task(task_id, updated_at),
    CONSTRAINT ai_feedback_action_check
        CHECK (action_type IN ('Vendor Return', 'Markdown', 'Donate', 'Dump')),
    CONSTRAINT ai_feedback_explanation_check CHECK (trim(original_explanation) <> ''),
    CONSTRAINT ai_feedback_text_check CHECK (trim(feedback_text) <> '')
);

CREATE INDEX idx_ai_feedback_relevant ON sobeys.ai_feedback
    (buyer_user_id, category_id, action_type, created_at DESC, feedback_id DESC);
CREATE INDEX idx_ai_feedback_version ON sobeys.ai_feedback (task_id, task_updated_at);

SELECT conname, pg_get_constraintdef(oid)
FROM pg_constraint WHERE conrelid = 'sobeys.ai_feedback'::regclass ORDER BY conname;
SELECT indexname, indexdef FROM pg_indexes
WHERE schemaname = 'sobeys' AND tablename = 'ai_feedback' ORDER BY indexname;
SELECT count(*) AS feedback_rows FROM sobeys.ai_feedback;

ROLLBACK;
