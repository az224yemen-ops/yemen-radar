# YOSIN Ar V3 + Admin V5 — isolated integration preview

This branch stages the V3 public interface and V5 administration interface without changing `main`, Render, the database, or the existing mobile page.

## Staged files
- `app/static/index-v3.html`: copied from `نسخة مطورة/index.html`; the install/PWA UI is retained.
- `app/static/admin-v5.html`: copied from `نسخة مطورة/admin.html`; the password visibility control is retained.
- `app/main.py`: desktop route points to V3; `/admin` serves the V5 login shell.
- Existing `app/static/index-v2.html`, `app/static/admin.html`, and mobile page are not overwritten.

## Integration changes
- V5 login now posts form-encoded credentials to the existing FastAPI `/api/login` endpoint and follows its 303 redirect/cookie session.
- Session restore checks `/api/me`; failed login/network requests no longer unlock the local-preview admin interface.
- V3 and V5 aircraft requests use the existing server-side `/api/live/aircraft` endpoint. OpenSky credentials are not requested from or persisted in browser storage; if OAuth is needed, configure `OPENSKY_CLIENT_ID` and `OPENSKY_CLIENT_SECRET` as server Environment variables only after the backend proxy has been implemented and reviewed.
- Legacy OpenSky credentials in the two interfaces' local storage are cleared on load.

## Important validation status
This is a code-staging branch, not a deployed preview. No Render deployment, production database operation, or merge to `main` has been performed.

Before production use, run the app and test:
1. Desktop V3, PWA install prompt and service worker on HTTPS.
2. Mobile user-agent route and the existing mobile page behavior.
3. Admin login with valid and invalid credentials, session refresh, logout, and protected API access.
4. Aircraft feed and all layer controls against real upstream availability.
5. Admin panels whose APIs or data contracts may differ from the existing backend.

The V3/V5 source includes optional AI/local-model features (`/api/tags`, `/api/generate`) and numerous third-party browser data sources. These must be validated individually; no claim is made that every optional integration is currently available on the production backend.
