from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    matchmaking_count = fields.Integer(
        string="Matchmaking Count",
        compute="_compute_matchmaking_count",
    )

    def _compute_matchmaking_count(self):
        Lead = self.env["mm.lead"]
        for partner in self:
            partner.matchmaking_count = Lead.search_count(
                [
                    "|",
                    ("partner_id", "=", partner.id),
                    ("partner_id_2", "=", partner.id),
                ]
            )

    def action_view_matchmaking(self):
        self.ensure_one()
        return {
            "name": "Match Making",
            "type": "ir.actions.act_window",
            "res_model": "mm.lead",
            "view_mode": "kanban,list,form",
            "domain": [
                "|",
                ("partner_id", "=", self.id),
                ("partner_id_2", "=", self.id),
            ],
            "context": {
                "default_partner_id": self.id,
            },
        }