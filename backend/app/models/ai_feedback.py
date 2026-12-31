from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, desc
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import ICTBase


class AIFeedback(ICTBase):
    __tablename__ = "ai_feedback"
    __table_args__ = (
        ForeignKeyConstraint(
            ["task_id", "task_updated_at"],
            ["sobeys.fact_task.task_id", "sobeys.fact_task.updated_at"],
            name="fk_ai_feedback_task_version",
        ),
        CheckConstraint(
            "action_type IN ('Vendor Return', 'Markdown', 'Donate', 'Dump')",
            name="ai_feedback_action_check",
        ),
        CheckConstraint("trim(original_explanation) <> ''", name="ai_feedback_explanation_check"),
        CheckConstraint("trim(feedback_text) <> ''", name="ai_feedback_text_check"),
        Index(
            "idx_ai_feedback_relevant", "buyer_user_id", "category_id", "action_type",
            desc("created_at"), desc("feedback_id"),
        ),
        Index("idx_ai_feedback_version", "task_id", "task_updated_at"),
        {"schema": "sobeys"},
    )

    feedback_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    buyer_user_id: Mapped[str] = mapped_column(String(50), ForeignKey("sobeys.platform_user.user_id"))
    task_id: Mapped[str] = mapped_column(String(50))
    task_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    category_id: Mapped[str] = mapped_column(String(50), ForeignKey("sobeys.dim_category.category_id"))
    action_type: Mapped[str] = mapped_column(String(50))
    original_explanation: Mapped[str] = mapped_column(Text)
    feedback_text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
