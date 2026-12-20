# In-memory sessions: one per uploaded file. They expire after SESSION_TTL without use
# so the server memory does not grow without limit.
import time
import uuid

SESSION_TTL = 2 * 60 * 60  # seconds
SESSIONS = {}

def purge_expired_sessions():
    now = time.monotonic()
    # list() copies the keys: other requests can create sessions while this loops
    for session_id, session in list(SESSIONS.items()):
        if now - session["last_used"] > SESSION_TTL:
            SESSIONS.pop(session_id, None)

def adopt_sessions(old_owner, new_owner):
    """Moves the files from one owner to another: on login, what was uploaded as a guest goes to the account."""
    for session in list(SESSIONS.values()):
        if session["owner_id"] == old_owner:
            session["owner_id"] = new_owner

def create_session(df, schema, owner_id, filename=""):
    purge_expired_sessions()
    session_id = str(uuid.uuid4())
    SESSIONS[session_id] = {
        "last_used": time.monotonic(),
        "df": df,
        "df_original": df.copy(),
        "schema": schema,
        "report_name": "",
        "filename": filename,
        "clean_report": None,
        "owner_id": owner_id
    }
    return session_id

def _get_session(session_id: str, owner_id: str):
    # Another user cannot see the session even if they know its id
    session = SESSIONS.get(session_id)
    if not session or session["owner_id"] != owner_id:
        return None
    if time.monotonic() - session["last_used"] > SESSION_TTL:
        SESSIONS.pop(session_id, None)
        return None
    session["last_used"] = time.monotonic()
    return session

def get_session_df(session_id: str, owner_id: str):
    session = _get_session(session_id, owner_id)
    if not session:
        return None
    return session["df"]

def update_session_df(session_id, owner_id, df):
    session = _get_session(session_id, owner_id)
    if session:
        session["df"] = df

def set_session_mapped_df(session_id, owner_id, df):
    # Stored separately so cleaning again (e.g. on reload) starts from the uncleaned data
    session = _get_session(session_id, owner_id)
    if session:
        session["df_mapped"] = df
        session["df"] = df

def set_session_mapping(session_id, owner_id, mapping):
    # {field: column} chosen in /map: when mapping again, the same choice is shown
    session = _get_session(session_id, owner_id)
    if session:
        session["mapping"] = mapping

def get_session_mapping(session_id: str, owner_id: str):
    session = _get_session(session_id, owner_id)
    return session.get("mapping") if session else None

def get_session_mapped_df(session_id: str, owner_id: str):
    session = _get_session(session_id, owner_id)
    if not session:
        return None
    return session.get("df_mapped", session["df"])

def claim_once(session_id, owner_id, key) -> bool:
    """True only the first time for each key: processing again (e.g. on reload)
    does not add to the stats again nor repeat the report in the history."""
    session = _get_session(session_id, owner_id)
    if not session or session.get(key):
        return False
    session[key] = True
    return True

def set_session_clean_report(session_id, owner_id, report):
    session = _get_session(session_id, owner_id)
    if session:
        session["clean_report"] = report

def get_session_clean_report(session_id: str, owner_id: str):
    session = _get_session(session_id, owner_id)
    return session["clean_report"] if session else None

def get_session_filename(session_id: str, owner_id: str):
    session = _get_session(session_id, owner_id)
    return session["filename"] if session else ""

def get_session_original_df(session_id: str, owner_id: str):
    session = _get_session(session_id, owner_id)
    if not session:
        return None
    return session["df_original"]

def set_session_report_name(session_id, owner_id, report_name):
    session = _get_session(session_id, owner_id)
    if session:
        session["report_name"] = report_name

def get_session_report_name(session_id: str, owner_id: str):
    session = _get_session(session_id, owner_id)
    if not session:
        return ""
    return session["report_name"]
