import hashlib
from http import HTTPStatus
from typing import Annotated, Optional

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse, Response
from googleapiclient.discovery import Resource
from googleapiclient.errors import HttpError
from negogv_log import log_exception

from src.api.auth import login_user, reg_user, start_new_session
from src.base import get_current_user_id, get_gmail_service, get_inbox_context, lg
from src.db.queries import (
    delete_inbox,
    delete_session,
    get_active_session_user_id,
    get_inbox_id_by_email,
    get_inboxes_by_user,
    get_login_account,
    get_user_id_by_email,
    insert_inbox,
    save_token,
)
from src.methods.request_api import add_inbox_emails, google_auth, retrieve_msg_list, sync_unsynced_details, update_msgs_list
from src.models import InboxContext

# &============================================ Update emails_ids table =============================================

updateRouter = APIRouter(prefix="/update")


@updateRouter.patch("/inbox", response_class=JSONResponse)
async def update_inbox(
    request: Request,
    background_tasks: BackgroundTasks,
    days: Optional[int] = Query(None),
    inbox: InboxContext = Depends(get_inbox_context),
    service: Resource = Depends(get_gmail_service),
) -> JSONResponse:
    try:
        success = await update_msgs_list(service, inbox, ["INBOX"], days or 30)  # updated email_ids
        if success[0]:
            await retrieve_msg_list(service, success[1], inbox)
            background_tasks.add_task(sync_unsynced_details, inbox)
            return JSONResponse({"message": "Successfully updated inbox emails!", "numOfMsgs": len(success[1])}, status_code=HTTPStatus.OK)
        return JSONResponse(
            {"message": "Unknown error occurred", "numOfMsgs": len(success[1])}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR
        )
    except Exception as e:
        lg.error(f"Couldn't update inbox for user {inbox.user_id}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@updateRouter.patch("/inbox/add", response_class=JSONResponse)
async def add_emails_to_inbox(
    limit: Annotated[int, Query(gt=0)],
    inbox: InboxContext = Depends(get_inbox_context),
    service: Resource = Depends(get_gmail_service),
) -> JSONResponse:
    try:
        complete, added = await add_inbox_emails(service, inbox, limit)
        if complete:
            return JSONResponse({"message": "Successfully updated inbox emails!", "numOfMsgs": added}, status_code=HTTPStatus.OK)
        return JSONResponse({"message": "Unable to update the emails", "numOfMsgs": added}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    except Exception as error:
        lg.error(f"Couldn't add emails for user {inbox.user_id}")
        log_exception(error)
        return JSONResponse({"message": "Unable to update the emails"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@updateRouter.patch("/sent", response_class=JSONResponse)
async def update_sent(
    request: Request,
    background_tasks: BackgroundTasks,
    days: Optional[int] = Query(None),
    inbox: InboxContext = Depends(get_inbox_context),
    service: Resource = Depends(get_gmail_service),
) -> JSONResponse:
    try:
        success = await update_msgs_list(service, inbox, ["SENT"], days or 30)
        if success[0]:
            background_tasks.add_task(sync_unsynced_details, inbox)
            return JSONResponse({"message": "Successfully updated sent emails!", "numOfMsgs": len(success[1])}, status_code=HTTPStatus.OK)
        return JSONResponse(
            {"message": "Unknown error occurred", "numOfMsgs": len(success[1])}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR
        )
    except Exception as e:
        lg.error(f"Couldn't update sent for user {inbox.user_id}")
        log_exception(e)
        return JSONResponse({"message": "Unknown error occurred"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


# &============================================ Auth =============================================

authRouter = APIRouter(prefix="/auth")


@authRouter.post("/login", response_class=JSONResponse)
async def login(request: Request):
    """Sign in with Google and start a cookie-based application session."""
    try:
        if session_secret := request.cookies.get("session_secret"):
            if await get_active_session_user_id(session_secret) is not None:
                return JSONResponse({"message": "Already authorized"}, status_code=HTTPStatus.OK)

        creds, usr_email = await google_auth()
        account = await get_login_account(usr_email)
        if account is None:
            token, usr_id = await reg_user(creds, usr_email)
            await save_token(token)
        else:
            usr_id, inbox_id = account
            if inbox_id is not None:
                await save_token(await login_user(creds, usr_email, usr_id))

        session_secret = await start_new_session(usr_id)

    except (HttpError, RuntimeError) as error:
        lg.error("Google rejected the login request")
        log_exception(error)
        response = JSONResponse({"message": "Google authorization failed"}, status_code=HTTPStatus.BAD_GATEWAY)
    except psycopg.Error as error:
        lg.error("Database operation failed during login")
        log_exception(error)
        response = JSONResponse({"message": "Login is temporarily unavailable"}, status_code=HTTPStatus.SERVICE_UNAVAILABLE)
    except Exception as error:
        lg.error("Unexpected error during login")
        log_exception(error)
        response = JSONResponse({"message": "Unable to complete login"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    else:
        response = JSONResponse({"message": "Authorized"}, status_code=HTTPStatus.OK)
        response.set_cookie("session_secret", session_secret, httponly=True, secure=True, samesite="lax")
        return response

    response.delete_cookie("session_secret")
    return response


@authRouter.patch("/gtoken", response_class=JSONResponse)
async def patch_gtoken(user_id: int = Depends(get_current_user_id)):
    try:
        creds, usr_email = await google_auth(select_account=True)
        owner_id = await get_user_id_by_email(usr_email)
        if owner_id is not None and owner_id != user_id:
            return JSONResponse({"message": "Inbox belongs to another user"}, status_code=HTTPStatus.CONFLICT)

        inbox_id = await get_inbox_id_by_email(usr_email, user_id)
        if inbox_id is None:
            await insert_inbox(usr_email, user_id)

        token = await login_user(creds, usr_email, user_id)
        await save_token(token)
        return JSONResponse({"message": "Successfully updated your Gmail API token"}, status_code=HTTPStatus.OK)
    except (HttpError, RuntimeError) as error:
        lg.error("Google rejected the inbox authorization request")
        log_exception(error)
        return JSONResponse({"message": "Google authorization failed"}, status_code=HTTPStatus.BAD_GATEWAY)
    except Exception as error:
        lg.error("Unexpected error during inbox authorization")
        log_exception(error)
        return JSONResponse({"message": "Unable to update Gmail authorization"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


@authRouter.get("/check", response_class=JSONResponse)
async def check_authorization(user_id: int = Depends(get_current_user_id)):
    inboxes = await get_inboxes_by_user(user_id)
    return JSONResponse(
        {"message": "Authorized", "user_id": user_id, "inboxes": [{"inbox_id": inbox_id, "email": email} for inbox_id, email in inboxes]},
        status_code=HTTPStatus.OK,
    )


@authRouter.delete("/inboxes/{inbox_id}", status_code=HTTPStatus.NO_CONTENT, response_class=Response)
async def unlink_inbox(inbox_id: Annotated[int, Path(gt=0)], user_id: int = Depends(get_current_user_id)) -> Response:
    try:
        deleted = await delete_inbox(inbox_id, user_id)
    except Exception as error:
        lg.error(f"Unable to unlink inbox for user {user_id}")
        log_exception(error)
        raise HTTPException(status_code=HTTPStatus.INTERNAL_SERVER_ERROR, detail="Unable to unlink the inbox") from error

    if not deleted:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail="Inbox not found for this user")
    return Response(status_code=HTTPStatus.NO_CONTENT)


@authRouter.post("/logout", response_class=JSONResponse)
async def logout(request: Request):
    try:
        if session_secret := request.cookies.get("session_secret"):
            secret_hash = hashlib.sha256(session_secret.encode()).hexdigest()
            await delete_session(secret_hash)
    except Exception as error:
        lg.error("Unable to revoke application session")
        log_exception(error)
        response = JSONResponse({"message": "Unable to complete logout"}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
    else:
        response = JSONResponse({"message": "Logged out"}, status_code=HTTPStatus.OK)
    response.delete_cookie("session_secret")
    return response
