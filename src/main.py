from typing import Optional, List
from fastapi import FastAPI, Depends, Query
from fastapi.concurrency import run_in_threadpool

from src.api.routers import updateRouter
from base import EmailResponse, get_user_context, UserContext

#! Check Obsidian to use async funcs

app = FastAPI(title="Mainali API", description="API to get analytics of own gmail")
app.include_router(updateRouter)


@app.get("/")
async def root():
    """Help message"""
    pass


@app.get("/emails", response_model=List[EmailResponse])
async def get_emails(
    user: UserContext = Depends(get_user_context),
    email: Optional[str] = Query(None, description="Filter by receiver email"),
    sender: Optional[str] = Query(None, description="Filter by sender email"),
    label: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
):
    pass
