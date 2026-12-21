from odoo import fields, models


class HousingMosque(models.Model):
    _name = 'housing.mosque'
    _description = 'مسجد إسكان'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'code, id'

    name = fields.Char('اسم المسجد', required=True, tracking=True)
    code = fields.Char('الرمز', required=True, tracking=True)
    phase_id = fields.Many2one('housing.mosque.phase', 'المرحلة', required=True,
                               ondelete='restrict', tracking=True, index=True)
    location = fields.Char('الموقع')
    latitude = fields.Float('خط العرض', digits=(10, 7))
    longitude = fields.Float('خط الطول', digits=(10, 7))
    state = fields.Selection([('draft', 'جديد'), ('in_progress', 'قيد التنفيذ'),
                              ('done', 'منجز'), ('hold', 'متوقف')],
                             string='الحالة', default='draft', tracking=True)
    note = fields.Text('ملاحظات')
    active = fields.Boolean(default=True)

    _code_uniq = models.Constraint('unique(code)', 'رمز المسجد مستخدم مسبقاً.')
