import re
from decimal import Decimal, InvalidOperation


def norm_id(val) -> str:
    if val is None:
        return ""
    return str(val).strip()


def norm_phone(val) -> str:
    if not val:
        return ""
    digits = re.sub(r"\D+", "", str(val))
    if digits.startswith("84") and len(digits) >= 10:
        digits = "0" + digits[2:]
    return digits


def norm_email(val) -> str:
    if not val:
        return ""
    return str(val).strip().lower()


def norm_amount(val) -> str:
    if val is None or str(val).strip() == "":
        return "0"
    cleaned = str(val).replace(",", "").replace(" ", "").strip()
    try:
        d = Decimal(cleaned).quantize(Decimal("0.01"))
        return format(d.normalize(), "f") if d != 0 else "0"
    except InvalidOperation:
        return cleaned.lower()


def norm_stage(val, stage_map: dict[str, str] | None = None) -> str:
    if not val:
        return ""
    s = str(val).strip().lower()
    if stage_map:
        s = stage_map.get(s, s).strip().lower()
    return s