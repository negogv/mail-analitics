from typing import Optional
from fastapi.responses import JSONResponse
from fastapi import FastAPI, Depends, Query
# from fastapi.concurrency import run_in_threadpool

from src.base import get_user_context, UserContext
from src.api.routers import updateRouter, authRouter

#! Check Obsidian to use async funcs

app = FastAPI(title="Gmail-Manal API", description="Gmail-Manal (abbr. Gmail Mail analytics) is an API to create analytics from your Gmail")
app.include_router(updateRouter)
app.include_router(authRouter)


@app.get("/", response_class=JSONResponse)
async def root():
    return JSONResponse(
        {
            "message": "You're got connection! Sign up on <this endpoint>, get your username, \
log in to google with your email and send them with each request in headers with X-Username and X-Email headers"
        }
    )


@app.get("/emails")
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
