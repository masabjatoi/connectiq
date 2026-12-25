"""For whoever runs this ConnectIQ, when it can't send email: print a one-time link to pass on yourself.

docker compose exec api python -m app.account_link reset you@example.com
docker compose exec api python -m app.account_link verify you@example.com
"""

import argparse
import sys

from sqlalchemy import select

from app.db import models  # noqa: F401  every table, so foreign keys resolve
from app.db.session import unit_of_work
from app.modules.auth import links
from app.modules.auth.models import User
from app.modules.auth.service import normalize_email

PURPOSES: dict[str, links.Purpose] = {"reset": "reset_password", "verify": "verify_email"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.account_link", description=__doc__)
    parser.add_argument("what", choices=sorted(PURPOSES))
    parser.add_argument("email")
    args = parser.parse_args(argv)
    with unit_of_work() as db:
        user = db.scalars(select(User).where(User.email == normalize_email(args.email))).first()
        if user is None or user.deletion_requested_at is not None:
            print("No account has that email.", file=sys.stderr)
            return 1
        print(links.create(db, user, PURPOSES[args.what]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
