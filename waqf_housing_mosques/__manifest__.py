# -*- coding: utf-8 -*-
{
    'name': 'مساجد الإسكان',
    'version': '19.0.2.0.0',
    'category': 'Project',
    'summary': 'مشروع مساجد الإسكان: مراحل ومساجد مستقلة عن مشروع التأهيل',
    'description': """
        موديول مستقل لمساجد الإسكان:
        - نموذج مراحل خاص (housing.mosque.phase) ومساجد خاصة (housing.mosque) بعلاقة Many2one
        - لا يعتمد على موديولات التأهيل ولا يغيّر مراحلها أو مساجدها
        - صلاحيات خاصة (مستخدم/مدير) فلا يراه إلا المضافون لمجموعات الإسكان
        - المراحل الأربع والمساجد الـ 25 كبيانات ديمو
    """,
    'author': 'Kawaqf IT',
    'website': 'https://www.kawaqf.org',
    'depends': ['base', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/views.xml',
    ],
    'demo': ['demo/housing_demo.xml'],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
