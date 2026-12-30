-- Fresh ICT installs only, after fact_task and its referenced tables.
-- Run migrations/V001__task_version_log.sql next to enable replication.
CREATE TABLE sobeys.platform_task_log (
    log_id varchar(50) PRIMARY KEY,
    LIKE sobeys.fact_task INCLUDING CONSTRAINTS,
    CONSTRAINT platform_task_log_version_key UNIQUE (task_id, updated_at),
    FOREIGN KEY (buyer_user_id) REFERENCES sobeys.platform_user(user_id),
    FOREIGN KEY (officer_user_id) REFERENCES sobeys.platform_user(user_id),
    FOREIGN KEY (executed_user_id) REFERENCES sobeys.platform_user(user_id),
    FOREIGN KEY (article_id) REFERENCES sobeys.dim_article(article_id),
    FOREIGN KEY (rsc_number_article_id__po_id)
        REFERENCES sobeys.fact_purchase_order(rsc_number_article_id__po_id)
);
