import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    ODOO_URL: str = os.getenv("ODOO_URL", "http://localhost:8070").rstrip("/")
    ODOO_DB: str = os.getenv("ODOO_DB", "")
    ODOO_USER: str = os.getenv("ODOO_USER", "")
    ODOO_API_KEY: str = os.getenv("ODOO_API_KEY", "")

    def validate(self) -> None:
        missing = [
            name
            for name, val in [
                ("ODOO_DB", self.ODOO_DB),
                ("ODOO_USER", self.ODOO_USER),
                ("ODOO_API_KEY", self.ODOO_API_KEY),
            ]
            if not val
        ]
        if missing:
            raise RuntimeError(f"Thiếu biến môi trường bắt buộc: {', '.join(missing)}")


settings = Settings()