import re
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


TIMESTAMP_PATTERNS = (
    re.compile(r"(?P<ts>\d{4}-\d\d-\d\d[T ][0-9:.+-]+Z?)"),
    re.compile(r"(?P<ts>\d{2}/\d{2}/\d{4} \d\d:\d\d:\d\d)"),
    re.compile(r"(?P<ts>[A-Z][a-z]{2}\s+[ 0-9]\d \d\d:\d\d:\d\d)"),
)


def parse_log_line(line: str, file_name: str, source: str = "LIVE_OPENPBS", line_number: int | None = None) -> dict | None:
    text = line.rstrip("\r\n")
    if not text.strip():
        return None
    timestamp = None
    for pattern in TIMESTAMP_PATTERNS:
        match = pattern.search(text)
        if match:
            raw = match.group("ts")
            for fmt in (None, "%m/%d/%Y %H:%M:%S", "%b %d %H:%M:%S"):
                try:
                    timestamp = datetime.fromisoformat(raw.replace("Z", "+00:00")) if fmt is None else datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
                    if timestamp.tzinfo is None:
                        timestamp = timestamp.replace(tzinfo=timezone.utc)
                    break
                except ValueError:
                    continue
            if timestamp:
                break
    lower = text.lower()
    severity = "error" if re.search(r"\b(error|fatal|critical|failed|failure)\b", lower) else (
        "warning" if re.search(r"\b(warn|warning)\b", lower) else (
            "info" if re.search(r"\b(info|started|exited|queued|running|terminated|modified)\b", lower) else "unknown"
        )
    )
    job = re.search(
        r"\b(?:job(?:\s+id)?|req(?:_id)?)\s*[=: ]+\s*(\d+(?:\.[A-Za-z0-9_.-]+)?)",
        text,
        re.I,
    )
    if not job:
        job = re.search(
r"(?<![\w])(\d+(?:\[[^\]]*\])?\.[A-Za-z0-9_.-]+)(?![\w])",
            text,
        )
    return {
        "file_name": Path(file_name).name,
        "timestamp": timestamp,
        "severity": severity,
        "event": text,
        "job_id": job.group(1) if job else None,
        "source": source,
        "fingerprint": hashlib.sha256(
            f"{source}\0{Path(file_name).resolve()}\0{line_number}\0{text}".encode()
        ).hexdigest(),
    }


def iter_log_file(path: str, source: str = "LIVE_OPENPBS") -> Iterator[dict]:
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8", errors="replace") as stream:
        for line_number, line in enumerate(stream, start=1):
            parsed = parse_log_line(line, str(file_path), source, line_number)
            if parsed:
                yield parsed
