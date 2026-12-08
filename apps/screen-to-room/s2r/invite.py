# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Logistics: invite text, a calendar file, and a one-time hand-off
# to the phone's messaging app. The transient contact (a phone number) lives only inside
# TransientContact and is purged the moment the hand-off link is built (TTL = 0).
import datetime as dt
import re
import urllib.parse

STEP_WORDS = {"in_person": "in person", "phone_call": "a phone call"}


def human_time(option):
    t = dt.datetime.strptime(option, "%Y-%m-%dT%H:%M")
    hour = t.strftime("%I").lstrip("0")
    return f"{t.strftime('%a %b')} {t.day}, {hour}:{t.strftime('%M %p')}"


def invite_text(plan):
    lines = [f"Want to get together? {plan['title']}, {STEP_WORDS[plan['offline_step']]}."]
    if plan.get("place"):
        lines.append(f"Where: {plan['place']}")
    opts = plan["options"]
    if len(opts) == 1:
        lines.append(f"When: {human_time(opts[0])} ({plan['duration_minutes']} min)")
    else:
        lines.append(f"Any of these work? ({plan['duration_minutes']} min)")
        lines += [f"  {i + 1}. {human_time(o)}" for i, o in enumerate(opts)]
    lines.append("Reply with what works for you.")
    return "\n".join(lines)


def _ics_escape(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics(plan, option_index=0, now=None):
    """A minimal iCalendar file (RFC 5545) for one option, in floating local time, with no
    attendees and no contact details."""
    start = dt.datetime.strptime(plan["options"][option_index], "%Y-%m-%dT%H:%M")
    end = start + dt.timedelta(minutes=plan["duration_minutes"])
    stamp = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    f = "%Y%m%dT%H%M%S"
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//human-first-ai//screen-to-room 0.1//EN",
        "BEGIN:VEVENT",
        f"UID:{plan['id']}-{option_index}@screen-to-room.invalid",
        f"DTSTAMP:{stamp}", f"DTSTART:{start.strftime(f)}", f"DTEND:{end.strftime(f)}",
        f"SUMMARY:{_ics_escape(plan['title'])}",
    ]
    if plan.get("place"):
        lines.append(f"LOCATION:{_ics_escape(plan['place'])}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


class TransientContact:
    """Holds one phone number for one hand-off. ttl_seconds must be 0: the number is cleared as
    soon as hand_off() returns the link, and it cannot be read, printed or serialised."""

    _PHONE = re.compile(r"^\+?[0-9][0-9 ().-]{5,20}$")

    def __init__(self, number, ttl_seconds=0):
        if ttl_seconds != 0:
            raise ValueError("transient contacts must have TTL 0")
        if not self._PHONE.match(number.strip()):
            raise ValueError("that does not look like a phone number")
        self._digits = re.sub(r"[^0-9+]", "", number)

    @property
    def purged(self):
        return self._digits is None

    def hand_off(self, body):
        if self._digits is None:
            raise RuntimeError("already handed off and purged")
        link = f"sms:{self._digits}?&body={urllib.parse.quote(body)}"
        self._digits = None  # TTL 0: purge at hand-off
        return link

    def __repr__(self):
        return "TransientContact(<purged>)" if self.purged else "TransientContact(<held>)"

    __str__ = __repr__

    def __getstate__(self):
        raise TypeError("transient contacts cannot be serialised")
