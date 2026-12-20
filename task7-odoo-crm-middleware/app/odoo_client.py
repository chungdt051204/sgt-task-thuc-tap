import xmlrpc.client
from typing import Optional
from app.config import settings
from app.schemas import CreateDealRequest


class OdooCrmClient:
    def __init__(self) -> None:
        settings.validate()
        self.url = settings.ODOO_URL
        self.db = settings.ODOO_DB
        self.user = settings.ODOO_USER
        self.api_key = settings.ODOO_API_KEY
        self._common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
        self._models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")
        self._uid: Optional[int] = None

    def authenticate(self) -> int:
        if self._uid is None:
            uid = self._common.authenticate(self.db, self.user, self.api_key, {})
            if not uid:
                raise PermissionError("Không xác thực được với Odoo 19. Kiểm tra DB, User và API Key.")
            self._uid = int(uid)
        return self._uid

    def _execute(self, model: str, method: str, *args, **kwargs):
        uid = self.authenticate()
        return self._models.execute_kw(self.db, uid, self.api_key, model, method, list(args), kwargs)

    @staticmethod
    def _extract_id(result) -> int:
        if isinstance(result, list):
            if not result:
                raise RuntimeError("Odoo tạo bản ghi nhưng trả về danh sách ID rỗng.")
            return int(result[0])
        return int(result)

    def find_or_create_partner(self, payload: CreateDealRequest) -> tuple[int, bool]:
        email = (payload.email or "").strip()
        phone = (payload.phone or "").strip()
        firstname = (payload.firstname or "").strip()
        lastname = (payload.lastname or "").strip()

        partner_id: Optional[int] = None

        if email:
            found_ids = self._execute("res.partner", "search", [["email", "=", email]], limit=1)
            if found_ids:
                partner_id = self._extract_id(found_ids)

        if partner_id is None and phone:
            found_ids = self._execute("res.partner", "search", [["phone", "=", phone]], limit=1)
            if found_ids:
                partner_id = self._extract_id(found_ids)

        if partner_id is not None:
            return partner_id, False

        full_name = f"{firstname} {lastname}".strip() or email or phone
        vals = {"name": full_name}
        if email:
            vals["email"] = email
        if phone:
            vals["phone"] = phone

        raw_new_id = self._execute("res.partner", "create", [vals])
        new_id = self._extract_id(raw_new_id)
        return new_id, True

    def create_opportunity(self, payload: CreateDealRequest, partner_id: int) -> int:
        email = (payload.email or "").strip()
        phone = (payload.phone or "").strip()
        source = (payload.source or "").strip()
        event = (payload.event or "").strip()
        note = (payload.note or "").strip()

        description_lines = []
        if source:
            description_lines.append(f"Source: {source}")
        if event:
            description_lines.append(f"Event: {event}")
        if note:
            description_lines.append(f"Note: {note}")

        vals = {
            "name": payload.deal_name.strip(),
            "type": "opportunity",
            "partner_id": partner_id,
            "description": "\n".join(description_lines),
        }
        if email:
            vals["email_from"] = email
        if phone:
            vals["phone"] = phone

        raw_deal_id = self._execute("crm.lead", "create", [vals])
        return self._extract_id(raw_deal_id)