# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

GROUP_BY_ROLE = {
    'contractor': 'waqf_approval_portal.group_wap_contractor',
    'consultant': 'waqf_approval_portal.group_wap_consultant',
}


class WapParty(models.Model):
    """جهة (مقاول أو استشاري) وتكليفها بمجموعة مساجد.

    هذا النموذج هو الذي يحدد «أي مستخدم يرى أي مسجد» داخل البوابتين،
    ومستقل تماماً عن إعدادات الوصول في المديولات الأخرى.
    """
    _name = 'wap.party'
    _description = 'جهة (مقاول / استشاري)'
    _order = 'role, name'

    name = fields.Char(string='اسم الجهة', required=True)
    role = fields.Selection([
        ('contractor', 'مقاول'),
        ('consultant', 'استشاري'),
    ], string='الدور', required=True, default='contractor')
    partner_id = fields.Many2one('res.partner', string='الشركة / جهة الاتصال')
    user_ids = fields.Many2many(
        'res.users', 'wap_party_user_rel', 'party_id', 'user_id',
        string='المستخدمون',
        help='عند إضافة مستخدم تُمنح له مجموعة الدور المناسبة تلقائياً.')
    all_mosques = fields.Boolean(string='كل المساجد')
    mosque_ids = fields.Many2many(
        'housing.mosque', 'wap_party_mosque_rel', 'party_id', 'mosque_id',
        string='المساجد المكلّف بها')
    active = fields.Boolean(default=True)
    notes = fields.Text(string='ملاحظات')

    user_count = fields.Integer(compute='_compute_counts')
    mosque_count = fields.Integer(compute='_compute_counts')

    @api.depends('user_ids', 'mosque_ids', 'all_mosques')
    def _compute_counts(self):
        total = None
        for rec in self:
            rec.user_count = len(rec.user_ids)
            if rec.all_mosques:
                if total is None:
                    total = self.env['housing.mosque'].sudo().search_count([])
                rec.mosque_count = total
            else:
                rec.mosque_count = len(rec.mosque_ids)

    @api.constrains('all_mosques', 'mosque_ids')
    def _check_scope(self):
        for rec in self:
            if rec.active and not rec.all_mosques and not rec.mosque_ids:
                raise ValidationError(_('حدّد مسجداً واحداً على الأقل أو فعّل «كل المساجد».'))

    # ── مزامنة مجموعات الأدوار مع الجهات ────────────────────────
    # الجهة هي مصدر الدور: المستخدم في مجموعة المقاول فقط إن كان ضمن جهة
    # مقاول نشطة، وكذلك الاستشاري. أي مستخدم يُزال من الجهة أو تتغير جهته
    # تُسحب منه المجموعة، فلا يدخل بوابة لا تخصه (مثل مستخدم منسوخ).
    @api.model
    def _sync_role_groups(self, users):
        users = users.exists()
        if not users:
            return
        Party = self.sudo().with_context(active_test=True)
        for role, xmlid in GROUP_BY_ROLE.items():
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if not group:
                continue
            members = Party.search([('role', '=', role)]).mapped('user_ids')
            add = (users & members) - group.sudo().user_ids
            remove = (users - members) & group.sudo().user_ids
            cmds = [(4, u.id) for u in add] + [(3, u.id) for u in remove]
            if cmds:
                group.sudo().write({'user_ids': cmds})

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self._sync_role_groups(records.mapped('user_ids'))
        return records

    def write(self, vals):
        before = self.mapped('user_ids')
        res = super().write(vals)
        if {'user_ids', 'role', 'active'} & set(vals):
            self._sync_role_groups(before | self.mapped('user_ids'))
        return res

    def unlink(self):
        users = self.mapped('user_ids')
        res = super().unlink()
        self._sync_role_groups(users)
        return res

    def action_view_mosques(self):
        self.ensure_one()
        domain = [] if self.all_mosques else [('id', 'in', self.mosque_ids.ids)]
        return {
            'type': 'ir.actions.act_window',
            'name': _('مساجد %s') % self.name,
            'res_model': 'housing.mosque',
            'view_mode': 'list,form',
            'domain': domain,
        }


class ResUsers(models.Model):
    _inherit = 'res.users'

    wap_party_ids = fields.Many2many(
        'wap.party', 'wap_party_user_rel', 'user_id', 'party_id',
        string='جهات بوابة الاعتمادات')
    wap_mosque_ids = fields.Many2many(
        'housing.mosque', string='مساجد بوابة الاعتمادات',
        compute='_compute_wap_mosque_ids')

    def _compute_wap_mosque_ids(self):
        Mosque = self.env['housing.mosque'].sudo()
        all_mosques = None
        for user in self:
            parties = user.sudo().wap_party_ids.filtered('active')
            if any(parties.mapped('all_mosques')):
                if all_mosques is None:
                    all_mosques = Mosque.search([])
                user.wap_mosque_ids = all_mosques
            else:
                user.wap_mosque_ids = parties.mapped('mosque_ids')

    def _wap_roles(self):
        """الأدوار الفعلية للمستخدم داخل بوابة الاعتمادات.

        المقاول/الاستشاري: يلزم وجود المجموعة **و** الانتماء لجهة نشطة بالدور نفسه،
        حتى لا يدخل مستخدم منسوخ أو ممنوح مجموعة يدوياً بوابة الطرف الآخر.
        """
        self.ensure_one()
        is_admin = self.has_group('base.group_system')
        party_roles = set(self.sudo().wap_party_ids.filtered('active').mapped('role'))

        def has(role):
            if not self.has_group(GROUP_BY_ROLE[role]):
                return False
            return role in party_roles or (is_admin and not party_roles)

        return {
            'contractor': has('contractor'),
            'consultant': has('consultant'),
            'waqf': is_admin or self.has_group('waqf_approval_portal.group_wap_waqf'),
        }
