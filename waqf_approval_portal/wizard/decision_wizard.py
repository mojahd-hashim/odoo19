# -*- coding: utf-8 -*-
from odoo import fields, models, _
from odoo.exceptions import UserError


class WapDecisionWizard(models.TransientModel):
    """نافذة قرار الاستشاري (A/B/C/D) أو قرار الوقف من الواجهة الخلفية."""
    _name = 'wap.decision.wizard'
    _description = 'نافذة قرار الاعتماد'

    request_id = fields.Many2one('wap.request', required=True, readonly=True)
    mode = fields.Selection([('consultant', 'الاستشاري'), ('waqf', 'الوقف')],
                            required=True, readonly=True)
    grade = fields.Selection([
        ('A', 'A — معتمد'),
        ('B', 'B — معتمد مع ملاحظات'),
        ('C', 'C — يحتاج تعديل وإعادة إرسال'),
        ('D', 'D — مرفوض'),
    ], string='مستوى الاعتماد')
    decision = fields.Selection([
        ('approved', 'اعتماد'),
        ('returned', 'إعادة للتعديل'),
        ('rejected', 'رفض'),
    ], string='القرار')
    notes = fields.Text(string='الملاحظات')

    def action_confirm(self):
        self.ensure_one()
        if self.mode == 'consultant':
            if not self.grade:
                raise UserError(_('اختر مستوى الاعتماد.'))
            self.request_id.action_grade(self.grade, self.notes)
        else:
            if not self.decision:
                raise UserError(_('اختر القرار.'))
            self.request_id.action_waqf_decide(self.decision, self.notes)
        return {'type': 'ir.actions.act_window_close'}
