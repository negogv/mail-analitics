from datetime import datetime
from pydantic import BaseModel
from typing import Dict, List, Literal, Optional, Union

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


class Message(BaseModel):
    id: str
    threadId: str
    labelIds: List[str]
    snippet: str
    payload: MessagePart
    sizeEstimate: int
    historyId: str
    internalDate: str


# ============================================ API Models =============================================


class UserContext(BaseModel):
    username: str
    email: Optional[str] = None


# ============================================ DB Models =============================================


class EmailId(BaseModel):
    id: int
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
