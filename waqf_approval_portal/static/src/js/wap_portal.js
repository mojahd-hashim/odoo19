/* بوابة الاعتمادات — تحسينات تفاعلية خفيفة (بدون أي مكتبات خارجية)
   كل الصفحات تعمل بدون JavaScript؛ هذا الملف يضيف الحركة والتحقق المسبق فقط. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  /* ── أيقونة SVG من المكتبة المضمّنة في الصفحة ── */
  function icon(name) {
    var NS = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'wp-i');
    svg.setAttribute('aria-hidden', 'true');
    var use = document.createElementNS(NS, 'use');
    use.setAttribute('href', '#wi-' + name);
    svg.appendChild(use);
    return svg;
  }

  /* ── عدّاد تصاعدي للأرقام ── */
  function countUp(el) {
    var target = parseFloat(el.getAttribute('data-count'));
    if (isNaN(target)) { return; }
    var isFloat = String(el.getAttribute('data-count')).indexOf('.') > -1;
    var start = null, dur = 900;
    function tick(ts) {
      if (start === null) { start = ts; }
      var p = Math.min((ts - start) / dur, 1);
      var e = 1 - Math.pow(1 - p, 3);
      var v = target * e;
      el.textContent = isFloat ? v.toFixed(1) : Math.round(v);
      if (p < 1) { requestAnimationFrame(tick); }
    }
    requestAnimationFrame(tick);
  }

  /* ── أشرطة النسب والمخططات: تتحرك من الصفر إلى قيمتها ── */
  function animateBars() {
    $$('.wp-bar i, .wp-trend .b').forEach(function (el) {
      var isH = el.classList.contains('b');
      var prop = isH ? 'height' : 'width';
      var final = el.style[prop];
      el.style[prop] = '0';
      void el.offsetWidth;
      setTimeout(function () { el.style[prop] = final; }, 60);
    });
  }

  /* ── إغلاق التنبيه تلقائياً ── */
  function toasts() {
    $$('.wp-toast').forEach(function (t) {
      var btn = $('button', t);
      var close = function () { t.style.display = 'none'; };
      if (btn) { btn.addEventListener('click', close); }
      setTimeout(close, 7000);
    });
  }

  /* ── تأكيد الإجراءات الحساسة ومنع الإرسال المزدوج ── */
  function forms() {
    $$('form').forEach(function (f) {
      f.addEventListener('submit', function (ev) {
        var msg = f.getAttribute('data-confirm');
        if (msg && !window.confirm(msg)) { ev.preventDefault(); return; }
        if (f.getAttribute('data-nodouble') !== null) {
          $$('button[type=submit]', f).forEach(function (b) {
            setTimeout(function () { b.disabled = true; b.style.opacity = '.6'; }, 10);
          });
        }
      });
    });
  }

  /* ── منطقة رفع الملفات (سحب وإفلات + تحقق الحجم والامتداد) ── */
  var BLOCKED = ['exe', 'bat', 'cmd', 'com', 'scr', 'msi', 'js', 'jse', 'vbs', 'vbe', 'wsf', 'ps1', 'sh',
                 'jar', 'dll', 'apk', 'app', 'php', 'py', 'html', 'htm', 'svg', 'hta', 'lnk'];
  function human(n) {
    if (n < 1024) { return n + ' B'; }
    if (n < 1048576) { return (n / 1024).toFixed(0) + ' KB'; }
    return (n / 1048576).toFixed(1) + ' MB';
  }
  function dropzones() {
    $$('.wp-drop').forEach(function (zone) {
      var input = $('input[type=file]', zone);
      var list = zone.parentNode.querySelector('.wp-picked');
      var form = zone.closest('form');
      if (!input || !list) { return; }

      function validate() {
        var maxMb = parseFloat(zone.getAttribute('data-max-mb') || '0');
        var exts = (zone.getAttribute('data-exts') || '').split(',').map(function (x) {
          return x.trim().toLowerCase();
        }).filter(Boolean);
        var bad = false;
        list.innerHTML = '';
        Array.prototype.forEach.call(input.files, function (f) {
          var ext = (f.name.split('.').pop() || '').toLowerCase();
          var problem = '';
          if (BLOCKED.indexOf(ext) > -1) { problem = 'نوع غير مسموح'; }
          else if (exts.length && exts.indexOf(ext) < 0) { problem = 'الامتداد غير مسموح'; }
          else if (maxMb && f.size > maxMb * 1048576) { problem = 'أكبر من ' + maxMb + ' MB'; }
          var row = document.createElement('div');
          if (problem) { row.className = 'bad'; bad = true; }
          var n = document.createElement('span');
          n.appendChild(icon('paperclip'));
          n.appendChild(document.createTextNode(' ' + f.name));
          var s = document.createElement('span');
          s.className = 's';
          s.textContent = problem || human(f.size);
          row.appendChild(n); row.appendChild(s);
          list.appendChild(row);
        });
        if (form) {
          $$('[data-needs-valid-files]', form).forEach(function (b) { b.disabled = bad; });
        }
      }
      input.addEventListener('change', validate);
      ['dragenter', 'dragover'].forEach(function (ev) {
        zone.addEventListener(ev, function () { zone.classList.add('over'); });
      });
      ['dragleave', 'drop'].forEach(function (ev) {
        zone.addEventListener(ev, function () { zone.classList.remove('over'); });
      });
      zone._wpValidate = validate;
    });
  }

  /* ── نموذج الطلب الجديد: تصفية الأنواع حسب البرنامج + لوحة معلومات النوع ── */
  function newForm() {
    var root = $('#wp-newform');
    if (!root) { return; }
    var labels = $$('.wp-typepick label', root);
    var progInputs = $$('input[name=program]', root);
    var info = $('#wp-type-info');
    var zone = $('.wp-drop', root);

    function currentProgram() {
      var p = progInputs.filter(function (i) { return i.checked; })[0];
      return p ? p.value : 'rehab';
    }
    function applyProgram() {
      var prog = currentProgram();
      labels.forEach(function (l) {
        var p = l.getAttribute('data-program');
        var show = (p === 'both' || p === prog);
        l.classList.toggle('off', !show);
        var inp = $('input', l);
        if (!show && inp.checked) { inp.checked = false; renderInfo(null); }
      });
      $$('.wp-famh', root).forEach(function (h) {
        var any = labels.some(function (l) {
          return l.getAttribute('data-fam') === h.getAttribute('data-fam') && !l.classList.contains('off');
        });
        h.classList.toggle('wp-hide', !any);
      });
    }
    function renderInfo(label) {
      if (!info) { return; }
      var empty = $('.empty', info), full = $('.full', info);
      if (!label) { empty.classList.remove('wp-hide'); full.classList.add('wp-hide'); return; }
      empty.classList.add('wp-hide'); full.classList.remove('wp-hide');
      var d = function (k) { return label.getAttribute('data-' + k) || ''; };
      $('[data-f=name]', info).textContent = d('name');
      var ic = $('[data-f=icon]', info);
      ic.textContent = '';
      ic.appendChild(icon(d('icon') || 'file'));
      $('[data-f=waqf]', info).textContent = d('waqf') === '1' ? 'نعم — بعد الاستشاري' : 'لا — يكفي الاستشاري';
      $('[data-f=sla]', info).textContent = d('sla') !== '0' ? d('sla') + ' أيام' : 'بدون مهلة';
      $('[data-f=minfiles]', info).textContent = d('minfiles') + ' مرفق على الأقل';
      $('[data-f=maxmb]', info).textContent = d('maxmb') + ' MB للملف';
      $('[data-f=exts]', info).textContent = d('exts') || 'كل الامتدادات الآمنة';
      $('[data-f=rev]', info).textContent = d('rev') !== '0' ? d('rev') + ' مرات' : 'غير محدود';
      var ins = $('[data-f=ins]', info);
      ins.textContent = d('ins');
      ins.parentNode.classList.toggle('wp-hide', !d('ins'));
      if (zone) {
        zone.setAttribute('data-max-mb', d('maxmb'));
        zone.setAttribute('data-exts', d('exts'));
        if (zone._wpValidate) { zone._wpValidate(); }
      }
    }
    labels.forEach(function (l) {
      $('input', l).addEventListener('change', function () { renderInfo(l); });
    });
    progInputs.forEach(function (i) { i.addEventListener('change', applyProgram); });
    applyProgram();
    var pre = labels.filter(function (l) { return $('input', l).checked; })[0];
    if (pre) { renderInfo(pre); }
  }

  /* ── منتقي المستوى A/B/C/D: تحديث وصف الملاحظات المطلوبة ── */
  function gradePicker() {
    var form = $('#wp-gradeform');
    if (!form) { return; }
    var notes = $('textarea[name=notes]', form);
    var hint = $('#wp-grade-hint', form);
    var map = {
      A: ['الملاحظات اختيارية للمستوى A.', false],
      B: ['اكتب الملاحظات التي يجب على المقاول مراعاتها (إلزامي).', true],
      C: ['اشرح بوضوح ما يلزم تعديله قبل إعادة الإرسال (إلزامي).', true],
      D: ['اذكر سبب الرفض النهائي (إلزامي).', true]
    };
    $$('input[name=grade]', form).forEach(function (r) {
      r.addEventListener('change', function () {
        var m = map[r.value];
        if (hint) { hint.textContent = m[0]; }
        if (notes) { notes.required = m[1]; }
        var btn = $('button[type=submit]', form);
        if (btn) { btn.disabled = false; btn.textContent = 'تأكيد القرار — المستوى ' + r.value; }
      });
    });
  }

  function waqfPicker() {
    var form = $('#wp-waqfform');
    if (!form) { return; }
    var notes = $('textarea[name=notes]', form);
    $$('input[name=decision]', form).forEach(function (r) {
      r.addEventListener('change', function () {
        if (notes) { notes.required = r.value !== 'approved'; }
        var btn = $('button[type=submit]', form);
        if (btn) { btn.disabled = false; }
      });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    $$('[data-count]').forEach(countUp);
    animateBars();
    toasts();
    forms();
    dropzones();
    newForm();
    gradePicker();
    waqfPicker();
  });
})();
