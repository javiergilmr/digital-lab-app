# User account in "My dashboard": sign-in method, password change and account deletion

import logging

from services.i18n import tr
from services.report_history import BUCKET
from services.supabase_auth import (
    AuthError, forget_token, rest_call, sign_in, sign_out, storage_list, storage_remove, update_password
)

log = logging.getLogger(__name__)

PROVIDER_LABELS = {"email": "Email and password", "google": "Google"}


class AccountError(Exception):
    def __init__(self, message):
        self.message = message
        super().__init__(message)


def access_methods(user):
    """How the user signs in: ["email"], ["google"] or both."""
    meta = user.get("app_metadata") or {}
    providers = meta.get("providers") or ([meta["provider"]] if meta.get("provider") else [])
    return [{"id": p, "label": tr(PROVIDER_LABELS.get(p, p.capitalize()))} for p in providers]


def has_password(user):
    return any(m["id"] == "email" for m in access_methods(user))


def change_password(user, current, new, confirm):
    if new != confirm:
        raise AccountError(tr("The new passwords do not match."))
    if new == current:
        raise AccountError(tr("The new password must be different from the current one."))

    # The current password is confirmed by signing in with it: this way a third party with
    # the session open cannot change it. That extra session is closed when done.
    try:
        session = sign_in(user["email"], current)
    except AuthError as e:
        if e.code == "invalid_credentials":
            raise AccountError(tr("The current password is not correct.")) from None
        raise AccountError(e.message) from None

    try:
        update_password(session["access_token"], new)
    except AuthError as e:
        raise AccountError(e.message) from None
    finally:
        sign_out(session["access_token"])


def delete_account(user, access_token, confirm_email):
    """Deletes the user's PDFs and then their account (stats and history are deleted in cascade)."""
    if confirm_email.strip().lower() != user["email"].lower():
        raise AccountError(tr("Type your email exactly as shown to confirm."))

    try:
        files = storage_list(BUCKET, user["id"], access_token)
        if files:
            storage_remove(BUCKET, [f"{user['id']}/{f['name']}" for f in files], access_token)
    except AuthError as e:
        # Without a bucket (reports.sql not run) there are no PDFs to delete; any other error stops everything
        if "bucket not found" not in f"{e.code} {e.detail}".lower():
            log.warning(f"Could not delete the user's PDFs: {e}")
            raise AccountError(tr("We could not delete your saved reports. Try again.")) from None

    try:
        rest_call("POST", "/rpc/delete_my_account", {}, token=access_token)
    except AuthError as e:
        log.warning(f"Could not delete the account: {e}")
        raise AccountError(tr("We could not delete your account. Try again later.")) from None

    forget_token(access_token)
