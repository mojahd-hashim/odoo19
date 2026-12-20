# -*- coding: utf-8 -*-
"""تحويل أيقونات الأنواع من رموز إيموجي إلى مفاتيح الأيقونات (SVG)."""

EMOJI_TO_KEY = {
    '🛠️': 'wrench', '🛠': 'wrench', '🧱': 'layers', '📐': 'ruler', '📏': 'ruler',
    '🚦': 'play', '🏁': 'flag', '🎨': 'palette', '🧩': 'cube', '🗂️': 'folder', '🗂': 'folder',
    '📁': 'folder', '🛡️': 'shield', '🛡': 'shield', '📄': 'file', '🏗️': 'hardhat', '🏗': 'hardhat',
}
KEYS = ('file', 'clipboard', 'wrench', 'hardhat', 'layers', 'palette', 'cube', 'puzzle', 'ruler',
        'play', 'flag', 'shield', 'folder', 'award', 'compass', 'mosque')


def migrate(cr, version):
    cr.execute("SELECT id, icon FROM wap_approval_type")
    for rec_id, icon in cr.fetchall():
        if icon in KEYS:
            continue
        cr.execute("UPDATE wap_approval_type SET icon = %s WHERE id = %s",
                   (EMOJI_TO_KEY.get(icon or '', 'file'), rec_id))
