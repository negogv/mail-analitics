from http import HTTPStatus
from typing import Optional, List
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query, HTTPException

from src.models import UserContext
from src.base import get_user_context
from src.db.queries import get_user_emails

emailsRouter = APIRouter(prefix="/emails")


def parse_query_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    try:
        return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(
                status_code=HTTPStatus.BAD_REQUEST, detail=f"Invalid date format: '{date_str}'. Please use YYYY-MM-DD or ISO-8601 format."
            )


@emailsRouter.get("", response_model=List[dict])
async def get_emails(
    user_context: UserContext = Depends(get_user_context),
    email: Optional[str] = Query(None, description="Filter by receiver email address"),
    sender_email: Optional[str] = Query(None, description="Filter by sender email address"),
    sender_name: Optional[str] = Query(None, description="Filter by sender name"),
    label: Optional[str] = Query(None, description="Filter by label (e.g., INBOX, SENT)"),
    from_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD or ISO-8601)"),
    to_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD or ISO-8601)"),
    limit: int = Query(20, ge=1, le=150, description="Maximum number of emails to return"),
):
    parsed_from = parse_query_date(from_date)
    parsed_to = parse_query_date(to_date)

    emails = await get_user_emails(
        username=user_context.username,
        email=email or user_context.email,
        sender_email=sender_email,
        sender_name=sender_name,
        label=label,
        from_date=parsed_from,
        to_date=parsed_to,
        limit=limit,
    )
    return emails
