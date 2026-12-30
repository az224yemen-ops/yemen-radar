from __future__ import annotations

import getpass
import sys
from pathlib import Path

from sqlalchemy import select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.database import SessionLocal
from app.models import User
from app.security import hash_password


def main() -> None:
    username = input("Administrator username: ").strip()
    if not username:
        raise SystemExit("Username cannot be empty")
    password = getpass.getpass("Administrator password (12+ characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        raise SystemExit("Passwords did not match")
    db = SessionLocal()
    try:
        if db.scalar(select(User.id).where(User.username == username)) is not None:
            raise SystemExit("That username already exists; no account was changed")
        user = User(username=username, password_hash=hash_password(password), role="admin", is_active=True)
        db.add(user)
        db.commit()
        print("Administrator created. Password was not printed or stored in plaintext.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
