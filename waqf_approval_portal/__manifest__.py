# -*- coding: utf-8 -*-
{
    'name': 'بوابة اعتمادات التأهيل والتطوير',
    'summary': 'بوابتان مستقلتان (مقاول / استشاري) لاعتماد أوامر العمل والعينات والوثائق '
               'بمستويات A-B-C-D واعتماد الوقف حسب الإعدادات',
    'description': """
بوابة اعتمادات التأهيل والتطوير
================================
مديول مستقل تماماً عن مديولات مساجد الوقف الحالية (لا يعدّل أياً منها).

* المقاول يرفع طلب الاعتماد مع المرفقات من بوابته الخاصة.
* الاستشاري يعتمد بمستويات A / B / C / D مع إمكانية إعادة الإرسال عند المستوى C.
* اعتماد الوقف اختياري ويُحدَّد من إعدادات كل نوع اعتماد.
* أنواع الاعتماد (أوامر العمل بدء/تسليم، العينات، الوثائق ...) تُدار بالكامل من الإعدادات
  وتخدم برنامجَي تأهيل المساجد وتطوير المساجد.
* سجل محادثات وملاحظات داخلية ومرفقات لكل طلب.
* لوحة متابعة مصنّفة حسب نوع الاعتماد لكل بوابة.
    """,
    'version': '19.0.1.1.0',
    'category': 'Project',
    'author': 'Kawaqf IT',
    'website': 'https://www.kawaqf.org',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
        'portal',
        'waqf_mosque_rehab',   # مصدر بيانات المساجد فقط (قراءة)
    ],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'data/approval_type_data.xml',
        'views/approval_type_views.xml',
        'views/party_views.xml',
        'views/request_views.xml',
        'views/wizard_views.xml',
        'views/menus.xml',
        'views/portal_layout.xml',
        'views/portal_dashboard.xml',
        'views/portal_requests.xml',
        'views/portal_detail.xml',
        'views/portal_home.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}
