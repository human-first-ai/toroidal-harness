# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Logistics: invite text, a calendar file, and a one-time hand-off
# to the phone's messaging app. The transient contact (a phone number) lives only inside
# TransientContact and is purged the moment the hand-off link is built (TTL = 0).
# Beta 0.3: words come from the shared strings files (web/i18n/<lang>.json), and a group of up to
# 6 numbers can be handed off at once (TransientGroup), then purged.
import datetime as dt
import functools
import json
import os
import re
import unicodedata
import urllib.parse
from zoneinfo import ZoneInfo

from . import __version__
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


def human_time(option, lang="en", with_year=False, clock=None):
    """`clock` ("12h" or "24h") overrides the language's usual clock (beta 0.5)."""
    S = strings(lang)
    t = dt.datetime.strptime(option, "%Y-%m-%dT%H:%M")
    if (clock or S["time.clock"]) == "24h":
        clock = f"{t.hour}:{t.minute:02d}"
    else:
        clock = f"{t.hour % 12 or 12}:{t.minute:02d} {S['time.am'] if t.hour < 12 else S['time.pm']}"
    return fmt(S["time.pattern_year" if with_year else "time.pattern"], wd=S["time.days"][(t.weekday() + 1) % 7],
               mon=S["time.months"][t.month - 1], d=t.day, y=t.year, time=clock)


# ---- time zones (beta 0.4; mirrors web/core.mjs) ------------------------------------------------
ZONE = re.compile(r"^(?:UTC|[A-Za-z]+(?:/[A-Za-z0-9_+-]+){1,2})$")
UTC = dt.timezone.utc


def valid_zone(tz):
    if not isinstance(tz, str) or len(tz) > 64 or not ZONE.match(tz):
        return False
    try:
        ZoneInfo(tz)
        return True
    except (ValueError, OSError):
        return False


def device_zone():
    """This computer's IANA zone: $TZ if it names one, else the /etc/localtime link, else UTC."""
    env = os.environ.get("TZ", "").lstrip(":")
    if valid_zone(env):
        return env
    try:
        target = os.path.realpath("/etc/localtime")
        name = target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else ""
        if valid_zone(name):
            return name
    except OSError:
        pass
    return "UTC"


def safe_zone(tz):
    return tz if valid_zone(tz) else device_zone()


def zone_offset(tz, ms):
    """UTC offset in minutes of zone `tz` at instant `ms` (milliseconds since 1970)."""
    off = dt.datetime.fromtimestamp(ms / 1000, UTC).astimezone(ZoneInfo(tz)).utcoffset()
    return int(off.total_seconds() // 60)


def zone_instant(option, tz):
    """Wall-clock time in zone `tz` -> instant in ms (fold=0, the same rule as core.mjs)."""
    local = dt.datetime.strptime(option, "%Y-%m-%dT%H:%M").replace(tzinfo=ZoneInfo(tz))
    return int(local.astimezone(UTC).timestamp()) * 1000


def offset_label(minutes):
    if not minutes:
        return "UTC"
    a = abs(minutes)
    return f"UTC{'-' if minutes < 0 else '+'}{a // 60}" + (f":{a % 60:02d}" if a % 60 else "")


def zone_label(tz, options, lang="en"):
    offs = []
    for o in options:
        lab = offset_label(zone_offset(tz, zone_instant(o, tz)))
        if lab not in offs:
            offs.append(lab)
    offs = " / ".join(offs)
    city = zone_city(tz, lang)
    return fmt(strings(lang)["time.zone"], city=city, offset=offs) if city else offs


def zone_city(tz, lang="en"):
    """The city part of an IANA zone, translated when the strings file names it (beta 0.5)."""
    if "/" not in tz or tz.startswith("Etc/"):
        return ""
    seg = tz.split("/")[-1]
    return strings(lang).get(f"city.{seg}") or seg.replace("_", " ")


def happened_date(plan, now_ms=None):
    """The date a plan happened, for its keepsake: the latest option already past, else the first (beta 0.5)."""
    now_ms = int(dt.datetime.now(UTC).timestamp() * 1000) if now_ms is None else now_ms
    tz = safe_zone(plan.get("tz"))
    past = sorted(o for o in plan["options"] if zone_instant(o, tz) <= now_ms)
    return (past[-1] if past else sorted(plan["options"])[0])[:10]


def plan_key(p):
    """What a share link carries, except names: the same key means the same shared plan (beta 0.5)."""
    return json.dumps([p["title"], p["offline_step"], sorted(p["options"]), p["duration_minutes"], p.get("tz") or "",
                       p.get("place") or ""], ensure_ascii=False, separators=(",", ":"))


def has_duplicate_name(names):
    return len({unicodedata.normalize("NFC", n).lower() for n in names}) != len(names)


def file_slug(title):
    """A file name from a title: accents folded to plain letters, "plan" if nothing is left."""
    s = re.sub(r"[\u0300-\u036f]", "", unicodedata.normalize("NFKD", str(title or ""))).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60].rstrip("-")
    return s or "plan"


def join_names(names, lang="en"):
    S = strings(lang)
    if len(names) <= 1:
        return "".join(names)
    return S["list.sep"].join(names[:-1]) + S["list.and"] + names[-1]


def parse_people(text):
    return [unicodedata.normalize("NFC", p.strip()) for p in re.split(r"[,;\n]", text or "") if p.strip()]


def invite_text(plan, lang="en", tz=None, clock=None):
    S = strings(lang)
    tz = tz or safe_zone(plan.get("tz"))
    people = plan.get("people") or []
    group = len(people) > 1
    opts = plan["options"]
    one = len(opts) == 1
    lines = []
    done = plan.get("status") == "happened"  # beta 0.5: a plain summary, not "Want to get together?"
    if people and not done:
        lines.append(fmt(S["invite.hello"], names=join_names(people, lang)))
    ask = "invite.recap" if done else "invite.ask_call" if plan["offline_step"] == "phone_call" else "invite.ask"
    lines.append(fmt(S[ask], title=plan["title"], step=S[f"step.{plan['offline_step']}"]))
    if done and people:
        lines.append(fmt(S["invite.recap_with"], names=join_names(people, lang)))
    if plan.get("place"):
        lines.append(fmt(S["invite.where"], place=plan["place"]))
    if one:
        lines.append(fmt(S["invite.when"], time=human_time(opts[0], lang, True, clock), minutes=plan["duration_minutes"]))
    else:
        lines.append(fmt(S["invite.any_group" if group else "invite.any"], minutes=plan["duration_minutes"]))
        lines += [f"  {i + 1}. {human_time(o, lang, True, clock)}" for i, o in enumerate(opts)]
    lines.append(fmt(S["invite.zone"], zone=zone_label(tz, opts, lang)))
    if done:
        pass
    elif one:
        lines.append(S["invite.reply_one_group" if group else "invite.reply_one"])
    else:
        lines.append(S["invite.reply_group" if group else "invite.reply"])
    return "\n".join(lines)


def _ics_escape(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    """RFC 5545 section 3.1: lines longer than 75 octets are folded with CRLF + one space,
    never splitting a UTF-8 character or (beta 0.5) an escape such as "\\,"."""
    out, cur = [], ""
    for ch in re.findall(r"\\.|.", line, re.S):
        limit = 75 if not out else 74  # continuation lines start with a space
        if len((cur + ch).encode("utf-8")) > limit:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    out.append(cur)
    return "\r\n ".join(out)


def _wall_stamp(ms, off):
    return (dt.datetime.fromtimestamp(ms / 1000, UTC) + dt.timedelta(minutes=off)).strftime("%Y%m%dT%H%M%S")


def _ics_offset(m):
    return f"{'-' if m < 0 else '+'}{abs(m) // 60:02d}{abs(m) % 60:02d}"


def _utc_ms(year, month=1, day=1):
    return int(dt.datetime(year, month, day, tzinfo=UTC).timestamp()) * 1000


def zone_transitions(tz, year):
    """Clock changes in zone `tz` during `year`, to the minute (same search as core.mjs)."""
    out, day, end = [], 86400000, _utc_ms(year + 1)
    prev = zone_offset(tz, _utc_ms(year))
    t = _utc_ms(year)
    while t < end:
        nxt = min(t + day, end)
        o = zone_offset(tz, nxt)
        if o != prev:
            lo, hi = t, nxt
            while hi - lo > 60000:
                mid = lo + ((hi - lo) // 120000) * 60000
                if zone_offset(tz, mid) == prev:
                    lo = mid
                else:
                    hi = mid
            out.append({"at": hi, "from": prev, "to": o})
            prev = o
        t += day
    return out


_WD = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"]


def _dim(y, m):
    return (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).day


def _wd(y, m, d):
    return (dt.date(y, m, d).weekday() + 1) % 7  # Sunday = 0, as in JavaScript


def _rule_of(stamp):
    """A yearly rule for one clock change from its local start (same as core.mjs, beta 0.5.1)."""
    y, m, d = int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8])
    n = -1 if d > _dim(y, m) - 7 else -(-d // 7)
    return {"month": m, "day": f"{n}{_WD[_wd(y, m, d)]}", "time": stamp[9:]}


def _rule_date(rule, year):
    n, wd, m = int(rule["day"][:-2]), _WD.index(rule["day"][-2:]), rule["month"]
    dim = _dim(year, m)
    if n > 0:
        d = 1 + ((wd - _wd(year, m, 1) + 7) % 7) + (n - 1) * 7
    else:
        d = dim - ((_wd(year, m, dim) - wd + 7) % 7)
    return f"{year}{m:02d}{d:02d}"


def vtimezone(tz, year):
    """RFC 5545 VTIMEZONE (same output as core.mjs). Beta 0.5.1: yearly RRULEs when the zone's changes
    follow one rule from the year before to five years after; otherwise the actual changes for the
    year before to the year after; one fixed observance for a zone with no changes."""
    years = [year - 1, year, year + 1, year + 2, year + 3, year + 4, year + 5]
    alltr = [zone_transitions(tz, y) for y in years]
    lines = ["BEGIN:VTIMEZONE", f"TZID:{tz}"]

    def kind(x):
        return "DAYLIGHT" if x["to"] > x["from"] else "STANDARD"

    def block(x, extra=()):
        return [f"BEGIN:{kind(x)}", f"DTSTART:{_wall_stamp(x['at'], x['from'])}", *extra,
                f"TZOFFSETFROM:{_ics_offset(x['from'])}", f"TZOFFSETTO:{_ics_offset(x['to'])}", f"END:{kind(x)}"]

    if all(not tr for tr in alltr):
        o = zone_offset(tz, _utc_ms(year))
        return lines + ["BEGIN:STANDARD", "DTSTART:19700101T000000", f"TZOFFSETFROM:{_ics_offset(o)}",
                        f"TZOFFSETTO:{_ics_offset(o)}", "END:STANDARD", "END:VTIMEZONE"]
    base = alltr[0]
    rules = [_rule_of(_wall_stamp(x["at"], x["from"])) for x in base]
    same = bool(base) and all(
        len(tr) == len(base) and all(
            x["from"] == base[j]["from"] and x["to"] == base[j]["to"]
            and _wall_stamp(x["at"], x["from"]) == f"{_rule_date(rules[j], years[i])}T{rules[j]['time']}"
            for j, x in enumerate(tr))
        for i, tr in enumerate(alltr))
    if same:
        for j, x in enumerate(base):
            lines += block(x, [f"RRULE:FREQ=YEARLY;BYMONTH={rules[j]['month']};BYDAY={rules[j]['day']}"])
    else:
        first = zone_offset(tz, _utc_ms(year - 1))
        tr = alltr[0] + alltr[1] + alltr[2]
        k0 = "DAYLIGHT" if tr and tr[0]["to"] < tr[0]["from"] else "STANDARD"
        lines += [f"BEGIN:{k0}", "DTSTART:19700101T000000", f"TZOFFSETFROM:{_ics_offset(first)}",
                  f"TZOFFSETTO:{_ics_offset(first)}", f"END:{k0}"]
        for x in tr:
            lines += block(x)
    lines.append("END:VTIMEZONE")
    return lines


def prodid():
    return f"PRODID:-//human-first-ai//screen-to-room {'.'.join(__version__.split('.')[:2])}//EN"


def ics(plan, option_index=0, now=None, tz=None, description=""):
    """A minimal iCalendar file (RFC 5545) for one option, with no attendees and no contact
    details. Beta 0.4: times carry the plan's own time zone (TZID plus a VTIMEZONE; `tz` overrides,
    then plan["tz"], then this computer's zone), and DESCRIPTION holds the invite text if given."""
    if tz is not None and not isinstance(tz, str):
        tz = tz.key  # a ZoneInfo
    tz = tz or safe_zone(plan.get("tz"))
    option = plan["options"][option_index]
    start = zone_instant(option, tz)
    end = start + plan["duration_minutes"] * 60000
    stamp = (now or dt.datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", prodid(), "CALSCALE:GREGORIAN", *vtimezone(tz, int(option[:4])),
             "BEGIN:VEVENT", f"UID:{plan['id']}-{option_index}@screen-to-room.invalid", f"DTSTAMP:{stamp}",
             f"DTSTART;TZID={tz}:{_wall_stamp(start, zone_offset(tz, start))}",
             f"DTEND;TZID={tz}:{_wall_stamp(end, zone_offset(tz, end))}",
             f"SUMMARY:{_ics_escape(plan['title'])}"]
    if plan.get("place"):
        lines.append(f"LOCATION:{_ics_escape(plan['place'])}")
    if description:
        lines.append(f"DESCRIPTION:{_ics_escape(description)}")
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
