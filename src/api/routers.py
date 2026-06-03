from typing import Optional
from http import HTTPStatus
from fastapi.responses import JSONResponse
from fastapi.concurrency import run_in_threadpool
from fastapi import Depends, APIRouter, Header, Query, Request

from src.methods.request_api import retrieve_inbox_list
from src.base import get_service, get_user_context, lg, UserContext

updateRouter = APIRouter("/update", title="Endpoints to update the emails in DB")


@updateRouter.patch("/inbox", response_class=JSONResponse)
async def update_inbox(
    request: Request,
    user: UserContext = Depends(get_user_context),
    email: str = Header(..., alias="X-Email"),
    days: Optional[int] = Query(None),
) -> JSONResponse:
    # TODO: Auth
    service = get_service()
    success = await run_in_threadpool(retrieve_inbox_list, service, days)
    if success:
        return JSONResponse({"message": "Successfully updated inbox emails!"}, status_code=HTTPStatus.NO_CONTENT)
    lg.error(f"Couldn't update inbox for user {user}")
    return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@updateRouter.patch("/sent", response_class=JSONResponse)
async def update_sent(
    request: Request,
    user: UserContext = Depends(get_user_context),
    email: str = Header(..., alias="X-Email"),
    days: Optional[int] = Query(None),
) -> JSONResponse:
    # TODO: Auth
    service = get_service()
    success = await run_in_threadpool(retrieve_inbox_list, service, days)
    if success:
        return JSONResponse({"message": "Successfully updated inbox emails!"}, status_code=HTTPStatus.NO_CONTENT)
    lg.error(f"Couldn't update inbox for user {user}")
    return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
