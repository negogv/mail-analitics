import asyncio
import threading
from http import HTTPStatus
from typing import Optional
from negogv_log import log_exception
from fastapi.responses import JSONResponse
from googleapiclient.discovery import Resource
from fastapi import Depends, APIRouter, Query, Request, BackgroundTasks


from src.models import UserContext
from src.base import get_service, get_user_context, lg
from src.db.queries import get_token, check_token_exists
from src.methods.request_api import update_msgs_list, get_gtoken, sync_unsynced_details, retrieve_msg_list

# &============================================ Update emails_ids table =============================================

updateRouter = APIRouter(prefix="/update")


@updateRouter.patch("/inbox", response_class=JSONResponse)
async def update_inbox(
    request: Request,
    background_tasks: BackgroundTasks,
    days: Optional[int] = Query(None),
    user_context: UserContext = Depends(get_user_context),
    service: Resource = Depends(get_service),
) -> JSONResponse:
    # TODO: Auth
    try:
        success = await update_msgs_list(service, user_context, ["INBOX"], days or 30)  # updated email_ids
        if success[0]:
            await retrieve_msg_list(service, success[1], user_context)
            #! await sync_unsynced_details(service, user_context)  # updating emails
            #! background_tasks.add_task(sync_unsynced_details, service, user_context)  # updating emails
            return JSONResponse({"message": "Successfully updated inbox emails!", "numOfMsgs": success[1]}, status_code=HTTPStatus.OK)
        return JSONResponse({"message": "Unknown error occurred", "numOfMsgs": success[1]}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    except Exception as e:
        lg.error(f"Couldn't update inbox for user {user_context.username}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@updateRouter.patch("/sent", response_class=JSONResponse)
async def update_sent(
    request: Request,
    background_tasks: BackgroundTasks,
    days: Optional[int] = Query(None),
    user_context: UserContext = Depends(get_user_context),
    service: Resource = Depends(get_service),
) -> JSONResponse:
    # TODO: Auth
    try:
        success = await update_msgs_list(service, user_context, ["SENT"], days or 30)
        if success[0]:
            background_tasks.add_task(sync_unsynced_details, service, user_context)
            return JSONResponse({"message": "Successfully updated sent emails!", "numOfMsgs": success[1]}, status_code=HTTPStatus.OK)
        return JSONResponse({"message": "Unknown error occurred", "numOfMsgs": success[1]}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    except Exception as e:
        lg.error(f"Couldn't update sent for user {user_context.username}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


# &============================================ Auth =============================================

authRouter = APIRouter(prefix="/auth")


@authRouter.patch("/gtoken", response_class=JSONResponse)
async def patch_gtoken(usr_ctx: UserContext = Depends(get_user_context)):
    if await get_token(usr_ctx):
        return JSONResponse({"message": "Successfully updated your Gmail API token"}, status_code=HTTPStatus.OK)
    google_login = await get_gtoken(usr_ctx)
    # for tests
    # google_login = (False, True)
    if not google_login[1]:
        lg.error("New created token can't be Redis")
    if google_login[0]:
        return JSONResponse({"message": "Google login is was successful, token was saved to the DB"})
    return JSONResponse({"message": "Google login has been interrupted, no token was updated"}, status_code=HTTPStatus.BAD_GATEWAY)


@authRouter.get("/check", response_class=JSONResponse)
async def check_authorization(user_context: UserContext = Depends(get_user_context)):
    if await check_token_exists(user_context):
        return JSONResponse({"message": "Authorized"}, status_code=HTTPStatus.OK)
    return JSONResponse({"message": "Unauthorized"}, status_code=HTTPStatus.UNAUTHORIZED)
