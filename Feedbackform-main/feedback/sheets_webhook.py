
import json
import urllib.request
from django.conf import settings


def push_rows_to_sheet(rows):
    """
    rows: list[list] (same shape as your sheet columns)
    """
    url = getattr(settings, "GOOGLE_SHEET_WEBHOOK_URL", "")
    if not url:
        return

    payload = json.dumps({"rows": rows}).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=10) as resp:
        resp.read()
