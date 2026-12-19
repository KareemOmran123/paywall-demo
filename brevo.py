"""Fixed-origin Brevo REST transport and event normalization."""

from base64 import b64encode
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException
import json
from math import ceil
import re
import ssl
from urllib.parse import urlencode

from email_config import EmailConfigurationError, address, api_key, validate_email_settings
from email_service import DeliveryEvent, RefreshError, Submission

HOST = "api.brevo.com"
MAX_BYTES = 1024 * 1024
EVENT_LIMIT = 100
REWRITE_DOMAINS = ("brevosend.com", "t-sender-sib.com")
EVENTS = {
    "requests": "accepted", "delivered": "delivered",
    "deferred": "deferred", "softBounces": "deferred",
    "hardBounces": "delivery_failed", "bounces": "delivery_failed",
    "blocked": "delivery_failed", "invalid": "delivery_failed", "error": "delivery_failed",
}


def _retry_after(response):
    delays = [0]
    for name in ("Retry-After", "x-sib-ratelimit-reset"):
        value = response.getheader(name)
        if value is None:
            continue
        try:
            if re.fullmatch(r"[0-9]+", value.strip()):
                delays.append(int(value))
            elif name == "Retry-After":
                remaining = parsedate_to_datetime(value) - datetime.now(timezone.utc)
                delays.append(ceil(remaining.total_seconds()))
            else:
                return None  # Never shorten an unclear wait.
        except (ValueError, OverflowError, TypeError):
            return None
    return max(delays)


def _unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Ambiguous response.")
    return data


def _event_sender(value, sender):
    """Allow Brevo's sender domains only as a consistency check, never as proof."""
    try:
        mailbox = address(value, "sender")
    except EmailConfigurationError:
        raise RefreshError("sender") from None
    domain = mailbox.split("@")[1]
    if mailbox != sender and not any(
            domain == base or domain.endswith("." + base) for base in REWRITE_DOMAINS):
        raise RefreshError("sender")
    return mailbox


def _check_tag(row, tag, *, required):
    # A send sets exactly one tag. Check every representation, never a substring.
    if "tags" in row and row["tags"] != [tag]:
        raise RefreshError("operation tag")
    if "tag" in row:
        if row["tag"] == "" and not required and "tags" not in row:
            return  # Brevo also uses an empty string for an absent optional tag.
        if row["tag"] not in (tag, [tag], json.dumps([tag])):
            raise RefreshError("operation tag")
    elif required and "tags" not in row:
        raise RefreshError("operation tag")


def _event_time(row):
    try:
        when = datetime.fromisoformat(row["date"])
        if when.tzinfo is None:
            raise ValueError
        return when.astimezone(timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise RefreshError("event time") from None


def _response(response, expected):
    status = response.status
    if not 100 <= status <= 599:
        return Submission("uncertain", "unexpected_status")
    try:
        raw = response.read(MAX_BYTES + 1)
    except (OSError, HTTPException) as error:
        category = "timeout" if isinstance(error, TimeoutError) else "transport"
        return Submission("uncertain", category, status)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields) if len(raw) <= MAX_BYTES else None
    except (ValueError, RecursionError):
        data = None
    code = data.get("code") if isinstance(data, dict) else None
    if code in ("duplicate_parameter", "duplicate_request"):
        return Submission("uncertain", "duplicate", status)
    if status == expected:
        if not isinstance(data, dict) or "code" in data:
            return Submission("uncertain", "invalid_response", status)
        return data
    if status == 429:
        return Submission("temporary_failure", "rate_limit", status, retry_after=_retry_after(response))
    if status in (401, 403):
        return Submission("permanent_failure", "authentication", status)
    if status in (400, 402, 404, 405, 413, 415, 422):
        return Submission("permanent_failure", "rejected", status)
    return Submission("uncertain", "provider_error" if status >= 500 else "unexpected_status", status)


class BrevoClient:
    def __init__(self, settings):
        validate_email_settings(settings)
        self._key = api_key()
        self.name = settings["sender_name"]
        self.timeout = settings["timeout_seconds"]
        self.days = settings["event_days"]

    def _request(self, method, path, body=None):
        # http.client performs neither automatic redirects nor POST retries.
        connected = False
        conn = None
        try:
            conn = HTTPSConnection(HOST, timeout=self.timeout, context=ssl.create_default_context())
            conn.set_debuglevel(0)
            conn.connect()
            connected = True
            headers = {"api-key": self._key, "Accept": "application/json"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            conn.request(method, path, body=body, headers=headers)
            with conn.getresponse() as response:
                return _response(response, 201 if method == "POST" else 200)
        except ssl.SSLCertVerificationError:
            return Submission("permanent_failure" if not connected else "uncertain", "tls")
        except (OSError, HTTPException, ValueError, OverflowError) as error:
            if not connected:
                return Submission("temporary_failure", "connect")
            return Submission("uncertain", "timeout" if isinstance(error, TimeoutError) else "transport")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass

    def _valid_id(self, value):
        # Support the documented bracketed single-message form only.
        return (isinstance(value, str) and len(value) <= 255 and self._key not in value
                and re.fullmatch(r"<[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+>", value))

    def send(self, operation_id, sender, recipient, email):
        payload = {
            "sender": {"name": self.name, "email": address(sender, "sender")},
            "to": [{"email": address(recipient)}],
            "subject": email.subject,
            "htmlContent": email.html,
            "headers": {"idempotencyKey": str(operation_id)},
            "tags": [operation_id.hex],
        }
        if email.attachment:
            name, content = email.attachment
            payload["attachment"] = [{"name": name, "content": b64encode(content).decode("ascii")}]
        result = self._request("POST", "/v3/smtp/email", json.dumps(payload).encode("utf-8"))
        if isinstance(result, Submission):
            return result
        identifier = result.get("messageId")
        if not self._valid_id(identifier) or "messageIds" in result:
            return Submission("uncertain", "invalid_response", 201)
        return Submission("accepted", http_status=201, provider_id=identifier)

    def events(self, operation_id, provider_id, sender, recipient):
        query = {"days": self.days, "limit": EVENT_LIMIT, "sort": "desc"}
        tag = operation_id.hex
        if provider_id is not None:
            query["messageId"] = provider_id
        else:
            query["tags"] = json.dumps([tag])
        data = self._request("GET", "/v3/smtp/statistics/events?" + urlencode(query))
        if isinstance(data, Submission):
            if data.category == "invalid_response":
                raise RefreshError("report")
            raise RefreshError("lookup", http_status=data.http_status)
        if not data:  # The events field is optional on an empty report.
            return []
        rows = data.get("events")
        if not isinstance(rows, list) or len(rows) >= EVENT_LIMIT:
            raise RefreshError("report")
        # Validate the entire page, including rows that cannot advance delivery.
        events = []
        seen_id = provider_id
        senders = {sender}
        for row in rows:
            if not isinstance(row, dict):
                raise RefreshError("report")
            if (not self._valid_id(row.get("messageId"))
                    or row.keys() & {"messageIds", "message-id", "message_id", "messageID"}
                    or (seen_id is not None and seen_id != row["messageId"])):
                raise RefreshError("message ID")
            seen_id = row["messageId"]
            if row.get("email") != recipient:
                raise RefreshError("recipient")
            _check_tag(row, tag, required=provider_id is None)
            if "from" in row:
                senders.add(_event_sender(row["from"], sender))
                if len(senders) > 2:  # Original sender plus at most one rewrite.
                    raise RefreshError("sender")
            if not isinstance(row.get("event"), str):
                raise RefreshError("event type")
            status = EVENTS.get(row["event"])
            if status:
                events.append(DeliveryEvent(seen_id, status, _event_time(row)))
        return events
