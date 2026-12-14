"""Text messages (SMS) to collectors and officers.

Pick the provider with the SMS_PROVIDER setting (in .env locally, or Environment on Render):

  textbee    Free. The TextBee app on an Android phone sends each text from that phone's SIM.
             Needs TEXTBEE_API_KEY (and TEXTBEE_DEVICE_ID if the account has several phones).
             https://textbee.dev
  semaphore  Philippine SMS gateway (paid credits). Needs SEMAPHORE_API_KEY;
             SEMAPHORE_SENDER is the sender name (optional). https://semaphore.co
  (not set)  Test mode: nothing leaves the server. Every message is still checked and saved in
             the SMS log, so the feature can be shown without a phone or credits.

Keys are read from the environment only, never from the code or the repository.
send() raises SmsError when the provider refuses or cannot be reached; the caller logs it as failed.
"""
import os
import re

import requests

TIMEOUT_SECONDS = 10
MAX_LENGTH = 320                       # two SMS parts at most
TEXTBEE_URL = os.environ.get("TEXTBEE_BASE_URL", "https://api.textbee.dev/api/v1")
SEMAPHORE_URL = "https://api.semaphore.co/api/v4/messages"
PH_MOBILE = re.compile(r"^(?:\+?63|0)(9\d{9})$")
DEMO_PREFIX = "+63900000"              # the sample accounts use 0900 000 00NN: never text those for real


class SmsError(Exception):
    """The text could not be sent (bad number, provider refused, no connection)."""


def provider():
    """'textbee', 'semaphore' or 'test' (test mode), from the settings."""
    name = os.environ.get("SMS_PROVIDER", "").strip().lower()
    if name == "textbee" and os.environ.get("TEXTBEE_API_KEY"):
        return "textbee"
    if name == "semaphore" and os.environ.get("SEMAPHORE_API_KEY"):
        return "semaphore"
    return "test"


def status():
    """What the SMS page shows at the top."""
    name = provider()
    labels = {"textbee": "Live: texts are sent through TextBee (an Android phone's SIM).",
              "semaphore": "Live: texts are sent through Semaphore.",
              "test": "Test mode: texts are checked and saved in the log below, but not sent to phones."}
    return {"provider": name, "live": name != "test", "label": labels[name], "max_length": MAX_LENGTH}


def normalize_phone(phone):
    """'0917 123 4567', '+63 917 123 4567' or '639171234567' -> '+639171234567'.
    Raises SmsError for anything that is not a Philippine mobile number."""
    digits = re.sub(r"[\s\-()]", "", str(phone or ""))
    match = PH_MOBILE.match(digits)
    if not match:
        raise SmsError("no valid mobile number (needs 09XXXXXXXXX)")
    return "+63" + match.group(1)


def check_message(message):
    """Trim the text and check its length. Returns the text or raises SmsError."""
    text = " ".join(str(message or "").split())
    if not text:
        raise SmsError("the message is empty")
    if len(text) > MAX_LENGTH:
        raise SmsError(f"the message is too long (maximum {MAX_LENGTH} characters)")
    return text


def _reason(response):
    try:
        data = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    if isinstance(data, dict):
        for key in ("message", "error", "number", "apikey"):
            if data.get(key):
                value = data[key]
                return str(value[0] if isinstance(value, list) else value)[:160]
    return f"HTTP {response.status_code}"


def _send_textbee(number, text):
    body = {"recipients": [number], "message": text}
    if os.environ.get("TEXTBEE_DEVICE_ID"):
        body["deviceId"] = os.environ["TEXTBEE_DEVICE_ID"]
    response = requests.post(f"{TEXTBEE_URL}/gateway/send-sms", json=body, timeout=TIMEOUT_SECONDS,
                             headers={"x-api-key": os.environ["TEXTBEE_API_KEY"]})
    if response.status_code >= 400:
        raise SmsError("TextBee refused it: " + _reason(response))
    data = (response.json() or {}).get("data") or {}
    return str(data.get("smsBatchId") or data.get("message") or "queued")


def _send_semaphore(number, text):
    form = {"apikey": os.environ["SEMAPHORE_API_KEY"], "number": "0" + number[3:], "message": text}
    if os.environ.get("SEMAPHORE_SENDER"):
        form["sendername"] = os.environ["SEMAPHORE_SENDER"]
    response = requests.post(SEMAPHORE_URL, data=form, timeout=TIMEOUT_SECONDS)
    if response.status_code >= 400:
        raise SmsError("Semaphore refused it: " + _reason(response))
    data = response.json()
    if isinstance(data, list) and data and data[0].get("message_id"):
        return str(data[0]["message_id"])
    raise SmsError("Semaphore refused it: " + _reason(response))


def send(phone, message):
    """Send one text. Returns {"status": "sent"|"test", "provider", "phone", "reference"}."""
    number = normalize_phone(phone)
    text = check_message(message)
    name = provider()
    if name == "test":
        return {"status": "test", "provider": name, "phone": number, "reference": ""}
    if number.startswith(DEMO_PREFIX):
        raise SmsError("sample number (0900 000 ...): put a real number on this account first")
    try:
        reference = _send_textbee(number, text) if name == "textbee" else _send_semaphore(number, text)
    except requests.RequestException as exc:
        raise SmsError(f"could not reach {name}: {exc.__class__.__name__}") from exc
    except ValueError as exc:                          # the provider answered with something that is not JSON
        raise SmsError(f"{name} gave an unreadable answer") from exc
    return {"status": "sent", "provider": name, "phone": number, "reference": reference}
