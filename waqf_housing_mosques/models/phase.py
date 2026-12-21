from odoo import api, fields, models


class HousingMosquePhase(models.Model):
    _name = 'housing.mosque.phase'
    _description = 'مرحلة مساجد الإسكان'
    _order = 'sequence, id'

    name = fields.Char('اسم المرحلة', required=True)
    code = fields.Char('رمز المرحلة', required=True)
    sequence = fields.Integer('التسلسل', default=10)
    color = fields.Integer('اللون')
    date_start = fields.Date('تاريخ البداية المخطط')
    date_end = fields.Date('تاريخ النهاية المخطط')
    note = fields.Text('ملاحظات')
    active = fields.Boolean(default=True)
    mosque_ids = fields.One2many('housing.mosque', 'phase_id', string='المساجد')
    mosque_count = fields.Integer('عدد المساجد', compute='_compute_mosque_count')

    _code_uniq = models.Constraint('unique(code)', 'رمز المرحلة مستخدم مسبقاً.')

    @api.depends('mosque_ids')
    def _compute_mosque_count(self):
        for rec in self:
            rec.mosque_count = len(rec.mosque_ids)

    def action_view_mosques(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'housing.mosque',
            'view_mode': 'list,form',
            'domain': [('phase_id', '=', self.id)],
            'context': {'default_phase_id': self.id},
        }
