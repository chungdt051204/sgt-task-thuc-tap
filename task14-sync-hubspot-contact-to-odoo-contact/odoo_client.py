import xmlrpc.client
from normalizer import norm_email, norm_phone


class OdooPartnerClient:
    def __init__(self, url: str, db: str, user: str, api_key: str):
        self.db = db
        self.api_key = api_key
        self.common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
        self.models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")
        self.uid = self.common.authenticate(db, user, api_key, {})
        if not self.uid:
            raise RuntimeError("Odoo authentication failed.")
        self._country_cache: dict[str, int] = {}

    def _exec(self, model: str, method: str, args: list, kwargs: dict | None = None):
        if kwargs:
            return self.models.execute_kw(
                self.db, self.uid, self.api_key, model, method, args, kwargs
            )
        return self.models.execute_kw(
            self.db, self.uid, self.api_key, model, method, args
        )

    @staticmethod
    def _first_id(result) -> int | None:
        if isinstance(result, list):
            if not result:
                return None
            first = result[0]
            return int(first[0] if isinstance(first, list) else first)
        if isinstance(result, int):
            return result
        return None

    def find_country_id(self, name_or_code: str | None) -> int | bool:
        key = (name_or_code or "").strip().lower()
        if not key:
            return False
        if key in self._country_cache:
            return self._country_cache[key]

        domain = ["|", ("name", "=ilike", key), ("code", "=ilike", key)]
        ids = self._exec("res.country", "search", [domain], {"limit": 1})
        country_id = self._first_id(ids)
        if country_id:
            self._country_cache[key] = country_id
            return country_id
        return False

    def find_existing_partner(self, hs_id: str, email: str, phone: str) -> int | None:
        if hs_id:
            ids = self._exec(
                "res.partner",
                "search",
                [[("x_hubspot_contact_id", "=", hs_id)]],
                {"limit": 1},
            )
            partner_id = self._first_id(ids)
            if partner_id:
                return partner_id

        clean_email = norm_email(email)
        if clean_email:
            ids = self._exec(
                "res.partner",
                "search",
                [[("email", "=ilike", clean_email)]],
                {"limit": 1},
            )
            partner_id = self._first_id(ids)
            if partner_id:
                return partner_id

        clean_phone = norm_phone(phone)
        if clean_phone:
            rows = self._exec(
                "res.partner",
                "search_read",
                [[("phone", "!=", False)]],
                {"fields": ["id", "phone"], "limit": 500},
            )
            for r in rows:
                if norm_phone(r.get("phone")) == clean_phone:
                    return int(r["id"])

        return None

    def upsert_partner(self, hs_id: str, email: str, phone: str, vals: dict) -> tuple[str, int]:
        partner_id = self.find_existing_partner(hs_id, email, phone)
        if partner_id is not None:
            pid = int(partner_id)
            self._exec("res.partner", "write", [[pid], dict(vals)])
            return ("updated", pid)

        created_res = self._exec("res.partner", "create", [dict(vals)])
        new_id = self._first_id(created_res)
        if new_id is None:
            raise RuntimeError(f"Unexpected Odoo create response: {created_res!r}")
        return ("created", new_id)