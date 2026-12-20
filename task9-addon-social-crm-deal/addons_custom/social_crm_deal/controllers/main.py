import base64
import binascii
import json
import logging
from pathlib import Path
import re

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import Response, request

try:
    from dotenv import dotenv_values
except ImportError:  # Fallback nếu container chưa cài python-dotenv
    dotenv_values = None

_logger = logging.getLogger(__name__)

_ADDON_DIR = Path(__file__).resolve().parent.parent
_ENV_CANDIDATES = [
    _ADDON_DIR / ".env",
    _ADDON_DIR.parent / ".env",
    _ADDON_DIR.parent.parent / ".env",
]

ALLOWED_MIME_TO_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
}

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB sau khi decode base64


def _parse_env_fallback(env_path):
    result = {}
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            result[key.strip()] = val.strip().strip('"').strip("'")
    except Exception:
        _logger.warning("Failed reading fallback .env at %s", env_path, exc_info=True)
    return result


def _load_env_values():
    for env_path in _ENV_CANDIDATES:
        if env_path.is_file():
            if dotenv_values:
                values = dotenv_values(env_path)
            else:
                values = _parse_env_fallback(env_path)
            if values:
                return values, env_path
    return {}, None


_ENV_VALUES, _ENV_PATH = _load_env_values()
DEFAULT_API_KEY = (_ENV_VALUES.get("SOCIAL_CRM_API_KEY") or "").strip()
DEFAULT_ALLOWED_ORIGINS = (_ENV_VALUES.get("SOCIAL_CRM_ALLOWED_ORIGINS") or "*").strip()


class SocialCrmController(http.Controller):

    def _get_expected_api_key(self):
        icp = request.env["ir.config_parameter"].sudo()
        param_key = (
            icp.get_param("social_crm_deal.api_key")
            or icp.get_param("crm_deal_attachment.api_key")
            or ""
        ).strip()
        return param_key or DEFAULT_API_KEY

    def _get_allowed_origins(self):
        icp = request.env["ir.config_parameter"].sudo()
        raw = (icp.get_param("social_crm_deal.allowed_origins") or DEFAULT_ALLOWED_ORIGINS).strip()
        if not raw or raw == "*":
            return "*"
        return [o.strip() for o in raw.split(",") if o.strip()]

    def _cors_headers(self):
        origin = (request.httprequest.headers.get("Origin") or "").strip()
        allowed = self._get_allowed_origins()

        headers = {
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, Authorization, X-API-Key",
            "Access-Control-Max-Age": "86400",
        }

        if allowed == "*":
            if origin:
                headers["Access-Control-Allow-Origin"] = origin
                headers["Vary"] = "Origin"
            else:
                headers["Access-Control-Allow-Origin"] = "*"
        elif origin in allowed:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Vary"] = "Origin"

        return headers

    def _json_response(self, payload, status=200):
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            **self._cors_headers(),
        }
        return Response(
            json.dumps(payload, ensure_ascii=False),
            status=status,
            headers=headers,
        )

    def _is_authorized(self):
        provided_key = (request.httprequest.headers.get("X-API-Key") or "").strip()
        expected_key = (self._get_expected_api_key() or "").strip()
        return bool(expected_key) and provided_key == expected_key

    def _parse_json_object(self):
        try:
            raw_body = request.httprequest.get_data(as_text=True)
            data = json.loads(raw_body) if raw_body else {}
        except Exception:
            return None, self._json_response(
                {"success": False, "error": "Invalid JSON payload"},
                status=400,
            )

        if not isinstance(data, dict):
            return None, self._json_response(
                {"success": False, "error": "JSON body must be an object"},
                status=400,
            )
        return data, None

    def _parse_base64_image(self, raw_b64, declared_mime):
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            raise ValueError("image_base64 is required")

        b64_str = raw_b64.strip()
        detected_mime = (declared_mime or "").strip().lower()

        if b64_str.startswith("data:") and "," in b64_str:
            header, b64_str = b64_str.split(",", 1)
            match = re.match(
                r"^data:([a-zA-Z0-9.+_-]+/[a-zA-Z0-9.+_-]+);base64$",
                header.strip(),
            )
            if match and not detected_mime:
                detected_mime = match.group(1).lower()

        if detected_mime == "image/jpg":
            detected_mime = "image/jpeg"

        if detected_mime not in ALLOWED_MIME_TO_EXT:
            raise ValueError(f"Unsupported mimetype: {detected_mime or 'missing'}")

        try:
            raw_bytes = base64.b64decode(b64_str, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("Invalid base64 image data")

        if not raw_bytes:
            raise ValueError("Decoded image is empty")

        if len(raw_bytes) > MAX_IMAGE_BYTES:
            raise ValueError(f"Image size exceeds limit ({MAX_IMAGE_BYTES} bytes)")

        return raw_bytes, detected_mime

    def _build_safe_filename(self, raw_filename, lead_id, ext):
        base = Path(raw_filename or f"deal_{lead_id}_screenshot").stem
        safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
        if not safe_base:
            safe_base = f"deal_{lead_id}_screenshot"
        return f"lead_{lead_id}_{safe_base}.{ext}"

    @http.route(
        "/social_deal/create",
        type="http",
        auth="public",
        methods=["POST", "OPTIONS"],
        csrf=False,
    )
    def create_social_deal(self, **kwargs):
        if request.httprequest.method == "OPTIONS":
            return Response("", status=204, headers=self._cors_headers())

        if not self._is_authorized():
            return self._json_response(
                {"success": False, "error": "Unauthorized: Invalid or missing X-API-Key"},
                status=401,
            )

        data, err_resp = self._parse_json_object()
        if err_resp:
            return err_resp

        try:
            lead = request.env["crm.lead"].sudo().create_from_social(data)
            return self._json_response(
                {
                    "success": True,
                    "message": "Social CRM deal created successfully",
                    "data": {
                        "lead_id": lead.id,
                        "name": lead.name,
                        "x_social_platform": lead.x_social_platform,
                        "x_social_profile_name": lead.x_social_profile_name,
                        "x_social_profile_url": lead.x_social_profile_url,
                        "x_social_page_url": lead.x_social_page_url,
                        "x_social_post_url": lead.x_social_post_url,
                        "x_social_post_text": lead.x_social_post_text,
                    },
                },
                status=201,
            )
        except ValidationError as exc:
            return self._json_response(
                {"success": False, "error": exc.args[0] if exc.args else str(exc)},
                status=400,
            )
        except Exception:
            _logger.exception("Error while creating social crm.lead")
            return self._json_response(
                {"success": False, "error": "Internal server error"},
                status=500,
            )

    @http.route(
        "/social_deal/attachment",
        type="http",
        auth="public",
        methods=["POST", "OPTIONS"],
        csrf=False,
    )
    def upload_deal_attachment(self, **kwargs):
        if request.httprequest.method == "OPTIONS":
            return Response("", status=204, headers=self._cors_headers())

        if not self._is_authorized():
            return self._json_response(
                {"success": False, "error": "Unauthorized: Invalid or missing X-API-Key"},
                status=401,
            )

        data, err_resp = self._parse_json_object()
        if err_resp:
            return err_resp

        try:
            lead_id = int(data.get("lead_id"))
        except (TypeError, ValueError):
            return self._json_response(
                {"success": False, "error": "lead_id must be a valid integer"},
                status=400,
            )

        lead = request.env["crm.lead"].sudo().browse(lead_id).exists()
        if not lead:
            return self._json_response(
                {"success": False, "error": f"CRM lead with id {lead_id} not found"},
                status=404,
            )

        try:
            raw_bytes, mime = self._parse_base64_image(
                data.get("image_base64"),
                data.get("mimetype"),
            )
        except ValueError as exc:
            return self._json_response(
                {"success": False, "error": str(exc)},
                status=400,
            )

        ext = ALLOWED_MIME_TO_EXT[mime]
        clean_filename = self._build_safe_filename(data.get("filename"), lead.id, ext)

        try:
            attachment = request.env["ir.attachment"].sudo().create({
                "name": clean_filename,
                "datas": base64.b64encode(raw_bytes).decode("ascii"),
                "mimetype": mime,
                "res_model": "crm.lead",
                "res_id": lead.id,
            })
            return self._json_response(
                {
                    "success": True,
                    "message": "Attachment uploaded successfully",
                    "data": {
                        "attachment_id": attachment.id,
                        "lead_id": lead.id,
                        "filename": attachment.name,
                        "mimetype": attachment.mimetype,
                        "size_bytes": len(raw_bytes),
                    },
                },
                status=201,
            )
        except Exception:
            _logger.exception("Error while creating ir.attachment for crm.lead %s", lead.id)
            return self._json_response(
                {"success": False, "error": "Internal server error"},
                status=500,
            )