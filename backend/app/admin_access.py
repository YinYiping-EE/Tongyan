"""Grant or revoke platform administration for an existing account from the server CLI."""
import argparse

from sqlalchemy import text

from .db import engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["grant", "revoke"])
    parser.add_argument("username")
    args = parser.parse_args()
    with engine.begin() as conn:
        user_id = conn.execute(text("""UPDATE users SET is_admin=:enabled
            WHERE username=:username RETURNING id"""),
            {"enabled":args.action == "grant","username":args.username.lower()}).scalar_one_or_none()
    if user_id is None:
        parser.exit(1, "Account does not exist. Register the account before assigning access.\n")
    print(f"{args.action}: user {user_id}")


if __name__ == "__main__":
    main()
