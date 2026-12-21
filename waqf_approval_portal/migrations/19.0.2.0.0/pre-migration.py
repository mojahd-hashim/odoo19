# -*- coding: utf-8 -*-
"""التحويل من مساجد التأهيل (mosque.mosque) إلى مساجد الإسكان (housing.mosque).

إسنادات المساجد للجهات تشير لمساجد التأهيل فلا تصلح بعد التحويل؛ تُمسح ويُعاد إسنادها.
طلبات الاعتماد القائمة لا تُحذف تلقائياً: إن وُجدت يتوقف التحديث برسالة واضحة.
"""


def migrate(cr, version):
    cr.execute("SELECT to_regclass('wap_request')")
    if cr.fetchone()[0]:
        cr.execute("SELECT count(*) FROM wap_request")
        n = cr.fetchone()[0]
        if n:
            raise Exception(
                "waqf_approval_portal: يوجد %s طلب اعتماد مرتبط بمساجد التأهيل. "
                "احذفها أو انقلها يدوياً قبل التحويل إلى مساجد الإسكان." % n)
    cr.execute("SELECT to_regclass('wap_party_mosque_rel')")
    if cr.fetchone()[0]:
        cr.execute("DELETE FROM wap_party_mosque_rel")
