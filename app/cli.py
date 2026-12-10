"""Command-line helpers.

    python -m app.cli set-password          set the web admin password
    python -m app.cli add-staff NAME CARD   register a staff RFID card
"""
import getpass
import sys

from . import auth, db


def main(argv):
    db.init()
    if len(argv) >= 1 and argv[0] == "set-password":
        pw = getpass.getpass("New admin password: ")
        if len(pw) < 8:
            sys.exit("Use at least 8 characters.")
        if pw != getpass.getpass("Repeat: "):
            sys.exit("Passwords didn't match.")
        auth.set_password(pw)
        print("Admin password set.")
    elif len(argv) == 3 and argv[0] == "add-staff":
        with db.tx() as c:
            c.execute("INSERT INTO staff(name, card_id) VALUES (?, ?)", (argv[1], argv[2]))
        print(f"Added {argv[1]}.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
