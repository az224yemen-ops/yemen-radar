/**
 * admin-auth.js — حماية لوحة إدارة YOSIN Ar
 * ============================================================
 * لا يحتاج أي مكتبات خارجية (يعمل مع Express أو أي توافق معه).
 *
 * التفعيل في server.js (أو الملف الرئيسي للخادم):
 *
 *   const { guard, loginHandler, logoutHandler } = require('./admin-auth');
 *   app.use(guard);                          // ← قبل كل المسارات
 *   app.post('/admin/login',  loginHandler);
 *   app.get ('/admin/logout', logoutHandler);
 *
 * متغيرات البيئة المطلوبة في Render:
 *   ADMIN_USER        (افتراضي: admin)
 *   ADMIN_PASSWORD    أو ADMIN_PASSWORD_SHA256 (يفضّل المجزّأ)
 *   ADMIN_SECRET      أو يُستخدم CRON_KEY كاحتياطي
 * ============================================================
 */
'use strict';
const crypto = require('crypto');
const fs   = require('fs');
const path = require('path');

const COOKIE        = 'yosin_admin';
const SESSION_HOURS = 12;
const SECRET        = process.env.ADMIN_SECRET || process.env.CRON_KEY || '';
const USER          = process.env.ADMIN_USER   || 'admin';
const PASS_STORED   = process.env.ADMIN_PASSWORD || process.env.ADMIN_PASSWORD_SHA256 || '';

/* ---------- أدوات تشفير ---------- */
function sha256(s) { return crypto.createHash('sha256').update(String(s), 'utf8').digest('hex'); }
function hmac(s)   { return crypto.createHmac('sha256', SECRET).update(String(s), 'utf8').digest('base64url'); }
function safeEq(a, b) {
  a = String(a); b = String(b);
  const ba = Buffer.from(a), bb = Buffer.from(b);
  return ba.length === bb.length && crypto.timingSafeEqual(ba, bb);
}

function checkPassword(input) {
  if (!PASS_STORED || !SECRET) return false;
  const stored = /^[a-f0-9]{64}$/i.test(PASS_STORED) ? PASS_STORED.toLowerCase() : sha256(PASS_STORED);
  return safeEq(sha256(input), stored);
}

/* ---------- إصدار والتحقق من الجلسة ---------- */
function issue() {
  const p = Buffer.from(JSON.stringify({ u: USER, exp: Date.now() + SESSION_HOURS * 3600e3 }))
    .toString('base64url');
  return p + '.' + hmac(p);
}
function verify(tok) {
  try {
    if (!tok) return false;
    const i = tok.lastIndexOf('.');
    const p = tok.slice(0, i), s = tok.slice(i + 1);
    if (!safeEq(hmac(p), s)) return false;
    const d = JSON.parse(Buffer.from(p, 'base64url').toString('utf8'));
    return d.u === USER && d.exp > Date.now();
  } catch (e) { return false; }
}

/* ---------- HTTP helpers ---------- */
function parseCookies(req) {
  const out = {};
  (req.headers.cookie || '').split(';').forEach(c => {
    const j = c.indexOf('=');
    if (j > 0) out[c.slice(0, j).trim()] = decodeURIComponent(c.slice(j + 1).trim());
  });
  return out;
}
function setCookie(res, val) {
  const parts = [
    `${COOKIE}=${encodeURIComponent(val)}`,
    'Path=/', 'HttpOnly', 'SameSite=Lax',
    `Max-Age=${val ? SESSION_HOURS * 3600 : 0}`
  ];
  if (process.env.NODE_ENV === 'production') parts.push('Secure');
  res.setHeader('Set-Cookie', parts.join('; '));
}
function sendLoginPage(res) {
  const file = path.join(__dirname, 'admin-login.html');
  res.statusCode = 200;
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(fs.readFileSync(file));
}
function readBody(req) {
  return new Promise((ok, no) => {
    let d = '';
    req.on('data', c => { d += c; if (d.length > 1e5) req.destroy(); });
    req.on('end', () => ok(d));
    req.on('error', no);
  });
}

/* ---------- المعالجات ---------- */
async function loginHandler(req, res) {
  let username = '', password = '';
  try {
    const raw = await readBody(req);
    const ct  = req.headers['content-type'] || '';
    if (ct.includes('json')) {
      const j = JSON.parse(raw);
      username = j.username || j.user || '';
      password = j.password || '';
    } else {
      const p  = new URLSearchParams(raw);
      username = p.get('username') || '';
      password = p.get('password') || '';
    }
  } catch (e) { /* تجاهل — ستفشل المقارنة */ }

  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  if (username === USER && checkPassword(password)) {
    setCookie(res, issue());
    res.end(JSON.stringify({ ok: true }));
  } else {
    res.statusCode = 401;
    res.end(JSON.stringify({ ok: false, error: 'بيانات الدخول غير صحيحة' }));
  }
}

function logoutHandler(req, res) {
  setCookie(res, '');
  res.statusCode = 302;
  res.setHeader('Location', '/admin');
  res.end();
}

/* ---------- الحارس: يُركّب قبل كل المسارات ---------- */
function guard(req, res, next) {
  const url = (req.originalUrl || req.url || '').split('?')[0];
  if (!url.startsWith('/admin')) return next();

  // فشل مُغلق: لا تسمح أبداً إن لم تُضبط بيانات الدخول
  if (!SECRET || !PASS_STORED) {
    res.statusCode = 500;
    res.setHeader('Content-Type', 'text/plain; charset=utf-8');
    return res.end('خطأ إعداد: لم يُضبط ADMIN_PASSWORD / ADMIN_SECRET في متغيرات البيئة.');
  }

  // السماح لطلب تسجيل الدخول نفسه
  if (url === '/admin/login' && req.method === 'POST') return next();

  // جلسة صالحة؟
  if (verify(parseCookies(req)[COOKIE])) return next();

  // غير مصرّح
  if (req.method === 'GET' || req.method === 'HEAD') return sendLoginPage(res);
  res.statusCode = 401;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.end(JSON.stringify({ ok: false, error: 'غير مصرّح — سجّل الدخول أولاً' }));
}

module.exports = { guard, loginHandler, logoutHandler };
