import os
from icecream import ic
from environs import env
from pydantic import BaseModel
from typing import List, Optional
from fastapi import Header, HTTPException
from google.oauth2.credentials import Credentials
from negogv_log import setup_logger, log_exception
from google.auth.transport.requests import Request
from googleapiclient.discovery import build, Resource
from google_auth_oauthlib.flow import InstalledAppFlow


env.read_env()
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
TOKEN = env.str("TOKEN")
LOGS = env.str("LOGS")
CREDENTIALS = env.str("CREDENTIALS")
SAVETO_PATH = env.str("SAVETO_PATH")
CURRENT_USER = env.str("CURRENT_USER")
DB_URL = env.str("DB_URL")


lg = setup_logger(LOGS)

# ================================= API shit ================================


class UserContext(BaseModel):
    username: str
    email: str


async def get_user_context(
    x_username: str = Header(..., alias="X-Username", description="The user's username"),
) -> UserContext:
    """
    Dependency to extract and verify user context from headers.
    This acts as a simple authorization middleware.
    """
    if not x_username:
        raise HTTPException(status_code=401, detail="User authentication failed: X-Username header is required.")

    return UserContext(username=x_username)


# ================================= Emails ================================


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


def get_service() -> Resource | None:
    try:
        creds = None
        if os.path.exists(TOKEN):
            creds = Credentials.from_authorized_user_file(TOKEN, SCOPES)
            ic(creds)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS, SCOPES)
                creds = flow.run_local_server(port=0)
            with open(TOKEN, "w") as token:
                token.write(creds.to_json())

        service = build("gmail", "v1", credentials=creds)

        return service
    except Exception as error:
        lg.error("An error occurred on get_service:")
        log_exception(error)
        return None
