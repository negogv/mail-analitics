from datetime import datetime

from pydantic import BaseModel

from google.oauth2.credentials import Credentials

from src.base import CLIENT_ID, CLIENT_SECRET
from src.methods.crypt import decrypt, encrypt


class EncryptedToken(BaseModel):
    id: int | None = None
    inbox_id: int
    token: str
    refresh_token: str
    # token_uri: str
    # client_id: str
    # client_secret: str
    scopes: list[str] = ["https://www.googleapis.com/auth/gmail.readonly"]
    expiry: datetime | None = None

    @classmethod
    async def from_credentials(cls, inbox_id: int, creds: Credentials):
        return EncryptedToken(
            inbox_id=inbox_id,
            token=encrypt(creds.token),
            refresh_token=encrypt(creds.refresh_token),  # type: ignore
            expiry=creds.expiry,
        )

    def to_credentials(self) -> Credentials:
        return Credentials(
            token=decrypt(self.token),
            refresh_token=decrypt(self.refresh_token),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            scopes=self.scopes,
            expiry=self.expiry,
        )
