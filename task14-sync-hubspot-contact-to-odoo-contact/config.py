import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    hubspot_token: str
    hubspot_base_url: str
    odoo_url: str
    odoo_db: str
    odoo_user: str
    odoo_api_key: str
    state_file: str
    buffer_minutes: int
    page_size: int


def load_config() -> Config:
    return Config(
        hubspot_token=os.environ["HUBSPOT_TOKEN"].strip(),
        hubspot_base_url=os.getenv("HUBSPOT_BASE_URL", "https://api.hubapi.com").rstrip("/"),
        odoo_url=os.environ["ODOO_URL"].rstrip("/"),
        odoo_db=os.environ["ODOO_DB"],
        odoo_user=os.environ["ODOO_USER"],
        odoo_api_key=os.environ["ODOO_API_KEY"],
        state_file=os.getenv("SYNC_STATE_FILE", "state.json"),
        buffer_minutes=int(os.getenv("SYNC_BUFFER_MINUTES", "5")),
        page_size=int(os.getenv("HUBSPOT_PAGE_SIZE", "100")),
    )