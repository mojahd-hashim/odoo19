# -*- coding: utf-8 -*-
"""متحكمات بوابات الاعتمادات: المقاول / الاستشاري / الوقف.

كل بوابة لها مسارها الخاص: /wap/contractor  /wap/consultant  /wap/waqf
الوصول يُفحص دائماً في ثلاث طبقات:
  1) مجموعة المستخدم (الدور)
  2) نطاق المساجد المكلّف بها (wap.party)
  3) تحقق إضافي داخل دوال النموذج (_assert_role)
"""
import base64
import logging
from urllib.parse import quote, urlencode

from odoo import http, fields, _
from odoo.exceptions import UserError
from odoo.http import request

from odoo.addons.waqf_approval_portal.models.request import (
    STATES, STATE_LABELS, GRADE_INFO, OPEN_STATES, EDITABLE_STATES,
)

_logger = logging.getLogger(__name__)

PAGE_SIZE = 15
MAX_FILES_PER_UPLOAD = 15
INLINE_MIMES = ('image/png', 'image/jpeg', 'image/gif', 'image/webp', 'application/pdf')
ASSET_VERSION = '6'

PORTALS = {
    'contractor': {
        'key': 'contractor', 'title': 'بوابة المقاول', 'short': 'المقاول',
        'tagline': 'ارفع طلباتك وتابع اعتمادها لحظة بلحظة', 'icon': 'hardhat',
    },
    'consultant': {
        'key': 'consultant', 'title': 'بوابة الاستشاري', 'short': 'الاستشاري',
        'tagline': 'راجع، قيّم، واعتمد بمستويات A · B · C · D', 'icon': 'compass',
    },
    'waqf': {
        'key': 'waqf', 'title': 'بوابة الوقف', 'short': 'الوقف',
        'tagline': 'الاعتماد النهائي للطلبات التي تستلزم قرار الوقف', 'icon': 'mosque',
    },
}


STATE_FILTERS = {
    'all': 'الكل',
    'action': 'تحتاج إجراءً',
    'open': 'قيد المراجعة',
    'returned': 'مُعاد للتعديل',
    'approved': 'معتمد',
    'rejected': 'مرفوض',
    'late': 'متأخر',
}


def _routes(suffix=''):
    return ['/wap/%s%s' % (p, suffix) for p in PORTALS]


def _portal_from_path():
    parts = request.httprequest.path.split('/')
    return parts[2] if len(parts) > 2 and parts[2] in PORTALS else 'contractor'


def _conic(values, colors):
    """يبني تدرجاً دائرياً (donut) من قيم وألوان."""
    total = float(sum(values)) or 0.0
    if not total:
        return 'conic-gradient(#E6E9EF 0 100%)'
    stops, acc = [], 0.0
    for v, c in zip(values, colors):
        if not v:
            continue
        start = acc
        acc += v * 100.0 / total
        stops.append('%s %.2f%% %.2f%%' % (c, start, acc))
    return 'conic-gradient(%s)' % ', '.join(stops)


class WapPortal(http.Controller):

    # ══════════════════════════════════════════════════════════════
    # أدوات مساعدة
    # ══════════════════════════════════════════════════════════════
    @staticmethod
    def _roles():
        return request.env.user._wap_roles()

    @staticmethod
    def _Req():
        # sudo للقراءة فقط — الصلاحيات تُفرض يدوياً عبر النطاق و can_user_see
        # (sudo لا يغيّر المستخدم الفعلي env.user المستخدم في فحوص النموذج)
        return request.env['wap.request'].sudo()

    @staticmethod
    def _user_mosques():
        user = request.env.user
        if user.has_group('base.group_system') and not user.sudo().wap_party_ids:
            return request.env['housing.mosque'].sudo().search([])
        return user.sudo().wap_mosque_ids

    @staticmethod
    def _flash(kind, text):
        request.session['wap_flash'] = {'kind': kind, 'text': text}

    @staticmethod
    def _err(exc):
        return exc.args[0] if exc.args else str(exc)

    def _render(self, template, portal, **values):
        roles = self._roles()
        user = request.env.user
        values.update({
            'portal': portal,
            'P': PORTALS[portal],
            'portals': PORTALS,
            'my_portals': [PORTALS[k] for k in PORTALS if roles.get(k)],
            'me': user,
            'flash': request.session.pop('wap_flash', None),
            'STATE_LABELS': STATE_LABELS,
            'STATES': STATES,
            'GRADE_INFO': GRADE_INFO,
            'STATE_FILTERS': STATE_FILTERS,
            'now': fields.Datetime.now(),
            'asset_v': ASSET_VERSION,
            'grade_order': ['A', 'B', 'C', 'D'],
            'action_count': self._Req().search_count(self._action_domain(portal)),
        })
        return request.render(template, values)

    def _guard(self, portal):
        """يرجع None إن كان مسموحاً، وإلا استجابة إعادة توجيه."""
        if not self._roles().get(portal):
            return request.redirect('/wap')
        return None

    def _get(self, rid, portal):
        if portal not in PORTALS or not self._roles().get(portal):
            return None
        rec = self._Req().browse(rid).exists()
        if not rec or not rec.can_user_see(portal):
            return None
        return rec

    def _scope(self, portal):
        return self._Req().wap_scope_domain(portal)

    def _action_domain(self, portal):
        """الطلبات التي تنتظر إجراءً من صاحب هذه البوابة."""
        Req = self._Req()
        scope = list(Req.wap_scope_domain(portal))
        if portal == 'contractor':
            return scope + [
                '|', ('state', '=', 'returned'),
                '&', ('state', '=', 'draft'), ('requester_id', '=', request.env.user.id)]
        return scope + [('state', 'in', Req.wap_action_states(portal))]

    @staticmethod
    def _type_groups():
        types = request.env['wap.approval.type'].sudo().search([('is_leaf', '=', True)])
        groups, seen = [], {}
        for t in types:
            fam = t.parent_id or t
            if fam.id not in seen:
                seen[fam.id] = {'family': fam, 'types': []}
                groups.append(seen[fam.id])
            seen[fam.id]['types'].append(t)
        return groups

    # ══════════════════════════════════════════════════════════════
    # المدخل
    # ══════════════════════════════════════════════════════════════
    @http.route('/wap', type='http', auth='user')
    def entry(self, **kw):
        roles = self._roles()
        available = [k for k in PORTALS if roles.get(k)]
        if len(available) == 1:
            return request.redirect('/wap/%s' % available[0])
        if not available:
            return request.render('waqf_approval_portal.wap_no_access', {
                'me': request.env.user, 'asset_v': ASSET_VERSION})
        return request.render('waqf_approval_portal.wap_chooser', {
            'me': request.env.user, 'asset_v': ASSET_VERSION,
            'my_portals': [PORTALS[k] for k in available]})

    # ══════════════════════════════════════════════════════════════
    # لوحة المتابعة
    # ══════════════════════════════════════════════════════════════
    @http.route(_routes(), type='http', auth='user')
    def dashboard(self, **kw):
        portal = _portal_from_path()
        denied = self._guard(portal)
        if denied:
            return denied
        Req = self._Req()
        data = Req.wap_dashboard(portal)
        scope = self._scope(portal)

        queue_domain = self._action_domain(portal)
        queue = Req.search(queue_domain, order='deadline asc, id desc', limit=8)
        queue_total = Req.search_count(queue_domain)
        recent = Req.search(scope + [('state', '!=', 'cancelled')],
                            order='write_date desc, id desc', limit=6)
        late = Req.search(scope + [
            ('state', 'in', OPEN_STATES), ('deadline', '!=', False),
            ('deadline', '<', fields.Datetime.now())], order='deadline asc', limit=5)

        g = data['grades']
        grade_donut = _conic(
            [g['A'], g['B'], g['C'], g['D']],
            [GRADE_INFO[k]['color'] for k in 'ABCD'])

        tmpl = {
            'contractor': 'waqf_approval_portal.wap_dash_contractor',
            'consultant': 'waqf_approval_portal.wap_dash_consultant',
            'waqf': 'waqf_approval_portal.wap_dash_waqf',
        }[portal]
        return self._render(
            tmpl, portal, data=data, queue=queue, queue_total=queue_total,
            recent=recent, late=late, grade_donut=grade_donut, nav='dashboard',
            mosque_count=len(self._user_mosques()))

    # ══════════════════════════════════════════════════════════════
    # قائمة الطلبات
    # ══════════════════════════════════════════════════════════════
    @http.route(_routes('/requests'), type='http', auth='user')
    def requests_list(self, q='', state='all', type_id='', family_id='', mosque_id='',
                      grade='', page='1', **kw):
        portal = _portal_from_path()
        denied = self._guard(portal)
        if denied:
            return denied
        Req = self._Req()
        domain = list(self._scope(portal))
        if state not in STATE_FILTERS:
            state = 'all'

        if state == 'action':
            domain = self._action_domain(portal)
        elif state == 'open':
            domain += [('state', 'in', OPEN_STATES)]
        elif state in ('returned', 'approved', 'rejected'):
            domain += [('state', '=', state)]
        elif state == 'late':
            domain += [('state', 'in', OPEN_STATES), ('deadline', '!=', False),
                       ('deadline', '<', fields.Datetime.now())]
        else:
            domain += [('state', '!=', 'cancelled')]

        def _int(v):
            try:
                return int(v)
            except (TypeError, ValueError):
                return 0

        type_i, family_i, mosque_i = _int(type_id), _int(family_id), _int(mosque_id)
        if type_i:
            domain.append(('type_id', '=', type_i))
        if family_i:
            domain.append(('family_id', '=', family_i))
        if mosque_i:
            domain.append(('mosque_id', '=', mosque_i))
        if grade in GRADE_INFO:
            domain.append(('consultant_grade', '=', grade))
        q = (q or '').strip()[:80]
        if q:
            domain += ['|', '|', ('name', 'ilike', q), ('title', 'ilike', q),
                       ('reference', 'ilike', q)]

        total = Req.search_count(domain)
        page_i = max(_int(page), 1)
        pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)
        page_i = min(page_i, pages)
        records = Req.search(domain, order='id desc', limit=PAGE_SIZE,
                             offset=(page_i - 1) * PAGE_SIZE)

        # أعداد الشرائح (خارج فلتر الحالة)
        base = list(self._scope(portal)) + [('state', '!=', 'cancelled')]
        counts = {
            'all': Req.search_count(base),
            'open': Req.search_count(base + [('state', 'in', OPEN_STATES)]),
            'returned': Req.search_count(base + [('state', '=', 'returned')]),
            'approved': Req.search_count(base + [('state', '=', 'approved')]),
            'rejected': Req.search_count(base + [('state', '=', 'rejected')]),
            'late': Req.search_count(base + [
                ('state', 'in', OPEN_STATES), ('deadline', '!=', False),
                ('deadline', '<', fields.Datetime.now())]),
        }
        counts['action'] = Req.search_count(self._action_domain(portal))

        qs_params = {'state': state}
        if q:
            qs_params['q'] = q
        if type_i:
            qs_params['type_id'] = type_i
        if mosque_i:
            qs_params['mosque_id'] = mosque_i
        if grade in GRADE_INFO:
            qs_params['grade'] = grade
        nav = {'action': 'action', 'late': 'late'}.get(state, 'requests')
        return self._render(
            'waqf_approval_portal.wap_requests', portal, nav=nav,
            records=records, total=total, page=page_i, pages=pages, counts=counts,
            f_state=state, f_q=q, f_type=type_i, f_family=family_i, f_mosque=mosque_i,
            f_grade=grade, families=self._type_groups(), mosques=self._user_mosques(),
            qs=urlencode(qs_params))

    # ══════════════════════════════════════════════════════════════
    # طلب جديد (المقاول)
    # ══════════════════════════════════════════════════════════════
    @http.route('/wap/contractor/new', type='http', auth='user')
    def new_form(self, type_id='', **kw):
        denied = self._guard('contractor')
        if denied:
            return denied
        families = self._type_groups()
        try:
            pre = int(type_id)
        except (TypeError, ValueError):
            pre = 0
        return self._render(
            'waqf_approval_portal.wap_new', 'contractor', nav='new',
            families=families, mosques=self._user_mosques(), pre_type=pre)

    @http.route('/wap/contractor/create', type='http', auth='user', methods=['POST'])
    def create_request(self, **post):
        denied = self._guard('contractor')
        if denied:
            return denied
        env = request.env
        title = (post.get('title') or '').strip()[:200]
        try:
            type_id = int(post.get('type_id') or 0)
            mosque_id = int(post.get('mosque_id') or 0)
        except ValueError:
            type_id = mosque_id = 0

        if not title or not type_id or not mosque_id:
            self._flash('err', _('أكمل الحقول المطلوبة: العنوان، النوع، المسجد.'))
            return request.redirect('/wap/contractor/new')
        if mosque_id not in self._user_mosques().ids:
            self._flash('err', _('هذا المسجد خارج نطاق تكليفك.'))
            return request.redirect('/wap/contractor/new')

        rtype = env['wap.approval.type'].sudo().browse(type_id).exists()
        if not rtype or not rtype.is_leaf or not rtype.active:
            self._flash('err', _('نوع الاعتماد غير صحيح.'))
            return request.redirect('/wap/contractor/new')

        Req = self._Req()
        try:
            with env.cr.savepoint():
                rec = Req.create({
                    'title': title, 'type_id': type_id,
                    'mosque_id': mosque_id,
                    'reference': (post.get('reference') or '').strip()[:100],
                    'description': (post.get('description') or '').strip()[:4000],
                })
                self._store_files(rec, 'contractor', post.get('file_note'))
        except UserError as e:
            self._flash('err', self._err(e))
            return request.redirect('/wap/contractor/new')

        if post.get('action') == 'submit':
            try:
                with env.cr.savepoint():
                    rec.action_submit()
                self._flash('ok', _('تم إرسال الطلب %s للاستشاري.') % rec.name)
            except UserError as e:
                self._flash('err', _('حُفظ كمسودة، لكن تعذّر الإرسال: %s') % self._err(e))
        else:
            self._flash('ok', _('حُفظ الطلب %s كمسودة. أضف المرفقات ثم أرسله.') % rec.name)
        return request.redirect('/wap/contractor/request/%d' % rec.id)

    # ══════════════════════════════════════════════════════════════
    # تفاصيل الطلب
    # ══════════════════════════════════════════════════════════════
    @http.route(_routes('/request/<int:rid>'), type='http', auth='user')
    def request_detail(self, rid, tab='files', **kw):
        portal = _portal_from_path()
        rec = self._get(rid, portal)
        if not rec:
            self._flash('err', _('الطلب غير متاح لك.'))
            return request.redirect('/wap/%s' % portal if self._roles().get(portal) else '/wap')

        user = request.env.user
        is_admin = user.has_group('base.group_system')
        up_rev = rec._upload_revision()

        can_upload = (
            (portal == 'contractor' and rec.state in EDITABLE_STATES) or
            (portal != 'contractor' and rec.state in OPEN_STATES))
        deletable = set()
        if portal == 'contractor' and rec.state in EDITABLE_STATES:
            for f in rec.file_ids.filtered(lambda x: not x.log_id):
                if f.side == 'contractor' and f.revision == up_rev and \
                        (f.user_id == user or is_admin):
                    deletable.add(f.id)

        by_rev = {}
        for f in rec.file_ids.filtered(lambda x: not x.log_id).sorted(lambda x: (-x.revision, x.id)):
            by_rev.setdefault(f.revision, []).append(f)
        files_by_rev = sorted(by_rev.items(), key=lambda kv: -kv[0])

        logs = rec.log_ids
        if portal == 'contractor':
            logs = logs.filtered(lambda l: l.visibility == 'all')
        thread = logs.filtered(lambda l: l.kind in ('message', 'event'))
        notes = logs.filtered(lambda l: l.kind == 'note')

        tab = tab if tab in ('files', 'chat', 'notes', 'timeline') else 'files'
        if tab == 'notes' and portal == 'contractor':
            tab = 'files'

        return self._render(
            'waqf_approval_portal.wap_detail', portal, nav='requests',
            rec=rec, steps=rec.get_steps(), files_by_rev=files_by_rev,
            thread=thread, notes=notes, tab=tab, up_rev=up_rev,
            can_upload=can_upload, deletable=deletable,
            can_submit=(portal == 'contractor' and rec.state == 'draft'),
            can_resubmit=(portal == 'contractor' and rec.state == 'returned'),
            can_cancel=(portal == 'contractor' and rec.state in EDITABLE_STATES),
            can_grade=(portal == 'consultant' and rec.state == 'submitted'),
            can_waqf=(portal == 'waqf' and rec.state == 'waqf_review'),
            n_up_files=len(rec._contractor_files(up_rev)),
            grade_order=['A', 'B', 'C', 'D'])

    # ══════════════════════════════════════════════════════════════
    # إجراءات POST
    # ══════════════════════════════════════════════════════════════
    def _portal_arg(self, post):
        p = post.get('portal')
        return p if p in PORTALS else 'contractor'

    def _act(self, rid, portal, ok_msg, fn, tab=None):
        rec = self._get(rid, portal)
        if not rec:
            self._flash('err', _('الطلب غير متاح لك.'))
            return request.redirect('/wap')
        try:
            with request.env.cr.savepoint():
                fn(rec)
            if ok_msg:
                self._flash('ok', ok_msg)
        except UserError as e:
            self._flash('err', self._err(e))
        url = '/wap/%s/request/%d' % (portal, rid)
        if tab:
            url += '?tab=%s' % tab
        return request.redirect(url)

    def _store_files(self, rec, role, note):
        """يحفظ كل الملفات المرفوعة؛ أي خطأ يُوقف العملية (ويُتراجع عنها بالـ savepoint)."""
        files = request.httprequest.files.getlist('files')[:MAX_FILES_PER_UPLOAD]
        count = 0
        for f in files:
            if not f or not f.filename:
                continue
            content = f.read()
            rec.add_file(f.filename, content, note=note or '', role=role)
            count += 1
        return count

    @http.route('/wap/request/<int:rid>/upload', type='http', auth='user', methods=['POST'])
    def upload(self, rid, **post):
        portal = self._portal_arg(post)

        def fn(rec):
            n = self._store_files(rec, portal, post.get('file_note'))
            if not n:
                raise UserError(_('اختر ملفاً واحداً على الأقل.'))
            self._flash('ok', _('تم رفع %d ملف.') % n)

        return self._act(rid, portal, None, fn, tab='files')

    @http.route('/wap/request/<int:rid>/delete-file/<int:fid>', type='http', auth='user',
                methods=['POST'])
    def delete_file(self, rid, fid, **post):
        portal = self._portal_arg(post)

        def fn(rec):
            f = request.env['wap.request.file'].sudo().browse(fid).exists()
            if not f:
                raise UserError(_('الملف غير موجود.'))
            rec.remove_file(f)

        return self._act(rid, portal, _('تم حذف الملف.'), fn, tab='files')

    @http.route('/wap/request/<int:rid>/submit', type='http', auth='user', methods=['POST'])
    def submit(self, rid, **post):
        return self._act(rid, 'contractor', _('تم إرسال الطلب للاستشاري.'),
                         lambda rec: rec.action_submit())

    @http.route('/wap/request/<int:rid>/resubmit', type='http', auth='user', methods=['POST'])
    def resubmit(self, rid, **post):
        return self._act(rid, 'contractor', _('تمت إعادة إرسال الطلب للمراجعة.'),
                         lambda rec: rec.action_resubmit())

    @http.route('/wap/request/<int:rid>/cancel', type='http', auth='user', methods=['POST'])
    def cancel(self, rid, **post):
        return self._act(rid, 'contractor', _('تم إلغاء الطلب.'),
                         lambda rec: rec.action_cancel())

    @http.route('/wap/request/<int:rid>/message', type='http', auth='user', methods=['POST'])
    def message(self, rid, **post):
        portal = self._portal_arg(post)
        internal = post.get('internal') == '1'
        files = [(f.filename, f.read())
                 for f in request.httprequest.files.getlist('files')[:MAX_FILES_PER_UPLOAD]
                 if f and f.filename]
        return self._act(
            rid, portal, _('تمت إضافة الملاحظة.') if internal else _('تم إرسال الرسالة.'),
            lambda rec: rec.action_post_message(post.get('body'), internal=internal,
                                                role=portal, files=files),
            tab='notes' if internal else 'chat')

    @http.route('/wap/request/<int:rid>/grade', type='http', auth='user', methods=['POST'])
    def grade(self, rid, **post):
        grade = post.get('grade')

        def fn(rec):
            # ملفات الاستشاري المرافقة للقرار (اختيارية) تُرفع قبل تغيّر الحالة
            if request.httprequest.files.getlist('files'):
                self._store_files(rec, 'consultant', post.get('file_note'))
            rec.action_grade(grade, post.get('notes'))

        return self._act(rid, 'consultant', _('تم تسجيل قرارك: المستوى %s.') % (grade or ''), fn)

    @http.route('/wap/request/<int:rid>/waqf-decision', type='http', auth='user',
                methods=['POST'])
    def waqf_decision(self, rid, **post):
        decision = post.get('decision')

        def fn(rec):
            if request.httprequest.files.getlist('files'):
                self._store_files(rec, 'waqf', post.get('file_note'))
            rec.action_waqf_decide(decision, post.get('notes'))

        return self._act(rid, 'waqf', _('تم تسجيل قرار الوقف.'), fn)

    # ══════════════════════════════════════════════════════════════
    # تنزيل / معاينة المرفقات
    # ══════════════════════════════════════════════════════════════
    @http.route('/wap/file/<int:fid>', type='http', auth='user')
    def download(self, fid, inline=None, **kw):
        f = request.env['wap.request.file'].sudo().browse(fid).exists()
        if not f:
            return request.not_found()
        roles = self._roles()
        rec = f.request_id
        if not any(roles.get(p) and rec.can_user_see(p) for p in PORTALS):
            return request.not_found()

        data = base64.b64decode(f.datas or b'')
        mimetype = f.mimetype or 'application/octet-stream'
        disposition = 'inline' if (inline and mimetype in INLINE_MIMES) else 'attachment'
        headers = [
            ('Content-Type', mimetype),
            ('Content-Length', str(len(data))),
            ('Content-Disposition',
             "%s; filename*=UTF-8''%s" % (disposition, quote(f.name or 'file'))),
            ('X-Content-Type-Options', 'nosniff'),
            ('Cache-Control', 'private, max-age=0'),
        ]
        return request.make_response(data, headers)
