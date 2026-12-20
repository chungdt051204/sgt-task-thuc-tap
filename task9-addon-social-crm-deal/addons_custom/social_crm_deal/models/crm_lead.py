from odoo import api, fields, models
from odoo.exceptions import ValidationError


class CrmLead(models.Model):
    _inherit = "crm.lead"

    x_social_platform = fields.Selection(
        selection=[
            ("facebook", "Facebook"),
            ("tiktok", "TikTok"),
        ],
        string="Social Platform",
        tracking=True,
    )
    x_social_profile_name = fields.Char(
        string="Social Profile Name",
        tracking=True,
    )
    x_social_profile_url = fields.Char(
        string="Social Profile URL",
    )
    x_social_post_url = fields.Char(
        string="Social Post URL",
    )
    x_social_page_url = fields.Char(
        string="Social Page URL",
    )
    x_social_post_text = fields.Text(
        string="Social Post / Message Content",
    )

    @api.model
    def _normalize_social_platform(self, raw_platform):
        if not raw_platform:
            return False
        value = str(raw_platform).strip().lower()
        mapping = {
            "fb": "facebook",
            "facebook": "facebook",
            "tt": "tiktok",
            "tik tok": "tiktok",
            "tiktok": "tiktok",
        }
        if value not in mapping:
            raise ValidationError(
                f"Unsupported social platform '{raw_platform}'. Allowed values: facebook, tiktok."
            )
        return mapping[value]

    @api.model
    def create_from_social(self, data):
        if not isinstance(data, dict):
            raise ValidationError("Payload must be a JSON object.")

        platform = self._normalize_social_platform(
            data.get("x_social_platform") or data.get("platform")
        )
        profile_name = (
            data.get("x_social_profile_name") or data.get("profile_name") or ""
        ).strip()
        profile_url = (
            data.get("x_social_profile_url") or data.get("profile_url") or ""
        ).strip()
        post_url = (
            data.get("x_social_post_url") or data.get("post_url") or ""
        ).strip()
        page_url = (
            data.get("x_social_page_url") or data.get("page_url") or ""
        ).strip()
        post_text = (
            data.get("x_social_post_text") or data.get("post_text") or ""
        ).strip()

        if not profile_name and not post_text:
            raise ValidationError(
                "At least 'x_social_profile_name' or 'x_social_post_text' is required."
            )

        platform_label = dict(self._fields["x_social_platform"].selection).get(
            platform, "Social"
        )
        deal_name = (data.get("name") or "").strip()
        if not deal_name:
            deal_name = (
                f"[{platform_label}] {profile_name}"
                if profile_name
                else f"[{platform_label}] Social Lead"
            )

        description_parts = []
        if platform:
            description_parts.append(f"Platform: {platform_label}")
        if profile_name:
            description_parts.append(f"Profile Name: {profile_name}")
        if profile_url:
            description_parts.append(f"Profile URL: {profile_url}")
        if page_url:
            description_parts.append(f"Page URL: {page_url}")
        if post_url:
            description_parts.append(f"Post URL: {post_url}")
        if post_text:
            description_parts.append(f"Post / Comment Content:\n{post_text}")

        vals = {
            "name": deal_name,
            "type": "opportunity",
            "contact_name": profile_name or False,
            "description": "\n".join(description_parts) if description_parts else False,
            "x_social_platform": platform,
            "x_social_profile_name": profile_name or False,
            "x_social_profile_url": profile_url or False,
            "x_social_post_url": post_url or False,
            "x_social_page_url": page_url or False,
            "x_social_post_text": post_text or False,
        }
        return self.create(vals)