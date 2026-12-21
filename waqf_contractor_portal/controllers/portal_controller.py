from odoo import http, _
from odoo.http import request
from odoo.exceptions import AccessError, UserError
from datetime import date, timedelta
import base64
import json
from odoo.tools import plaintext2html
# -*- coding: utf-8 -*-
from odoo import http, _
from odoo.http import request
from odoo.exceptions import UserError
from datetime import date
import base64


class ContractorPortal(http.Controller):

    def _get_portal_user(self):
        """يرجع waqf.portal.user للمستخدم الحالي إذا كان مقاولاً."""
        contractor_roles = ['site_supervisor', 'contractor_admin', 'contractor_engineer']
        portal_user = request.env['waqf.portal.user'].sudo().search([
            ('user_id', '=', request.env.user.id),
            ('role', 'in', contractor_roles),
            ('is_active', '=', True),
        ], limit=1)
        return portal_user or None

    def _get_supervisor(self):
        """Get current logged-in supervisor — يدعم النظام القديم والجديد."""
        # ① النظام الجديد — waqf.portal.user
        portal_user = self._get_portal_user()
        if portal_user:
            return portal_user.user_id.partner_id

        # ② النظام القديم — contractor_supervisor
        partner = request.env.user.partner_id
        if not partner.contractor_supervisor:
            return None
        return partner

    def _can_submit_certificate(self, portal_user=None):
        """Return whether the current contractor may create a certificate."""
        portal_user = portal_user or self._get_portal_user()
        if not portal_user:
            return False
        permission = portal_user.permission_id[:1]
        return bool(permission and permission.can_submit_certificate)

    def _check_mosque_access(self, mosque_id):
        """Verify supervisor has granted BOQ access to this mosque."""
        supervisor = self._get_supervisor()
        if not supervisor:
            return False
        Access = request.env['contractor.boq.access'].sudo()
        return Access.check_contractor_access(mosque_id, supervisor.id)

        # ══════════════════════════════════════════════════════════════
        # استبدل portal_home كاملاً
        # ══════════════════════════════════════════════════════════════

    @http.route('/contractor', type='http', auth='user', website=True)
    def portal_home(self, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()

        if not portal_user and not supervisor:
            return request.redirect('/web')

        if portal_user:
            mosques = portal_user.effective_mosque_ids.sorted('name')
            is_admin = portal_user.role == 'contractor_admin'
        else:
            mosques = portal_user.effective_mosque_ids.sorted('name')

        # if len(mosques) == 1:
        #     return request.redirect(f'/contractor/mosque/{mosques[0].id}')

        mosque_ids = mosques.ids

        # ── أوامر العمل ────────────────────────────────────
        wo_pending = request.env['contractor.work.order'].sudo().search_count([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'submitted')])
        wo_rework = request.env['contractor.work.order'].sudo().search_count([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'rework')])
        wo_active = request.env['contractor.work.order'].sudo().search_count([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'approved')])

        # ── عينات المواد ───────────────────────────────────
        sub_pending = request.env['contractor.material.submittal'].sudo().search_count([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'submitted')])
        sub_approved = request.env['contractor.material.submittal'].sudo().search_count([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'approved')])
        sub_rejected = request.env['contractor.material.submittal'].sudo().search_count([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'rejected')])

        # ── التأهيلات ──────────────────────────────────────
        qual_domain = []
        qual_approved = request.env['contractor.qualification'].sudo().search_count(
            qual_domain + [('state', '=', 'approved')])
        qual_pending = request.env['contractor.qualification'].sudo().search_count(
            qual_domain + [('state', '=', 'submitted')])

        # ── الوثائق والمخططات ──────────────────────────────
        doc_domain = [('submitted_by', '=', request.env.user.id)]
        if portal_user.role in ['contractor_admin']:
            doc_domain = []
        doc_draft = request.env['waqf.document.approval'].sudo().search_count(
            doc_domain + [('state', '=', 'draft')])
        doc_pending = request.env['waqf.document.approval'].sudo().search_count(
            doc_domain + [('state', '=', 'submitted')])
        doc_approved = request.env['waqf.document.approval'].sudo().search_count(
            doc_domain + [('state', 'in', ('approved', 'approved_comments'))])
        doc_rejected = request.env['waqf.document.approval'].sudo().search_count(
            doc_domain + [('state', '=', 'rejected')])

        # ── طلبات تتطلب إجراء ──────────────────────────────
        rework_orders = request.env['contractor.work.order'].sudo().search([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'rework')
        ], limit=5, order='write_date desc')

        rejected_subs = request.env['contractor.material.submittal'].sudo().search([
            ('mosque_id', 'in', mosque_ids), ('state', '=', 'revision')
        ], limit=5, order='write_date desc')

        # وثائق مرفوضة تتطلب إجراء
        rejected_docs = request.env['waqf.document.approval'].sudo().search(
            doc_domain + [('state', '=', 'rejected')],
            limit=5, order='write_date desc')

        return request.render('waqf_contractor_portal.tmpl_mosque_select', {
            'portal_user': portal_user,
            'mosques': mosques,
            'is_admin': is_admin,
            # أوامر عمل
            'wo_pending': wo_pending,
            'wo_rework': wo_rework,
            'wo_active': wo_active,
            # عينات
            'sub_pending': sub_pending,
            'sub_approved': sub_approved,
            'sub_rejected': sub_rejected,
            # تأهيلات
            'qual_approved': qual_approved,
            'qual_pending': qual_pending,
            # وثائق
            'doc_draft': doc_draft,
            'doc_pending': doc_pending,
            'doc_approved': doc_approved,
            'doc_rejected': doc_rejected,
            # تتطلب إجراء
            'rework_orders': rework_orders,
            'rejected_subs': rejected_subs,
            'rejected_docs': rejected_docs,
            'can_submit_certificate': self._can_submit_certificate(portal_user),
        })

    def _resolve_mosque(self, mosque_id):
        """تحقق أن المستخدم يملك صلاحية على المسجد."""
        portal_user = self._get_portal_user()
        mosque = request.env['mosque.mosque'].sudo().browse(mosque_id)
        if not mosque.exists():
            return None, None
        if portal_user:
            if mosque not in portal_user.effective_mosque_ids:
                return None, None
        return mosque, portal_user

    def _wo_domain(self, portal_user, supervisor, mosque_id=None):
        """
        يحدّد نطاق أوامر العمل حسب صلاحية المستخدم:
        - مشرف عام (contractor_admin): كل أوامر مساجده المخوّلة
        - مشرف موقع (site_supervisor): أوامره التي رفعها + مساجده فقط
        """
        domain = []

        if mosque_id:
            domain.append(('mosque_id', '=', mosque_id))

        if portal_user:
            if portal_user.role == 'contractor_admin':
                # المشرف العام — كل أوامر مساجده المخوّلة
                domain.append(
                    ('mosque_id', 'in', portal_user.effective_mosque_ids.ids))
            else:
                # مشرف الموقع — أوامره التي رفعها أو في مساجده المتابعة
                domain += [
                    '|',
                    ('portal_user_id', '=', portal_user.user_id.id),
                    ('mosque_id', 'in', portal_user.effective_mosque_ids.ids),
                ]
        elif supervisor:
            domain.append(('supervisor_id', '=', supervisor.id))

        return domain

    @http.route('/contractor/mosque/<int:mosque_id>', type='http', auth='user', website=True)
    def mosque_home(self, mosque_id, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()

        if not portal_user and not supervisor:
            return request.redirect('/web')

        mosque = request.env['mosque.mosque'].sudo().browse(mosque_id)
        if not mosque.exists():
            return request.redirect('/contractor')

        # تحقق من الصلاحية
        if portal_user:
            if mosque not in portal_user.effective_mosque_ids:
                return request.redirect('/contractor')
            has_access = bool(portal_user.permission_id[:1].can_submit_works)
        else:
            has_access = self._check_mosque_access(mosque_id)

        # ── Work Orders (الجديدة) ─────────────────────────────
        WO = request.env['contractor.work.order'].sudo()
        wo_domain = [('mosque_id', '=', mosque.id)]
        # if supervisor:
        #     wo_domain.append(('supervisor_id', '=', supervisor.id))

        all_wo = WO.search(wo_domain, order='date_requested desc')
        recent_work_orders = all_wo[:8]

        pending_wo_count = sum(1 for w in all_wo if w.state == 'submitted')
        active_wo_count = sum(1 for w in all_wo if w.state == 'approved')
        delivered_wo_count = sum(1 for w in all_wo if w.state == 'delivered')
        total_wo_count = len(all_wo)

        rejected_work_orders = all_wo.filtered(lambda w: w.state == 'rework')

        # ── Legacy Work Logs ──────────────────────────────────
        log_domain = [('mosque_id', '=', mosque.id)]
        # if supervisor:
        #     log_domain.append(('supervisor_id', '=', supervisor.id))

        recent_logs = request.env['contractor.work.log'].sudo().search(
            log_domain, limit=5, order='log_date desc')
        rejected_logs = request.env['contractor.work.log'].sudo().search(
            log_domain + [('state', '=', 'rejected')]) if has_access else []

        # ── Tasks ─────────────────────────────────────────────
        tasks = []
        if mosque.project_id:
            tasks = request.env['project.task'].sudo().search([
                ('project_id', '=', mosque.project_id.id),
                ('parent_id', '=', False),
                ('stage_id.fold', '=', False),
            ], order='date_deadline asc')

        # ── Submittals count ──────────────────────────────────
        active_submittals = request.env['contractor.material.submittal'].sudo().search_count([
            ('mosque_id', '=', mosque.id),
            ('state', 'in', ['draft', 'submitted']),
        ])
        qual_domain_base = []
        if supervisor:
            qual_domain_base.append(('supervisor_id', '=', supervisor.id))

        qual_approved_count = request.env['contractor.qualification'].sudo().search_count(
            qual_domain_base + [('state', '=', 'approved')])
        qual_pending_count = request.env['contractor.qualification'].sudo().search_count(
            qual_domain_base + [('state', '=', 'submitted')])

        # ── Submittals stats ───────────────────────────────────
        sub_domain_base = [('mosque_id', '=', mosque.id)]
        sub_approved_count = request.env['contractor.material.submittal'].sudo().search_count(
            sub_domain_base + [('state', '=', 'approved')])
        sub_pending_count = request.env['contractor.material.submittal'].sudo().search_count(
            sub_domain_base + [('state', '=', 'submitted')])

        return request.render('waqf_contractor_portal.tmpl_home', {
            'supervisor': supervisor,
            'portal_user': portal_user,
            'mosque': mosque,
            'has_access': has_access,
            'tasks': tasks,
            'recent_logs': recent_logs,
            'rejected_logs': rejected_logs,
            'recent_work_orders': recent_work_orders,
            'rejected_work_orders': rejected_work_orders,
            'pending_wo_count': pending_wo_count,
            'active_wo_count': active_wo_count,
            'delivered_wo_count': delivered_wo_count,
            'total_wo_count': total_wo_count,
            'active_submittals': active_submittals,
            'qual_approved_count': qual_approved_count,
            'qual_pending_count': qual_pending_count,
            'sub_approved_count': sub_approved_count,
            'sub_pending_count': sub_pending_count,
            'can_submit_certificate': self._can_submit_certificate(portal_user),
        })

    # ══════════════════════════════════════════════════════
    # QUALIFICATIONS LIST
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/qualifications', type='http',
                auth='user', website=True)
    def qualifications_list(self, state=None, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        domain = []
        # if supervisor:
        #     domain.append(('supervisor_id', '=', supervisor.id))
        if state and state != 'all':
            domain.append(('state', '=', state))

        quals = request.env['contractor.qualification'].sudo().search(
            domain, order='id desc')

        counts = {
            'all': len(quals),
            'draft': sum(1 for q in quals if q.state == 'draft'),
            'submitted': sum(1 for q in quals if q.state == 'submitted'),
            'approved': sum(1 for q in quals if q.state == 'approved'),
            'senior_done': sum(1 for q in quals if q.state == 'senior_done'),
            'rejected': sum(1 for q in quals if q.state == 'rejected'),
        }

        return request.render('waqf_contractor_portal.tmpl_qual_list', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'qualifications': quals,
            'active_state': state or 'all',
            'counts': counts,
        })

    @http.route('/contractor/submittals', type='http',
                auth='user', website=True)
    def submittals_list(self, state=None, mosque=None, grade=None,
                        period=None, boq=None, revised=None,
                        search=None, sort=None, view_mode=None, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        domain = []

        if mosque and mosque not in ('', 'all'):
            try:
                domain.append(('mosque_id', '=', int(mosque)))
            except ValueError:
                pass

        if state and state not in ('', 'all'):
            domain.append(('state', '=', state))

        if grade and grade not in ('', 'all'):
            domain.append(('grade', '=', grade))

        if period and period not in ('', 'all'):
            from datetime import datetime, timedelta
            today = datetime.now().date()
            days_map = {'week': 7, 'month': 30, '3months': 90}
            if period in days_map:
                domain.append(('date_submitted', '>=',
                               str(today - timedelta(days=days_map[period]))))

        if boq and boq not in ('', 'all'):
            try:
                domain.append(('boq_id', '=', int(boq)))
            except ValueError:
                pass

        if revised == '1':
            domain.append(('revision', '>', 0))
        elif revised == '0':
            domain.append(('revision', '=', 0))

        if search and search.strip():
            q = search.strip()
            domain += ['|', '|',
                       ('name', 'ilike', q),
                       ('material_name', 'ilike', q),
                       ('manufacturer', 'ilike', q),
                       ]

        sort_map = {
            'date_desc': 'date_submitted desc, id desc',
            'date_asc': 'date_submitted asc, id asc',
            'name': 'material_name asc',
            'state': 'state asc, date_submitted desc',
            'grade': 'grade asc, date_submitted desc',
        }
        order = sort_map.get(sort, 'date_submitted desc, id desc')

        subs = request.env['contractor.material.submittal'].sudo().search(
            domain, order=order)

        base_domain = []
        if mosque and mosque not in ('', 'all'):
            try:
                base_domain.append(('mosque_id', '=', int(mosque)))
            except ValueError:
                pass

        all_subs = request.env['contractor.material.submittal'].sudo().search(base_domain)

        counts = {
            'all': len(all_subs),
            'draft': len(all_subs.filtered(lambda s: s.state == 'draft')),
            'submitted': len(all_subs.filtered(lambda s: s.state == 'submitted')),
            'approved': len(all_subs.filtered(lambda s: s.state == 'approved')),
            'approved_b': len(all_subs.filtered(lambda s: s.state == 'approved_b')),
            'revision': len(all_subs.filtered(lambda s: s.state == 'revision')),
            'rejected': len(all_subs.filtered(lambda s: s.state == 'rejected')),
        }
        grade_counts = {
            'a': len(all_subs.filtered(lambda s: s.grade == 'a')),
            'b': len(all_subs.filtered(lambda s: s.grade == 'b')),
            'c': len(all_subs.filtered(lambda s: s.grade == 'c')),
            'd': len(all_subs.filtered(lambda s: s.grade == 'd')),
        }

        mosques = portal_user.effective_mosque_ids if portal_user else []

        boq_ids = request.env['mosque.boq'].sudo().browse(
            list(set(s.boq_id.id for s in all_subs if s.boq_id)))
        boq_items = boq_ids.sorted(key=lambda b: b.item_code or '')

        active_boq = None
        if boq and boq not in ('', 'all'):
            try:
                active_boq = int(boq)
            except ValueError:
                pass

        return request.render('waqf_contractor_portal.tmpl_sub_list', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'submittals': subs,
            'active_state': state or 'all',
            'active_mosque': int(mosque) if mosque and mosque not in ('', 'all') else None,
            'active_grade': grade or 'all',
            'active_period': period or 'all',
            'active_boq': active_boq,
            'active_revised': revised or '',
            'active_search': search or '',
            'active_sort': sort or 'date_desc',
            'active_view': view_mode or 'card',
            'mosques': mosques,
            'boq_items': boq_items,
            'counts': counts,
            'grade_counts': grade_counts,
            'result_count': len(subs),
        })

    @http.route('/contractor/submittals/export', type='http',
                auth='user', website=True)
    def submittals_export(self, **kwargs):
        import io
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        except ImportError:
            return request.redirect('/contractor/submittals?error=openpyxl+not+installed')

        portal_user = self._get_portal_user()
        if not portal_user:
            return request.redirect('/web')

        subs = request.env['contractor.material.submittal'].sudo().search(
            [], order='date_submitted desc')

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'عينات المواد'
        ws.sheet_view.rightToLeft = True

        headers = [
            'رقم العينة', 'اسم المادة', 'المصنع', 'الموديل',
            'المسجد', 'البند', 'الحالة', 'التقييم', 'الإصدار',
            'تاريخ التقديم', 'المراجع', 'تاريخ المراجعة',
            'ملاحظات الاستشاري', 'ردّ المقاول',
        ]
        hdr_font = Font(name='Cairo', bold=True, size=11, color='FFFFFF')
        hdr_fill = PatternFill(start_color='237292', end_color='237292', fill_type='solid')
        hdr_align = Alignment(horizontal='center', vertical='center', wrap_text=True)
        thin = Border(
            left=Side(style='thin', color='D9D9D9'),
            right=Side(style='thin', color='D9D9D9'),
            top=Side(style='thin', color='D9D9D9'),
            bottom=Side(style='thin', color='D9D9D9'))

        for col, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=h)
            cell.font = hdr_font
            cell.fill = hdr_fill
            cell.alignment = hdr_align
            cell.border = thin

        grade_fills = {
            'a': PatternFill(start_color='D5F5E3', end_color='D5F5E3', fill_type='solid'),
            'b': PatternFill(start_color='D6EAF8', end_color='D6EAF8', fill_type='solid'),
            'c': PatternFill(start_color='FDEBD0', end_color='FDEBD0', fill_type='solid'),
            'd': PatternFill(start_color='FADBD8', end_color='FADBD8', fill_type='solid'),
        }
        state_labels = {
            'draft': 'مسودة', 'submitted': 'بانتظار', 'approved': 'معتمد A',
            'approved_b': 'معتمد B', 'revision': 'تعديل C', 'rejected': 'مرفوض D',
        }

        data_font = Font(name='Cairo', size=10)
        data_align = Alignment(vertical='center', wrap_text=True)

        for row_idx, s in enumerate(subs, 2):
            values = [
                s.name or '',
                s.material_name or '',
                s.manufacturer or '',
                s.model_number or '',
                s.mosque_id.name if s.mosque_id else '',
                '%s — %s' % (s.boq_id.item_code or '', (s.boq_id.description or '')[:40]) if s.boq_id else '',
                state_labels.get(s.state, s.state or ''),
                (s.grade or '').upper(),
                s.revision or 0,
                str(s.date_submitted or ''),
                s.reviewed_by.name if s.reviewed_by else '',
                str(s.review_date or '')[:16],
                s.review_notes or '',
                getattr(s, 'contractor_response', '') or '',
            ]
            for col, val in enumerate(values, 1):
                cell = ws.cell(row=row_idx, column=col, value=val)
                cell.font = data_font
                cell.alignment = data_align
                cell.border = thin

            if s.grade and s.grade in grade_fills:
                gc = ws.cell(row=row_idx, column=8)
                gc.fill = grade_fills[s.grade]
                gc.font = Font(name='Cairo', size=10, bold=True)
                gc.alignment = Alignment(horizontal='center', vertical='center')

        widths = [14, 22, 16, 14, 18, 28, 14, 8, 8, 14, 16, 18, 35, 35]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        from datetime import datetime
        filename = 'submittals_%s.xlsx' % datetime.now().strftime('%Y%m%d_%H%M')

        return request.make_response(
            output.read(),
            headers=[
                ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                ('Content-Disposition', 'attachment; filename="%s"' % filename),
            ])


    @http.route('/contractor/task/<int:task_id>', type='http',
                auth='user', website=True)
    def task_detail(self, task_id, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()

        if not portal_user and not supervisor:
            return request.redirect('/contractor')

        task = request.env['project.task'].sudo().browse(task_id)

        # تحديد المسجد من المهمة
        mosque = task.project_id.mosque_id if task.project_id else None
        if not mosque:
            return request.redirect('/contractor')

        # BOQ items
        boq_items = request.env['mosque.boq'].sudo().search([
            ('mosque_id', '=', mosque.id),
        ], order='category_id, sequence')

        # Work logs
        domain_logs = [('task_id', '=', task_id)]
        # if supervisor:
        #     domain_logs.append(('supervisor_id', '=', supervisor.id))

        logs = request.env['contractor.work.log'].sudo().search(
            domain_logs, order='log_date desc')

        return request.render('waqf_contractor_portal.tmpl_task_detail', {
            'supervisor': supervisor,
            'portal_user': portal_user,
            'mosque': mosque,
            'task': task,
            'boq_items': boq_items,
            'logs': logs,
        })

    # ── Submit Work Log ───────────────────────────────────────────
    @http.route('/contractor/work/submit', type='http',
                auth='user', website=True, methods=['POST'])
    def submit_work(self, **post):
        supervisor = self._get_supervisor()
        if not supervisor:
            return request.redirect('/contractor')

        mosque = supervisor.assigned_mosque_id
        task_id = int(post.get('task_id', 0))
        boq_id = int(post.get('boq_id', 0))
        qty = float(post.get('qty_executed', 0))
        desc = post.get('name', '').strip()
        location = post.get('location_detail', '').strip()

        if not all([boq_id, qty, desc]):
            return request.redirect('/contractor/task/%d?error=missing' % task_id)

        # Check qty warning before creating
        boq = request.env['mosque.boq'].sudo().browse(boq_id)
        other_logs = request.env['contractor.work.log'].sudo().search([
            ('boq_id', '=', boq_id),
            ('state', 'in', ['submitted', 'approved']),
        ])
        total_qty = sum(other_logs.mapped('qty_executed')) + qty
        needs_co = total_qty > boq.contracted_qty * 1.10

        WorkLog = request.env['contractor.work.log'].sudo()
        log = WorkLog.create({
            'name': desc,
            'mosque_id': mosque.id,
            'supervisor_id': supervisor.id,
            'boq_id': boq_id,
            'task_id': task_id,
            'log_date': post.get('log_date'),
            'qty_executed': qty,
            'location_detail': location,
        })

        if needs_co:
            return request.redirect(
                '/contractor/change-order/new?log_id=%d' % log.id)

        return request.redirect(
            '/contractor/work/%d/photos' % log.id)

    # ── Upload Photos ─────────────────────────────────────────────
    @http.route('/contractor/work/<int:log_id>/photos', type='http',
                auth='user', website=True)
    def upload_photos(self, log_id, **kwargs):
        supervisor = self._get_supervisor()
        log = request.env['contractor.work.log'].sudo().browse(log_id)
        if not log.exists() or log.supervisor_id.id != supervisor.id:
            return request.redirect('/contractor')
        return request.render('waqf_contractor_portal.tmpl_upload_photos', {
            'log': log,
            'supervisor': supervisor,
            'mosque': log.mosque_id,
        })

    @http.route('/contractor/work/<int:log_id>/photos/save', type='http',
                auth='user', website=True, methods=['POST'])
    def save_photos(self, log_id, **post):
        supervisor = self._get_supervisor()
        log = request.env['contractor.work.log'].sudo().browse(log_id)
        if not log.exists() or log.supervisor_id.id != supervisor.id:
            return request.redirect('/contractor')

        files = request.httprequest.files.getlist('photos')
        Attachment = request.env['ir.attachment'].sudo()

        for f in files:
            if f and f.filename:
                Attachment.create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.work.log',
                    'res_id': log.id,
                    'mimetype': f.content_type,
                })

        # Auto-submit if has photos
        if log.photo_ids:
            try:
                log.action_submit()
            except Exception:
                pass

        return request.redirect(
            '/contractor/task/%d?submitted=1' % (log.task_id.id or 0))

    # ── Change Order Request ──────────────────────────────────────
    @http.route('/contractor/change-order/new', type='http',
                auth='user', website=True)
    def change_order_form(self, log_id=None, **kwargs):
        supervisor = self._get_supervisor()
        mosque = supervisor.assigned_mosque_id if supervisor else None
        log = None
        if log_id:
            log = request.env['contractor.work.log'].sudo().browse(int(log_id))
        return request.render('waqf_contractor_portal.tmpl_change_order', {
            'supervisor': supervisor,
            'mosque': mosque,
            'log': log,
        })

    @http.route('/contractor/change-order/submit', type='http',
                auth='user', website=True, methods=['POST'])
    def submit_change_order(self, **post):
        supervisor = self._get_supervisor()
        mosque = supervisor.assigned_mosque_id

        co_type = post.get('type', 'scope')
        reason = post.get('reason', '').strip()
        amount = float(post.get('amount', 0) or 0)
        days = int(post.get('days_extension', 0) or 0)

        CO = request.env['mosque.change.order'].sudo()
        co = CO.create({
            'mosque_id': mosque.id,
            'type': co_type,
            'reason': reason,
            'amount': amount,
            'days_extension': days,
            'state': 'review',
        })

        # Link log if provided
        log_id = int(post.get('log_id', 0) or 0)
        if log_id:
            log = request.env['contractor.work.log'].sudo().browse(log_id)
            if log.exists():
                log.message_post(
                    body=_('Change order %s submitted.') % co.name)

        return request.redirect('/contractor?co_submitted=1')

    # ── Certificate Request ───────────────────────────────────────
    @http.route('/contractor/certificate/new', type='http',
                auth='user', website=True)
    def certificate_form(self, **kwargs):
        portal_user = self._get_portal_user()
        if not self._can_submit_certificate(portal_user):
            return request.redirect('/contractor?error=certificate_permission')

        supervisor = self._get_supervisor()
        mosque = supervisor.assigned_mosque_id if supervisor else None
        if (not mosque or
                mosque not in portal_user.effective_mosque_ids or
                not self._check_mosque_access(mosque.id)):
            return request.redirect('/contractor')

        # Last cert number
        last_cert = request.env['mosque.certificate'].sudo().search([
            ('mosque_id', '=', mosque.id),
        ], order='cert_number desc', limit=1)
        next_num = (last_cert.cert_number + 1) if last_cert else 1

        # Approved work logs not yet certified
        logs = request.env['contractor.work.log'].sudo().search([
            ('mosque_id', '=', mosque.id),
            ('supervisor_id', '=', supervisor.id),
            ('state', '=', 'approved'),
        ])

        return request.render('waqf_contractor_portal.tmpl_certificate', {
            'supervisor': supervisor,
            'mosque': mosque,
            'next_num': next_num,
            'logs': logs,
        })

    @http.route('/contractor/certificate/submit', type='http',
                auth='user', website=True, methods=['POST'])
    def submit_certificate(self, **post):
        portal_user = self._get_portal_user()
        if not self._can_submit_certificate(portal_user):
            return request.redirect('/contractor?error=certificate_permission')

        supervisor = self._get_supervisor()
        mosque = supervisor.assigned_mosque_id if supervisor else None
        if (not mosque or mosque not in portal_user.effective_mosque_ids or
                not self._check_mosque_access(mosque.id)):
            return request.redirect('/contractor')

        if not post.get('period_from') or not post.get('period_to'):
            return request.redirect('/contractor/certificate/new?error=period')

        Cert = request.env['mosque.certificate'].sudo()
        CertLine = request.env['mosque.certificate.line'].sudo()

        log_ids = request.httprequest.form.getlist('log_ids')
        logs = request.env['contractor.work.log'].sudo().search([
            ('id', 'in', [int(log_id) for log_id in log_ids if str(log_id).isdigit()]),
            ('mosque_id', '=', mosque.id),
            ('supervisor_id', '=', supervisor.id),
            ('state', '=', 'approved'),
        ])
        if not logs:
            return request.redirect('/contractor/certificate/new?error=no_logs')

        cert = Cert.create({
            'mosque_id': mosque.id,
            'cert_number': int(post.get('cert_number', 1)),
            'period_from': post.get('period_from'),
            'period_to': post.get('period_to'),
            'submission_date': post.get('period_to'),
        })

        # Add lines from selected logs
        for log in logs:
            if log.boq_id:
                CertLine.create({
                    'certificate_id': cert.id,
                    'boq_id': log.boq_id.id,
                    'this_period_qty': log.qty_executed,
                })

        # Submit to consultant
        cert.action_submit_to_consultant()

        return request.redirect('/contractor?cert_submitted=1')

    # ══════════════════════════════════════════════════════════════
    # WORK LOG HISTORY — سجل الأعمال الكامل
    # ══════════════════════════════════════════════════════════════
    @http.route('/contractor/logs', type='http', auth='user', website=True)
    def work_log_history(self, state=None, **kwargs):
        supervisor = self._get_supervisor()
        if not supervisor:
            return request.redirect('/contractor')

        mosque = supervisor.assigned_mosque_id
        if not mosque or not self._check_mosque_access(mosque.id):
            return request.redirect('/contractor')

        # Filter by state
        domain = [
            ('mosque_id', '=', mosque.id),
            ('supervisor_id', '=', supervisor.id),
        ]
        if state and state != 'all':
            domain.append(('state', '=', state))

        logs = request.env['contractor.work.log'].sudo().search(
            domain, order='log_date desc, id desc')

        # BOQ balance per item (all logs)
        all_logs = request.env['contractor.work.log'].sudo().search([
            ('mosque_id', '=', mosque.id),
            ('supervisor_id', '=', supervisor.id),
            ('state', 'in', ['submitted', 'approved']),
        ])

        boq_balance = {}
        for log in all_logs:
            bid = log.boq_id.id
            if bid not in boq_balance:
                boq_balance[bid] = {
                    'boq': log.boq_id,
                    'executed': 0.0,
                    'contracted': log.boq_id.contracted_qty,
                }
            boq_balance[bid]['executed'] += log.qty_executed

        # Financial summary
        approved_val = sum(l.line_value for l in logs if l.state == 'approved')
        pending_val = sum(l.line_value for l in logs if l.state == 'submitted')
        rejected_val = sum(l.line_value for l in logs if l.state == 'rejected')
        total_val = sum(l.line_value for l in logs)

        # Rejected logs needing action
        rejected_logs = request.env['contractor.work.log'].sudo().search([
            ('mosque_id', '=', mosque.id),
            ('supervisor_id', '=', supervisor.id),
            ('state', '=', 'rejected'),
        ])

        return request.render('waqf_contractor_portal.tmpl_log_history', {
            'supervisor': supervisor,
            'mosque': mosque,
            'logs': logs,
            'active_state': state or 'all',
            'boq_balance': list(boq_balance.values()),
            'approved_val': approved_val,
            'pending_val': pending_val,
            'rejected_val': rejected_val,
            'total_val': total_val,
            'rejected_count': len(rejected_logs),
        })

    # ══════════════════════════════════════════════════════════════
    # REJECTED WORK — عرض العمل المرفوض وتعديله
    # ══════════════════════════════════════════════════════════════
    @http.route('/contractor/work/<int:log_id>/rejected', type='http',
                auth='user', website=True)
    def view_rejected(self, log_id, **kwargs):
        supervisor = self._get_supervisor()
        if not supervisor:
            return request.redirect('/contractor')

        log = request.env['contractor.work.log'].sudo().browse(log_id)
        if not log.exists() or log.supervisor_id.id != supervisor.id:
            return request.redirect('/contractor')
        if log.state != 'rejected':
            return request.redirect('/contractor/logs')

        mosque = log.mosque_id
        boq_items = request.env['mosque.boq'].sudo().search([
            ('mosque_id', '=', mosque.id),
        ], order='category_id, sequence')

        return request.render('waqf_contractor_portal.tmpl_rejected_detail', {
            'supervisor': supervisor,
            'mosque': mosque,
            'log': log,
            'boq_items': boq_items,
        })

    @http.route('/contractor/work/<int:log_id>/resubmit', type='http',
                auth='user', website=True, methods=['POST'])
    def resubmit_work(self, log_id, **post):
        """
        Edit a rejected work log and resubmit.
        Updates description, qty, BOQ item, then redirects to photo upload.
        """
        supervisor = self._get_supervisor()
        log = request.env['contractor.work.log'].sudo().browse(log_id)

        if not log.exists() or log.supervisor_id.id != supervisor.id:
            return request.redirect('/contractor')
        if log.state != 'rejected':
            return request.redirect('/contractor/logs')

        new_name = post.get('name', '').strip()
        new_qty = float(post.get('qty_executed', 0) or 0)
        new_boq_id = int(post.get('boq_id', 0) or 0)
        new_location = post.get('location_detail', '').strip()
        note_to_cons = post.get('note_to_consultant', '').strip()

        if not new_name or new_qty <= 0 or not new_boq_id:
            return request.redirect(
                '/contractor/work/%d/rejected?error=missing' % log_id)

        # Reverse previous BOQ qty
        if log.boq_id:
            log.boq_id.executed_qty = max(
                0, log.boq_id.executed_qty - log.qty_executed)

        # Remove old photos so supervisor uploads fresh ones
        log.sudo().photo_ids.unlink()

        # Update log fields
        log.write({
            'name': new_name,
            'qty_executed': new_qty,
            'boq_id': new_boq_id,
            'location_detail': new_location,
            'state': 'draft',  # back to draft pending new photos
            'reject_reason': False,
        })

        # Post chatter note
        msg = _('تم تعديل العمل وإعادة التقديم.')
        if note_to_cons:
            msg += '<br/><b>ملاحظة للاستشاري:</b> %s' % note_to_cons
        log.message_post(body=msg)

        # Redirect to photo upload — same flow as new submission
        return request.redirect('/contractor/work/%d/photos' % log_id)

    @http.route('/contractor/work/<int:log_id>/cancel', type='http',
                auth='user', website=True, methods=['POST'])
    def cancel_rejected(self, log_id, **post):
        """Cancel a rejected work log."""
        supervisor = self._get_supervisor()
        log = request.env['contractor.work.log'].sudo().browse(log_id)

        if not log.exists() or log.supervisor_id.id != supervisor.id:
            return request.redirect('/contractor')
        if log.state != 'rejected':
            return request.redirect('/contractor/logs')

        log.message_post(body=_('تم إلغاء هذا العمل من قِبل المشرف.'))
        log.write({'state': 'draft'})  # soft cancel — stays visible but inactive

        return request.redirect('/contractor/logs?cancelled=1')

    # ══════════════════════════════════════════════════════
    # LIST — /contractor/work-orders
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/work-orders', type='http',
                auth='user', website=True)
    def work_orders_list(self, mosque=None, state=None, task=None, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        domain = self._wo_domain(portal_user, supervisor,
                                 int(mosque) if mosque else None)
        if state and state != 'all':
            domain.append(('state', '=', state))
        if task:
            domain.append(('task_id', '=', int(task)))

        work_orders = request.env['contractor.work.order'].sudo().search(
            domain, order='date_requested desc')

        # Mosque list for filter
        if portal_user:
            mosques = portal_user.effective_mosque_ids
        else:
            mosques = []

        return request.render('waqf_contractor_portal.tmpl_wo_list', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'work_orders': work_orders,
            'mosques': mosques,
            'active_state': state or 'all',
            'active_mosque': int(mosque) if mosque else None,
        })

    # ══════════════════════════════════════════════════════
    # NEW — /contractor/work-orders/new
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/work-orders/new', type='http',
                auth='user', website=True)
    def work_order_new(self, mosque=None, task=None, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        mosque_id = int(mosque) if mosque else None
        task_id = int(task) if task else None

        # BOQ categories & items
        boq_items = []
        selected_mosque = None
        tasks = []

        if mosque_id:
            selected_mosque, _ = self._resolve_mosque(mosque_id)
            if selected_mosque:
                boq_items = request.env['mosque.boq'].sudo().search([
                    ('mosque_id', '=', mosque_id),
                    ('remaining_qty', '>', 0),
                ], order='category_id, sequence')

                if selected_mosque.project_id:
                    tasks = request.env['project.task'].sudo().search([
                        ('project_id', '=', selected_mosque.project_id.id),
                        ('parent_id', '=', False),
                        ('stage_id.fold', '=', False),
                    ], order='date_deadline asc')

        # Approved qualifications
        qual_domain = []
        if supervisor:
            qual_domain.append(('supervisor_id', '=', supervisor.id))
        qualifications = request.env['contractor.qualification'].sudo().search(
            qual_domain + [('state', '=', 'approved')])

        # Available mosques
        if portal_user:
            mosques = portal_user.effective_mosque_ids
        else:
            mosques = []

        return request.render('waqf_contractor_portal.tmpl_wo_new', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'mosque': selected_mosque,
            'mosques': mosques,
            'boq_items': boq_items,
            'tasks': tasks,
            'qualifications': qualifications,
            'selected_task_id': task_id,
        })

    # ══════════════════════════════════════════════════════
    # CREATE — POST /contractor/work-orders/create
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/work-orders/create', type='http',
                auth='user', website=True, methods=['POST'])
    def work_order_create(self, **post):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        mosque_id = int(post.get('mosque_id', 0) or 0)
        task_id = int(post.get('task_id', 0) or 0)
        desc = post.get('work_description', '').strip()
        qual_id = int(post.get('qualification_id', 0) or 0)
        notes = post.get('commencement_notes', '').strip()
        date_start = post.get('date_planned_start') or False
        date_end = post.get('date_planned_end') or False

        if not mosque_id or not desc:
            return request.redirect('/contractor/work-orders/new?error=missing')

        mosque, _ = self._resolve_mosque(mosque_id)
        if not mosque:
            return request.redirect('/contractor')

        # جمع بنود BOQ
        boq_ids = request.httprequest.form.getlist('boq_ids')
        boq_qtys = request.httprequest.form.getlist('boq_qtys')

        if not boq_ids:
            return request.redirect(
                f'/contractor/work-orders/new?mosque={mosque_id}&error=no_boq')

        vals = {
            'mosque_id': mosque.id,
            'work_description': desc,
            'commencement_notes': notes,
            'date_planned_start': date_start,
            'date_planned_end': date_end,
        }
        if supervisor:
            vals['supervisor_id'] = supervisor.id
        if portal_user:
            vals['portal_user_id'] = portal_user.user_id.id
        if task_id:
            vals['task_id'] = task_id
        if qual_id:
            vals['qualification_id'] = qual_id

        WO = request.env['contractor.work.order'].sudo()
        wo = WO.create(vals)

        # إضافة بنود BOQ
        for bid, qty in zip(boq_ids, boq_qtys):
            try:
                request.env['contractor.work.order.boq'].sudo().create({
                    'work_order_id': wo.id,
                    'boq_id': int(bid),
                    'qty_requested': float(qty or 0),
                })
            except Exception:
                pass

        attachment_files = request.httprequest.files.getlist('attachments')

        for f in attachment_files:
            if not f or not f.filename:
                continue

            request.env['ir.attachment'].sudo().create({
                'name': f.filename,
                'datas': base64.b64encode(f.read()),
                'res_model': 'contractor.work.order',
                'res_id': wo.id,
                'type': 'binary',
                'mimetype': f.content_type,
            })

        # رفع صور الموقع
        files = request.httprequest.files.getlist('site_photos')
        for f in files:
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.work.order',
                    'res_id': wo.id,
                    'mimetype': f.content_type,
                    'public': True,
                })
                wo.write({'site_photo_ids': [(4, att.id)]})

        return request.redirect(f'/contractor/work-order/{wo.id}?created=1')

    # ══════════════════════════════════════════════════════
    # DETAIL — /contractor/work-order/<id>
    @http.route('/contractor/work-order/<int:wo_id>', type='http',
                auth='user', website=True)
    def work_order_detail(self, wo_id, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user:
            return request.redirect('/web')

        wo = request.env['contractor.work.order'].sudo().browse(wo_id)
        if not wo.exists():
            return request.redirect('/contractor/work-orders')

        # ── رسائل الـ chatter ──────────────────────────────
        messages = request.env['mail.message'].sudo().search([
            ('model', '=', 'contractor.work.order'),
            ('res_id', '=', wo.id),
            ('message_type', 'in', ('comment', 'notification')),
            ('subtype_id', '!=', False),
        ], order='date desc', limit=30)

        # ── جميع المرفقات المرتبطة بأمر العمل ─────────────
        attachments = request.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'contractor.work.order'),
            ('res_id', '=', wo.id),
        ], order='create_date desc')

        return request.render('waqf_contractor_portal.tmpl_wo_detail', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'mosque': wo.mosque_id,
            'wo': wo,
            'messages': messages,
            'attachments': attachments,
        })
    # ══════════════════════════════════════════════════════
    # SUBMIT COMMENCEMENT
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/work-order/<int:wo_id>/submit-commencement',
                type='http', auth='user', website=True, methods=['POST'])
    def submit_commencement(self, wo_id, **post):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        wo = request.env['contractor.work.order'].sudo().browse(wo_id)
        if not wo.exists():
            return request.redirect('/contractor/work-orders')
        try:
            wo.action_submit_commencement()
        except UserError as e:
            return request.redirect(
                f'/contractor/work-order/{wo_id}?error={str(e)[:80]}')
        return request.redirect(f'/contractor/work-order/{wo_id}?submitted=1')

    # ══════════════════════════════════════════════════════
    # ADD NOTE / FILES — قبل الإرسال للاستشاري (مسودة / مرفوض)
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/work-order/<int:wo_id>/add-note',
                type='http', auth='user', website=True, methods=['POST'])
    def work_order_add_note(self, wo_id, **post):
        portal_user = self._get_portal_user()
        if not portal_user:
            return request.redirect('/web')
        wo = request.env['contractor.work.order'].sudo().browse(wo_id)
        if not wo.exists():
            return request.redirect('/contractor/work-orders')
        if wo.state not in ('draft', 'rejected'):
            return request.redirect(
                f'/contractor/work-order/{wo_id}?error=لا يمكن الإضافة في هذه المرحلة')

        note = (post.get('note') or '').strip()
        att_ids = []
        for f in request.httprequest.files.getlist('note_files'):
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.work.order',
                    'res_id': wo.id,
                    'type': 'binary',
                    'mimetype': f.content_type,
                })
                att_ids.append(att.id)

        if not note and not att_ids:
            return request.redirect(
                f'/contractor/work-order/{wo_id}?error=أدخل ملاحظة أو أرفق ملفاً')

        wo.message_post(
            body=plaintext2html(note) if note else '📎 تم إرفاق ملفات',
            author_id=request.env.user.partner_id.id,
            attachment_ids=att_ids,
            message_type='comment',
            subtype_xmlid='mail.mt_note',
        )
        return request.redirect(f'/contractor/work-order/{wo_id}?note_added=1')

    # ══════════════════════════════════════════════════════
    # SUBMIT DELIVERY
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/work-order/<int:wo_id>/submit-delivery',
                type='http', auth='user', website=True, methods=['POST'])
    def submit_delivery(self, wo_id, **post):
        wo = request.env['contractor.work.order'].sudo().browse(wo_id)
        if not wo.exists():
            return request.redirect('/contractor/work-orders')

        notes = post.get('delivery_notes', '').strip()
        if notes:
            wo.write({'delivery_notes': notes})

        # رفع صور التسليم
        files = request.httprequest.files.getlist('delivery_photos')
        for f in files:
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.work.order',
                    'res_id': wo.id,
                    'mimetype': f.content_type,
                    'public': True,
                })
                wo.write({'delivery_photo_ids': [(4, att.id)]})

        try:
            wo.action_submit_delivery()
        except UserError as e:
            return request.redirect(
                f'/contractor/work-order/{wo_id}?error={str(e)[:80]}')
        return request.redirect(f'/contractor/work-order/{wo_id}?delivered=1')

    # ══════════════════════════════════════════════════════
    # REWORK — إعادة العمل
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/work-order/<int:wo_id>/rework-submit',
                type='http', auth='user', website=True, methods=['POST'])
    def rework_submit(self, wo_id, **post):
        wo = request.env['contractor.work.order'].sudo().browse(wo_id)
        if not wo.exists() or wo.state != 'rework':
            return request.redirect('/contractor/work-orders')

        # النموذج يرسل الحقل باسم delivery_notes؛ نقبل الاسمين
        notes = (post.get('rework_notes') or post.get('delivery_notes') or '').strip()

        files = request.httprequest.files.getlist('rework_photos')
        att_ids = []
        for f in files:
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.work.order',
                    'res_id': wo.id,
                    'mimetype': f.content_type,
                    'public': True,
                })
                att_ids.append(att.id)
        if att_ids:
            # تظهر في مرفقات أمر العمل ويراها الاستشاري عند التقييم
            wo.write({'delivery_photo_ids': [(4, i) for i in att_ids]})

        # أحدّث آخر سجل rework
        last_rework = wo.rework_log_ids.sorted('date', reverse=True)[:1]
        if last_rework:
            vals = {'resolved': True, 'resolved_date': date.today()}
            if att_ids:
                vals['photo_ids'] = [(4, i) for i in att_ids]
            last_rework.write(vals)

        # إرسال التسليم مجدداً
        if notes:
            wo.write({'delivery_notes': notes})
        try:
            wo.action_submit_delivery()
        except UserError as e:
            return request.redirect(
                f'/contractor/work-order/{wo_id}?error={str(e)[:80]}')
        return request.redirect(f'/contractor/work-order/{wo_id}?rework_done=1')

    # ══════════════════════════════════════════════════════
    # SUBMITTALS — عينات المواد
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/submittals/new', type='http',
                auth='user', website=True)
    def submittal_new(self, mosque=None, wo=None, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()

        allowed_mosques = request.env['mosque.mosque']

        if portal_user:
            allowed_mosques = portal_user.effective_mosque_ids
        elif supervisor:
            allowed_mosques = supervisor.effective_mosque_ids

        mosque_id = int(mosque) if mosque else None
        wo_id = int(wo) if wo else None

        boq_items = []
        if mosque_id:
            boq_items = request.env['mosque.boq'].sudo().search([
                ('mosque_id', '=', mosque_id),
            ])
        else:
            boq_items = request.env['mosque.boq'].sudo().search([
            ])


        work_order = None
        if wo_id:
            work_order = request.env['contractor.work.order'].sudo().browse(wo_id)

        return request.render('waqf_contractor_portal.tmpl_submittal_new', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'boq_items': boq_items,
            'work_order': work_order,
            'mosque_id': mosque_id,
            'allowed_mosques': allowed_mosques,
        })

    @http.route('/contractor/submittals/create', type='http',
                auth='user', website=True, methods=['POST'])
    def submittal_create(self, **post):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        wo_id = int(post.get('work_order_id', 0) or 0)
        boq_id = int(post.get('boq_id', 0) or 0)
        material_name = post.get('material_name', '').strip()
        manufacturer = post.get('manufacturer', '').strip()
        model_number = post.get('model_number', '').strip()
        specs = post.get('specifications', '').strip()
        mosque_id = int(post.get('mosque_id', 0) or 0)

        if not boq_id or not material_name:
            return request.redirect('/contractor/submittals/new?error=missing')

        vals = {
            'boq_id': boq_id,
            'material_name': material_name,
            'manufacturer': manufacturer,
            'model_number': model_number,
            'specifications': specs,
        }

        if wo_id:
            vals['work_order_id'] = wo_id
        if mosque_id:
            vals['mosque_id'] = mosque_id

        else:

            if post.get('all_mosques') == '1':

                if portal_user:
                    mosque_ids = portal_user.effective_mosque_ids.ids
                else:
                    mosque_ids = supervisor.effective_mosque_ids.ids

            else:
                mosque_ids = list(
                    map(int, request.httprequest.form.getlist('mosque_ids[]'))
                )

            if mosque_ids:
                vals['mosque_ids'] = [(6, 0, mosque_ids)]

                if len(mosque_ids) == 1:
                    vals['mosque_id'] = mosque_ids[0]


        sub = request.env['contractor.material.submittal'].sudo().create(vals)

        # رفع الوثائق
        files = request.httprequest.files.getlist('documents')
        for f in files:
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.material.submittal',
                    'res_id': sub.id,
                    'mimetype': f.content_type,
                    'public': True,
                })
                sub.write({'document_ids': [(4, att.id)]})

        # إرسال مباشر
        try:
            sub.action_submit()
        except Exception:
            pass

        redirect = f'/contractor/work-order/{wo_id}' if wo_id else '/contractor'
        return request.redirect(f'{redirect}?sub_submitted=1')

    # ══════════════════════════════════════════════════════
    # QUALIFICATIONS
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/qualifications/new', type='http',
                auth='user', website=True)
    def qualification_new(self, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        categories = request.env['mosque.boq.category'].sudo().search([])

        if portal_user:
            mosques = portal_user.effective_mosque_ids
        else:
            mosques = []

        return request.render('waqf_contractor_portal.tmpl_qualification_new', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'categories': categories,
            'mosques': mosques,
        })

    @http.route('/contractor/qualifications/create', type='http',
                auth='user', website=True, methods=['POST'])
    def qualification_create(self, **post):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not supervisor and not portal_user:
            return request.redirect('/web')

        category_id = int(post.get('work_category_id', 0) or 0)
        scope = post.get('scope', 'all')
        desc = post.get('description', '').strip()
        mosque_ids = [int(i) for i in
                      request.httprequest.form.getlist('mosque_ids')]

        if not category_id:
            return request.redirect('/contractor/qualifications/new?error=missing')

        vals = {
            'work_category_id': category_id,
            'scope': scope,
            'supervisor_id': supervisor.id,
            'description': desc,
        }
        if mosque_ids and scope == 'specific':
            vals['mosque_ids'] = [(6, 0, mosque_ids)]

        qual = request.env['contractor.qualification'].sudo().create(vals)

        # رفع الوثائق
        files = request.httprequest.files.getlist('documents')
        for f in files:
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.qualification',
                    'res_id': qual.id,
                    'public': True,
                    'mimetype': f.content_type,
                })
                qual.write({'document_ids': [(4, att.id)]})

        try:
            qual.action_submit()
        except Exception:
            pass

        return request.redirect('/contractor?qual_submitted=1')

        # ══════════════════════════════════════════════════════════════
        # أضف هذه الدوال داخل class ContractorPortal
        # ══════════════════════════════════════════════════════════════

        # ══════════════════════════════════════════════════════
        # SUBMITTAL DETAIL — /contractor/submittal/<id>
        # ══════════════════════════════════════════════════════

    @http.route('/contractor/submittal/<int:sub_id>', type='http',
                auth='user', website=True)
    def submittal_detail(self, sub_id, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        sub = request.env['contractor.material.submittal'].sudo().browse(sub_id)
        if not sub.exists():
            return request.redirect('/contractor/submittals')

        # if portal_user:
        #     if sub.mosque_id not in portal_user.effective_mosque_ids:
        #         return request.redirect('/contractor/submittals')

        boq_items = request.env['mosque.boq'].sudo().search([
            ('mosque_id', '=', sub.mosque_id.id),
        ]) if sub.state in ('draft', 'revision') else []
        # في submittal_detail controller أضف:
        messages = request.env['mail.message'].sudo().search([
            ('model', '=', 'contractor.material.submittal'),
            ('res_id', '=', sub.id),
            ('message_type', 'in', ('comment', 'notification')),
            ('subtype_id', '!=', False),
        ], order='date desc', limit=20)
        attachments = request.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'contractor.material.submittal'),
            ('res_id', '=', sub.id),
        ], order='create_date desc')
        if attachments:
            for att in attachments:
                att.sudo().write({'public': True})

        return request.render('waqf_contractor_portal.tmpl_submittal_detail', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'sub': sub,
            'attachments': attachments,
            'boq_items': boq_items,
            'mosque': sub.mosque_id,
            'messages': messages,
        })

    # ── إرسال / تعديل + إرسال ────────────────────────────
    @http.route('/contractor/submittal/<int:sub_id>/submit', type='http',
                auth='user', website=True, methods=['POST'])
    def submittal_submit(self, sub_id, **post):
        sub = request.env['contractor.material.submittal'].sudo().browse(sub_id)
        if not sub.exists() or sub.state not in ('draft', 'revision'):
            return request.redirect('/contractor/submittals')

        import base64

        # تحديث الحقول
        vals = {}
        material_name = post.get('material_name', '').strip()
        manufacturer = post.get('manufacturer', '').strip()
        model_number = post.get('model_number', '').strip()
        specs = post.get('specifications', '').strip()
        boq_id = post.get('boq_id', '')

        if material_name: vals['material_name'] = material_name
        if manufacturer:  vals['manufacturer'] = manufacturer
        if model_number:  vals['model_number'] = model_number
        if specs:         vals['specifications'] = specs
        if boq_id and boq_id not in ('', '0'):
            try:
                vals['boq_id'] = int(boq_id)
            except ValueError:
                pass

        # ردّ المقاول (حالة C)
        contractor_response = post.get('contractor_response', '').strip()
        if contractor_response:
            vals['contractor_response'] = contractor_response

        if vals:
            sub.write(vals)

        # رفع وثائق
        files = request.httprequest.files.getlist('documents')
        for f in files:
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.material.submittal',
                    'res_id': sub.id,
                    'mimetype': f.content_type,
                    'public': True,
                })
                sub.write({'document_ids': [(4, att.id)]})

        # إرسال أو إعادة إرسال
        if sub.state == 'revision':
            try:
                sub.action_resubmit()
            except Exception as e:
                return request.redirect(
                    '/contractor/submittal/%d?error=%s' % (sub_id, str(e)[:120]))
            return request.redirect(
                '/contractor/submittal/%d?resubmitted=1' % sub_id)
        else:
            try:
                sub.action_submit()
            except Exception as e:
                return request.redirect(
                    '/contractor/submittal/%d?error=%s' % (sub_id, str(e)[:120]))
            return request.redirect(
                '/contractor/submittal/%d?submitted=1' % sub_id)

    # ── حذف وثيقة ────────────────────────────────────────
    @http.route('/contractor/submittal/<int:sub_id>/delete-doc/<int:att_id>',
                type='http', auth='user', website=True, methods=['POST'])
    def submittal_delete_doc(self, sub_id, att_id, **kwargs):
        sub = request.env['contractor.material.submittal'].sudo().browse(sub_id)
        if sub.exists() and sub.state in ('draft', 'revision'):
            att = request.env['ir.attachment'].sudo().browse(att_id)
            if att.exists() and att.res_model == 'contractor.material.submittal' \
                    and att.res_id == sub_id:
                att.unlink()
        return request.redirect('/contractor/submittal/%d' % sub_id)

    # ══════════════════════════════════════════════════════
    # SUBMITTAL DELETE DOC — POST /contractor/submittal/<id>/delete-doc/<att_id>
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/submittal/<int:sub_id>/delete-doc/<int:att_id>',
                type='http', auth='user', website=True, methods=['POST'])
    def submittal_delete_doc(self, sub_id, att_id, **kwargs):
        sub = request.env['contractor.material.submittal'].sudo().browse(sub_id)
        if sub.exists() and sub.state == 'draft':
            att = request.env['ir.attachment'].sudo().browse(att_id)
            if att.exists() and att.res_model == 'contractor.material.submittal' \
                    and att.res_id == sub_id:
                att.unlink()
        return request.redirect(f'/contractor/submittal/{sub_id}')

    @http.route('/contractor/qualification/<int:qual_id>', type='http',
                auth='user', website=True)
    def qualification_detail(self, qual_id, **kwargs):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()
        if not portal_user and not supervisor:
            return request.redirect('/web')

        qual = request.env['contractor.qualification'].sudo().browse(qual_id)
        if not qual.exists():
            return request.redirect('/contractor/qualifications')

        # # تحقق الصلاحية
        # if supervisor and qual.supervisor_id != supervisor:
        #     return request.redirect('/contractor/qualifications')

        # فئات العمل للتعديل
        categories = request.env['mosque.boq.category'].sudo().search([]) \
            if qual.state == 'draft' else []

        # مساجد للتعديل
        mosques = portal_user.effective_mosque_ids \
            if portal_user and qual.state == 'draft' else []

        messages = request.env['mail.message'].sudo().search([
            ('model', '=', 'contractor.qualification'),
            ('res_id', '=', qual.id),
            ('message_type', 'in', ('comment', 'notification')),
            ('subtype_id', '!=', False),
        ], order='date desc', limit=20)
        attachments = request.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'contractor.qualification'),
            ('res_id', '=', qual.id),
        ], order='create_date desc')
        if attachments:
            for att in attachments:
                att.sudo().write({'public': True})

        return request.render('waqf_contractor_portal.tmpl_qual_detail', {
            'portal_user': portal_user,
            'supervisor': supervisor,
            'qual': qual,
            'messages':messages,
            'attachments':attachments,
            'categories': categories,
            'mosques': mosques,
        })

    # ══════════════════════════════════════════════════════
    # QUALIFICATION SUBMIT — POST /contractor/qualification/<id>/submit
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/qualification/<int:qual_id>/submit', type='http',
                auth='user', website=True, methods=['POST'])
    def qualification_submit(self, qual_id, **post):
        portal_user = self._get_portal_user()
        supervisor = self._get_supervisor()

        qual = request.env['contractor.qualification'].sudo().browse(qual_id)
        if not qual.exists() or qual.state != 'draft':
            return request.redirect('/contractor/qualifications')

        # تحديث الحقول
        category_id = int(post.get('work_category_id', 0) or 0)
        scope = post.get('scope', 'all')
        desc = post.get('description', '').strip()
        mosque_ids = [int(i) for i in
                      request.httprequest.form.getlist('mosque_ids')]

        vals = {'scope': scope}
        if category_id: vals['work_category_id'] = category_id
        if desc:         vals['description'] = desc
        if mosque_ids and scope == 'specific':
            vals['mosque_ids'] = [(6, 0, mosque_ids)]
        qual.write(vals)

        # رفع وثائق جديدة
        files = request.httprequest.files.getlist('documents')
        for f in files:
            if f and f.filename:
                att = request.env['ir.attachment'].sudo().create({
                    'name': f.filename,
                    'datas': base64.b64encode(f.read()),
                    'res_model': 'contractor.qualification',
                    'res_id': qual.id,
                    'mimetype': f.content_type,
                    'public': True,
                })
                qual.write({'document_ids': [(4, att.id)]})

        # إرسال الطلب
        try:
            qual.action_submit()
        except Exception as e:
            return request.redirect(
                f'/contractor/qualification/{qual_id}?error={str(e)[:80]}')

        return request.redirect(
            f'/contractor/qualification/{qual_id}?submitted=1')

    # ══════════════════════════════════════════════════════
    # QUALIFICATION DELETE DOC
    # ══════════════════════════════════════════════════════
    @http.route('/contractor/qualification/<int:qual_id>/delete-doc/<int:att_id>',
                type='http', auth='user', website=True, methods=['POST'])
    def qualification_delete_doc(self, qual_id, att_id, **kwargs):
        qual = request.env['contractor.qualification'].sudo().browse(qual_id)
        if qual.exists() and qual.state == 'draft':
            att = request.env['ir.attachment'].sudo().browse(att_id)
            if att.exists() and att.res_model == 'contractor.qualification' \
                    and att.res_id == qual_id:
                att.unlink()
        return request.redirect(f'/contractor/qualification/{qual_id}')
