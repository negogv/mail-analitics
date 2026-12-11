from datetime import datetime, timezone

from pydantic import BaseModel, Field

from google.oauth2.credentials import Credentials

from src.base import CLIENT_ID, CLIENT_SECRET, SCOPES
from src.methods.crypt import decrypt, encrypt


class EncryptedToken(BaseModel):
    id: int | None = None
    inbox_id: int
    token: str
    refresh_token: str
    # token_uri: str
    # client_id: str
    # client_secret: str
    scopes: list[str] = Field(default_factory=lambda: ["https://www.googleapis.com/auth/gmail.readonly"])
    expiry: datetime | None = None

    @classmethod
    async def from_credentials(
        cls, inbox_id: int, creds: Credentials, previous_token: "EncryptedToken | None" = None
    ) -> "EncryptedToken":
        if not creds.token:
            raise ValueError("Google did not provide an access token")
        if previous_token is not None and previous_token.inbox_id != inbox_id:
            raise ValueError("Previous credentials belong to another inbox")
        refresh_token = encrypt(creds.refresh_token) if creds.refresh_token else None
        if refresh_token is None and previous_token is not None:
            refresh_token = previous_token.refresh_token
        if refresh_token is None:
            raise ValueError("Google did not provide a refresh token; please authorize offline access")
        return cls(
            inbox_id=inbox_id,
            token=encrypt(creds.token),
            refresh_token=refresh_token,
            scopes=list(creds.scopes or (previous_token.scopes if previous_token else SCOPES)),
            expiry=creds.expiry,
        )

    def to_credentials(self) -> Credentials:
        expiry = self.expiry
        if expiry is not None and expiry.tzinfo is not None:
            expiry = expiry.astimezone(timezone.utc).replace(tzinfo=None)
        return Credentials(
            token=decrypt(self.token),
            refresh_token=decrypt(self.refresh_token),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            scopes=self.scopes,
            expiry=expiry,
        )
