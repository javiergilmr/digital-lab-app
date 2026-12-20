# Stats of the user dashboard: saved in the Supabase user_stats table (see supabase/user_stats.sql)

import logging

from services.supabase_auth import AuthError, rest_call

log = logging.getLogger(__name__)

EMPTY_STATS = {
    "files_uploaded": 0,
    "rows_processed": 0,
    "rows_fixed": 0,
    "rows_removed": 0,
}


class StatsUnavailable(Exception):
    pass


def record_activity(access_token, files=0, processed=0, fixed=0, removed=0):
    """Adds activity to the token's user. If it fails it only logs a warning: it never blocks the user."""
    try:
        rest_call("POST", "/rpc/record_activity", {
            "files": int(files),
            "processed": int(processed),
            "fixed": int(fixed),
            "removed": int(removed),
        }, token=access_token)
    except AuthError as e:
        log.warning(f"Could not save the user stats: {e}")


def get_stats(access_token, user_id):
    """The user's stats; if there is no activity yet, everything is 0."""
    try:
        rows = rest_call("GET", "/user_stats", token=access_token, query={
            "select": "files_uploaded,rows_processed,rows_fixed,rows_removed",
            "user_id": f"eq.{user_id}",
        })
    except AuthError as e:
        log.warning(f"Could not read the user stats: {e}")
        raise StatsUnavailable() from None

    return {**EMPTY_STATS, **(rows[0] if rows else {})}
