import hashlib
import secrets
from typing import Tuple

from google.oauth2.credentials import Credentials

from src.db.models import EncryptedToken
from src.db.queries import get_inbox_id_by_email, insert_session, insert_user_n_inbox, retrieve_token


async def reg_user(credentials: Credentials, user_email: str) -> Tuple[EncryptedToken, int]:
    user_id, inbox_id = await insert_user_n_inbox(user_email)

    token = await EncryptedToken.from_credentials(inbox_id, credentials)
    return token, user_id


async def login_user(credentials: Credentials, user_email: str, user_id: int) -> EncryptedToken:
    inbox_id = await get_inbox_id_by_email(user_email, user_id)
    if inbox_id is None:
        raise ValueError(f"Inbox not found for user {user_id}")

    previous_token = await retrieve_token(user_email)
    token = await EncryptedToken.from_credentials(inbox_id, credentials, previous_token=previous_token)
    return token


async def start_new_session(user_id: int) -> str:
    """
    Starts a new session and saves it to PostgreSQL and Redis

    Returns:
        str: session_secret, that should be given to user as cookie
    """
    session_secret = secrets.token_urlsafe(32)
    secret_hash = hashlib.sha256(session_secret.encode()).hexdigest()

    await insert_session(secret_hash, user_id)
    return session_secret
