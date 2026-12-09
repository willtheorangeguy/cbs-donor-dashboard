"""Parse only donor-facing CBS page content. No access to private service APIs."""
from dataclasses import dataclass, field
from datetime import date, datetime
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from .models import DonationType

DASHBOARD_URL = "https://myaccount.blood.ca/en/dashboard"
METRIC_LABELS = {
    "my hemoglobin level": "hemoglobin",
    "my bleed time": "bleed_time",
    "my collection volume": "collection_volume",
}
ELIGIBILITY_LABELS = {
    "days until my next eligible blood donation": "blood",
    "days until my next eligible plasma donation": "plasma",
    "days until my next eligible platelet donation": "platelets",
    "days until my next eligible platelets donation": "platelets",
}
METRIC_COLUMNS = {
    "hemoglobin": re.compile(r"ha?emoglobin", re.I),
    "bleed_time": re.compile(r"bleed time|collection duration", re.I),
    "collection_volume": re.compile(r"collection volume|amount collected|volume collected|donation volume", re.I),
}
MISSING = re.compile(r"^[-–—]+$|^(?:n/?a|unavailable|not available|no data|not applicable)$", re.I)
HISTORY_LINK = re.compile(r"^(?:(?:my|view) )?(?:donation history|past donations)$", re.I)
APPOINTMENT_LINK = re.compile(r"^(?:(?:my|view|upcoming|manage) )?(?:upcoming )?appointments?$", re.I)


@dataclass
class PortalData:
    metrics: dict = field(default_factory=dict)
    eligibility: dict = field(default_factory=dict)
    donations: list = field(default_factory=list)
    appointments: list = field(default_factory=list)
    history_valid: bool = False
    appointments_valid: bool = False
    no_upcoming_appointments: bool = False

    @property
    def recognized(self):
        return bool(self.metrics or self.eligibility or self.history_valid or self.appointments_valid)

    @property
    def partial(self):
        return not (
            len(self.metrics) == 3 and len(self.eligibility) == 3
            and self.history_valid and self.appointments_valid
        )


def normalize(value):
    return " ".join(value.replace("\u00a0", " ").split())


def portal_rejected(body):
    return "the requested url was rejected" in normalize(body).casefold()


def parse_date(value):
    text = normalize(value)
    match = re.search(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if match:
        try:
            return date.fromisoformat(match[0])
        except ValueError:
            return None
    match = re.search(
        r"\b(?:[A-Za-z]{3,9}\.? \d{1,2},? \d{4}|\d{1,2} [A-Za-z]{3,9}\.? \d{4})\b",
        text,
    )
    if match:
        cleaned = match[0].replace(",", "").replace(".", "")
        for pattern in ("%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
            try:
                return datetime.strptime(cleaned, pattern).date()
            except ValueError:
                continue
    return None


def parse_metric(key, value):
    text = normalize(value)
    if key == "bleed_time":
        match = re.fullmatch(r"(\d{1,4}):([0-5]\d)(?: min(?:utes)?)?", text, re.I)
        if match:
            return int(match[1]) * 60 + int(match[2])
        match = re.fullmatch(r"(\d{1,5}) (?:s|sec|seconds)", text, re.I)
        return int(match[1]) if match else None
    units = r"g\s*/\s*l|grams?\s*/\s*litres?" if key == "hemoglobin" else r"ml|millilit(?:re|er)s?"
    match = re.fullmatch(rf"(\d{{1,5}})(?:\s*(?:{units}))?", text, re.I)
    if not match:
        return None
    value = int(match[1])
    if key == "hemoglobin" and not value:
        return None
    return value


def dashboard_data(body):
    result = PortalData()
    lines = [normalize(line) for line in body.splitlines() if normalize(line)]
    headings = METRIC_LABELS.keys() | ELIGIBILITY_LABELS.keys()
    for index, line in enumerate(lines):
        label = line.lower()
        if label not in headings:
            continue
        section = []
        for entry in lines[index + 1:index + 8]:
            if entry.lower() in headings or entry.lower() == "view details":
                break
            section.append(entry)
        if label in METRIC_LABELS:
            key = METRIC_LABELS[label]
            for entry in section:
                value = parse_metric(key, entry)
                if value is not None or MISSING.fullmatch(entry):
                    result.metrics[key] = value
                    break
        else:
            key = ELIGIBILITY_LABELS[label]
            for entry in section:
                value = parse_date(entry)
                if value or MISSING.fullmatch(entry):
                    result.eligibility[key] = value
                    break
    return result


def table_rows(html, document=None):
    document = document or BeautifulSoup(html, "html.parser")
    for table in document.select("table"):
        if table.has_attr("hidden") or table.find_parent(attrs={"hidden": True}):
            continue
        header = table.select_one("thead tr") or table.find("tr")
        if not header:
            continue
        labels = [normalize(cell.get_text(" ", strip=True)).lower() for cell in header.find_all(["th", "td"], recursive=False)]
        if not labels:
            continue
        rows = []
        for row in table.select("tr"):
            if row is header:
                continue
            cells = row.find_all(["th", "td"], recursive=False)
            if len(cells) != len(labels):
                continue
            rows.append((row, dict(zip(labels, [normalize(cell.get_text(" ", strip=True)) for cell in cells]))))
        yield table, labels, rows


def field_value(values, pattern):
    matcher = re.compile(pattern, re.I) if isinstance(pattern, str) else pattern
    return next((text for name, text in values.items() if matcher.search(name)), "")


def donation_kind(text):
    text = text.lower()
    if "platelet" in text:
        return DonationType.PLATELETS
    if "plasma" in text:
        return DonationType.PLASMA
    if re.search(r"\b(?:whole blood|blood)\b", text):
        return DonationType.BLOOD
    return ""


def donation_history(html, metric=None):
    found = False
    results = []
    for table, labels, rows in table_rows(html):
        has_date = any(re.search(r"\bdate\b|^donated on$", label) for label in labels)
        has_type = any(re.search(r"\btype\b|^product$", label) for label in labels)
        metrics = {key for key, pattern in METRIC_COLUMNS.items() if any(pattern.search(label) for label in labels)}
        if metric and any(label in {"result", "value", "reading", "measurement"} for label in labels):
            metrics.add(metric)
        if not has_date or not (metrics or has_type and not metric):
            continue
        parsed = []
        for row, values in rows:
            day = parse_date(field_value(values, r"\bdate\b|^donated on$"))
            kind = donation_kind(field_value(values, r"\btype\b|^product$"))
            if not day:
                continue
            readings = {}
            for key in metrics:
                raw = field_value(values, METRIC_COLUMNS[key])
                if not raw and key == metric:
                    raw = field_value(values, r"^(?:result|value|reading|measurement)$")
                value = parse_metric(key, raw)
                if value is not None or MISSING.fullmatch(raw):
                    readings[key] = value
            source_id = row.get("data-donation-id", "")[:100]
            if readings or kind:
                parsed.append({"day": day, "kind": kind, "id": source_id, "readings": readings})
        if parsed:
            found = True
            results.extend(parsed)
        elif not rows and table.select_one("tbody"):
            found = True
    return found, results


def parse_start(raw, time, zone):
    raw = normalize(raw)
    try:
        result = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if result.tzinfo is not None:
            return result
    except ValueError:
        pass
    day = parse_date(raw)
    if not day:
        return None
    match = re.search(r"\b(\d{1,2}:\d{2})(?::\d{2})?\s*(a\.?m\.?|p\.?m\.?)?\b", time or raw, re.I)
    if not match:
        return None
    try:
        clock = match[1]
        if match[2]:
            clock += " " + match[2].upper().replace(".", "")
            parsed = datetime.strptime(clock, "%I:%M %p").time()
        else:
            parsed = datetime.strptime(clock, "%H:%M").time()
        local = datetime.combine(day, parsed, zone)
        if local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset():
            return None
        return local
    except ValueError:
        return None


def appointment_history(html, default_zone):
    document = BeautifulSoup(html, "html.parser")
    data = []
    valid = False
    for _, labels, rows in table_rows(html, document):
        if not any(re.search(r"\bdate\b|^start", label) for label in labels):
            continue
        if not any(re.search(r"location|centre|clinic|appointment", label) for label in labels):
            continue
        valid = True
        for row, values in rows:
            start = row.select_one("time[datetime]")
            date_text = (start.get("datetime") if start else "") or field_value(values, r"\bdate\b|^start")
            clock = field_value(values, r"^time$|start time")
            name = field_value(values, r"time zone|timezone") or default_zone
            try:
                zone = ZoneInfo(name)
            except (ValueError, ZoneInfoNotFoundError):
                continue
            when = parse_start(date_text, clock, zone)
            kind = donation_kind(field_value(values, r"\btype\b|^product$|^appointment$"))
            if not when:
                continue
            status = field_value(values, r"^status$").lower()
            data.append({
                "id": row.get("data-appointment-id", "")[:100],
                "starts_at": when, "timezone": name, "kind": kind,
                "location": field_value(values, r"location|centre|clinic|address")[:250],
                "status": "cancelled" if re.search(r"cancel(?:l)?ed", status) else "scheduled",
            })
    empty = bool(re.search(
        r"\b(?:you have no|you do not have any|no upcoming) (?:upcoming )?appointments\b",
        normalize(document.get_text(" ", strip=True)), re.I,
    ))
    return valid or empty, data, empty and not any(row["status"] == "scheduled" for row in data)


def allowed_cbs_url(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname in {"myaccount.blood.ca", "www.blood.ca", "blood.ca"} and parts.port in (None, 443)
