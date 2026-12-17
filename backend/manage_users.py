import argparse
import getpass
import sqlite3
import re

from auth import hash_password
from database import init_db, create_user, VALID_ROLES
from database import get_user_by_username, assign_family_device

# ==================================================
# Account Management
# ==================================================

def create_account(args):

    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", args.username):
        raise SystemExit("Invalid username.")

    password = getpass.getpass("Password: ")
    confirmation = getpass.getpass("Confirm password: ")

    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    try:
        user_id = create_user(
            args.username,
            hash_password(password),
            args.role
        )

        print("User created successfully.")
        print(f"User ID: {user_id}")
        print(f"Username: {args.username}")
        print(f"Role: {args.role}")

    except ValueError as error:
        raise SystemExit(str(error))

    except sqlite3.IntegrityError:
        raise SystemExit("Unable to create user. Username may already exist.")

# ==================================================
# Device Assignment
# ==================================================

def assign_device(args):

    user = get_user_by_username(args.username)

    if user is None:
        raise SystemExit("User not found.")

    if user["role"] != "family":
        raise SystemExit("Only family accounts can own devices.")

    if not assign_family_device(user["id"], args.device_id):
        raise SystemExit(
            "Assignment failed. Device may not exist "
            "or permission already exists."
        )

    print("Device assigned successfully.")
    print(f"Username: {args.username}")
    print(f"Device ID: {args.device_id}")

# ==================================================
# Command Line Interface
# ==================================================

def main():

    parser = argparse.ArgumentParser(
        description="Elderly Health Monitor account management"
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True
    )

    create_parser = subparsers.add_parser(
        "create-user",
        help="Create a new user account"
    )

    create_parser.add_argument("--username", required=True)

    create_parser.add_argument(
        "--role",
        required=True,
        choices=sorted(VALID_ROLES)
    )

    create_parser.set_defaults(handler=create_account)
    # -------------------- Assign Device Command --------------------

    assign_parser = subparsers.add_parser(
        "assign-device",
        help="Assign an existing device to a family account"
    )

    assign_parser.add_argument("--username", required=True)
    assign_parser.add_argument("--device-id", required=True)

    assign_parser.set_defaults(handler=assign_device)
    args = parser.parse_args()

    init_db()
    args.handler(args)


if __name__ == "__main__":
    main()