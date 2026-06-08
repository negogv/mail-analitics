from src.base import lg
from negogv_log import log_exception
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Union
from pydantic import BaseModel, ValidationError, Field, AliasChoices, field_validator

Labels = Literal[
    "INBOX",
    "SPAM",
    "TRASH",
    "UNREAD",
    "STARRED",
    "IMPORTANT",
    "SENT",
    "DRAFT",
    "CATEGORY_PERSONAL",
    "CATEGORY_SOCIAL",
    "CATEGORY_PROMOTIONS",
    "CATEGORY_UPDATES",
    "CATEGORY_FORUMS",
]

# ============================================ Raw Messages =============================================


class MessageHeader(BaseModel):
    name: str
    value: str


class MessageBody(BaseModel):
    size: int
    data: Optional[str] = None


class MessagePart(BaseModel):
    partId: str
    mimeType: str
    filename: Optional[str]
    headers: Optional[List[MessageHeader]] = None
    body: MessageBody
    parts: Optional[List["MessagePart"]] = None


# class Message(BaseModel):
#     id: str
#     threadId: str
#     labelIds: List[str]
#     snippet: str
#     payload: MessagePart
#     sizeEstimate: int
#     historyId: str
#     internalDate: str
#     # New columns
#     sender_email: Optional[str] = None
#     sender_name: Optional[str] = None
#     subject: Optional[str] = None
#     has_unsubscribe: Optional[bool] = False
#     body_char_count: Optional[int] = 0
#     sent_at: Optional[datetime] = None


class Message(BaseModel):
    id: str
    label_ids: List[str] = Field(validation_alias=AliasChoices("label_ids", "labelIds"))
    payload: MessagePart
    internal_date: Optional[datetime] = Field(default=None, validation_alias=AliasChoices("internalDate", "internal_date"))
    # New columns
    received_email: Optional[str] = None
    sender_email: str = "Unknown"
    sender_name: str = "Unknown"
    subject: str = "No Subject"
    additional: Optional[Dict] = None
    sent_at: Optional[datetime] = None

    @field_validator("internal_date", mode="before")
    @classmethod
    def parse_internal_date(cls, v):
        if v is None:
            return None
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000, tz=timezone.utc)
        if isinstance(v, str):
            if v.isdigit():
                return datetime.fromtimestamp(int(v) / 1000, tz=timezone.utc)
            try:
                return datetime.fromisoformat(v)
            except ValueError:
                pass
        return v


# ============================================ API Models =============================================


class UserContext(BaseModel):
    username: str
    email: Optional[str] = None


# ============================================ DB Models =============================================


class EmailId(BaseModel):
    id: Optional[int] = None
    created: datetime
    account: str
    email: str
    labels: List[str]
    messageId: str


class Token(BaseModel):
    id: Union[int, None] = None
    username: str
    email: str
    token: Dict
