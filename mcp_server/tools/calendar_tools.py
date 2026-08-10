import os
import datetime
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar"
]

TOKEN_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "google_auth", "token.json"
)


def get_calendar_service():
    creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    service = build("calendar", "v3", credentials=creds)
    return service


def create_calendar_event(title: str, date: str, time: str, duration_minutes: int = 30, description: str = "", reminder_minutes_before: int = 30):
    """
    date format expected: YYYY-MM-DD (e.g. "2026-08-15")
    time format expected: HH:MM in 24-hour time (e.g. "14:30")
    """
    try:
        service = get_calendar_service()

        start_datetime = datetime.datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
        end_datetime = start_datetime + datetime.timedelta(minutes=duration_minutes)

        event = {
            "summary": title,
            "description": description,
            "start": {
                "dateTime": start_datetime.isoformat(),
                "timeZone": "Asia/Karachi",
            },
            "end": {
                "dateTime": end_datetime.isoformat(),
                "timeZone": "Asia/Karachi",
            },
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": reminder_minutes_before}
                ]
            }
        }

        
        created_event = service.events().insert(calendarId="primary", body=event).execute()

        return {
            "status": "success",
            "event_link": created_event.get("htmlLink"),
            "event_id": created_event.get("id")
        }

    except Exception as e:
        return {"status": "error", "error": str(e)}


if __name__ == "__main__":
    # Quick standalone test
    result = create_calendar_event(
        title="Test Appointment",
        date="2026-08-15",
        time="14:30",
        duration_minutes=30,
        description="This is a test event created by the voice assistant."
    )
    print(result)