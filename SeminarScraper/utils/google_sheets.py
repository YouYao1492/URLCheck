"""
Google Sheets update module using service account authentication.
"""
import json
import os
from typing import List

from ..sites.models import Seminar

# Scopes needed for Google Sheets API
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def get_credentials():
    """
    Get Google service account credentials from environment variable.
    Reads GOOGLE_SERVICE_ACCOUNT_JSON from environment.
    """
    from google.oauth2 import service_account

    service_account_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not service_account_json:
        raise ValueError("GOOGLE_SERVICE_ACCOUNT_JSON environment variable is not set")

    try:
        service_account_info = json.loads(service_account_json)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid GOOGLE_SERVICE_ACCOUNT_JSON format: {e}")

    credentials = service_account.Credentials.from_service_account_info(
        service_account_info, scopes=SCOPES
    )
    return credentials


def get_sheets_service():
    """Create Google Sheets API service object."""
    from googleapiclient.discovery import build

    credentials = get_credentials()
    service = build("sheets", "v4", credentials=credentials)
    return service


def update_sheet(seminars: List[Seminar]):
    """
    Update Google Sheets with seminar data.
    Clears existing data and writes new data with header row.

    Args:
        seminars: List of Seminar objects to write to the sheet
    """
    spreadsheet_id = os.environ.get("SPREADSHEET_ID")
    sheet_name = os.environ.get("SHEET_NAME", "Seminars")

    if not spreadsheet_id:
        raise ValueError("SPREADSHEET_ID environment variable is not set")

    service = get_sheets_service()

    # Build data rows
    values = [["活動名稱", "活動日期", "活動地點", "報名連結", "來源網站"]]

    for seminar in seminars:
        values.append([
            seminar.title,
            seminar.date,
            seminar.location,
            seminar.link,
            seminar.source,
        ])

    range_name = f"{sheet_name}!A1"

    # Clear existing data
    service.spreadsheets().values().clear(
        spreadsheetId=spreadsheet_id,
        range=range_name,
        body={}
    ).execute()

    # Write new data
    body = {
        "values": values
    }

    result = service.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=range_name,
        valueInputOption="RAW",
        body=body
    ).execute()

    print(f"Updated {result.get('updatedCells', 0)} cells in Google Sheets")
    return result