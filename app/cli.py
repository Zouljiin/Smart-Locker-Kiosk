"""Command-line helpers.

    python -m app.cli set-password          set the web admin password
    python -m app.cli add-staff NAME CARD   register a staff RFID card
    python -m app.cli set-setting KEY VALUE change a setting (same keys as the admin page)
    python -m app.cli has-password          exit code 0 if an admin password is set
"""
import getpass
import os
import sys

from . import auth, config, db


def main(argv):
    db.init()
    if len(argv) >= 1 and argv[0] == "set-password":
        # The installer passes the password in the environment, never on the command line.
        pw = os.environ.pop("SMARTLOCKER_NEW_PASSWORD", None)
        if pw is None:
            pw = getpass.getpass("New admin password: ")
            if pw != getpass.getpass("Repeat: "):
                sys.exit("Passwords didn't match.")
        if len(pw) < 8:
            sys.exit("Use at least 8 characters.")
        auth.set_password(pw)
        print("Admin password set.")
    elif len(argv) == 1 and argv[0] == "has-password":
        sys.exit(0 if auth.has_password() else 1)
    elif len(argv) == 3 and argv[0] == "set-setting":
        if argv[1] not in config.DEFAULT_SETTINGS:
            sys.exit(f"Unknown setting: {argv[1]}")
        db.set_setting(argv[1], argv[2])
        print(f"{argv[1]} set.")
    elif len(argv) == 3 and argv[0] == "add-staff":
        with db.tx() as c:
            c.execute(f"INSERT INTO {db.S}.staff(name, card_id) VALUES (?, ?)", (argv[1], argv[2]))
        print(f"Added {argv[1]}.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
