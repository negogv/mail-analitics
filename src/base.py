import os
from environs import env
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from negogv_log import setup_logger, log_exception
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow


env.read_env()
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
TOKEN = env.str("TOKEN")
LOGS = env.str("LOGS")
CREDENTIALS = env.str("CREDENTIALS")

lg = setup_logger(LOGS, "ERROR")


def get_service():
    try:
        creds = None
        if os.path.exists(TOKEN):
            creds = Credentials.from_authorized_user_file(TOKEN, SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS, SCOPES)
                creds = flow.run_local_server(port=0)
            with open(TOKEN, "w") as token:
                token.write(creds.to_json())

        service = build("gmail", "v1", credentials=creds)

        return service
    except Exception as error:
        lg.error("An error occurred on get_service:")
        log_exception(error)
        return None
