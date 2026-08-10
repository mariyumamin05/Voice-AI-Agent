import os
import re
import base64
from email.mime.text import MIMEText
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "google_auth", "token.json"
)


def get_gmail_service():
    creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    service = build("gmail", "v1", credentials=creds)
    return service


def send_email(to: str, subject: str, body: str):
    if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', to.strip()):
        return {"status": "error", "error": f"'{to}' is not a valid email address format (missing @ symbol or proper domain)."}
    try:
        service = get_gmail_service()

        message = MIMEText(body)
        message["to"] = to
        message["subject"] = subject

        raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode()

        sent = service.users().messages().send(
            userId="me",
            body={"raw": raw_message}
        ).execute()

        return {"status": "success", "message_id": sent.get("id")}

    except Exception as e:
        return {"status": "error", "error": str(e)}


if __name__ == "__main__":
    # Quick standalone test
    result = send_email(
        to="mariumamin987@gmail.com",
        subject="Test from Voice Assistant",
        body="This is a test email sent through the email tool."
    )
    print(result)