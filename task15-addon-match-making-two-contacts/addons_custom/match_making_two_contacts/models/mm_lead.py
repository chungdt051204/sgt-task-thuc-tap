from odoo import api, fields, models
from odoo.exceptions import ValidationError


class MmStage(models.Model):
    _name = "mm.stage"
    _description = "Matchmaking Stage"
    _order = "sequence, id"

    name = fields.Char(string="Stage Name", required=True)
    sequence = fields.Integer(string="Sequence", default=10)
    fold = fields.Boolean(string="Folded in Kanban", default=False)


class MmLead(models.Model):
    _name = "mm.lead"
    _description = "Matchmaking Lead"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(
        string="Reference",
        default="New",
        copy=False,
        readonly=True,
        tracking=True,
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Contact A",
        required=True,
        tracking=True,
    )
    partner_id_2 = fields.Many2one(
        comodel_name="res.partner",
        string="Contact B",
        required=True,
        tracking=True,
    )
    email_1 = fields.Char(
        string="Email A",
        related="partner_id.email",
        store=True,
        readonly=True,
    )
    phone_1 = fields.Char(
        string="Phone A",
        related="partner_id.phone",
        store=True,
        readonly=True,
    )
    email_2 = fields.Char(
        string="Email B",
        related="partner_id_2.email",
        store=True,
        readonly=True,
    )
    phone_2 = fields.Char(
        string="Phone B",
        related="partner_id_2.phone",
        store=True,
        readonly=True,
    )
    stage_id = fields.Many2one(
        comodel_name="mm.stage",
        string="Stage",
        default=lambda self: self._default_stage_id(),
        group_expand="_read_group_stage_ids",
        tracking=True,
    )
    user_id = fields.Many2one(
        comodel_name="res.users",
        string="Owner",
        default=lambda self: self.env.user,
        tracking=True,
    )

    @api.model
    def _default_stage_id(self):
        return self.env["mm.stage"].search([], order="sequence, id", limit=1)

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        return self.env["mm.stage"].search([], order="sequence, id")

    @api.constrains("partner_id", "partner_id_2")
    def _check_distinct_partners(self):
        for rec in self:
            if rec.partner_id and rec.partner_id_2 and rec.partner_id == rec.partner_id_2:
                raise ValidationError("Contact A và Contact B không được trùng nhau.")

    def _build_display_name(self):
        self.ensure_one()
        name_a = (self.partner_id.name or "").strip()
        name_b = (self.partner_id_2.name or "").strip()
        parts = [f"MM{self.id}", name_a, name_b, "XSGT"]
        return " ".join(p for p in parts if p)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            rec.with_context(skip_mm_rename=True).write({"name": rec._build_display_name()})
        return records

    def write(self, vals):
        res = super().write(vals)
        if self.env.context.get("skip_mm_rename"):
            return res
        if any(k in vals for k in ("partner_id", "partner_id_2")):
            for rec in self:
                new_name = rec._build_display_name()
                if rec.name != new_name:
                    rec.with_context(skip_mm_rename=True).write({"name": new_name})
        return res