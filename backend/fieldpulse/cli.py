"""Admin commands.  python -m fieldpulse.cli create-admin <username> <full name> <password>"""
import sys

from .db import Base, SessionLocal, engine
from .models import User
from .security import hash_password


def main(argv):
    if len(argv) >= 4 and argv[0] == "create-admin":
        Base.metadata.create_all(engine)
        db = SessionLocal()
        db.add(User(username=argv[1].lower(), full_name=argv[2], password_hash=hash_password(argv[3]), role="admin"))
        db.commit()
        print("admin created")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
