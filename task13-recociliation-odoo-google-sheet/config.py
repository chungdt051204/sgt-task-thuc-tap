import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    odoo_url: str
    odoo_db: str
    odoo_user: str
    odoo_api_key: str
    google_credentials_file: str
    source_spreadsheet_id: str
    source_sheet_range: str
    result_spreadsheet_id: str
    result_sheet_name: str
    sync_state_file: str
    sync_buffer_minutes: int
    write_mode: str


def load_config() -> Config:
    return Config(
        odoo_url=os.environ["ODOO_URL"].rstrip("/"),
        odoo_db=os.environ["ODOO_DB"],
        odoo_user=os.environ["ODOO_USER"],
        odoo_api_key=os.environ["ODOO_API_KEY"],
        google_credentials_file=os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json"),
        source_spreadsheet_id=os.environ["SOURCE_SPREADSHEET_ID"],
        source_sheet_range=os.getenv("SOURCE_SHEET_RANGE", "Deals!A:F"),
        result_spreadsheet_id=os.environ["RESULT_SPREADSHEET_ID"],
        result_sheet_name=os.getenv("RESULT_SHEET_NAME", "reconciliation_result"),
        sync_state_file=os.getenv("SYNC_STATE_FILE", "state.json"),
        sync_buffer_minutes=int(os.getenv("SYNC_BUFFER_MINUTES", "5")),
        write_mode=os.getenv("WRITE_MODE", "replace").strip().lower(),
    )