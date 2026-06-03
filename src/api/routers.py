from typing import Optional
from http import HTTPStatus
from negogv_log import log_exception
from fastapi.responses import JSONResponse
from fastapi.concurrency import run_in_threadpool
from fastapi import Depends, APIRouter, Header, Query, Request

from src.base import get_service, get_user_context, lg, UserContext
from src.methods.request_api import retrieve_inbox_list, update_sent_msgs

updateRouter = APIRouter(prefix="/update")


@updateRouter.patch("/inbox", response_class=JSONResponse)
async def update_inbox(
    request: Request,
    user_context: UserContext = Depends(get_user_context),
    email: Optional[str] = Header(None, alias="X-Email"),
    days: Optional[int] = Query(None),
) -> JSONResponse:
    # TODO: Auth
    try:
        service = get_service()
        if not service:
            lg.critical("Cannot generate service")
            # now it's okay, but later this error will occur when user gave wrong email/username/...
            return JSONResponse({"message": "Internal error"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        success = await run_in_threadpool(retrieve_inbox_list, service, user_context, days or 30)
        if await success:
            return JSONResponse({"message": "Successfully updated inbox emails!"}, status_code=HTTPStatus.OK)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    except Exception as e:
        lg.error(f"Couldn't update inbox for user {user_context.username}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@updateRouter.patch("/sent", response_class=JSONResponse)
async def update_sent(
    request: Request,
    user_context: UserContext = Depends(get_user_context),
    email: Optional[str] = Header(None, alias="X-Email"),
    days: Optional[int] = Query(None),
) -> JSONResponse:
    # TODO: Auth
    try:
        service = get_service()
        if not service:
            lg.critical("Cannot generate service")
            # now it's okay, but later this error will occur when user gave wrong email/username/...
            return JSONResponse({"message": "Internal error"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        success = await run_in_threadpool(update_sent_msgs, service, user_context, days or 30)
        if await success:
            return JSONResponse({"message": "Successfully updated sent emails!"}, status_code=HTTPStatus.OK)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    except Exception as e:
        lg.error(f"Couldn't update sent for user {user_context.username}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
