/**
 * brand-unify.js — توحيد هوية YOSIN Ar في كل الواجهات
 * ============================================================
 * يُضاف قبل إغلاق </body> في الصفحات الرئيسية وصفحة الإدارة:
 *   <script src="/brand-unify.js"></script>
 *
 * يعمل كإصلاح فوري (دون تعديل ملفاتك الأصلية) ويستمر حتى
 * تُجرى التعديلات الدائمة في القوالب.
 * لإيقاف أي استبدال مؤقت: ضع data-keep على العنصر.
 * ============================================================
 */
(function () {
  'use strict';

  var BRAND_EN = 'YOSIN Ar';
  var BRAND_AR = 'يوسين أر';

  var MAP = [
    [/رادار اليمن/g,  BRAND_EN],           // الاسم القديم في الإدارة
    [/Yemen Radar/gi,  BRAND_EN],
    [/رادار اليمن \| YOSIN Ar/g, BRAND_EN], // تكرار الهوية
    [/YOSIN Ar \| YOSIN Ar/g, BRAND_EN]
  ];

  function isEditable(n) {
    var p = n.parentNode;
    return p && (p.isContentEditable || p.tagName === 'SCRIPT' || p.tagName === 'STYLE' || p.tagName === 'TEXTAREA' ||
                 (p.closest && p.closest('[data-keep]')));
  }

  function fixTextNode(node) {
    if (node.nodeType !== 3 || !node.nodeValue) return;
    var v = node.nodeValue;
    MAP.forEach(function (m) { v = v.replace(m[0], m[1]); });
    if (v !== node.nodeValue) node.nodeValue = v;
  }

  function fixTitle() {
    var t = document.title;
    MAP.forEach(function (m) { t = t.replace(m[0], m[1]); });
    // صياغة موحدة للتبويب
    if (!/YOSIN Ar/.test(t)) t = t.replace(/^[^|—-]+/, BRAND_EN + ' — ');
    document.title = t.replace(/\s{2,}/g, ' ').replace(/^[—|\s]+/, '');
  }

  function walk(root) {
    var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        return isEditable(n) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
      }
    });
    var n;
    while ((n = w.nextNode())) fixTextNode(n);
  }

  function run() { fixTitle(); walk(document.body); }

  // تشغيل أولي + مراقبة المحتوى الديناميكي
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', run);
  } else { run(); }

  var t;
  new MutationObserver(function () {
    clearTimeout(t); t = setTimeout(run, 400);
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
