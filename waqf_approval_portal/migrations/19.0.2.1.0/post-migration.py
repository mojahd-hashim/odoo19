# -*- coding: utf-8 -*-
"""تنظيف مجموعات المقاول/الاستشاري: تبقى فقط لمن ينتمي لجهة نشطة بالدور نفسه."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    users = env['res.users']
    for xmlid in ('waqf_approval_portal.group_wap_contractor',
                  'waqf_approval_portal.group_wap_consultant'):
        group = env.ref(xmlid, raise_if_not_found=False)
        if group:
            users |= group.user_ids
    env['wap.party']._sync_role_groups(users)
