# -*- coding: utf-8 -*-
from odoo import fields, models


class MosquePackage(models.Model):
    _inherit = 'mosque.package'

    # مراحل مساجد الإسكان قيم مستقلة (h1..h4) حتى لا تختلط بالمراحل 1-4 الحالية
    phase = fields.Selection(
        selection_add=[
            ('h1', 'الإسكان — المرحلة الأولى'),
            ('h2', 'الإسكان — المرحلة الثانية'),
            ('h3', 'الإسكان — المرحلة الثالثة'),
            ('h4', 'الإسكان — المرحلة الرابعة'),
        ],
        ondelete={'h1': 'cascade', 'h2': 'cascade', 'h3': 'cascade', 'h4': 'cascade'},
    )


class MosqueMosque(models.Model):
    _inherit = 'mosque.mosque'

    # الموقع الجغرافي لمساجد الإسكان مكتوب في اسم المسجد/الحي
    city = fields.Selection(
        selection_add=[('housing', 'مساجد الإسكان')],
        ondelete={'housing': 'cascade'},
    )
