import io
import logging
import os
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pandas as pd
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from models.payloads import ColumnMappingPayload
from routers.api import router as api_router
from routers.auth import ACCESS_COOKIE, REFRESH_COOKIE, clear_session_cookies, set_session_cookies
from routers.auth import router as auth_router
from routers.pages import router as pages_router
from services.account import AccountError, access_methods, change_password, delete_account, has_password
from services.analyzer import analyze_sales_data
from services.auto_mapping import auto_map_columns
from services.cleaner import clean_sales_data
from services.column_validator import detect_sales_columns, validate_sales_file
from services.i18n import DEFAULT_LANGUAGE, LANG_COOKIE, LANGUAGES, set_language, tr
from services.mapping import apply_column_mapping
from services.monthly_quota import QuotaExceeded, claim_file, get_usage
from services.pdf_report import build_sales_report_pdf, report_slug
from services.report_history import HistoryUnavailable, get_report_pdf, list_reports, save_report
from services.schema import ALL_FIELDS, SALES_SCHEMA
from services.sessions import (
    SESSION_TTL,
    adopt_sessions,
    claim_once,
    create_session,
    get_session_clean_report,
    get_session_df,
    get_session_filename,
    get_session_mapped_df,
    get_session_mapping,
    get_session_original_df,
    get_session_report_name,
    set_session_clean_report,
    set_session_mapped_df,
    set_session_mapping,
    set_session_report_name,
    update_session_df,
)
from services.supabase_auth import AuthError, get_user, refresh_session
from services.templating import templates
from services.user_stats import StatsUnavailable, get_stats, record_activity

# Log level comes from the LOG_LEVEL variable (DEBUG shows the detail of every cleaning run)
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("data_cleaner")

app = FastAPI()
app.include_router(api_router, prefix="/api")
app.mount("/static", StaticFiles(directory="static"), name="static")
app.include_router(pages_router)
app.include_router(auth_router)


# =========================
# OPTIONAL LOGIN
# =========================
# Without an account the whole flow (upload -> map -> process -> report -> downloads) works as a guest.
# With an account, stats and the report history of the dashboard are saved as well.

PUBLIC_PATHS = ("/login", "/signup", "/forgot-password", "/about", "/api/health")
PUBLIC_PREFIXES = ("/static/", "/auth/", "/lang/")
# What a guest can use; the dashboard and the account page ask for a login
GUEST_PATHS = ("/", "/api/upload", "/api/demo")
GUEST_PREFIXES = ("/map/", "/clean/", "/export/", "/export-pdf/",
                  "/api/map-columns/", "/api/clean-data/", "/api/analyze/")
GUEST_COOKIE = "guest_id"


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def is_guest_allowed(path: str) -> bool:
    return path in GUEST_PATHS or path.startswith(GUEST_PREFIXES)


def valid_guest_id(value) -> bool:
    try:
        return uuid.UUID(hex=value).hex == value
    except (TypeError, ValueError):
        return False


@app.middleware("http")
async def require_login(request: Request, call_next):
    # Interface language: set once per request so tr() works anywhere (routes, services, templates)
    lang = request.cookies.get(LANG_COOKIE)
    lang = lang if lang in LANGUAGES else DEFAULT_LANGUAGE
    set_language(lang)
    request.state.lang = lang

    access_token = request.cookies.get(ACCESS_COOKIE)
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    user = await run_in_threadpool(get_user, access_token) if access_token else None

    # The access token lasts ~1 hour: when it expires, it is renewed with the refresh token
    new_session = None
    if user is None and refresh_token:
        try:
            new_session = await run_in_threadpool(refresh_session, refresh_token)
            user = new_session["user"]
            access_token = new_session["access_token"]
        except AuthError:
            pass

    request.state.user = user
    request.state.access_token = access_token if user else None

    # Guest: a random id in a cookie identifies their files (the in-memory sessions)
    guest_id = request.cookies.get(GUEST_COOKIE)
    guest_id = guest_id if valid_guest_id(guest_id) else None
    new_guest = False
    if user is None and guest_id is None and is_guest_allowed(request.url.path):
        guest_id, new_guest = uuid.uuid4().hex, True
    request.state.guest_id = guest_id

    # On login, the files uploaded as a guest move to the account
    adopted = False
    if user and guest_id:
        adopt_sessions(f"guest:{guest_id}", user["id"])
        adopted = True

    if user is None and not is_public(request.url.path) and not is_guest_allowed(request.url.path):
        if request.url.path.startswith("/api/"):
            response = JSONResponse({"detail": tr("Your session expired. Sign in again.")}, status_code=401)
        else:
            target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            response = RedirectResponse(f"/login?next={quote(target)}", status_code=303)
        if access_token or refresh_token:
            clear_session_cookies(response)
        return response

    response = await call_next(request)
    secure = request.url.scheme == "https"
    if new_session:
        set_session_cookies(response, new_session, secure)
    elif user is None and (access_token or refresh_token):
        # Expired or invalid tokens on a guest page: they are cleared
        clear_session_cookies(response)
    if new_guest:
        response.set_cookie(GUEST_COOKIE, guest_id, max_age=SESSION_TTL,
                            httponly=True, samesite="lax", secure=secure, path="/")
    if adopted:
        response.delete_cookie(GUEST_COOKIE, path="/")
    return response


def current_user_id(request: Request) -> str:
    """Owner of the uploaded files: the signed-in user or the guest of this cookie."""
    if request.state.user:
        return request.state.user["id"]
    return f"guest:{request.state.guest_id}"


def is_logged_in(request: Request) -> bool:
    return request.state.user is not None


def monthly_usage(request: Request):
    return get_usage(request.state.user, request.state.access_token, request.state.guest_id)


@app.get("/api/health")
def health():
    return {"status": "ok"}


# =========================
# UPLOAD
# =========================
# Protects server memory: a bigger file would not fit in a small instance
MAX_UPLOAD_MB = 10


@app.post("/api/upload")
async def upload_file(request: Request, background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    if not file.filename.lower().endswith((".csv", ".xlsx")):
        raise HTTPException(400, tr("This file does not look like sales data. Upload an Excel or CSV file with your sales."))

    if file.size is not None and file.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, tr("The file is larger than {mb} MB. Upload a smaller one.", mb=MAX_UPLOAD_MB))

    try:
        if file.filename.lower().endswith(".csv"):
            df = pd.read_csv(file.file)
        else:
            df = pd.read_excel(file.file)
    except Exception as e:
        raise HTTPException(400, tr("Error reading file: {error}", error=e))

    return start_session(request, background_tasks, df, file.filename, count_quota=True)


# Sample data: a year of sales from 4 stores with typical errors, so the cleaning has something to show.
# It does not count toward the monthly limit: it is there to get to know the app.
# There is one copy per interface language (the Spanish one keeps Spanish column names and products).
DEMO_FILES = {
    "en": Path(__file__).resolve().parent / "static" / "demo_sales.csv",
    "es": Path(__file__).resolve().parent / "static" / "demo_sales_es.csv",
}


@app.post("/api/demo")
def demo_file(request: Request, background_tasks: BackgroundTasks):
    demo_path = DEMO_FILES[request.state.lang]
    df = pd.read_csv(demo_path)
    result = start_session(request, background_tasks, df, demo_path.name)
    set_session_report_name(result["session_id"], current_user_id(request), tr("Demo Stores"))
    return result


def start_session(request: Request, background_tasks: BackgroundTasks, df, filename, count_quota=False):
    """Checks that the file looks like sales data, counts it in the monthly limit and creates its session."""
    if df.empty:
        raise HTTPException(400, tr("The file is empty."))

    detected_columns = detect_sales_columns(df)
    validate_sales_file(df)

    # Not a sales file
    if len(detected_columns) == 0:
        raise HTTPException(
            status_code=400,
            detail=tr("No sales columns were detected. Make sure you upload a file with dates, products, quantities and prices.")
        )

    # It is counted after validating: a rejected file does not use up the quota
    if count_quota:
        try:
            claim_file(request.state.user, request.state.access_token, request.state.guest_id)
        except QuotaExceeded as e:
            raise HTTPException(429, e.message)

    session_id = create_session(df, SALES_SCHEMA, current_user_id(request), filename)
    # Stats only exist with an account; they are saved after responding so the user does not wait
    if is_logged_in(request):
        background_tasks.add_task(record_activity, request.state.access_token, files=1)

    return {
        "status": "ok",
        "session_id": session_id,
        "filename": filename,
        "rows": len(df),
        "detected_columns": detected_columns,
        "required_fields": SALES_SCHEMA["required"],
        "all_columns": list(df.columns),
    }


@app.get("/")
def upload_page(request: Request):
    return templates.TemplateResponse(request, "index.html", {"request": request, "usage": monthly_usage(request)})


# =========================
# USER DASHBOARD
# =========================
@app.get("/panel")
def panel_page(request: Request, ok: str = ""):
    notice = tr("Your password was changed successfully.") if ok == "password" else None
    return render_panel(request, password_notice=notice)


def render_panel(request: Request, status_code=200, **messages):
    user = request.state.user
    token = request.state.access_token
    try:
        stats = get_stats(token, user["id"])
    except StatsUnavailable:
        stats = None
    try:
        reports = list_reports(token)
    except HistoryUnavailable:
        reports = None

    return templates.TemplateResponse(
        request, "panel.html",
        {
            "request": request,
            "stats": stats,
            "reports": reports,
            "usage": monthly_usage(request),
            "last_sign_in_at": user.get("last_sign_in_at"),
            "member_since": user.get("created_at"),
            "access_methods": access_methods(user),
            "has_password": has_password(user),
            **messages,
        },
        status_code=status_code
    )


@app.post("/panel/password")
def panel_change_password(
    request: Request, current: str = Form(...), password: str = Form(...), confirm: str = Form(...)
):
    if not has_password(request.state.user):
        raise HTTPException(400, tr("Your account signs in with Google and has no password."))
    try:
        change_password(request.state.user, current, password, confirm)
    except AccountError as e:
        return render_panel(request, status_code=400, password_error=e.message)
    return RedirectResponse("/panel?ok=password#account", status_code=303)


@app.post("/panel/delete-account")
def panel_delete_account(request: Request, confirm_email: str = Form(...)):
    try:
        delete_account(request.state.user, request.state.access_token, confirm_email)
    except AccountError as e:
        return render_panel(request, status_code=400, delete_error=e.message)

    response = RedirectResponse("/login?deleted=1", status_code=303)
    clear_session_cookies(response)
    return response


@app.get("/panel/reports/{report_id}/pdf")
def panel_report_pdf(request: Request, report_id: str):
    result = get_report_pdf(request.state.access_token, report_id)
    if result is None:
        raise HTTPException(404, tr("We could not find the PDF of this report."))

    filename, pdf = result
    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# =========================
# PROCESS (CLEAN + ANALYZE)
# =========================
@app.get("/clean/{session_id}")
def clean_page(request: Request, session_id: str):
    # Expired (2 h unused), someone else's or nonexistent session: back to the upload with a notice
    if get_session_original_df(session_id, current_user_id(request)) is None:
        return RedirectResponse("/?expired=1", status_code=303)
    return templates.TemplateResponse(
        request, "clean.html",
        {
            "request": request,
            "session_id": session_id,
            "report_name": get_session_report_name(session_id, current_user_id(request))
        }
    )


# MAP COLUMNS
@app.post("/api/map-columns/{session_id}")
def map_columns(request: Request, session_id: str, payload: ColumnMappingPayload):
    owner_id = current_user_id(request)
    df = get_session_original_df(session_id, owner_id)

    if df is None:
        raise HTTPException(404, tr("Session not found."))

    mapped = apply_column_mapping(df, payload.mapping)
    set_session_mapped_df(session_id, owner_id, mapped)
    set_session_mapping(session_id, owner_id, {
        field: col for col, field in payload.mapping.items() if col in df.columns and field in ALL_FIELDS
    })
    set_session_report_name(session_id, owner_id, payload.report_name.strip())

    return {"status": "ok"}


@app.get("/map/{session_id}")
def map_page(request: Request, session_id: str):
    owner_id = current_user_id(request)
    df = get_session_original_df(session_id, owner_id)

    if df is None:
        return RedirectResponse("/?expired=1", status_code=303)

    auto_mapping = auto_map_columns(list(df.columns))
    # If it was already mapped (e.g. coming back from Process), show the choice, not the automatic one
    saved_mapping = get_session_mapping(session_id, owner_id)

    return templates.TemplateResponse(
        request, "map.html",
        {
            "request": request,
            "session_id": session_id,
            "required": SALES_SCHEMA["required"],
            "optional": SALES_SCHEMA["optional"],
            "labels": SALES_SCHEMA["labels"],
            "columns": list(df.columns),
            "auto_mapping": auto_mapping,
            "selected": saved_mapping if saved_mapping is not None else auto_mapping,
            "report_name": get_session_report_name(session_id, owner_id)
        }
    )


# CLEAN DATA
@app.post("/api/clean-data/{session_id}")
def clean_data(request: Request, session_id: str, background_tasks: BackgroundTasks):
    owner_id = current_user_id(request)
    df = get_session_mapped_df(session_id, owner_id)

    if df is None:
        raise HTTPException(404, tr("Invalid session."))

    df_clean, report = clean_sales_data(df, SALES_SCHEMA)
    update_session_df(session_id, owner_id, df_clean)
    set_session_clean_report(session_id, owner_id, report)

    if is_logged_in(request) and claim_once(session_id, owner_id, "stats_recorded"):
        background_tasks.add_task(
            record_activity, request.state.access_token,
            processed=report["rows_initial"], fixed=report["rows_fixed"], removed=report["rows_removed"]
        )

    return {
        "status": "ok",
        "report": report,
        "rows": len(df_clean),
        "preview": df_clean.head(10).to_dict(orient="records")
    }


# ANALYZE DATA
@app.post("/api/analyze/{session_id}")
def analyze_data(request: Request, session_id: str, background_tasks: BackgroundTasks):
    owner_id = current_user_id(request)
    df = get_session_df(session_id, owner_id)

    if df is None:
        raise HTTPException(404, tr("Invalid session."))

    result = analyze_sales_data(df)

    # First analysis of this file: it goes to the dashboard history together with its PDF
    clean_report = get_session_clean_report(session_id, owner_id)
    if clean_report and is_logged_in(request) and claim_once(session_id, owner_id, "report_saved"):
        background_tasks.add_task(
            save_report, request.state.access_token, owner_id,
            get_session_filename(session_id, owner_id), get_session_report_name(session_id, owner_id),
            clean_report, result
        )

    return {
        "status": "ok",
        "analysis": result
    }


# =========================
# EXPORTS
# =========================
@app.get("/export/{session_id}")
def export_data(request: Request, session_id: str):
    owner_id = current_user_id(request)
    df = get_session_df(session_id, owner_id)

    if df is None:
        raise HTTPException(404, tr("Session not found."))

    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    buffer.seek(0)

    slug = report_slug(get_session_report_name(session_id, owner_id))
    filename = f"{slug}_data_{date.today()}.csv" if slug else f"clean_data_{date.today()}.csv"

    return StreamingResponse(
        buffer,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.get("/export-pdf/{session_id}")
def export_pdf(request: Request, session_id: str):
    owner_id = current_user_id(request)
    df = get_session_df(session_id, owner_id)

    if df is None:
        raise HTTPException(404, tr("Session not found."))

    # The date is only a datetime once the data has been cleaned
    if "date" not in df.columns or not pd.api.types.is_datetime64_any_dtype(df["date"]):
        raise HTTPException(409, tr("Process the file first to generate the PDF."))

    report_name = get_session_report_name(session_id, owner_id)
    pdf = build_sales_report_pdf(analyze_sales_data(df), report_name)

    slug = report_slug(report_name)
    filename = f"{slug}_report_{date.today()}.pdf" if slug else f"sales_report_{date.today()}.pdf"

    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


if __name__ == "__main__":
    import uvicorn
    log.info("Open http://127.0.0.1:8000 in your browser")
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
