import asyncio
from environs import env
from http import HTTPStatus
from fastapi import Depends, HTTPException, Query, Request, Response
from google.auth.exceptions import RefreshError
from negogv_log import setup_logger
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build, Resource

from src.models import InboxContext


env.read_env()
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
LOGS = env.str("LOGS")
CREDENTIALS = env.str("CREDENTIALS")
DB_URL = env.str("DB_URL")
ENCRYPTION_KEY = env.str("ENCRYPTION_KEY")
REDIS_HOST = env.str("REDIS_HOST")
REDIS_PORT = env.int("REDIS_PORT")
REDIS_DB = env.str("REDIS_DB_NUM", "1")
CLIENT_ID = env.str("CLIENT_ID")
CLIENT_SECRET = env.str("CLIENT_SECRET")


lg = setup_logger(LOGS)


# ============================================ Dependencies =============================================


async def get_current_user_id(request: Request) -> int:
    from src.db.queries import get_active_session_user_id

    session_secret = request.cookies.get("session_secret")
    user_id = await get_active_session_user_id(session_secret) if session_secret else None
    if user_id is None:
        response = Response()
        response.delete_cookie("session_secret", httponly=True, secure=True, samesite="lax")
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail="Not authenticated",
            headers={"Set-Cookie": response.headers["set-cookie"]},
        )
    return user_id


async def get_inbox_context(
    email: str | None = Query(None, description="An owned Gmail inbox; defaults to your primary inbox"),
    user_id: int = Depends(get_current_user_id),
) -> InboxContext:
    from src.db.queries import get_user_inbox

    inbox = await get_user_inbox(user_id, email)
    if inbox is None:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail="Inbox not found for this user")
    return InboxContext(user_id=user_id, inbox_id=inbox[0], email=inbox[1])


async def build_gmail_service(inbox_id: int, inbox_email: str) -> Resource:
    from src.db.models import EncryptedToken
    from src.db.queries import retrieve_token, save_token

    encrypted_token = await retrieve_token(inbox_email)
    if encrypted_token is None or encrypted_token.inbox_id != inbox_id:
        raise HTTPException(status_code=HTTPStatus.UNAUTHORIZED, detail="Gmail authorization required")

    creds = encrypted_token.to_credentials()
    if creds.expired and creds.refresh_token:
        try:
            await asyncio.to_thread(creds.refresh, GoogleRequest())
        except RefreshError as error:
            raise HTTPException(
                status_code=HTTPStatus.UNAUTHORIZED, detail="Gmail authorization expired; please re-authorize"
            ) from error
        await save_token(await EncryptedToken.from_credentials(inbox_id, creds, previous_token=encrypted_token))

    if not creds.valid:
        raise HTTPException(status_code=HTTPStatus.UNAUTHORIZED, detail="Gmail authorization expired; please re-authorize")
    return await asyncio.to_thread(build, "gmail", "v1", credentials=creds)


async def get_gmail_service(inbox: InboxContext = Depends(get_inbox_context)) -> Resource:
    return await build_gmail_service(inbox.inbox_id, inbox.email)
