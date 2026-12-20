# -*- coding: utf-8 -*-
{
    'name': 'مساجد الإسكان',
    'version': '19.0.1.0.0',
    'category': 'Project',
    'summary': 'إضافة 4 مراحل و25 مسجداً (مساجد الإسكان) دون المساس بالمراحل والمساجد الحالية',
    'description': """
        بيانات فقط: مراحل (حزم) ومساجد جديدة لمساجد الإسكان فوق waqf_mosque_rehab.
        - 4 حزم جديدة بقيم مرحلة مستقلة (الإسكان — المرحلة الأولى … الرابعة)
        - 25 مسجداً بأسمائها حسب الكشف المعتمد، بأكواد HSG-01 … HSG-25
        - لا تعديل ولا حذف لأي سجل موجود، والبيانات noupdate
    """,
    'author': 'Kawaqf IT',
    'website': 'https://www.kawaqf.org',
    'depends': ['waqf_mosque_rehab'],
    'data': ['data/housing_mosques_data.xml'],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
