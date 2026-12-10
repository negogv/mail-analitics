import os
from environs import env
from http import HTTPStatus
from warnings import deprecated
from fastapi import Header, HTTPException
from google.oauth2.credentials import Credentials
from negogv_log import setup_logger, log_exception
from google.auth.transport.requests import Request
from googleapiclient.discovery import build, Resource
from google_auth_oauthlib.flow import InstalledAppFlow

# UserContext is imported inside functions to prevent circular import


env.read_env()
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
TOKEN = env.str("TOKEN")
LOGS = env.str("LOGS")
CREDENTIALS = env.str("CREDENTIALS")
SAVETO_PATH = env.str("SAVETO_PATH")
CURRENT_USER = env.str("CURRENT_USER")
DB_URL = env.str("DB_URL")
ENCRYPTION_KEY = env.str("ENCRYPTION_KEY")
REDIS_HOST = env.str("REDIS_HOST")
REDIS_PORT = env.int("REDIS_PORT")
REDIS_DB = env.str("REDIS_DB_NUM", "1")
PROJ_ROOT = env.str("PROJ_ROOT")
CLIENT_ID = env.str("CLIENT_ID")
CLIENT_SECRET = env.str("CLIENT_SECRET")


lg = setup_logger(LOGS)


@deprecated("Legacy file-based token logic: loads the token from the TOKEN file on disk instead of the encrypted DB token")
def init_service() -> Resource | None:
    try:
        creds = None
        if os.path.exists(TOKEN):
            creds = Credentials.from_authorized_user_file(TOKEN, SCOPES)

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
        lg.error("An error occurred on init_service:")
        log_exception(error)
        return None


# ============================================ Dependencies =============================================


@deprecated("Legacy header-based identity: Manal-* headers are not authenticated; use the session cookie instead")
async def get_user_context(
    username: str = Header(..., alias="Manal-Username", description="The user's username"),
    email: str = Header(..., alias="Manal-Email", description="The current email"),
):
    """
    Dependency to extract and verify user context from headers.
    This acts as a simple authorization middleware.
    """
    from src.models import UserContext

    if not username or not email:
        raise HTTPException(status_code=401, detail="User authentication failed: Manal-Username and Manal-Email headers are required.")
    return UserContext(username=username, email=email)


@deprecated("Legacy file-based token logic: builds the service from the TOKEN file instead of the encrypted DB token")
async def get_service() -> Resource:
    service = init_service()
    if not service:
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED, detail="The user with given username and email doesn't exist in our system"
        )
    return service
