import token
from http import HTTPStatus
from typing import Optional
from negogv_log import log_exception
from fastapi.responses import JSONResponse
from googleapiclient.discovery import Resource
from fastapi.concurrency import run_in_threadpool
from fastapi import Depends, APIRouter, Query, Request
from google_auth_oauthlib.flow import InstalledAppFlow


from src.db.queries import save_token
from src.methods.security import encrypt, decrypt
from src.methods.request_api import update_msgs_list
from src.base import SCOPES, get_service, get_user_context, lg, UserContext

# &============================================ Update emails_ids table =============================================

updateRouter = APIRouter(prefix="/update")


@updateRouter.patch("/inbox", response_class=JSONResponse)
async def update_inbox(
    request: Request,
    days: Optional[int] = Query(None),
    user_context: UserContext = Depends(get_user_context),
    service: Resource = Depends(get_service),
) -> JSONResponse:
    # TODO: Auth
    try:
        success = await update_msgs_list(service, user_context, ["INBOX"], days or 30)
        if success[0]:
            return JSONResponse({"message": "Successfully updated inbox emails!", "numOfMsgs": success[1]}, status_code=HTTPStatus.OK)
        return JSONResponse({"message": "Unknown error occurred", "numOfMsgs": success[1]}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    except Exception as e:
        lg.error(f"Couldn't update inbox for user {user_context.username}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@updateRouter.patch("/sent", response_class=JSONResponse)
async def update_sent(
    request: Request,
    days: Optional[int] = Query(None),
    user_context: UserContext = Depends(get_user_context),
    service: Resource = Depends(get_service),
) -> JSONResponse:
    # TODO: Auth
    try:
        success = await run_in_threadpool(update_msgs_list, service, user_context, ["SENT"], days or 30)
        if await success:
            return JSONResponse({"message": "Successfully updated sent emails!"}, status_code=HTTPStatus.OK)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    except Exception as e:
        lg.error(f"Couldn't update sent for user {user_context.username}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


# &============================================ Auth =============================================

authRouter = APIRouter(prefix="/auth")


async def google_login(user_context: UserContext = Depends(get_user_context)):
    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    # token = flow.run_local_server(port=9000)
    dumped_token = flow.run_local_server(port=9000).to_json()
    encrypted_token = encrypt(dumped_token)

    # TODO: save to redis

    if await save_token(user_context, encrypted_token):
        return JSONResponse({"message": "Successfully updated your Gmail API token"}, status_code=HTTPStatus.OK)
    return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@authRouter.get("/check", response_class=JSONResponse)
def check_authorization(
    user_context: UserContext = Depends(get_user_context),
):
    pass
