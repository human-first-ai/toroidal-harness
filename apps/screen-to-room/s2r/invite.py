# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Logistics: invite text, a calendar file, and a one-time hand-off
# to the phone's messaging app. The transient contact (a phone number) lives only inside
# TransientContact and is purged the moment the hand-off link is built (TTL = 0).
# Beta 0.3: words come from the shared strings files (web/i18n/<lang>.json), and a group of up to
# 6 numbers can be handed off at once (TransientGroup), then purged.
import datetime as dt
import functools
import json
import re
import urllib.parse

from .paths import WEB_DIR

LANGUAGES = ("en", "es")
MAX_PEOPLE = 6


@functools.lru_cache(maxsize=None)
def strings(lang="en"):
    """The strings for `lang`, with English filling any missing key (same rule as web/i18n.mjs)."""
    if lang not in LANGUAGES:
        raise ValueError(f"language must be one of {', '.join(LANGUAGES)}")
    en = json.loads((WEB_DIR / "i18n" / "en.json").read_text(encoding="utf-8"))
    if lang == "en":
        return en
    other = json.loads((WEB_DIR / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    return {**en, **other}


def fmt(template, **values):
    """One pass over the template; values containing "{...}" are never expanded again."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), template)


STEP_WORDS = {k: strings("en")[f"step.{k}"] for k in ("in_person", "phone_call")}


def human_time(option, lang="en"):
    S = strings(lang)
    t = dt.datetime.strptime(option, "%Y-%m-%dT%H:%M")
    if S["time.clock"] == "24h":
        clock = f"{t.hour}:{t.minute:02d}"
    else:
        clock = f"{t.hour % 12 or 12}:{t.minute:02d} {S['time.am'] if t.hour < 12 else S['time.pm']}"
    return fmt(S["time.pattern"], wd=S["time.days"][(t.weekday() + 1) % 7], mon=S["time.months"][t.month - 1],
               d=t.day, time=clock)


def join_names(names, lang="en"):
    S = strings(lang)
    if len(names) <= 1:
        return "".join(names)
    return S["list.sep"].join(names[:-1]) + S["list.and"] + names[-1]


def parse_people(text):
    return [p.strip() for p in re.split(r"[,;\n]", text or "") if p.strip()]


def invite_text(plan, lang="en"):
    S = strings(lang)
    people = plan.get("people") or []
    group = len(people) > 1
    lines = []
    if people:
        lines.append(fmt(S["invite.hello"], names=join_names(people, lang)))
    lines.append(fmt(S["invite.ask"], title=plan["title"], step=S[f"step.{plan['offline_step']}"]))
    if plan.get("place"):
        lines.append(fmt(S["invite.where"], place=plan["place"]))
    opts = plan["options"]
    if len(opts) == 1:
        lines.append(fmt(S["invite.when"], time=human_time(opts[0], lang), minutes=plan["duration_minutes"]))
    else:
        lines.append(fmt(S["invite.any_group" if group else "invite.any"], minutes=plan["duration_minutes"]))
        lines += [f"  {i + 1}. {human_time(o, lang)}" for i, o in enumerate(opts)]
    lines.append(S["invite.reply_group" if group else "invite.reply"])
    return "\n".join(lines)


def _ics_escape(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    """RFC 5545 section 3.1: lines longer than 75 octets are folded with CRLF + one space,
    never splitting a UTF-8 character."""
    out, cur = [], ""
    for ch in line:
        limit = 75 if not out else 74  # continuation lines start with a space
        if len((cur + ch).encode("utf-8")) > limit:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    out.append(cur)
    return "\r\n ".join(out)


def ics(plan, option_index=0, now=None, tz=None):
    """A minimal iCalendar file (RFC 5545) for one option, with no attendees and no contact
    details. Times are entered as local wall-clock times in `tz` (default: this computer's
    time zone) and written in UTC (`...Z`), so every calendar app reads the same instant."""
    local = dt.datetime.strptime(plan["options"][option_index], "%Y-%m-%dT%H:%M")
    local = local.replace(tzinfo=tz) if tz is not None else local.astimezone()
    start = local.astimezone(dt.timezone.utc)
    end = start + dt.timedelta(minutes=plan["duration_minutes"])
    stamp = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    f = "%Y%m%dT%H%M%SZ"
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
    return "\r\n".join(fold(line) for line in lines) + "\r\n"


def sms_link(digits, body, platform="android"):
    if platform not in ("ios", "android"):
        raise ValueError("platform must be ios or android")
    sep = "&" if platform == "ios" else "?"
    return f"sms:{digits}{sep}body={urllib.parse.quote(body, safe='')}"


def sms_group_link(digits_list, body, platform="android"):
    """Several recipients. Android / RFC 5724: sms:N1,N2?body=...; iOS Messages:
    sms:/open?addresses=N1,N2&body=...  One recipient uses sms_link. Real phones: [VERIFY]."""
    if len(digits_list) == 1:
        return sms_link(digits_list[0], body, platform)
    if platform not in ("ios", "android"):
        raise ValueError("platform must be ios or android")
    enc = urllib.parse.quote(body, safe="")
    if platform == "ios":
        return f"sms:/open?addresses={','.join(urllib.parse.quote(d, safe='') for d in digits_list)}&body={enc}"
    return f"sms:{','.join(digits_list)}?body={enc}"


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

    def hand_off(self, body, platform="android"):
        """Build the sms: link and purge the number. iOS Messages expects sms:NUMBER&body=...;
        Android and RFC 5724 use sms:NUMBER?body=...  The body is percent-encoded UTF-8."""
        if self._digits is None:
            raise RuntimeError("already handed off and purged")
        link = sms_link(self._digits, body, platform)
        self._digits = None  # TTL 0: purge at hand-off
        return link

    def __repr__(self):
        return "TransientContact(<purged>)" if self.purged else "TransientContact(<held>)"

    __str__ = __repr__

    def __getstate__(self):
        raise TypeError("transient contacts cannot be serialised")


class TransientGroupError(ValueError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


class TransientGroup:
    """Up to 6 phone numbers for one group hand-off. TTL must be 0: every number is cleared as soon
    as hand_off() returns the link, and none can be read, printed or serialised."""

    @classmethod
    def parse(cls, text, ttl_seconds=0):
        return cls([p.strip() for p in re.split(r"[,;\n]", text or "") if p.strip()], ttl_seconds)

    def __init__(self, numbers, ttl_seconds=0):
        if ttl_seconds != 0:
            raise TransientGroupError("transient contacts must have TTL 0", "ttl")
        if not numbers:
            raise TransientGroupError("type at least one phone number", "none")
        if len(numbers) > MAX_PEOPLE:
            raise TransientGroupError(f"up to {MAX_PEOPLE} numbers at a time", "too_many")
        if not all(TransientContact._PHONE.match(n.strip()) for n in numbers):
            raise TransientGroupError("that does not look like a phone number", "bad_number")
        self._digits = [re.sub(r"[^0-9+]", "", n) for n in numbers]
        self.size = len(self._digits)

    @property
    def purged(self):
        return self._digits is None

    def hand_off(self, body, platform="android"):
        if self._digits is None:
            raise RuntimeError("already handed off and purged")
        link = sms_group_link(self._digits, body, platform)
        self._digits.clear()
        self._digits = None  # TTL 0: purge at hand-off
        return link

    def __repr__(self):
        return f"TransientGroup(<{'purged' if self.purged else 'held'}>, size={self.size})"

    __str__ = __repr__

    def __getstate__(self):
        raise TypeError("transient contacts cannot be serialised")
