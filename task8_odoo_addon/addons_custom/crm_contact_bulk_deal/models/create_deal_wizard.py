from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CrmCreateDealWizard(models.TransientModel):
    _name = "crm.create.deal.wizard"
    _description = "Create CRM Deals from Selected Contacts Wizard"

    deal_name = fields.Char(string="Deal Name", required=True)
    amount = fields.Float(string="Amount")
    notes = fields.Text(string="Notes")
    event = fields.Char(string="Event")
    event_location = fields.Char(string="Event Location")
    partner_ids = fields.Many2many(
        comodel_name="res.partner",
        string="Contacts",
        required=True,
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if "partner_ids" in fields_list and not res.get("partner_ids"):
            active_model = self.env.context.get("active_model")
            active_ids = self.env.context.get("active_ids") or []
            if active_model == "res.partner" and active_ids:
                res["partner_ids"] = [fields.Command.set(active_ids)]
        return res

    def _prepare_opportunity_vals(self, partner):
        self.ensure_one()
        description_parts = []
        if self.event:
            description_parts.append(f"Event: {self.event.strip()}")
        if self.event_location:
            description_parts.append(f"Event Location: {self.event_location.strip()}")
        if self.notes:
            description_parts.append(f"Notes:\n{self.notes.strip()}")

        title = self.deal_name.strip()
        if len(self.partner_ids) > 1 and partner.name:
            title = f"{title} - {partner.name}"

        vals = {
            "name": title,
            "type": "opportunity",
            "partner_id": partner.id,
            "expected_revenue": self.amount or 0.0,
            "description": "\n\n".join(description_parts),
        }
        if partner.email:
            vals["email_from"] = partner.email
        if partner.phone:
            vals["phone"] = partner.phone
        return vals

    def action_create_deals(self):
        self.ensure_one()
        if not self.partner_ids:
            raise UserError(_("Please select at least one contact to create deals."))

        lead_env = self.env["crm.lead"]
        created_leads = lead_env.browse()
        for partner in self.partner_ids:
            created_leads |= lead_env.create(self._prepare_opportunity_vals(partner))

        action = {
            "name": _("Created Deals"),
            "type": "ir.actions.act_window",
            "res_model": "crm.lead",
            "view_mode": "list,form",
            "domain": [("id", "in", created_leads.ids)],
            "context": {"default_type": "opportunity"},
        }
        return action