"""FastAPI application: thin handlers, one error envelope, exact API contract."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import auth, db, llm, pdf_utils, rag, seed
from .config import settings

logger = logging.getLogger(__name__)

HTTP_CODES = {
    400: "INVALID_INPUT",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
}
TASK_KEYS = ("completed", "in_progress", "pending")
EXPOSED_HEADERS = ["X-Report-Id", "X-LLM-Mode", "X-Session-Id"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    seed.seed_demo_data()
    yield


app = FastAPI(title="Work Report Analyzer API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=EXPOSED_HEADERS,
)


# --------------------------------------------------------------------------- errors


def bad_request(message: str) -> HTTPException:
    return HTTPException(status_code=400, detail={"error": message, "code": "INVALID_INPUT"})


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict) and "error" in detail:
        return JSONResponse(detail, status_code=exc.status_code)
    return JSONResponse(
        {"error": str(detail), "code": HTTP_CODES.get(exc.status_code, "HTTP_ERROR")},
        status_code=exc.status_code,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        {"error": "Malformed request body.", "code": "INVALID_INPUT"}, status_code=400
    )


@app.exception_handler(llm.LLMUnavailable)
async def llm_unavailable_handler(request: Request, exc: llm.LLMUnavailable) -> JSONResponse:
    logger.warning("LLM unavailable: %s", exc)
    return JSONResponse(
        {"error": "The language model is currently unavailable. Try again shortly.",
         "code": "LLM_UNAVAILABLE"},
        status_code=503,
    )


@app.exception_handler(llm.LLMInvalidOutput)
async def llm_invalid_handler(request: Request, exc: llm.LLMInvalidOutput) -> JSONResponse:
    logger.warning("LLM invalid output: %s", exc)
    return JSONResponse(
        {"error": "The language model returned an unreadable response. Try again.",
         "code": "LLM_INVALID_RESPONSE"},
        status_code=502,
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        {"error": "Internal server error.", "code": "INTERNAL_ERROR"}, status_code=500
    )


# --------------------------------------------------------------------------- helpers


async def read_json_object(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise bad_request("Request body must be valid JSON.") from exc
    if not isinstance(payload, dict):
        raise bad_request("Request body must be a JSON object.")
    return payload


def validated_report_text(value: Any) -> str:
    if not isinstance(value, str):
        raise bad_request("Field 'report_text' must be a string.")
    if not value.strip():
        raise bad_request("Field 'report_text' must not be empty.")
    if len(value) > settings.max_report_chars:
        raise bad_request(
            f"Field 'report_text' must be at most {settings.max_report_chars:,} characters."
        )
    return value.strip()


def persist_analysis(
    *,
    analysis: dict[str, Any],
    mode: str,
    report_text: str,
    scope: dict[str, Any],
    source_type: str = "text",
    source_filename: str | None = None,
) -> JSONResponse:
    session = None
    if scope["role"] == "guest":
        session = scope["session_id"] or auth.new_session_id()
    report_id = db.save_report(
        user_id=scope["user_id"],
        session_id=session,
        report_text=report_text,
        analysis=analysis,
        llm_mode=mode,
        source_type=source_type,
        source_filename=source_filename,
    )
    rag.index_report(report_id, {**analysis, "report_text": report_text})
    headers = {"X-Report-Id": str(report_id), "X-LLM-Mode": mode}
    if session:
        headers["X-Session-Id"] = session
    return JSONResponse(content=analysis, headers=headers)


def summarize(reports: list[dict[str, Any]]) -> dict[str, Any]:
    total_tasks = sum(len(report[key]) for report in reports for key in TASK_KEYS)
    completed = sum(len(report["completed"]) for report in reports)
    return {
        "total_reports": len(reports),
        "reports_with_blockers": sum(1 for report in reports if report["blockers"]),
        "total_blockers": sum(len(report["blockers"]) for report in reports),
        "completion_rate": round(completed / total_tasks, 3) if total_tasks else 0.0,
    }


# --------------------------------------------------------------------------- analyze


@app.post("/api/analyze")
async def analyze(request: Request) -> JSONResponse:
    scope = auth.resolve_scope(request)
    payload = await read_json_object(request)
    report_text = validated_report_text(payload.get("report_text"))
    analysis, mode = llm.analyze_report(report_text)
    return persist_analysis(
        analysis=analysis, mode=mode, report_text=report_text, scope=scope
    )


@app.post("/api/analyze/pdf")
async def analyze_pdf(
    request: Request, file: UploadFile = File(...)
) -> JSONResponse:
    scope = auth.resolve_scope(request)
    try:
        text = pdf_utils.extract_text(file.filename or "", await file.read())
    except pdf_utils.PdfValidationError as exc:
        raise bad_request(str(exc)) from exc
    analysis, mode = llm.analyze_report(text)
    return persist_analysis(
        analysis=analysis,
        mode=mode,
        report_text=text,
        scope=scope,
        source_type="pdf",
        source_filename=file.filename,
    )


@app.post("/api/extract-pdf")
async def extract_pdf(file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        text = pdf_utils.extract_text(file.filename or "", await file.read())
    except pdf_utils.PdfValidationError as exc:
        raise bad_request(str(exc)) from exc
    return {"filename": file.filename, "characters": len(text), "extracted_text": text}


# --------------------------------------------------------------------------- auth


@app.post("/api/auth/register")
async def register(request: Request) -> dict[str, Any]:
    payload = await read_json_object(request)
    name = payload.get("name")
    email = payload.get("email")
    password = payload.get("password")
    if not all(isinstance(value, str) for value in (name, email, password)):
        raise bad_request("Fields 'name', 'email' and 'password' must be strings.")
    auth.validate_registration(name, email, password)
    if db.get_user_by_email(email):
        raise HTTPException(
            status_code=409,
            detail={"error": "An account with that email already exists.",
                    "code": "EMAIL_TAKEN"},
        )
    user = db.create_user(name, email, auth.hash_password(password), "technician")
    return {
        "access_token": auth.create_access_token(user["id"], user["role"]),
        "token_type": "bearer",
        "user": db.user_summary(user),
    }


@app.post("/api/auth/login")
async def login(request: Request) -> dict[str, Any]:
    payload = await read_json_object(request)
    email = payload.get("email")
    password = payload.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        raise bad_request("Fields 'email' and 'password' must be strings.")
    user = db.get_user_by_email(email)
    if user is None or not auth.verify_password(password, user["password_hash"]):
        raise HTTPException(
            status_code=401,
            detail={"error": "Invalid email or password.", "code": "INVALID_CREDENTIALS"},
        )
    return {
        "access_token": auth.create_access_token(user["id"], user["role"]),
        "token_type": "bearer",
        "user": db.user_summary(user),
    }


@app.get("/api/auth/me")
async def me(user: dict[str, Any] = Depends(auth.require_user)) -> dict[str, Any]:
    return user


# --------------------------------------------------------------------------- reports


@app.get("/api/reports")
async def list_reports(request: Request) -> dict[str, Any]:
    scope = auth.resolve_scope(request)
    reports = db.list_reports(scope)
    for report in reports:
        report["can_delete"] = db.deletion_allowed(report, scope)
    return {"scope": scope["role"], "reports": reports, "summary": summarize(reports)}


@app.get("/api/reports/{report_id}")
async def report_detail(report_id: int, request: Request) -> dict[str, Any]:
    scope = auth.resolve_scope(request)
    report = db.get_report_text(report_id, scope)
    if report is None:
        raise HTTPException(
            status_code=404,
            detail={"error": "Report not found in your scope.", "code": "NOT_FOUND"},
        )
    report["can_delete"] = db.deletion_allowed(report, scope)
    return report


@app.delete("/api/reports/{report_id}")
async def remove_report(report_id: int, request: Request) -> dict[str, Any]:
    auth.require_user(request)
    scope = auth.resolve_scope(request)
    report = db.get_report_any(report_id)
    if report is None:
        raise HTTPException(
            status_code=404, detail={"error": "Report not found.", "code": "NOT_FOUND"}
        )
    if not db.deletion_allowed(report, scope):
        raise HTTPException(
            status_code=403,
            detail={"error": "You cannot delete this report.", "code": "FORBIDDEN"},
        )
    db.delete_report(report_id)
    return {"deleted": report_id}


@app.get("/api/admin/overview")
async def admin_overview(user: dict[str, Any] = Depends(auth.require_admin)) -> dict[str, Any]:
    return db.admin_overview()


# --------------------------------------------------------------------------- RAG


@app.post("/api/rag/chat")
async def rag_chat(request: Request) -> JSONResponse:
    scope = auth.resolve_scope(request)
    payload = await read_json_object(request)
    question = payload.get("question")
    if not isinstance(question, str) or not question.strip():
        raise bad_request("Field 'question' must be a non-empty string.")
    if len(question) > 2_000:
        raise bad_request("Field 'question' must be at most 2,000 characters.")

    if scope["role"] == "guest" and not scope["session_id"]:
        scope = {**scope, "session_id": auth.new_session_id()}

    result = rag.chat(scope, question.strip())
    headers = {"X-LLM-Mode": result["llm_mode"]}
    if scope["role"] == "guest" and scope["session_id"]:
        headers["X-Session-Id"] = scope["session_id"]
    return JSONResponse(content=result, headers=headers)


@app.get("/api/rag/history")
async def rag_history(request: Request) -> dict[str, Any]:
    scope = auth.resolve_scope(request)
    return {"messages": db.list_chat_messages(scope)}


@app.delete("/api/rag/history")
async def clear_rag_history(request: Request) -> dict[str, Any]:
    scope = auth.resolve_scope(request)
    return {"deleted": db.clear_chat_messages(scope)}


# --------------------------------------------------------------------------- health


@app.get("/api/health")
async def health() -> dict[str, Any]:
    database = "ok"
    reports_count = 0
    try:
        reports_count = db.report_count()
    except Exception:  # health must never raise
        logger.exception("Database health check failed")
        database = "error"
    return {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "llm_mode": settings.resolved_llm_mode,
        "provider": "gemini",
        "reports_count": reports_count,
    }
