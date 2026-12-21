# -*- coding: utf-8 -*-
"""رفع الحد الأقصى لحجم الملف إلى 100 MB لكل أنواع الاعتماد الأقل من ذلك."""


def migrate(cr, version):
    cr.execute("UPDATE wap_approval_type SET max_file_mb = 100 WHERE max_file_mb < 100")
