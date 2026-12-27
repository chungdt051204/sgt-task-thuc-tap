from google.oauth2 import service_account
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
RESULT_HEADERS = ["output ID", "Field", "Odoo Value", "Sheet Value", "Status"]


class SheetsClient:
    def __init__(self, credentials_file: str):
        creds = service_account.Credentials.from_service_account_file(credentials_file, scopes=SCOPES)
        self.service = build("sheets", "v4", credentials=creds, cache_discovery=False)
        self.sheet_api = self.service.spreadsheets()

    def read_deals(self, spreadsheet_id: str, range_name: str) -> list[dict]:
        resp = self.sheet_api.values().get(spreadsheetId=spreadsheet_id, range=range_name).execute()
        values = resp.get("values", [])
        if len(values) < 2:
            return []

        headers = [h.strip().lower() for h in values[0]]
        deals = []
        for row in values[1:]:
            if not any(cell.strip() for cell in row if isinstance(cell, str)):
                continue
            item = {headers[i]: row[i] if i < len(row) else "" for i in range(len(headers))}
            deal_id = str(item.get("deal_id", "")).strip()
            if not deal_id:
                continue
            deals.append({
                "deal_id": deal_id,
                "phone": item.get("phone", ""),
                "email": item.get("email", ""),
                "amount": item.get("amount", ""),
                "stage": item.get("stage", ""),
                "modified_date": item.get("modified_date", ""),
            })
        return deals

    def ensure_result_header(self, spreadsheet_id: str, sheet_name: str) -> None:
        range_name = f"{sheet_name}!A1:E1"
        resp = self.sheet_api.values().get(spreadsheetId=spreadsheet_id, range=range_name).execute()
        values = resp.get("values", [])
        if not values or values[0] != RESULT_HEADERS:
            self.sheet_api.values().update(
                spreadsheetId=spreadsheet_id,
                range=range_name,
                valueInputOption="RAW",
                body={"values": [RESULT_HEADERS]},
            ).execute()

    def write_results(self, spreadsheet_id: str, sheet_name: str, rows: list[list], mode: str = "replace") -> None:
        self.ensure_result_header(spreadsheet_id, sheet_name)
        if mode == "append":
            if rows:
                self.sheet_api.values().append(
                    spreadsheetId=spreadsheet_id,
                    range=f"{sheet_name}!A:E",
                    valueInputOption="RAW",
                    insertDataOption="INSERT_ROWS",
                    body={"values": rows},
                ).execute()
            return

        # replace mode: clear old data below header, then write
        self.sheet_api.values().clear(
            spreadsheetId=spreadsheet_id,
            range=f"{sheet_name}!A2:E",
        ).execute()
        if rows:
            self.sheet_api.values().update(
                spreadsheetId=spreadsheet_id,
                range=f"{sheet_name}!A2",
                valueInputOption="RAW",
                body={"values": rows},
            ).execute()