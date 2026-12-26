"""FastAPI application for OfficeHours & LabSlot Tracker."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import Settings
from app.models import (
    BookingRecord,
    CancelBookingRequest,
    CreateBookingRequest,
    CreateSlotRequest,
    CreateUserRequest,
    HistoryEvent,
    LoginRequest,
    MarkAttendanceRequest,
    SessionInfo,
    SlotPublic,
    SlotRecord,
    UpdateSlotStatusRequest,
    UpdateUserStatusRequest,
    UserRecord,
)
from app.s3_store import S3JsonStore
from app.security import (
    SessionClaims,
    create_session_token,
    verify_csrf,
    verify_session_token,
)
from app.service import OfficeHoursService, ServiceError

BASE_DIR = Path(__file__).resolve().parent
SESSION_COOKIE_NAME = "oh_session"
CSRF_COOKIE_NAME = "oh_csrf"


@dataclass(frozen=True)
class AuthContext:
    user: UserRecord
    claims: SessionClaims
    auth_mode: str  # "cookie" or "bearer"


def create_app(
    *,
    settings: Settings | None = None,
    service: OfficeHoursService | None = None,
    store: S3JsonStore | None = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()
    if store is None:
        if service is not None:
            store = service.store
        else:
            store = S3JsonStore(
                cfg.s3_bucket_name or "unconfigured-local-bucket",
                region_name=cfg.aws_region,
                prefix=cfg.s3_prefix,
            )
    svc = service or OfficeHoursService(
        store,
        pbkdf2_iterations=cfg.pbkdf2_iterations,
    )

    api = FastAPI(
        title=cfg.app_name,
        version="1.0.0",
        description=(
            "Original COMP637 cloud web service managing office-hour and lab-slot "
            "bookings with capacity/overlap checks, server-clock cutoffs, PBKDF2-SHA256 "
            "auth on private Amazon S3, RBAC, and append-only booking history."
        ),
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    api.state.settings = cfg
    api.state.store = store
    api.state.service = svc

    api.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

    # ---------- Security headers & error handlers ----------

    @api.middleware("http")
    async def security_headers(request: Request, call_next: Callable):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @api.exception_handler(ServiceError)
    async def handle_service_error(_request: Request, exc: ServiceError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )

    @api.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError):
        errors = [
            {"field": ".".join(str(p) for p in err.get("loc", [])), "message": err.get("msg", "")}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request payload.", "errors": errors},
        )

    # ---------- Auth dependencies ----------

    def _extract_auth(
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> AuthContext:
        token: str | None = None
        auth_mode = "cookie"
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
            auth_mode = "bearer"
        else:
            token = request.cookies.get(SESSION_COOKIE_NAME)

        if not token:
            raise ServiceError(401, "Authentication required.")

        claims = verify_session_token(
            token, secret=cfg.session_secret, now=svc.now()
        )
        if claims is None:
            raise ServiceError(401, "Session is invalid or expired.")

        user = svc.get_user(claims.user_id)
        if not user.active:
            raise ServiceError(403, "User account is deactivated.")
        return AuthContext(user=user, claims=claims, auth_mode=auth_mode)

    def _optional_user(request: Request) -> UserRecord | None:
        try:
            ctx = _extract_auth(request, request.headers.get("authorization"))
            return ctx.user
        except ServiceError:
            return None

    def require_auth(ctx: AuthContext = Depends(_extract_auth)) -> AuthContext:
        return ctx

    def require_csrf(
        request: Request,
        ctx: AuthContext = Depends(_extract_auth),
    ) -> AuthContext:
        if ctx.auth_mode == "cookie":
            provided = request.headers.get("x-csrf-token")
            if not verify_csrf(ctx.claims.csrf_token, provided):
                raise ServiceError(403, "Invalid or missing CSRF token.")
        return ctx

    # ---------- Health endpoint ----------

    @api.get("/health", tags=["System"])
    def health():
        s3_ok = False
        try:
            s3_ok = store.check_bucket_access()
        except Exception:
            return JSONResponse(
                status_code=503,
                content={
                    "status": "degraded",
                    "service": "officehours-labslot-tracker",
                    "s3_reachable": False,
                    "server_time_utc": svc.now().isoformat(),
                },
            )
        return {
            "status": "ok",
            "service": "officehours-labslot-tracker",
            "s3_reachable": s3_ok,
            "server_time_utc": svc.now().isoformat(),
        }

    # ---------- HTML UI Routes ----------

    @api.get("/", response_class=HTMLResponse, include_in_schema=False)
    def root(request: Request):
        if _optional_user(request) is not None:
            return RedirectResponse(url="/dashboard", status_code=303)
        return RedirectResponse(url="/login", status_code=303)

    @api.get("/login", response_class=HTMLResponse, include_in_schema=False)
    def login_page(request: Request):
        if _optional_user(request) is not None:
            return RedirectResponse(url="/dashboard", status_code=303)
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"app_name": cfg.app_name},
        )

    @api.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard_page(request: Request):
        user = _optional_user(request)
        if user is None:
            return RedirectResponse(url="/login", status_code=303)
        return templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={
                "app_name": cfg.app_name,
                "user": user,
                "server_time_utc": svc.now().isoformat(),
            },
        )

    # ---------- Authentication API ----------

    @api.post("/api/auth/login", response_model=SessionInfo, tags=["Authentication"])
    def login_cookie(payload: LoginRequest, response: Response):
        user = svc.authenticate(payload.email, payload.password)
        token, claims = create_session_token(
            user_id=user.user_id,
            email=user.email,
            role=user.role,
            secret=cfg.session_secret,
            ttl_seconds=cfg.session_ttl_seconds,
            now=svc.now(),
        )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            secure=cfg.cookie_secure,
            samesite="lax",
            max_age=cfg.session_ttl_seconds,
            path="/",
        )
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=claims.csrf_token,
            httponly=False,
            secure=cfg.cookie_secure,
            samesite="lax",
            max_age=cfg.session_ttl_seconds,
            path="/",
        )
        return SessionInfo(
            user=user,
            csrf_token=claims.csrf_token,
            expires_at=claims.expires_dt,
        )

    @api.post("/api/auth/token", tags=["Authentication"])
    def issue_bearer_token(payload: LoginRequest):
        """Issue a signed Bearer token for CLI/curl or Swagger UI API testing."""
        user = svc.authenticate(payload.email, payload.password)
        token, claims = create_session_token(
            user_id=user.user_id,
            email=user.email,
            role=user.role,
            secret=cfg.session_secret,
            ttl_seconds=cfg.session_ttl_seconds,
            now=svc.now(),
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_at": claims.expires_dt.isoformat(),
            "user": user.model_dump(mode="json"),
        }

    @api.post("/api/auth/logout", tags=["Authentication"])
    def logout(response: Response):
        response.delete_cookie(SESSION_COOKIE_NAME, path="/")
        response.delete_cookie(CSRF_COOKIE_NAME, path="/")
        return {"status": "signed_out"}

    @api.get("/api/auth/me", response_model=SessionInfo, tags=["Authentication"])
    def auth_me(ctx: AuthContext = Depends(require_auth)):
        return SessionInfo(
            user=ctx.user,
            csrf_token=ctx.claims.csrf_token,
            expires_at=ctx.claims.expires_dt,
        )

    # ---------- Admin Users API ----------

    @api.get("/api/users", response_model=list[UserRecord], tags=["Users (Admin)"])
    def list_users(ctx: AuthContext = Depends(require_auth)):
        return svc.list_users(ctx.user)

    @api.post(
        "/api/users",
        response_model=UserRecord,
        status_code=201,
        tags=["Users (Admin)"],
    )
    def create_user(
        payload: CreateUserRequest,
        ctx: AuthContext = Depends(require_csrf),
    ):
        return svc.create_user(payload, actor=ctx.user)

    @api.patch(
        "/api/users/{user_id}/status",
        response_model=UserRecord,
        tags=["Users (Admin)"],
    )
    def update_user_status(
        user_id: str,
        payload: UpdateUserStatusRequest,
        ctx: AuthContext = Depends(require_csrf),
    ):
        return svc.set_user_active(user_id, payload.active, ctx.user)

    # ---------- Slots API ----------

    @api.get("/api/slots", response_model=list[SlotPublic], tags=["Slots"])
    def list_slots(ctx: AuthContext = Depends(require_auth)):
        return svc.list_slots(ctx.user)

    @api.post(
        "/api/slots",
        response_model=SlotRecord,
        status_code=201,
        tags=["Slots"],
    )
    def create_slot(
        payload: CreateSlotRequest,
        ctx: AuthContext = Depends(require_csrf),
    ):
        return svc.create_slot(payload, ctx.user)

    @api.patch(
        "/api/slots/{slot_id}/status",
        response_model=SlotRecord,
        tags=["Slots"],
    )
    def update_slot_status(
        slot_id: str,
        payload: UpdateSlotStatusRequest,
        ctx: AuthContext = Depends(require_csrf),
    ):
        return svc.set_slot_open(slot_id, payload.is_open, ctx.user)

    # ---------- Bookings API ----------

    @api.get("/api/bookings", response_model=list[BookingRecord], tags=["Bookings"])
    def list_bookings(
        slot_id: str | None = Query(default=None),
        ctx: AuthContext = Depends(require_auth),
    ):
        return svc.list_bookings(ctx.user, slot_id=slot_id)

    @api.get(
        "/api/bookings/{booking_id}",
        response_model=BookingRecord,
        tags=["Bookings"],
    )
    def get_booking(booking_id: str, ctx: AuthContext = Depends(require_auth)):
        return svc.get_booking(booking_id, ctx.user)

    @api.post(
        "/api/bookings",
        response_model=BookingRecord,
        status_code=201,
        tags=["Bookings"],
    )
    def create_booking(
        payload: CreateBookingRequest,
        ctx: AuthContext = Depends(require_csrf),
    ):
        return svc.book_slot(payload, ctx.user)

    @api.post(
        "/api/bookings/{booking_id}/cancel",
        response_model=BookingRecord,
        tags=["Bookings"],
    )
    def cancel_booking(
        booking_id: str,
        payload: CancelBookingRequest,
        ctx: AuthContext = Depends(require_csrf),
    ):
        return svc.cancel_booking(booking_id, payload, ctx.user)

    @api.post(
        "/api/bookings/{booking_id}/attendance",
        response_model=BookingRecord,
        tags=["Bookings"],
    )
    def mark_attendance(
        booking_id: str,
        payload: MarkAttendanceRequest,
        ctx: AuthContext = Depends(require_csrf),
    ):
        return svc.mark_attendance(booking_id, payload, ctx.user)

    # ---------- Append-Only History API ----------

    @api.get("/api/history", response_model=list[HistoryEvent], tags=["History"])
    def list_history(
        booking_id: str | None = Query(default=None),
        slot_id: str | None = Query(default=None),
        ctx: AuthContext = Depends(require_auth),
    ):
        return svc.list_history(ctx.user, booking_id=booking_id, slot_id=slot_id)

    return api


app = create_app()
