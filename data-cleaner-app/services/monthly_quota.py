# Usage limit of the demo: 10 files per month, reset on day 1 (see supabase/monthly_usage.sql)
# With an account the counter lives in Supabase; without one, in memory per guest.
# The sample data does not count.

import logging
import threading
from datetime import datetime, timezone

from services.analyzer import month_name
from services.i18n import tr
from services.supabase_auth import AuthError, rest_call

log = logging.getLogger(__name__)

MONTHLY_FILES = 10


class QuotaExceeded(Exception):
    def __init__(self, message):
        self.message = message
        super().__init__(message)


def current_month():
    """First day of the month in UTC (the same one Supabase uses in monthly_usage.sql)."""
    return datetime.now(timezone.utc).date().replace(day=1)


def reset_text():
    month = current_month()
    reset = month.replace(year=month.year + 1, month=1) if month.month == 12 else month.replace(month=month.month + 1)
    return tr("{month} 1", month=month_name(reset.month))


def limit_message():
    return tr(
        "You reached the limit of {limit} files this month. It resets on {reset}. "
        "In the meantime you can try the sample data.",
        limit=MONTHLY_FILES, reset=reset_text(),
    )


# =========================
# WITH AN ACCOUNT (Supabase)
# =========================

def _account_used(access_token, user_id):
    """Files this month, or None if it could not be read (monthly_usage.sql not run, or no connection)."""
    try:
        rows = rest_call("GET", "/monthly_usage", token=access_token, query={
            "select": "files_uploaded",
            "user_id": f"eq.{user_id}",
            "month": f"eq.{current_month().isoformat()}",
        })
    except AuthError as e:
        log.warning(f"Could not read the monthly usage: {e}")
        return None
    return rows[0]["files_uploaded"] if rows else 0


def _account_claim(access_token):
    """Adds a file if there is room left (in a single operation, no race conditions). None if Supabase fails."""
    try:
        return bool(rest_call("POST", "/rpc/claim_monthly_file", {"max_files": MONTHLY_FILES}, token=access_token))
    except AuthError as e:
        log.warning(f"Could not add the file to the monthly usage: {e}")
        return None


# =========================
# GUESTS (memory)
# =========================
# It is lost when the server restarts: a reasonable brake for a demo, not a barrier.

_guest_usage = {}  # guest_id -> (month, files)
_guest_lock = threading.Lock()


def _guest_used(guest_id):
    month, used = _guest_usage.get(guest_id, (None, 0))
    return used if month == current_month() else 0


def _guest_claim(guest_id):
    with _guest_lock:
        used = _guest_used(guest_id)
        if used >= MONTHLY_FILES:
            return False
        # When the month changes, the old counters are discarded
        month = current_month()
        for key in [k for k, (m, _) in _guest_usage.items() if m != month]:
            del _guest_usage[key]
        _guest_usage[guest_id] = (month, used + 1)
        return True


# =========================
# API
# =========================

def get_usage(user, access_token, guest_id):
    """Usage this month to show on screen; used = None if it could not be read."""
    if user:
        used = _account_used(access_token, user["id"])
    else:
        used = _guest_used(guest_id) if guest_id else 0
    remaining = None if used is None else max(0, MONTHLY_FILES - used)
    return {
        "used": used,
        "limit": MONTHLY_FILES,
        "remaining": remaining,
        "pct": 0 if used is None else min(100, round(used / MONTHLY_FILES * 100)),
        "reset": reset_text(),
    }


def claim_file(user, access_token, guest_id):
    """Counts a file for the month or raises QuotaExceeded. If Supabase fails, it lets it through: it never blocks because of our own error."""
    claimed = _account_claim(access_token) if user else _guest_claim(guest_id)
    if claimed is False:
        raise QuotaExceeded(limit_message())
