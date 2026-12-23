#!/usr/bin/env bash
# تشغيل رادار اليمن | YOSIN Ar
set -e
cd "$(dirname "$0")/.."
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-YosinAr!2026}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
