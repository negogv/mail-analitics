from http import HTTPStatus
from typing import Optional
from warnings import deprecated

import psycopg

# from google.auth.transport.requests import Request
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import JSONResponse
from googleapiclient.discovery import Resource
from googleapiclient.errors import HttpError
from icecream import ic
from negogv_log import log_exception

from src.api.auth import login_user, reg_user, start_new_session
from src.base import get_service, get_user_context, lg
from src.db.queries import (
    check_token_exists,
    get_active_session_user_id,
    get_user_id_by_email,
    retrieve_token,
    save_token,
    set_current_token,
)
from src.methods.request_api import google_auth, retrieve_msg_list, sync_unsynced_details, update_msgs_list
from src.models import UserContext

# &============================================ Update emails_ids table =============================================

updateRouter = APIRouter(prefix="/update")


@updateRouter.patch("/inbox", response_class=JSONResponse)
@deprecated("Legacy auth: uses header-based UserContext and the file-based Gmail service instead of the session and DB token")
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
            return JSONResponse({"message": "Successfully updated inbox emails!", "numOfMsgs": len(success[1])}, status_code=HTTPStatus.OK)
        return JSONResponse(
            {"message": "Unknown error occurred", "numOfMsgs": len(success[1])}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR
        )
    except Exception as e:
        lg.error(f"Couldn't update inbox for user {user_context.username}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@updateRouter.patch("/sent", response_class=JSONResponse)
@deprecated("Legacy auth: uses header-based UserContext and the file-based Gmail service instead of the session and DB token")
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


@authRouter.post("/login", response_class=JSONResponse)
async def login(request: Request):
    """
    If there is no session and no token

    Use to signup/login the user
    runs google sign in, checks wether the user is already registered, does registration if needed and sends logged in cookies
    """
    # after all of that the user is redirected to some profile page, sees his inboxes and can send some requests

    if session_secret := request.cookies.get("session_secret"):
        if await get_active_session_user_id(session_secret) is not None:
            return JSONResponse({"message": "Already authorized"}, status_code=HTTPStatus.OK)

    try:
        creds, usr_email = google_auth()
        usr_id = await get_user_id_by_email(usr_email)

        if usr_id is None:
            token, usr_id = await reg_user(creds, usr_email)
        else:
            token = await login_user(creds, usr_email, usr_id)

        await save_token(token)
        session_secret = await start_new_session(usr_id)

    except (HttpError, RuntimeError) as error:
        lg.error("Google rejected the login request")
        log_exception(error)
        return JSONResponse({"message": "Google authorization failed"}, status_code=HTTPStatus.BAD_GATEWAY)
    except psycopg.Error as error:
        lg.error("Database operation failed during login")
        log_exception(error)
        return JSONResponse({"message": "Login is temporarily unavailable"}, status_code=HTTPStatus.SERVICE_UNAVAILABLE)
    except Exception as error:
        lg.error("Unexpected error during login")
        log_exception(error)
        return JSONResponse({"message": "Unable to complete login"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)

    response = JSONResponse({"message": "Authorized"}, status_code=HTTPStatus.OK)
    response.set_cookie("session_secret", session_secret, httponly=True, secure=True, samesite="lax")
    return response


@authRouter.patch("/gtoken", response_class=JSONResponse)
@deprecated("Legacy auth: built around UserContext and file-based token logic; should start from the session cookie and save credentials via save_token")
async def patch_gtoken(usr_ctx: UserContext = Depends(get_user_context)):
    if await retrieve_token(usr_ctx):
        return JSONResponse({"message": "Successfully updated your Gmail API token"}, status_code=HTTPStatus.OK)

    lg.info("creating new token")
    token_path = await create_token(usr_ctx)
    if token_path:
        set_current_token(token_path)
        return JSONResponse({"message": "Google login is was successful, token was saved to the DB"})
    return JSONResponse({"message": "Google login has been interrupted, no token was updated"}, status_code=HTTPStatus.BAD_GATEWAY)


@authRouter.get("/check", response_class=JSONResponse)
@deprecated("Legacy auth: checks the header-based UserContext instead of the session cookie")
async def check_authorization(user_context: UserContext = Depends(get_user_context)):
    if await check_token_exists(user_context):
        return JSONResponse({"message": "Authorized"}, status_code=HTTPStatus.OK)
    return JSONResponse({"message": "Unauthorized"}, status_code=HTTPStatus.UNAUTHORIZED)
