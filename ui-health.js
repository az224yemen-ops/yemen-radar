/**
 * ui-health.js — إصلاحات مظهرية عاجلة للمرحلة الأولى
 * ============================================================
 * 1) يحوّل مؤشرات «جارٍ التحميل…» العالقة إلى حالة مهنية:
 *    «المصدر غير متصل حالياً» بدل التحميل اللانهائي.
 * 2) يخفي عدادات الكاميرات الفارغة (— / 0).
 * 3) يضع شارة صريحة «محاكاة تدريبية» على البيانات المولّدة
 *    (مسارات صواريخ/مسيّرات/مؤشرات غير موثقة) حمايةً للمصداقية.
 * 4) يضيف تذييل هوية YOSIN Ar.
 *
 * الاستخدام: <script src="/ui-health.js"></script> قبل </body>
 * ============================================================
 */
(function () {
  'use strict';
  var CHECK_MS = 12000; // مهلة التحقق من اكتمال التحميل

  var LOADING_RE = /^\s*(جارٍ|جاري|تهيئة)/;
  var SIM_RE     = /(TRJ-\d|مسار صاروخي|مسيّرة استطلاع|محاكاة|مؤشر ML\s*\d)/;

  var css = document.createElement('style');
  css.textContent = [
    '.yosin-src-off{color:#8b9bb4;font-size:12.5px;display:inline-flex;align-items:center;gap:6px}',
    '.yosin-src-off::before{content:"";width:8px;height:8px;border-radius:50%;background:#64748b;display:inline-block}',
    '.yosin-sim-badge{display:inline-block;margin-inline-start:6px;padding:2px 8px;border-radius:20px;',
    'font-size:10.5px;font-weight:700;background:rgba(251,191,36,.15);color:#fbbf24;',
    'border:1px solid rgba(251,191,36,.45);vertical-align:middle}',
    '.yosin-footer-identity{margin-top:28px;padding:14px 0 6px;border-top:1px solid #1f2c44;',
    'text-align:center;color:#8b9bb4;font-size:12px}'
  ].join('\n');
  document.head.appendChild(css);

  function textOf(el) { return (el.textContent || '').trim(); }

  function markStuck(el) {
    if (el.dataset.yosinFixed) return;
    el.dataset.yosinFixed = '1';
    var span = document.createElement('span');
    span.className = 'yosin-src-off';
    span.textContent = 'المصدر غير متصل حالياً — تُستأنف المزامنة عند توفره';
    el.replaceChildren(span);
  }

  function tagSimulation(el) {
    if (el.dataset.yosinSim) return;
    el.dataset.yosinSim = '1';
    var badge = document.createElement('span');
    badge.className = 'yosin-sim-badge';
    badge.textContent = 'محاكاة تدريبية';
    el.appendChild(badge);
  }

  function hideEmptyCounters(el) {
    var t = textOf(el);
    if (t === '—' || t === '0' || t === '') el.style.display = 'none';
  }

  function check() {
    // 1) مؤشرات التحميل العالقة
    document.querySelectorAll('div,span,p,li,section,aside').forEach(function (el) {
      if (el.dataset.yosinFixed) return;
      var t = textOf(el);
      if (t.length < 90 && LOADING_RE.test(t) && el.children.length < 4) markStuck(el);
    });
    // 2) عدادات فارغة
    document.querySelectorAll('*').forEach(function (el) {
      if (el.children.length === 0) {
        var t = textOf(el);
        if ((t === '—' || t === '0') && /كامير|الفهرس|إجمالي/i.test(el.parentElement ? el.parentElement.textContent : '')) {
          hideEmptyCounters(el);
        }
      }
    });
    // 3) شارات المحاكاة
    document.querySelectorAll('div,span,li').forEach(function (el) {
      if (el.children.length > 6) return;
      var t = textOf(el);
      if (t.length < 160 && SIM_RE.test(t)) tagSimulation(el);
    });
  }

  function footer() {
    if (document.querySelector('.yosin-footer-identity')) return;
    var f = document.createElement('div');
    f.className = 'yosin-footer-identity';
    f.innerHTML = 'YOSIN Ar · منصة الاستخبارات الجيوسياسية العالمية · مصادر مفتوحة ومنهجية تحقق علنية';
    document.body.appendChild(f);
  }

  function run() { check(); footer(); }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { setTimeout(run, CHECK_MS); });
  } else { setTimeout(run, CHECK_MS); }
})();
