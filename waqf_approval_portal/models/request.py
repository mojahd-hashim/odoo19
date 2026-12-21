# -*- coding: utf-8 -*-
import base64
import logging
import os
import re
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════
# ثوابت مشتركة (تُستخدم أيضاً في المتحكمات والقوالب)
# ═══════════════════════════════════════════════════════════════════
STATES = [
    ('draft', 'مسودة'),
    ('submitted', 'بانتظار الاستشاري'),
    ('waqf_review', 'بانتظار اعتماد الوقف'),
    ('returned', 'مُعاد للتعديل'),
    ('approved', 'معتمد'),
    ('rejected', 'مرفوض'),
    ('cancelled', 'ملغي'),
]
STATE_LABELS = dict(STATES)

GRADES = [
    ('A', 'A — معتمد'),
    ('B', 'B — معتمد مع ملاحظات'),
    ('C', 'C — يحتاج تعديل وإعادة إرسال'),
    ('D', 'D — مرفوض'),
]

# معلومات عرض المستويات (للبوابة)
GRADE_INFO = {
    'A': {'title': 'معتمد', 'desc': 'المستند مطابق ويُعتمد كما هو.',
          'color': '#1F9D6B', 'needs_notes': False},
    'B': {'title': 'معتمد مع ملاحظات', 'desc': 'يُعتمد مع ملاحظات تُراعى دون إعادة إرسال.',
          'color': '#2F7FB8', 'needs_notes': True},
    'C': {'title': 'تعديل وإعادة إرسال', 'desc': 'يلزم تعديل المستند ثم إعادة إرساله للمراجعة.',
          'color': '#E39A1B', 'needs_notes': True},
    'D': {'title': 'مرفوض', 'desc': 'مرفوض نهائياً — يُقدَّم طلب جديد إن لزم.',
          'color': '#D0463F', 'needs_notes': True},
}

OPEN_STATES = ('submitted', 'waqf_review')
EDITABLE_STATES = ('draft', 'returned')

BLOCKED_EXT = {
    'exe', 'bat', 'cmd', 'com', 'scr', 'msi', 'js', 'jse', 'vbs', 'vbe', 'wsf', 'ps1',
    'sh', 'jar', 'dll', 'apk', 'app', 'php', 'py', 'html', 'htm', 'svg', 'hta', 'lnk',
}

MONTHS_AR = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو',
             'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']


def clean_filename(name):
    name = os.path.basename((name or '').replace('\\', '/'))
    name = re.sub(r'[\x00-\x1f<>:"|?*]', '', name).strip().strip('.')
    return (name or 'file')[:150]


class WapRequest(models.Model):
    _name = 'wap.request'
    _description = 'طلب اعتماد'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='رقم الطلب', readonly=True, copy=False,
                       default=lambda s: _('جديد'), index=True)
    title = fields.Char(string='عنوان الطلب', required=True, tracking=True)
    type_id = fields.Many2one(
        'wap.approval.type', string='نوع الاعتماد', required=True, tracking=True,
        domain="[('is_leaf', '=', True)]", ondelete='restrict', index=True)
    family_id = fields.Many2one(
        'wap.approval.type', string='نوع الطلب', compute='_compute_family',
        store=True, index=True)
    mosque_id = fields.Many2one(
        'housing.mosque', string='المسجد', required=True, tracking=True,
        ondelete='restrict', index=True)
    reference = fields.Char(string='المرجع', help='رقم أمر العمل أو المستند المرتبط (اختياري)')
    description = fields.Text(string='وصف الطلب')

    requester_id = fields.Many2one(
        'res.users', string='مقدّم الطلب', default=lambda s: s.env.user,
        readonly=True, index=True)
    contractor_party_id = fields.Many2one(
        'wap.party', string='جهة المقاول', compute='_compute_contractor_party', store=True)

    state = fields.Selection(STATES, string='الحالة', default='draft',
                             required=True, tracking=True, index=True)
    revision = fields.Integer(string='رقم المراجعة', default=0, tracking=True)
    needs_waqf = fields.Boolean(
        string='يحتاج اعتماد الوقف', copy=False,
        help='لقطة من إعداد النوع وقت الإرسال، فلا يتأثر الطلب بتغيير الإعدادات لاحقاً.')
    returned_by = fields.Selection([
        ('consultant', 'الاستشاري'), ('waqf', 'الوقف')], string='أُعيد بواسطة', copy=False)

    # ── قرار الاستشاري ───────────────────────────────────────────
    consultant_grade = fields.Selection(GRADES, string='مستوى الاعتماد', tracking=True, copy=False)
    consultant_notes = fields.Text(string='ملاحظات الاستشاري', copy=False)
    consultant_id = fields.Many2one('res.users', string='الاستشاري', readonly=True, copy=False)
    consultant_date = fields.Datetime(string='تاريخ قرار الاستشاري', readonly=True, copy=False)

    # ── قرار الوقف ───────────────────────────────────────────────
    waqf_decision = fields.Selection([
        ('approved', 'اعتماد'), ('returned', 'إعادة للتعديل'), ('rejected', 'رفض')],
        string='قرار الوقف', copy=False, tracking=True)
    waqf_notes = fields.Text(string='ملاحظات الوقف', copy=False)
    waqf_user_id = fields.Many2one('res.users', string='معتمد الوقف', readonly=True, copy=False)
    waqf_date = fields.Datetime(string='تاريخ قرار الوقف', readonly=True, copy=False)

    # ── التواريخ والمهلة ─────────────────────────────────────────
    submit_date = fields.Datetime(string='تاريخ الإرسال', readonly=True, copy=False)
    deadline = fields.Datetime(string='آخر موعد للرد', readonly=True, copy=False)
    closed_date = fields.Datetime(string='تاريخ الإغلاق', readonly=True, copy=False)
    is_late = fields.Boolean(string='متأخر', compute='_compute_is_late',
                             search='_search_is_late')
    sla_hours_left = fields.Integer(string='ساعات متبقية', compute='_compute_is_late')

    file_ids = fields.One2many('wap.request.file', 'request_id', string='المرفقات')
    file_count = fields.Integer(compute='_compute_file_count', store=True)
    log_ids = fields.One2many('wap.request.log', 'request_id', string='سجل المحادثات والملاحظات')
    message_total = fields.Integer(compute='_compute_message_total', string='عدد الرسائل')

    active = fields.Boolean(default=True)

    # ══════════════════════════════════════════════════════════════
    # Compute
    # ══════════════════════════════════════════════════════════════
    @api.depends('type_id', 'type_id.parent_id')
    def _compute_family(self):
        for rec in self:
            rec.family_id = rec.type_id.parent_id or rec.type_id

    @api.depends('requester_id', 'mosque_id')
    def _compute_contractor_party(self):
        Party = self.env['wap.party'].sudo()
        for rec in self:
            party = Party.browse()
            if rec.requester_id and rec.mosque_id:
                party = Party.search([
                    ('role', '=', 'contractor'),
                    ('user_ids', 'in', rec.requester_id.ids),
                    '|', ('all_mosques', '=', True),
                    ('mosque_ids', 'in', rec.mosque_id.ids),
                ], limit=1)
            rec.contractor_party_id = party

    @api.depends('file_ids', 'file_ids.log_id')
    def _compute_file_count(self):
        for rec in self:
            rec.file_count = len(rec.file_ids.filtered(lambda f: not f.log_id))

    def _compute_message_total(self):
        for rec in self:
            rec.message_total = len(rec.log_ids.filtered(lambda l: l.kind != 'event'))

    @api.depends('state', 'deadline')
    def _compute_is_late(self):
        now = fields.Datetime.now()
        for rec in self:
            open_ = rec.state in OPEN_STATES and rec.deadline
            rec.is_late = bool(open_ and rec.deadline < now)
            rec.sla_hours_left = int((rec.deadline - now).total_seconds() // 3600) if open_ else 0

    def _search_is_late(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise UserError(_('عملية بحث غير مدعومة على حقل «متأخر».'))
        positive = (operator == '=') == value
        late = [('state', 'in', OPEN_STATES), ('deadline', '!=', False),
                ('deadline', '<', fields.Datetime.now())]
        return late if positive else ['!', '&', '&'] + late

    @api.depends('name', 'title')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s — %s' % (rec.name, rec.title) if rec.title else rec.name

    # ══════════════════════════════════════════════════════════════
    # Constraints / CRUD
    # ══════════════════════════════════════════════════════════════
    @api.constrains('type_id')
    def _check_type(self):
        for rec in self:
            t = rec.type_id
            if not t.is_leaf:
                raise ValidationError(_('اختر نوع اعتماد محدداً وليس نوع طلب رئيسي.'))

    @api.model_create_multi
    def create(self, vals_list):
        Type = self.env['wap.approval.type']
        for vals in vals_list:
            t = Type.browse(vals.get('type_id'))
            if vals.get('name') in (None, False, _('جديد')):
                seq = self.env['ir.sequence'].sudo().next_by_code('wap.request') or '00000'
                vals['name'] = '%s-%s' % (t.code or 'REQ', seq)
            if 'needs_waqf' not in vals and t:
                vals['needs_waqf'] = t.require_waqf_approval
        records = super().create(vals_list)
        for rec in records:
            rec._log('event', _('أُنشئ الطلب كمسودة.'), role='system')
        return records

    def write(self, vals):
        if {'type_id', 'mosque_id'} & set(vals):
            for rec in self:
                if rec.state not in EDITABLE_STATES and not self.env.context.get('wap_force'):
                    raise UserError(_('لا يمكن تغيير النوع أو المسجد بعد إرسال الطلب.'))
        res = super().write(vals)
        if 'type_id' in vals:
            for rec in self.filtered(lambda r: r.state in EDITABLE_STATES):
                rec.needs_waqf = rec.type_id.require_waqf_approval
        return res

    def unlink(self):
        if any(r.state not in ('draft', 'cancelled') for r in self):
            raise UserError(_('يمكن حذف المسودات والطلبات الملغاة فقط — أرشِف الطلب بدلاً من ذلك.'))
        return super().unlink()

    # ══════════════════════════════════════════════════════════════
    # الصلاحيات
    # ══════════════════════════════════════════════════════════════
    def _assert_role(self, role):
        """يتأكد أن المستخدم الحالي يملك الدور وأن المسجد ضمن نطاقه."""
        user = self.env.user
        if user.has_group('base.group_system'):
            return
        if not user._wap_roles().get(role):
            raise AccessError(_('ليست لديك صلاحية تنفيذ هذا الإجراء.'))
        if role != 'waqf':
            allowed = user.sudo().wap_mosque_ids
            for rec in self:
                if rec.mosque_id not in allowed:
                    raise AccessError(_('هذا المسجد خارج نطاق تكليفك.'))

    def _resolve_role(self, role=None):
        if role:
            self._assert_role(role)
            return role
        for candidate in ('contractor', 'consultant', 'waqf'):
            try:
                self._assert_role(candidate)
                return candidate
            except AccessError:
                continue
        raise AccessError(_('ليست لديك صلاحية على هذا الطلب.'))

    def can_user_see(self, role):
        """هل يرى المستخدم الحالي هذا الطلب ضمن بوابة `role`؟ (يُستخدم في المتحكم)"""
        self.ensure_one()
        user = self.env.user
        try:
            self._assert_role(role)
        except AccessError:
            return False
        if role == 'contractor':
            return self.state != 'draft' or self.requester_id == user or \
                user.has_group('base.group_system')
        return self.state != 'draft'

    # ══════════════════════════════════════════════════════════════
    # السجل والإشعارات
    # ══════════════════════════════════════════════════════════════
    def _log(self, kind, body, visibility='all', role='system'):
        self.ensure_one()
        return self.env['wap.request.log'].sudo().create({
            'request_id': self.id,
            'kind': kind,
            'visibility': visibility,
            'role': role,
            'body': body,
            'revision': self.revision,
            'author_id': self.env.user.id,
        })

    def _party_users(self, role):
        self.ensure_one()
        parties = self.env['wap.party'].sudo().search([
            ('role', '=', role),
            '|', ('all_mosques', '=', True), ('mosque_ids', 'in', self.mosque_id.ids),
        ])
        return parties.mapped('user_ids')

    def _waqf_users(self):
        group = self.env.ref('waqf_approval_portal.group_wap_waqf', raise_if_not_found=False)
        return group.sudo().user_ids if group else self.env['res.users']

    def _contractor_users(self):
        return (self.requester_id | self._party_users('contractor'))

    def _notify_users(self, users, subject, body):
        """إشعار بالبريد/صندوق الوارد — لا يوقف العملية عند الفشل."""
        users = users.sudo().filtered(lambda u: u.active and u != self.env.user)
        partners = users.mapped('partner_id')
        if not partners:
            return
        try:
            with self.env.cr.savepoint():
                self.sudo().message_notify(
                    partner_ids=partners.ids,
                    subject='%s — %s' % (self.name, subject),
                    body='<p>%s</p><p><b>%s</b> — %s<br/>المسجد: %s</p>' % (
                        body, self.name, self.title, self.mosque_id.name),
                )
        except Exception:  # pragma: no cover
            _logger.warning('wap: فشل إرسال الإشعار للطلب %s', self.name, exc_info=True)

    def _schedule_review_activity(self, users, summary):
        internal = users.sudo().filtered(lambda u: u.active and not u.share)
        for user in internal:
            try:
                with self.env.cr.savepoint():
                    self.sudo().activity_schedule(
                        'mail.mail_activity_data_todo',
                        date_deadline=(self.deadline or fields.Datetime.now()).date(),
                        summary=summary, user_id=user.id)
            except Exception:  # pragma: no cover
                _logger.warning('wap: تعذّر إنشاء نشاط للطلب %s', self.name, exc_info=True)

    def _clear_activities(self):
        try:
            with self.env.cr.savepoint():
                self.sudo().activity_unlink(['mail.mail_activity_data_todo'])
        except Exception:  # pragma: no cover
            _logger.warning('wap: تعذّر حذف الأنشطة للطلب %s', self.name, exc_info=True)

    # ══════════════════════════════════════════════════════════════
    # الملفات
    # ══════════════════════════════════════════════════════════════
    def _upload_revision(self):
        self.ensure_one()
        return self.revision + 1 if self.state == 'returned' else self.revision

    def add_file(self, filename, content, note='', role=None, log=None):
        """يضيف مرفقاً. role: contractor | consultant | waqf
        log: رسالة محادثة يُربط بها المرفق (لا يخضع لقيود مراحل الرفع)."""
        self.ensure_one()
        role = self._resolve_role(role)
        if not log:
            if role == 'contractor' and self.state not in EDITABLE_STATES:
                raise UserError(_('لا يمكن رفع ملفات في هذه المرحلة.'))
            if role != 'contractor' and self.state not in OPEN_STATES:
                raise UserError(_('يمكن للمراجع رفع ملفات أثناء المراجعة فقط.'))
        if not content:
            raise UserError(_('الملف فارغ.'))
        filename = clean_filename(filename)
        return self.env['wap.request.file'].sudo().create({
            'request_id': self.id,
            'name': filename,
            'datas': base64.b64encode(content),
            'note': (note or '').strip()[:250],
            'side': role,
            'revision': self.revision if log or role != 'contractor' else self._upload_revision(),
            'user_id': self.env.user.id,
            'log_id': log.id if log else False,
        })

    def remove_file(self, file_rec):
        self.ensure_one()
        self._assert_role('contractor')
        if self.state not in EDITABLE_STATES:
            raise UserError(_('لا يمكن حذف ملفات بعد الإرسال.'))
        if file_rec.request_id != self or file_rec.side != 'contractor' \
                or file_rec.revision != self._upload_revision():
            raise UserError(_('لا يمكن حذف هذا الملف.'))
        if file_rec.user_id != self.env.user and not self.env.user.has_group('base.group_system'):
            raise AccessError(_('يمكنك حذف الملفات التي رفعتها أنت فقط.'))
        file_rec.sudo().unlink()

    def _contractor_files(self, revision):
        return self.file_ids.filtered(
            lambda f: f.side == 'contractor' and f.revision == revision and not f.log_id)

    # ══════════════════════════════════════════════════════════════
    # مسار الاعتماد
    # ══════════════════════════════════════════════════════════════
    def _do_submit(self, event):
        self.ensure_one()
        now = fields.Datetime.now()
        sla = self.type_id.sla_days
        self.write({
            'state': 'submitted',
            'submit_date': now,
            'deadline': now + timedelta(days=sla) if sla else False,
            'needs_waqf': self.type_id.require_waqf_approval,
            'consultant_grade': False,
            'consultant_notes': False,
            'consultant_id': False,
            'consultant_date': False,
            'waqf_decision': False,
            'waqf_notes': False,
            'waqf_user_id': False,
            'waqf_date': False,
            'returned_by': False,
        })
        self._log('event', event, role='contractor')
        consultants = self._party_users('consultant')
        self._notify_users(consultants, _('طلب جديد بانتظار مراجعتك'),
                           _('تم رفع طلب اعتماد جديد (%s).') % self.type_id.display_name)
        self._schedule_review_activity(consultants, _('مراجعة طلب اعتماد %s') % self.name)

    def action_submit(self):
        self._assert_role('contractor')
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('الطلب ليس مسودة.'))
            needed = rec.type_id.min_files
            if len(rec._contractor_files(rec.revision)) < needed:
                raise UserError(_('يجب رفع %d مرفق على الأقل قبل الإرسال.') % needed)
            rec._do_submit(_('أُرسل الطلب للاستشاري (%d مرفق).') % rec.file_count)

    def action_resubmit(self):
        self._assert_role('contractor')
        for rec in self:
            if rec.state != 'returned':
                raise UserError(_('الطلب غير مُعاد للتعديل.'))
            new_rev = rec.revision + 1
            limit = rec.type_id.max_revisions
            if limit and new_rev > limit:
                raise UserError(_(
                    'استُنفد عدد مرات إعادة الإرسال المسموحة (%d). قدّم طلباً جديداً.') % limit)
            if not rec._contractor_files(new_rev):
                raise UserError(_('ارفع الملفات المعدّلة قبل إعادة الإرسال.'))
            rec.revision = new_rev
            rec._do_submit(_('أُعيد إرسال الطلب بعد التعديل (مراجعة R%d).') % new_rev)

    def action_cancel(self):
        self._assert_role('contractor')
        for rec in self:
            if rec.state not in EDITABLE_STATES:
                raise UserError(_('لا يمكن إلغاء طلب قيد المراجعة أو مُغلق.'))
            rec.write({'state': 'cancelled', 'closed_date': fields.Datetime.now()})
            rec._log('event', _('أُلغي الطلب بواسطة مقدّمه.'), role='contractor')

    def action_grade(self, grade, notes=''):
        """قرار الاستشاري: A / B / C / D."""
        self._assert_role('consultant')
        notes = (notes or '').strip()
        if grade not in GRADE_INFO:
            raise UserError(_('مستوى اعتماد غير صحيح.'))
        if GRADE_INFO[grade]['needs_notes'] and not notes:
            raise UserError(_('الملاحظات مطلوبة للمستوى %s.') % grade)
        for rec in self:
            if rec.state != 'submitted':
                raise UserError(_('الطلب ليس بانتظار قرار الاستشاري.'))
            now = fields.Datetime.now()
            vals = {
                'consultant_grade': grade,
                'consultant_notes': notes or False,
                'consultant_id': self.env.user.id,
                'consultant_date': now,
            }
            info = GRADE_INFO[grade]
            if grade in ('A', 'B'):
                if rec.needs_waqf:
                    vals['state'] = 'waqf_review'
                    outcome = _('أُحيل لاعتماد الوقف')
                else:
                    vals.update(state='approved', closed_date=now)
                    outcome = _('اعتماد نهائي')
            elif grade == 'C':
                vals.update(state='returned', returned_by='consultant')
                outcome = _('أُعيد للمقاول للتعديل وإعادة الإرسال')
            else:
                vals.update(state='rejected', closed_date=now)
                outcome = _('رفض نهائي')
            rec.write(vals)
            body = _('قرار الاستشاري: المستوى %s (%s) — %s.') % (grade, info['title'], outcome)
            if notes:
                body += '\n' + notes
            rec._log('event', body, role='consultant')
            rec._clear_activities()
            rec._notify_users(
                rec._contractor_users(),
                _('قرار الاستشاري: %s') % grade, body.replace('\n', '<br/>'))
            if vals['state'] == 'waqf_review':
                waqf = rec._waqf_users()
                rec._notify_users(waqf, _('طلب بانتظار اعتماد الوقف'),
                                  _('اعتمده الاستشاري بمستوى %s.') % grade)
                rec._schedule_review_activity(waqf, _('اعتماد الوقف للطلب %s') % rec.name)

    def action_waqf_decide(self, decision, notes=''):
        """قرار الوقف: approved / returned / rejected."""
        self._assert_role('waqf')
        notes = (notes or '').strip()
        if decision not in ('approved', 'returned', 'rejected'):
            raise UserError(_('قرار غير صحيح.'))
        if decision != 'approved' and not notes:
            raise UserError(_('اكتب سبب القرار.'))
        labels = {'approved': _('اعتماد نهائي'), 'returned': _('إعادة للتعديل'),
                  'rejected': _('رفض')}
        for rec in self:
            if rec.state != 'waqf_review':
                raise UserError(_('الطلب ليس بانتظار اعتماد الوقف.'))
            now = fields.Datetime.now()
            vals = {'waqf_decision': decision, 'waqf_notes': notes or False,
                    'waqf_user_id': self.env.user.id, 'waqf_date': now}
            if decision == 'approved':
                vals.update(state='approved', closed_date=now)
            elif decision == 'returned':
                vals.update(state='returned', returned_by='waqf')
            else:
                vals.update(state='rejected', closed_date=now)
            rec.write(vals)
            body = _('قرار الوقف: %s.') % labels[decision]
            if notes:
                body += '\n' + notes
            rec._log('event', body, role='waqf')
            rec._clear_activities()
            rec._notify_users(
                rec._contractor_users() | rec._party_users('consultant'),
                _('قرار الوقف: %s') % labels[decision], body.replace('\n', '<br/>'))

    def action_post_message(self, body, internal=False, role=None, files=None):
        """رسالة ظاهرة للجميع، أو ملاحظة داخلية (للاستشاري والوقف فقط).
        files: قائمة (اسم الملف، المحتوى) تُرفق بالرسالة."""
        self.ensure_one()
        role = self._resolve_role(role)
        body = (body or '').strip()
        files = [(n, c) for n, c in (files or []) if n and c]
        if files and internal:
            raise UserError(_('المرفقات متاحة في المحادثة فقط.'))
        if not body and not files:
            raise UserError(_('اكتب نص الرسالة أو أرفق ملفاً.'))
        if len(body) > 4000:
            raise UserError(_('الرسالة طويلة جداً (الحد 4000 حرف).'))
        if internal and role == 'contractor':
            raise AccessError(_('الملاحظات الداخلية غير متاحة للمقاول.'))
        log = self._log('note' if internal else 'message', body or _('📎 مرفقات'),
                        visibility='internal' if internal else 'all', role=role)
        for name, content in files:
            self.add_file(name, content, role=role, log=log)
        if not internal:
            if role == 'contractor':
                targets = self._party_users('consultant')
                if self.state == 'waqf_review':
                    targets |= self._waqf_users()
            else:
                targets = self._contractor_users()
            self._notify_users(targets, _('رسالة جديدة'),
                               (body or _('📎 مرفقات')).replace('\n', '<br/>'))
        return log

    # ══════════════════════════════════════════════════════════════
    # أزرار الواجهة الخلفية (Wizards)
    # ══════════════════════════════════════════════════════════════
    def _open_decision_wizard(self, mode):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('قرار الاستشاري') if mode == 'consultant' else _('قرار الوقف'),
            'res_model': 'wap.decision.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id, 'default_mode': mode},
        }

    def action_open_grade_wizard(self):
        return self._open_decision_wizard('consultant')

    def action_open_waqf_wizard(self):
        return self._open_decision_wizard('waqf')

    # ══════════════════════════════════════════════════════════════
    # مراحل الاعتماد (للمخطط الزمني في البوابة)
    # ══════════════════════════════════════════════════════════════
    def get_steps(self):
        """خطوات المسار مع حالة كل خطوة: done/current/todo/fail/warn/skip."""
        self.ensure_one()
        st = self.state
        s = [
            {'key': 'contractor', 'label': 'إعداد وإرسال المقاول', 'icon': 'send', 'status': 'todo'},
            {'key': 'consultant', 'label': 'مراجعة الاستشاري', 'icon': 'compass', 'status': 'todo'},
            {'key': 'waqf', 'label': 'اعتماد الوقف', 'icon': 'mosque', 'status': 'todo'},
            {'key': 'final', 'label': 'القرار النهائي', 'icon': 'check-circle', 'status': 'todo'},
        ]
        if not self.needs_waqf and st != 'draft':
            s[2]['status'] = 'skip'
        elif not self.type_id.require_waqf_approval and st == 'draft':
            s[2]['status'] = 'skip'

        if st == 'draft':
            s[0]['status'] = 'current'
        elif st == 'submitted':
            s[0]['status'] = 'done'
            s[1]['status'] = 'current'
        elif st == 'waqf_review':
            s[0]['status'] = s[1]['status'] = 'done'
            s[2]['status'] = 'current'
        elif st == 'returned':
            s[0]['status'] = 'warn'
            s[0]['label'] = 'تعديل المقاول'
            if self.returned_by == 'waqf':
                s[1]['status'] = 'done'
                s[2]['status'] = 'warn'
            else:
                s[1]['status'] = 'warn'
        elif st == 'approved':
            for x in s:
                if x['status'] != 'skip':
                    x['status'] = 'done'
        elif st == 'rejected':
            s[0]['status'] = 'done'
            if self.waqf_decision == 'rejected':
                s[1]['status'] = 'done'
                s[2]['status'] = 'fail'
            else:
                s[1]['status'] = 'fail'
            s[3]['status'] = 'fail'
        elif st == 'cancelled':
            s[0]['status'] = 'fail'
        return s

    # ══════════════════════════════════════════════════════════════
    # لوحات المتابعة (بوابات)
    # ══════════════════════════════════════════════════════════════
    @api.model
    def wap_scope_domain(self, role):
        """نطاق ما يراه المستخدم الحالي في بوابة `role`."""
        user = self.env.user
        if role == 'waqf':
            return [('state', '!=', 'draft')]
        if user.has_group('base.group_system') and not user.sudo().wap_party_ids:
            mosques_dom = []
        else:
            mosques_dom = [('mosque_id', 'in', user.sudo().wap_mosque_ids.ids)]
        if role == 'consultant':
            return mosques_dom + [('state', '!=', 'draft')]
        return mosques_dom + ['|', ('state', '!=', 'draft'), ('requester_id', '=', user.id)]

    @api.model
    def wap_action_states(self, role):
        """الحالات التي تتطلب إجراءً من هذا الدور."""
        return {'contractor': ['returned', 'draft'], 'consultant': ['submitted'],
                'waqf': ['waqf_review']}[role]

    @api.model
    def wap_dashboard(self, role):
        """يجمع أرقام اللوحة مصنفة حسب العائلة والنوع."""
        domain = self.wap_scope_domain(role) + [('state', '!=', 'cancelled')]
        rows = self.search_read(domain, [
            'type_id', 'family_id', 'state', 'consultant_grade',
            'deadline', 'submit_date', 'consultant_date'])
        now = fields.Datetime.now()

        def bucket(state):
            return 'pending' if state in OPEN_STATES else state

        per_type = defaultdict(lambda: defaultdict(int))
        grades = defaultdict(int)
        kpi = defaultdict(int)
        by_state = defaultdict(int)
        spans = []
        month_counts = defaultdict(int)
        for r in rows:
            tid = r['type_id'][0] if r['type_id'] else 0
            by_state[r['state']] += 1
            b = bucket(r['state'])
            per_type[tid][b] += 1
            per_type[tid]['total'] += 1
            kpi[b] += 1
            kpi['total'] += 1
            if r['state'] in OPEN_STATES and r['deadline'] and r['deadline'] < now:
                per_type[tid]['late'] += 1
                kpi['late'] += 1
            if r['consultant_grade']:
                grades[r['consultant_grade']] += 1
            if r['submit_date'] and r['consultant_date'] and r['consultant_date'] >= r['submit_date']:
                spans.append((r['consultant_date'] - r['submit_date']).total_seconds() / 86400.0)
            if r['submit_date']:
                month_counts[(r['submit_date'].year, r['submit_date'].month)] += 1

        types = self.env['wap.approval.type'].search([('is_leaf', '=', True)])
        fam_map = {}
        for t in types:
            fam = t.parent_id or t
            entry = fam_map.setdefault(fam.id, {'family': fam, 'types': [], 'total': 0,
                                                'pending': 0, 'late': 0})
            c = per_type.get(t.id, {})
            total = c.get('total', 0)
            seg = []
            for key in ('approved', 'pending', 'returned', 'rejected', 'draft'):
                if total and c.get(key):
                    seg.append({'key': key, 'n': c[key], 'pct': round(c[key] * 100.0 / total, 1)})
            entry['types'].append({
                'type': t, 'total': total, 'pending': c.get('pending', 0),
                'approved': c.get('approved', 0), 'returned': c.get('returned', 0),
                'rejected': c.get('rejected', 0), 'draft': c.get('draft', 0),
                'late': c.get('late', 0), 'segments': seg,
            })
            entry['total'] += total
            entry['pending'] += c.get('pending', 0)
            entry['late'] += c.get('late', 0)
        families = sorted(fam_map.values(), key=lambda e: (e['family'].sequence, e['family'].id))

        # اتجاه آخر 6 أشهر
        today = fields.Date.context_today(self)
        y, m = today.year, today.month
        trend = []
        for i in range(5, -1, -1):
            mm = m - i
            yy = y
            while mm <= 0:
                mm += 12
                yy -= 1
            trend.append({'label': MONTHS_AR[mm - 1], 'n': month_counts.get((yy, mm), 0)})
        peak = max([t['n'] for t in trend] + [1])
        for t in trend:
            t['h'] = round(t['n'] * 100.0 / peak)

        grade_total = sum(grades.values())
        return {
            'kpi': {k: kpi.get(k, 0) for k in
                    ('total', 'pending', 'approved', 'returned', 'rejected', 'draft', 'late')},
            'states': {s: by_state.get(s, 0) for s, _l in STATES},
            'avg_days': round(sum(spans) / len(spans), 1) if spans else 0,
            'families': families,
            'grades': {g: grades.get(g, 0) for g in 'ABCD'},
            'grade_total': grade_total,
            'trend': trend,
            'approval_rate': round(kpi['approved'] * 100.0 / kpi['total']) if kpi['total'] else 0,
        }


class WapRequestFile(models.Model):
    _name = 'wap.request.file'
    _description = 'مرفق طلب اعتماد'
    _order = 'revision, id'

    request_id = fields.Many2one('wap.request', required=True, ondelete='cascade', index=True)
    name = fields.Char(string='اسم الملف', required=True)
    datas = fields.Binary(string='الملف', attachment=True, required=True)
    file_size = fields.Integer(string='الحجم (بايت)', readonly=True)
    file_size_human = fields.Char(string='الحجم', compute='_compute_size_human')
    mimetype = fields.Char(string='النوع', readonly=True)
    revision = fields.Integer(string='المراجعة', default=0)
    side = fields.Selection([
        ('contractor', 'المقاول'), ('consultant', 'الاستشاري'), ('waqf', 'الوقف')],
        string='الجهة', required=True, default='contractor')
    note = fields.Char(string='ملاحظة')
    user_id = fields.Many2one('res.users', string='رفعه', default=lambda s: s.env.user)
    log_id = fields.Many2one('wap.request.log', string='رسالة المحادثة',
                             ondelete='cascade', index=True)
    ext = fields.Char(compute='_compute_ext')

    @api.depends('file_size')
    def _compute_size_human(self):
        for rec in self:
            size = float(rec.file_size or 0)
            for unit in ('B', 'KB', 'MB', 'GB'):
                if size < 1024 or unit == 'GB':
                    rec.file_size_human = ('%d %s' % (size, unit)) if unit == 'B' \
                        else ('%.1f %s' % (size, unit))
                    break
                size /= 1024.0

    @api.depends('name')
    def _compute_ext(self):
        for rec in self:
            rec.ext = os.path.splitext(rec.name or '')[1].lower().lstrip('.')

    @api.model_create_multi
    def create(self, vals_list):
        import mimetypes
        for vals in vals_list:
            name = clean_filename(vals.get('name'))
            vals['name'] = name
            if vals.get('datas') and not vals.get('file_size'):
                raw = vals['datas']
                raw_len = len(raw)
                pad = raw.count(b'=') if isinstance(raw, bytes) else raw.count('=')
                vals['file_size'] = raw_len * 3 // 4 - min(pad, 2)
            if not vals.get('mimetype'):
                vals['mimetype'] = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        return super().create(vals_list)

    @api.constrains('name', 'file_size')
    def _check_file(self):
        for rec in self:
            ext = os.path.splitext(rec.name or '')[1].lower().lstrip('.')
            if ext in BLOCKED_EXT:
                raise ValidationError(_('نوع الملف «.%s» غير مسموح لأسباب أمنية.') % ext)
            t = rec.request_id.type_id
            allowed = t.get_allowed_ext_set()
            if allowed and ext not in allowed:
                raise ValidationError(_('الامتدادات المسموحة لهذا النوع: %s') % ', '.join(sorted(allowed)))
            if t.max_file_mb and rec.file_size > t.max_file_mb * 1024 * 1024:
                raise ValidationError(_('حجم الملف «%s» يتجاوز الحد المسموح (%d MB).') % (
                    rec.name, t.max_file_mb))


class WapRequestLog(models.Model):
    """سجل واحد للمحادثات والملاحظات الداخلية وأحداث المسار."""
    _name = 'wap.request.log'
    _description = 'سجل طلب اعتماد'
    _order = 'create_date, id'

    request_id = fields.Many2one('wap.request', required=True, ondelete='cascade', index=True)
    kind = fields.Selection([
        ('message', 'رسالة'), ('note', 'ملاحظة داخلية'), ('event', 'حدث')],
        string='النوع', required=True, default='message')
    visibility = fields.Selection([
        ('all', 'الجميع'), ('internal', 'الاستشاري والوقف فقط')],
        string='الظهور', required=True, default='all')
    role = fields.Selection([
        ('contractor', 'المقاول'), ('consultant', 'الاستشاري'),
        ('waqf', 'الوقف'), ('system', 'النظام')], string='الجهة', default='system')
    author_id = fields.Many2one('res.users', string='الكاتب', default=lambda s: s.env.user)
    body = fields.Text(string='النص', required=True)
    revision = fields.Integer(string='المراجعة', default=0)
    file_ids = fields.One2many('wap.request.file', 'log_id', string='المرفقات')
