"""Bounded failure history; issue text is display data, not executable state."""

from datetime import datetime, timezone
import hashlib
import json
import os
import re

CURRENT_BEGIN = "<!-- nix-opendeck-current-diagnostics-begin -->"
CURRENT_END = "<!-- nix-opendeck-current-diagnostics-end -->"
ENTRY_BEGIN = "<!-- nix-opendeck-history-entry-begin -->"
ENTRY_END = "<!-- nix-opendeck-history-entry-end -->"
FINGERPRINT = re.compile(
    r"<!-- nix-opendeck-package-update-failures:([0-9a-f]{64}) -->"
)
MAX_HISTORY_ENTRIES = 10
MAX_HISTORY_CHARS = 22000


def normalise(text):
    """Remove known volatile locations, not package names or error details."""
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", str(text))
    text = re.sub(r"/nix/store/[0-9a-z]{32}-", "/nix/store/<hash>-", text)
    text = re.sub(r"/(?:home|Users)/runner/work/_temp(?=/|$)", "$RUNNER_TEMP", text)
    text = re.sub(
        r"/(?:private/)?tmp/nix-build-([^/\n]+?)-[0-9]+(?=/|$)",
        r"/tmp/nix-build-\1-<id>",
        text,
    )
    return text.replace("\r\n", "\n")


def fingerprint(state):
    diagnostics = [
        {
            key: normalise(item.get(key, ""))
            for key in ("label", "system", "phase", "error", "excerpt")
        }
        for item in state.get("failureDiagnostics", [])
    ]
    payload = {
        "failures": sorted(normalise(e) for e in state["packageFailures"]),
        "diagnostics": sorted(diagnostics, key=lambda d: json.dumps(d, sort_keys=True)),
        "packages": sorted(state["failedPackages"]),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def blocks(body, begin, end):
    """Read exact machine-owned delimiters. Reject a malformed history."""
    starts = len(re.findall(r"(?m)^" + re.escape(begin) + r"$", body))
    ends = len(re.findall(r"(?m)^" + re.escape(end) + r"$", body))
    values = re.findall(
        r"(?ms)^" + re.escape(begin) + r"\n(.*?)\n" + re.escape(end) + r"$", body
    )
    if starts != ends or starts != len(values):
        raise ValueError("Malformed failure history delimiters")
    return values


def history(previous_body, current_fingerprint):
    if not previous_body:
        return []
    marker = FINGERPRINT.fullmatch(previous_body.splitlines()[0])
    current = blocks(previous_body, CURRENT_BEGIN, CURRENT_END)
    entries = blocks(previous_body, ENTRY_BEGIN, ENTRY_END)
    if marker is None or len(current) != 1:
        raise ValueError("Unrecognised failure issue history")
    if marker[1] != current_fingerprint:
        entries.insert(0, current[0])
    kept = []
    remaining = MAX_HISTORY_CHARS
    for entry in entries[:MAX_HISTORY_ENTRIES]:
        size = len(entry) + len(ENTRY_BEGIN) + len(ENTRY_END) + 12
        if size > remaining:
            break
        kept.append(entry)
        remaining -= size
    return kept


def render_history(entries):
    if not entries:
        return []
    rows = [
        "",
        "<details>",
        f"<summary>Previous failures ({len(entries)})</summary>",
        "",
    ]
    for i, entry in enumerate(entries):
        if i:
            rows += ["", "---", ""]
        rows += [ENTRY_BEGIN, entry, ENTRY_END]
    return rows + ["", "</details>", ""]


def recorded_at():
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    revision = os.getenv("BASE_SHA", os.getenv("GITHUB_SHA", ""))
    text = f"Recorded {stamp}"
    if re.fullmatch(r"[0-9a-f]{40}", revision):
        text += f" · Source revision `{revision}`"
    return text
