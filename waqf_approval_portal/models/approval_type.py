# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

PROGRAMS = [
    ('both', 'تأهيل وتطوير'),
    ('rehab', 'تأهيل المساجد'),
    ('development', 'تطوير المساجد'),
]


ICON_CHOICES = [
    ('file', 'وثيقة'), ('clipboard', 'قائمة / نموذج'), ('wrench', 'أعمال'), ('hardhat', 'إنشاءات'),
    ('layers', 'مواد'), ('palette', 'عينات'), ('cube', 'نموذج تنفيذي'), ('puzzle', 'تركيب'),
    ('ruler', 'مخططات'), ('play', 'بدء'), ('flag', 'تسليم'), ('shield', 'ضمان'),
    ('folder', 'ملفات'), ('award', 'تقييم'), ('compass', 'مراجعة'), ('mosque', 'مسجد'),
]


class WapApprovalType(models.Model):
    """نوع الاعتماد — الشاشة المركزية للإعدادات.

    مستويان: «عائلة» (مثل أوامر العمل) وتحتها «أنواع» (بدء / تسليم ...).
    الطلبات تُرفع على الأنواع الطرفية فقط. كل نوع يحدد:
      * هل يحتاج اعتماد الوقف بعد الاستشاري؟
      * مهلة الاستشاري (SLA) وعدد مرات إعادة الإرسال المسموحة.
      * شروط المرفقات (الحد الأدنى / الحجم / الامتدادات).
      * البرنامج: تأهيل / تطوير / كلاهما.
    """
    _name = 'wap.approval.type'
    _description = 'نوع الاعتماد'
    _order = 'sequence, id'
    _parent_name = 'parent_id'
    _parent_store = True

    name = fields.Char(string='اسم النوع', required=True, translate=True)
    code = fields.Char(string='الرمز', required=True,
                       help='يُستخدم كبادئة لرقم الطلب مثل WO-START')
    sequence = fields.Integer(string='الترتيب', default=10)
    active = fields.Boolean(string='نشط', default=True)

    parent_id = fields.Many2one(
        'wap.approval.type', string='العائلة', index=True,
        ondelete='restrict', domain="[('parent_id', '=', False)]",
        help='اتركه فارغاً إذا كان هذا السجل عائلة (تصنيف رئيسي).')
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many('wap.approval.type', 'parent_id', string='الأنواع')
    is_leaf = fields.Boolean(
        string='نوع طرفي', compute='_compute_is_leaf', store=True,
        help='الأنواع الطرفية فقط هي التي تُرفع عليها الطلبات.')

    program = fields.Selection(PROGRAMS, string='البرنامج', default='both', required=True)
    icon = fields.Selection(ICON_CHOICES, string='الأيقونة', default='file',
                            help='الأيقونة التي تظهر في البوابات.')
    color = fields.Char(string='اللون', default='#237292')

    # ── مسار الاعتماد ────────────────────────────────────────────
    require_waqf_approval = fields.Boolean(
        string='يحتاج اعتماد الوقف', default=False,
        help='إذا فُعّل: بعد اعتماد الاستشاري (A أو B) ينتقل الطلب لاعتماد الوقف النهائي.')
    sla_days = fields.Integer(
        string='مهلة الاستشاري (أيام)', default=5,
        help='عدد الأيام المسموحة للاستشاري للرد. صفر = بدون مهلة.')
    max_revisions = fields.Integer(
        string='أقصى عدد لإعادة الإرسال', default=0,
        help='عدد المرات المسموح فيها للمقاول بإعادة الإرسال بعد المستوى C. صفر = غير محدود.')

    # ── المرفقات ─────────────────────────────────────────────────
    min_files = fields.Integer(string='الحد الأدنى للمرفقات', default=1)
    max_file_mb = fields.Integer(string='أقصى حجم للملف (MB)', default=25)
    allowed_ext = fields.Char(
        string='الامتدادات المسموحة',
        help='مفصولة بفاصلة مثل: pdf,dwg,jpg,png — اتركها فارغة للسماح بكل الامتدادات الآمنة.')

    instructions = fields.Text(
        string='تعليمات للمقاول',
        help='تظهر للمقاول عند اختيار هذا النوع في نموذج الطلب.')

    # ── إحصائيات (لوحة المتابعة) ─────────────────────────────────
    request_count = fields.Integer(compute='_compute_stats', string='الطلبات')
    pending_count = fields.Integer(compute='_compute_stats', string='قيد المراجعة')
    approved_count = fields.Integer(compute='_compute_stats', string='معتمد')
    returned_count = fields.Integer(compute='_compute_stats', string='مُعاد للتعديل')
    rejected_count = fields.Integer(compute='_compute_stats', string='مرفوض')
    late_count = fields.Integer(compute='_compute_stats', string='متأخر')

    # ------------------------------------------------------------------
    @api.depends('child_ids')
    def _compute_is_leaf(self):
        for rec in self:
            rec.is_leaf = not rec.child_ids

    @api.depends('name', 'parent_id.name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = (
                '%s / %s' % (rec.parent_id.name, rec.name) if rec.parent_id else rec.name)

    def _compute_stats(self):
        Req = self.env['wap.request'].sudo()
        now = fields.Datetime.now()
        by_type_state = {}
        for type_rec, state, cnt in Req._read_group(
                [], groupby=['type_id', 'state'], aggregates=['__count']):
            by_type_state.setdefault(type_rec.id, {})[state] = cnt
        late = {}
        for type_rec, cnt in Req._read_group(
                [('state', 'in', ('submitted', 'waqf_review')),
                 ('deadline', '!=', False), ('deadline', '<', now)],
                groupby=['type_id'], aggregates=['__count']):
            late[type_rec.id] = cnt

        for rec in self:
            ids = (rec | rec.child_ids).ids
            states = {}
            late_n = 0
            for tid in ids:
                for st, n in by_type_state.get(tid, {}).items():
                    states[st] = states.get(st, 0) + n
                late_n += late.get(tid, 0)
            rec.request_count = sum(n for st, n in states.items() if st != 'cancelled')
            rec.pending_count = states.get('submitted', 0) + states.get('waqf_review', 0)
            rec.approved_count = states.get('approved', 0)
            rec.returned_count = states.get('returned', 0)
            rec.rejected_count = states.get('rejected', 0)
            rec.late_count = late_n

    # ------------------------------------------------------------------
    @api.constrains('parent_id')
    def _check_two_levels(self):
        for rec in self:
            if rec.parent_id and rec.parent_id.parent_id:
                raise ValidationError(_('مسموح بمستويين فقط: عائلة ثم نوع.'))
            if rec.parent_id and self.env['wap.request'].sudo().search_count(
                    [('type_id', '=', rec.parent_id.id)]):
                raise ValidationError(_(
                    'لا يمكن جعل «%s» عائلة لأن عليها طلبات مرفوعة.') % rec.parent_id.name)

    @api.constrains('color')
    def _check_color(self):
        import re
        for rec in self:
            if rec.color and not re.fullmatch(r'#[0-9a-fA-F]{3,8}', rec.color):
                raise ValidationError(_('اللون يجب أن يكون بصيغة #RRGGBB.'))

    @api.constrains('code')
    def _check_code_unique(self):
        for rec in self:
            if self.with_context(active_test=False).search_count(
                    [('code', '=', rec.code), ('id', '!=', rec.id)]):
                raise ValidationError(_('رمز النوع «%s» مستخدم من قبل.') % rec.code)

    @api.constrains('min_files', 'max_file_mb', 'sla_days', 'max_revisions')
    def _check_numbers(self):
        for rec in self:
            if min(rec.min_files, rec.max_file_mb, rec.sla_days, rec.max_revisions) < 0:
                raise ValidationError(_('القيم الرقمية لا يمكن أن تكون سالبة.'))
            if rec.is_leaf and rec.max_file_mb == 0:
                raise ValidationError(_('أقصى حجم للملف يجب أن يكون أكبر من صفر.'))

    def get_allowed_ext_set(self):
        self.ensure_one()
        return {e.strip().lower().lstrip('.') for e in (self.allowed_ext or '').split(',')
                if e.strip()}

    # ------------------------------------------------------------------
    def action_open_requests(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.display_name,
            'res_model': 'wap.request',
            'view_mode': 'list,kanban,form,pivot,graph',
            'domain': [('type_id', 'child_of', self.id)],
            'context': {'search_default_open': 1},
        }

    def action_open_late(self):
        self.ensure_one()
        action = self.action_open_requests()
        action['domain'] = [('type_id', 'child_of', self.id), ('is_late', '=', True)]
        action['context'] = {}
        return action
