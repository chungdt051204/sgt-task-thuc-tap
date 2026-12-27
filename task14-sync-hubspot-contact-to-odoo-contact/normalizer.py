import re


def norm_email(val: str | None) -> str:
    return (val or "").strip().lower()


def norm_phone(val: str | None) -> str:
    if not val:
        return ""
    digits = re.sub(r"\D+", "", str(val))
    if digits.startswith("84") and len(digits) >= 10:
        digits = "0" + digits[2:]
    return digits


def norm_website(val: str | None) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if not s.startswith(("http://", "https://")):
        return "https://" + s
    return s


def build_full_name(firstname: str | None, lastname: str | None, email: str | None) -> str:
    parts = [p.strip() for p in (firstname or "", lastname or "") if p and p.strip()]
    if parts:
        return " ".join(parts)
    return (email or "").strip() or "HubSpot Contact"