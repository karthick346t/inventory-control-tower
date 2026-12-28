from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NotificationFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    notification_type: str | None = Field(None, min_length=1, max_length=50)
    article: str | None = Field(None, min_length=1, max_length=500)
    page: int = Field(1, ge=1)
    page_size: int = Field(25, ge=1, le=100)


class NotificationItem(BaseModel):
    notification_id: str
    notification_type: str | None
    article_id: str | None
    article_name: str | None
    message: str | None
    sender_user_id: str | None
    sender_name: str | None
    created_at: datetime
    is_read: bool
    task_id: str | None
    task_updated_at: datetime | None
    task_status: str | None
    navigation_task_id: str | None


class NotificationPage(BaseModel):
    records: list[NotificationItem]
    total: int
    page: int
    page_size: int


class UnreadCount(BaseModel):
    unread_count: int
