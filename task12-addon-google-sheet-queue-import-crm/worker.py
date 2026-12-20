import base64
import hashlib
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xmlrpc.client

SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
TOKEN_URL = "https://oauth2.googleapis.com/token"
_TOKEN_CACHE = {}


def load_env_file(env_path=None, override=False):
    if env_path is None:
        env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if override:
                os.environ[key] = val
            else:
                os.environ.setdefault(key, val)


def setup_logger(log_dir):
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, "worker.log")
    logger = logging.getLogger("sheet_queue_worker")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)

    logger.addHandler(sh)
    logger.addHandler(fh)
    return logger


def _b64url_encode(data_bytes):
    return base64.urlsafe_b64encode(data_bytes).rstrip(b"=").decode("ascii")


def _sign_jwt_rs256(private_key_pem, payload_dict):
    header = {"alg": "RS256", "typ": "JWT"}
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload_dict, separators=(',', ':')).encode('utf-8'))}"
    ).encode("ascii")

    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        key = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
        signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        return f"{signing_input.decode('ascii')}.{_b64url_encode(signature)}"
    except ImportError as exc:
        raise RuntimeError(
            "Missing 'cryptography' library. Install with: pip install cryptography"
        ) from exc


class GoogleSheetsClient:
    def __init__(self, spreadsheet_id, sheet_name, credentials_path):
        self.spreadsheet_id = spreadsheet_id.strip()
        self.sheet_name = (sheet_name or "Sheet1").strip()
        self.credentials_path = credentials_path.strip()

    def _get_token(self):
        if not os.path.exists(self.credentials_path):
            raise FileNotFoundError(f"Credentials file not found: {self.credentials_path}")

        with open(self.credentials_path, "r", encoding="utf-8") as f:
            sa_info = json.load(f)

        client_email = sa_info.get("client_email")
        private_key = sa_info.get("private_key")
        token_uri = sa_info.get("token_uri") or TOKEN_URL
        if not client_email or not private_key:
            raise ValueError("Invalid Service Account JSON: missing client_email or private_key")

        cache_key = hashlib.sha256(f"{client_email}:{self.credentials_path}".encode("utf-8")).hexdigest()
        now = int(time.time())
        cached = _TOKEN_CACHE.get(cache_key)
        if cached and cached.get("expires_at", 0) - 60 > now:
            return cached["access_token"]

        assertion = _sign_jwt_rs256(
            private_key,
            {
                "iss": client_email,
                "scope": SHEETS_SCOPE,
                "aud": token_uri,
                "iat": now,
                "exp": now + 3600,
            },
        )
        body = urllib.parse.urlencode(
            {
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            token_uri,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OAuth2 token error {exc.code}: {err}") from exc

        token = data.get("access_token")
        if not token:
            raise RuntimeError(f"Missing access_token in OAuth2 response: {data}")

        _TOKEN_CACHE[cache_key] = {
            "access_token": token,
            "expires_at": now + int(data.get("expires_in") or 3600),
        }
        return token

    def _request(self, method, path, payload=None):
        token = self._get_token()
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{self.spreadsheet_id}{path}"
        data = None
        headers = {"Authorization": f"Bearer {token}"}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            err = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Google Sheets HTTPError {exc.code}: {err}") from exc

    def read_rows(self, start_row=2):
        rng = urllib.parse.quote(f"{self.sheet_name}!A{start_row}:I")
        res = self._request("GET", f"/values/{rng}")
        return res.get("values", [])

    def update_row(self, row_number, values):
        rng = urllib.parse.quote(f"{self.sheet_name}!A{row_number}:I{row_number}")
        body = {
            "range": f"{self.sheet_name}!A{row_number}:I{row_number}",
            "majorDimension": "ROWS",
            "values": [values],
        }
        self._request("PUT", f"/values/{rng}?valueInputOption=USER_ENTERED", payload=body)


class OdooClient:
    def __init__(self, url, db, login, password, protocol="jsonrpc"):
        self.url = url.rstrip("/")
        self.db = db
        self.login = login
        self.password = password
        self.protocol = (protocol or "jsonrpc").lower()
        self.uid = None

    def _jsonrpc(self, endpoint, params):
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "params": params,
            "id": int(time.time() * 1000),
        }
        req = urllib.request.Request(
            f"{self.url}{endpoint}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                res = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Odoo HTTP {exc.code}: {err}") from exc

        if res.get("error"):
            err_data = res["error"].get("data", {})
            msg = err_data.get("message") or res["error"].get("message") or str(res["error"])
            raise RuntimeError(f"Odoo RPC error: {msg}")
        return res.get("result")

    def authenticate(self):
        if self.protocol == "xmlrpc":
            common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
            uid = common.authenticate(self.db, self.login, self.password, {})
            if not uid:
                raise RuntimeError("Odoo XML-RPC authentication failed")
            self.uid = uid
            return uid

        uid = self._jsonrpc(
            "/jsonrpc",
            {
                "service": "common",
                "method": "login",
                "args": [self.db, self.login, self.password],
            },
        )
        if not uid:
            raise RuntimeError("Odoo JSON-RPC authentication failed")
        self.uid = uid
        return uid

    def create_lead(self, vals):
        if not self.uid:
            self.authenticate()

        if self.protocol == "xmlrpc":
            models_proxy = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")
            lead_id = models_proxy.execute_kw(
                self.db,
                self.uid,
                self.password,
                "crm.lead",
                "create",
                [vals],
            )
            return lead_id

        lead_id = self._jsonrpc(
            "/jsonrpc",
            {
                "service": "object",
                "method": "execute_kw",
                "args": [
                    self.db,
                    self.uid,
                    self.password,
                    "crm.lead",
                    "create",
                    [vals],
                ],
            },
        )
        return lead_id


def build_idempotency_key(deal_name, phone, email, event):
    raw = "|".join(
        [
            (email or "").strip().lower(),
            (phone or "").strip(),
            (event or "").strip().lower(),
            (deal_name or "").strip().lower(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_state(state_path):
    if not os.path.exists(state_path):
        return {}
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state_path, state):
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    tmp_path = f"{state_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, state_path)


def normalize_row(row):
    padded = list(row) + [""] * (9 - len(row))
    status = (padded[0] or "").strip().upper()
    deal_name = (padded[1] or "").strip()
    phone = (padded[2] or "").strip()
    email = (padded[3] or "").strip()
    event = (padded[4] or "").strip()
    try:
        retry_count = int(str(padded[5] or "0").strip() or 0)
    except ValueError:
        retry_count = 0
    last_error = (padded[6] or "").strip()
    odoo_lead_id = (padded[7] or "").strip()
    processed_at = (padded[8] or "").strip()
    return {
        "status": status,
        "deal_name": deal_name,
        "phone": phone,
        "email": email,
        "event": event,
        "retry_count": retry_count,
        "last_error": last_error,
        "odoo_lead_id": odoo_lead_id,
        "processed_at": processed_at,
    }


def is_stale_processing(processed_at, lock_timeout_sec):
    if not processed_at:
        return True
    try:
        ts = float(processed_at)
        return (time.time() - ts) > lock_timeout_sec
    except ValueError:
        return False


def process_once(sheets, odoo, state, state_path, max_retries, lock_timeout_sec, logger):
    rows = sheets.read_rows(start_row=2)
    if not rows:
        logger.info("No rows found in Google Sheet queue.")
        return

    for idx, raw_row in enumerate(rows, start=2):
        item = normalize_row(raw_row)
        status = item["status"]

        if status == "DONE":
            continue
        if status == "ERROR":
            continue
        if status == "PROCESSING":
            if not is_stale_processing(item["processed_at"], lock_timeout_sec):
                logger.info("Row %s is currently PROCESSING, skipping.", idx)
                continue
            logger.warning("Row %s has stale PROCESSING lock, reclaiming.", idx)
        elif status != "NEW":
            continue

        if not item["deal_name"]:
            err_msg = "Missing deal_name"
            retry_count = item["retry_count"] + 1
            sheets.update_row(
                idx,
                [
                    "ERROR",
                    item["deal_name"],
                    item["phone"],
                    item["email"],
                    item["event"],
                    retry_count,
                    err_msg,
                    item["odoo_lead_id"],
                    str(int(time.time())),
                ],
            )
            logger.error("Row %s failed validation: %s", idx, err_msg)
            continue

        idem_key = build_idempotency_key(
            item["deal_name"], item["phone"], item["email"], item["event"]
        )
        if idem_key in state and state[idem_key].get("lead_id"):
            existing_lead_id = state[idem_key]["lead_id"]
            logger.info("Row %s already created in Odoo (lead_id=%s), marking DONE.", idx, existing_lead_id)
            sheets.update_row(
                idx,
                [
                    "DONE",
                    item["deal_name"],
                    item["phone"],
                    item["email"],
                    item["event"],
                    item["retry_count"],
                    "",
                    str(existing_lead_id),
                    str(int(time.time())),
                ],
            )
            continue

        # Lock row: NEW -> PROCESSING
        lock_ts = str(int(time.time()))
        sheets.update_row(
            idx,
            [
                "PROCESSING",
                item["deal_name"],
                item["phone"],
                item["email"],
                item["event"],
                item["retry_count"],
                item["last_error"],
                item["odoo_lead_id"],
                lock_ts,
            ],
        )
        logger.info("Row %s locked as PROCESSING (%s).", idx, item["deal_name"])

        vals = {
            "name": item["deal_name"],
            "type": "opportunity",
            "phone": item["phone"] or False,
            "email_from": item["email"] or False,
        }
        if item["event"]:
            vals["description"] = f"Event: {item['event']}"

        try:
            lead_id = odoo.create_lead(vals)
            state[idem_key] = {
                "lead_id": lead_id,
                "deal_name": item["deal_name"],
                "updated_at": int(time.time()),
            }
            save_state(state_path, state)

            sheets.update_row(
                idx,
                [
                    "DONE",
                    item["deal_name"],
                    item["phone"],
                    item["email"],
                    item["event"],
                    item["retry_count"],
                    "",
                    str(lead_id),
                    str(int(time.time())),
                ],
            )
            logger.info("Row %s DONE -> created crm.lead id=%s.", idx, lead_id)
        except Exception as exc:
            err_msg = str(exc).strip()[:500]
            retry_count = item["retry_count"] + 1
            next_status = "ERROR" if retry_count >= max_retries else "NEW"
            sheets.update_row(
                idx,
                [
                    next_status,
                    item["deal_name"],
                    item["phone"],
                    item["email"],
                    item["event"],
                    retry_count,
                    err_msg,
                    item["odoo_lead_id"],
                    str(int(time.time())),
                ],
            )
            logger.error(
                "Row %s failed (retry %s/%s, next=%s): %s",
                idx,
                retry_count,
                max_retries,
                next_status,
                err_msg,
            )


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    env_path = os.path.join(base_dir, ".env")
    # override=True để luôn ưu tiên GOOGLE_SHEET_ID trong .env nếu bạn sửa file .env
    load_env_file(env_path, override=True)

    log_dir_env = os.environ.get("LOG_DIR", "logs").strip()
    log_dir = log_dir_env if os.path.isabs(log_dir_env) else os.path.join(base_dir, log_dir_env)
    logger = setup_logger(log_dir)

    spreadsheet_id = os.environ.get("GOOGLE_SHEET_ID", "").strip()
    sheet_name = os.environ.get("GOOGLE_SHEET_NAME", "Sheet1").strip()

    creds_env = os.environ.get("GOOGLE_CREDENTIALS_JSON", "credentials.json").strip()
    credentials_path = creds_env if os.path.isabs(creds_env) else os.path.join(base_dir, creds_env)

    odoo_url = os.environ.get("ODOO_URL", "http://localhost:8070").strip()
    odoo_db = os.environ.get("ODOO_DB", "").strip()
    odoo_login = os.environ.get("ODOO_LOGIN", "").strip()
    odoo_password = os.environ.get("ODOO_PASSWORD", "").strip()
    odoo_protocol = os.environ.get("ODOO_PROTOCOL", "jsonrpc").strip()

    max_retries = int(os.environ.get("MAX_RETRIES", "3"))
    poll_interval = int(os.environ.get("POLL_INTERVAL_SEC", "0"))
    lock_timeout_sec = int(os.environ.get("LOCK_TIMEOUT_SEC", "300"))
    state_path = os.path.join(log_dir, "idempotency_state.json")

    if not spreadsheet_id or not odoo_db or not odoo_login or not odoo_password:
        logger.error(
            "Missing required env vars: GOOGLE_SHEET_ID (in .env), ODOO_DB, ODOO_LOGIN, ODOO_PASSWORD"
        )
        sys.exit(1)

    sheets = GoogleSheetsClient(spreadsheet_id, sheet_name, credentials_path)
    odoo = OdooClient(odoo_url, odoo_db, odoo_login, odoo_password, protocol=odoo_protocol)
    state = load_state(state_path)

    if poll_interval > 0:
        logger.info("Starting daemon loop (interval=%ss)...", poll_interval)
        while True:
            try:
                process_once(
                    sheets, odoo, state, state_path, max_retries, lock_timeout_sec, logger
                )
            except Exception as exc:
                logger.exception("Worker loop error: %s", exc)
            time.sleep(poll_interval)
    else:
        process_once(sheets, odoo, state, state_path, max_retries, lock_timeout_sec, logger)


if __name__ == "__main__":
    main()