"""Email policy is public configuration. Check private values only on demand."""

import os
import re


class EmailConfigurationError(RuntimeError):
    pass


def validate_email_settings(settings):
    limits = {"timeout_seconds": 30, "max_attempts": 5,
              "max_retry_delay_seconds": 300, "event_days": 90}
    if (not isinstance(settings, dict)
            or settings.keys() != {*limits, "sender_name", "retry_delays_seconds"}):
        raise EmailConfigurationError("Missing or unknown email settings.")
    for name, maximum in limits.items():
        value = settings[name]
        if type(value) is not int or not 1 <= value <= maximum:
            raise EmailConfigurationError(f"Invalid email.{name}.")
    name = settings["sender_name"]
    if not isinstance(name, str) or not name.isprintable() or not name.strip() or len(name) > 80:
        raise EmailConfigurationError("Invalid email.sender_name.")
    delays = settings["retry_delays_seconds"]
    if (not isinstance(delays, list) or len(delays) != settings["max_attempts"] - 1
            or any(type(d) is not int or not 1 <= d <= settings["max_retry_delay_seconds"] for d in delays)
            or any(a >= b for a, b in zip(delays, delays[1:]))):
        raise EmailConfigurationError("Invalid email.retry_delays_seconds.")


def address(value, field="recipient"):
    """Accept one ASCII dot-atom mailbox with a fully qualified DNS domain."""
    invalid = EmailConfigurationError(f"Missing or invalid {field} address.")
    if not isinstance(value, str) or len(value) > 254 or value.count("@") != 1:
        raise invalid
    local, domain = value.split("@")
    if len(local) > 64 or any(not re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_{|}~-]+", part)
                              for part in local.split(".")):
        raise invalid
    labels = domain.split(".")
    if (len(labels) < 2 or labels[-1].isdigit()
            or any(not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                   for label in labels)):
        raise invalid
    return local + "@" + domain.lower()


def private_address(name):
    return address(os.getenv(name), name)


def api_key():
    key = os.getenv("BREVO_API_KEY")
    if not key or not re.fullmatch(r"[!-~]{1,1024}", key):
        raise EmailConfigurationError("Missing or invalid BREVO_API_KEY.")
    return key
