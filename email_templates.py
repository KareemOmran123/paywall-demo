"""Render both forms in memory. Keep message content out of diagnostic reprs."""

from dataclasses import dataclass
from html import escape
import re


@dataclass(frozen=True, repr=False)
class Email:
    kind: str
    subject: str
    text: str
    html: str
    attachment: tuple[str, bytes] | None = None


def _render(kind, subject, *paragraphs):
    body = "".join(f"<p>{escape(line)}</p>" for line in paragraphs)
    return Email(kind, subject, "\n\n".join(paragraphs), f"<html><body>{body}</body></html>")


def infrastructure_test():
    return _render("infrastructure_test", "Database Paywall Demo email test",
                   "This is a test of email delivery for Database Paywall Demo.",
                   "No action is needed.")


def verification(code, expiry_minutes, *, display_name=None):
    if (not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code)
            or type(expiry_minutes) is not int or not 1 <= expiry_minutes <= 1440):
        raise ValueError("Invalid verification template parameters.")
    greeting = "Hello,"
    if display_name is not None:
        if (not isinstance(display_name, str) or not display_name.isprintable()
                or not display_name.strip() or len(display_name) > 80):
            raise ValueError("Invalid display name.")
        greeting = f"Hello {display_name},"
    unit = "minute" if expiry_minutes == 1 else "minutes"
    return _render("verification", "Verify your email for Database Paywall Demo", greeting,
                   f"Enter {code} in Database Paywall Demo to verify your email address.",
                   f"This code expires in {expiry_minutes} {unit}.",
                   "Do not share this code. If you did not request it, ignore this email.")
