"""Local owner utility. No guest routes and no recipient or body overrides."""

import sys
from uuid import UUID, uuid4

import psycopg

from brevo import BrevoClient
from email_config import EmailConfigurationError, private_address
from email_service import EmailService, RefreshError
from email_store import EmailStore
from email_templates import infrastructure_test

USAGE = "Usage: email_tool.py check | new-id | send-test UUID --confirm | status UUID | refresh UUID"


def _show(row):
    print(f"Operation {row['operation_id']}  Status {row['status']}  Attempts {row['attempt_count']}")
    for field in ("accepted_at", "delivered_at", "provider_event_at"):
        if row[field]:
            print(field, row[field].isoformat())
    if row["error_category"]:
        print("Last attempt", row["error_category"], row["http_status"] or "")
    if row["status"] in ("submitting", "uncertain"):
        print("Check again later with status and refresh. Do not resend.")


def _run(args):
    if args == ["new-id"]:
        print(uuid4())
        return 0
    if args == ["check"]:
        from server import CONFIG

        BrevoClient(CONFIG["email"])
        private_address("SENDER_EMAIL")
        private_address("ADMIN_EMAIL")
        print("Local email configuration passed. Provider access and delivery remain unverified.")
        return 0
    if not (len(args) == 2 and args[0] in ("status", "refresh")
            or len(args) == 3 and args[0] == "send-test" and args[2] == "--confirm"):
        print(USAGE)
        return 2
    key = UUID(args[1])
    if key.version != 4 or str(key) != args[1]:
        raise ValueError
    if args[0] == "status":
        _show(EmailStore(target="development").status(key))
        return 0

    from server import CONFIG

    settings = CONFIG["email"]
    provider = BrevoClient(settings)
    sender = private_address("SENDER_EMAIL")
    if args[0] == "send-test":
        recipient = private_address("ADMIN_EMAIL")
        if not sys.stdin.isatty() or input("Type SEND to email one test to ADMIN_EMAIL: ") != "SEND":
            print("Cancelled.")
            return 2
    service = EmailService(EmailStore(target="development"), provider, settings, sender)
    if args[0] == "refresh":
        row = service.refresh(key)
    else:
        row = service.submit(key, recipient, infrastructure_test())
    _show(row)
    return 0 if row["status"] in ("accepted", "delivered") else 1


def main(args=None):
    try:
        return _run(sys.argv[1:] if args is None else args)
    except EmailConfigurationError as error:
        print(error)
    except RefreshError as error:
        print(error, "Inspect local status and check Brevo logs. Do not resend.")
    except LookupError:
        print("Email operation unavailable.")
    except ValueError:
        print("Invalid or conflicting operation. Check the original UUID.")
    except (EOFError, KeyboardInterrupt):
        print("Interrupted. Check local status before taking any further action.")
    except (RuntimeError, OSError, psycopg.Error):
        print("Operation unavailable. Check configuration, migrations and local status before retrying.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
