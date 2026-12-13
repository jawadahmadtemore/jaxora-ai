"""V2 Stage 1 REST API (/api/v1): web auth, RBAC, API keys, chat + SSE,
conversations, memory, tasks, usage/quotas, admin. Telegram bot unchanged."""
from __future__ import annotations

import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt as pyjwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from app.ai.embeddings import EmbeddingProvider, encode_vector
from app.ai.router import ModelNotAllowed, ModelRouter, ProviderUnavailable
from app.api.stage2 import build_stage2_router
from app.api.stage4 import build_stage4_router
from app.integrations.webhooks import fire_event
from app.core.emailer import EmailNotConfigured, send_email
from app.core.redis_client import RateLimitBackend
from app.database.models import (API_KEY_SCOPES, LANGUAGES, PLANS, ROLES,
                                 AgentRun, AgentStep, ApiKey, ApprovalRequest,
                                 AuditLog, Document, DocumentChunk, EmailToken,
                                 FeatureFlag,
                                 Integration, Invoice, OAuthState, RefreshToken,
                                 Subscription, UsageRecord, UserWebhook,
                                 WebConversation, WebMemory, WebMessage,
                                 WebTask, WebUser, WebhookDelivery, utcnow)
from app.integrations import google as google_svc
from app.integrations.crypto import EncryptionNotConfigured
from app.security import mfa as mfa_svc
from app.security.web import (create_access_token, decode_access_token,
                              hash_password, new_api_key, new_refresh_token,
                              password_policy_error, sha256_hex,
                              verify_password)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEFAULT_FLAGS = [("web_chat", True, "Web chat API"),
                 ("registration", True, "New web registrations"),
                 ("api_keys", True, "Developer API keys")]


# ---------- schemas ----------
class RegisterIn(BaseModel):
    email: str
    password: str
    display_name: str | None = None
    language: str = "en"


class LoginIn(BaseModel):
    email: str
    password: str
    totp_code: str | None = None  # Stage 5 MFA (or a recovery code)


class RefreshIn(BaseModel):
    refresh_token: str | None = None  # optional: httpOnly cookie fallback


class EmailIn(BaseModel):
    email: str


class TokenIn(BaseModel):
    token: str


class ResetPasswordIn(BaseModel):
    token: str
    new_password: str


class MfaCodeIn(BaseModel):
    code: str


class MfaDisableIn(BaseModel):
    password: str
    code: str


class ProfileIn(BaseModel):
    display_name: str | None = None
    language: str | None = None


class DeleteAccountIn(BaseModel):
    password: str


class ApiKeyIn(BaseModel):
    name: str = "default"
    scopes: list[str] | None = None  # subset of chat/documents/agents/read


class ChatIn(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: int | None = None
    model: str | None = None


class ConversationIn(BaseModel):
    title: str = "New chat"


class MemoryIn(BaseModel):
    content: str = Field(min_length=1)


class TaskIn(BaseModel):
    title: str = Field(min_length=1)


class TaskPatch(BaseModel):
    title: str | None = None
    is_done: bool | None = None


class AdminUserPatch(BaseModel):
    is_active: bool | None = None
    role: str | None = None
    plan: str | None = None


class FlagIn(BaseModel):
    enabled: bool
    description: str | None = None


# ---------- helpers ----------
def user_out(u: WebUser) -> dict:
    return {"id": u.id, "email": u.email, "display_name": u.display_name,
            "role": u.role, "plan": u.plan, "language": u.language,
            "is_active": u.is_active,
            "email_verified": bool(getattr(u, "email_verified", False)),
            "mfa_enabled": bool(getattr(u, "mfa_enabled", False)),
            "created_at": u.created_at.isoformat() if u.created_at else None}


async def audit(session, web_user_id, action, detail=""):
    session.add(AuditLog(user_id=None, web_user_id=web_user_id, action=action,
                         detail=(detail or "")[:1000]))
    await session.commit()


def aware(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def build_router(settings, session_factory, ai_client=None, http_client=None) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    ai = ModelRouter(settings, client=ai_client)
    embeddings = EmbeddingProvider(settings, client=ai_client)

    async def get_session():
        async with session_factory() as session:
            yield session

    def require_jwt():
        if not settings.jwt_secret:
            raise HTTPException(503, "Web auth is not configured: set JWT_SECRET")

    async def issue_tokens(session, user, family_id=None):
        plain, token_hash, new_family = new_refresh_token()
        row = RefreshToken(
            user_id=user.id, token_hash=token_hash,
            family_id=family_id or new_family,
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_days))
        session.add(row)
        await session.commit()
        return {"access_token": create_access_token(settings, user),
                "refresh_token": plain, "token_type": "bearer",
                "expires_in": settings.jwt_access_minutes * 60,
                "user": user_out(user)}, row

    flags_backend = RateLimitBackend(settings)

    async def flag_enabled(session, key: str, default: bool = True) -> bool:
        cached = await flags_backend.flag_get(key)
        if cached is not None:
            return cached
        row = await session.scalar(select(FeatureFlag).where(
            FeatureFlag.key == key))
        enabled = row.enabled if row is not None else default
        await flags_backend.flag_set(key, enabled)
        return enabled

    REFRESH_COOKIE = "jaxora_refresh"

    def set_refresh_cookie(response, plain: str) -> None:
        samesite = (settings.cookie_samesite or "lax").lower()
        if samesite not in ("lax", "strict", "none"):
            samesite = "lax"
        response.set_cookie(
            REFRESH_COOKIE, plain, httponly=True,
            secure=bool(settings.cookie_secure) or samesite == "none",
            samesite=samesite, path="/api/v1/auth",
            max_age=settings.refresh_token_days * 86400,
            domain=settings.cookie_domain or None)

    def token_response(tokens: dict, status_code: int = 200):
        response = JSONResponse(tokens, status_code=status_code)
        set_refresh_cookie(response, tokens["refresh_token"])
        return response

    async def send_email_token(session, user, purpose: str) -> bool:
        """Create + email a verify/reset token. Raises EmailNotConfigured
        when SMTP is unset (callers turn that into an honest 503)."""
        if not settings.smtp_configured:
            raise EmailNotConfigured(
                "Email is not configured: set SMTP_HOST and SMTP_FROM. "
                "No email was sent.")
        plain = secrets.token_urlsafe(32)
        session.add(EmailToken(
            user_id=user.id, purpose=purpose,
            token_hash=sha256_hex(plain),
            expires_at=datetime.now(timezone.utc)
            + timedelta(hours=settings.email_token_hours)))
        await session.commit()
        base = (settings.frontend_url or "").rstrip("/")
        if purpose == "verify":
            subject = "Verify your JAXORA AI email"
            link = f"{base}/verify-email?token={plain}" if base else ""
            body = ("Welcome to JAXORA AI. Confirm this email address:\n"
                    + (link or f"Verification token: {plain}")
                    + f"\nThe link/token expires in "
                      f"{settings.email_token_hours} hours.")
        else:
            subject = "Reset your JAXORA AI password"
            link = f"{base}/reset-password?token={plain}" if base else ""
            body = ("A password reset was requested for your JAXORA AI "
                    "account.\n"
                    + (link or f"Reset token: {plain}")
                    + f"\nThe link/token expires in "
                      f"{settings.email_token_hours} hours. "
                      "Ignore this email if you did not request it.")
        if settings.email_debug_log:
            logging.getLogger("jaxora.email").warning(
                "EMAIL_DEBUG_LOG token for %s (%s): %s",
                user.email, purpose, plain)
        await send_email(settings, user.email, subject, body)
        return True

    async def current_user(request: Request, session=Depends(get_session),
                           authorization: str | None = Header(default=None),
                           x_api_key: str | None = Header(default=None)) -> WebUser:
        user = None
        if x_api_key:
            row = await session.scalar(select(ApiKey).where(
                ApiKey.key_hash == sha256_hex(x_api_key), ApiKey.revoked_at.is_(None)))
            if row is None:
                raise HTTPException(401, "Invalid API key")
            # Stage 4 scopes: empty = legacy key with all scopes.
            scopes = [x.strip() for x in (row.scopes or "").split(",") if x.strip()]
            if scopes:
                path = request.url.path
                method = request.method.upper()
                if path.startswith("/api/v1/chat"):
                    needed = "chat"
                elif path.startswith("/api/v1/documents"):
                    needed = "documents"
                elif path.startswith(("/api/v1/agents", "/api/v1/approvals")):
                    needed = "agents"
                elif method == "GET":
                    needed = "read"
                else:
                    raise HTTPException(
                        403, "API keys cannot perform this action; "
                             "log in with your account instead")
                if needed not in scopes:
                    raise HTTPException(
                        403, f"API key lacks the '{needed}' scope "
                             f"(has: {', '.join(scopes)})")
            row.last_used_at = utcnow()
            await session.commit()
            user = await session.get(WebUser, row.user_id)
        elif authorization and authorization.lower().startswith("bearer "):
            require_jwt()
            try:
                payload = decode_access_token(settings, authorization.split(" ", 1)[1])
            except pyjwt.PyJWTError:
                raise HTTPException(401, "Invalid or expired access token")
            user = await session.get(WebUser, int(payload["sub"]))
        if user is None:
            raise HTTPException(401, "Authentication required")
        if not user.is_active:
            raise HTTPException(403, "Account is suspended")
        request.state.web_user = user
        return user

    async def admin_user(user: WebUser = Depends(current_user)) -> WebUser:
        if user.role != "admin":
            raise HTTPException(403, "Admin access required")
        return user

    # ---------- auth ----------
    @router.post("/auth/register", status_code=201)
    async def register(body: RegisterIn, session=Depends(get_session)):
        require_jwt()
        email = body.email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(422, "Invalid email address")
        if body.language not in LANGUAGES:
            raise HTTPException(422, f"Language must be one of {', '.join(LANGUAGES)}")
        err = password_policy_error(body.password)
        if err:
            raise HTTPException(422, err)
        if not await flag_enabled(session, "registration"):
            raise HTTPException(403, "Registration is currently disabled")
        if settings.require_email_verification and not settings.smtp_configured:
            raise HTTPException(
                503, "Email verification is required but email is not "
                     "configured: set SMTP_HOST and SMTP_FROM")
        if await session.scalar(select(WebUser).where(WebUser.email == email)):
            raise HTTPException(409, "Email already registered")
        admins = {e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()}
        user = WebUser(email=email, password_hash=hash_password(body.password),
                       display_name=body.display_name, language=body.language,
                       role="admin" if email in admins else "user")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        await audit(session, user.id, "web_register", email)
        verification_sent = False
        if settings.smtp_configured:
            try:
                verification_sent = await send_email_token(
                    session, user, "verify")
            except Exception as exc:
                logging.getLogger("jaxora.email").warning(
                    "verification email failed for %s: %s", email, exc)
        if settings.require_email_verification:
            return JSONResponse(
                {"email_verification_required": True,
                 "email_verification_sent": verification_sent,
                 "user": user_out(user)}, status_code=201)
        tokens, _ = await issue_tokens(session, user)
        tokens["email_verification_sent"] = verification_sent
        return token_response(tokens, status_code=201)

    @router.post("/auth/login")
    async def login(body: LoginIn, session=Depends(get_session)):
        require_jwt()
        user = await session.scalar(select(WebUser).where(
            WebUser.email == body.email.strip().lower()))
        if user is None or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "Invalid email or password")
        if not user.is_active:
            raise HTTPException(403, "Account is suspended")
        if settings.require_email_verification and not user.email_verified:
            raise HTTPException(403, {
                "message": "Email address is not verified yet. Use the "
                           "verification link sent to your email, or "
                           "request a new one.",
                "email_verification_required": True})
        if user.mfa_enabled:
            code = (body.totp_code or "").strip()
            if not code:
                raise HTTPException(401, {
                    "message": "Two-factor code required",
                    "mfa_required": True})
            ok = False
            try:
                secret = mfa_svc.decrypt_secret(settings, user.mfa_secret_enc or "")
                ok = mfa_svc.verify_code(secret, code)
            except Exception:
                ok = False
            if not ok:
                remaining = mfa_svc.consume_recovery_code(
                    user.mfa_recovery_hashes, code)
                if remaining is not None:
                    user.mfa_recovery_hashes = remaining
                    await session.commit()
                    ok = True
            if not ok:
                raise HTTPException(401, {
                    "message": "Invalid two-factor code",
                    "mfa_required": True})
        await audit(session, user.id, "web_login", user.email)
        tokens, _ = await issue_tokens(session, user)
        return token_response(tokens)

    @router.post("/auth/refresh")
    async def refresh(request: Request, body: RefreshIn | None = None,
                      session=Depends(get_session)):
        require_jwt()
        plain = (body.refresh_token if body else None) \
            or request.cookies.get(REFRESH_COOKIE)
        if not plain:
            raise HTTPException(401, "Invalid refresh token")
        row = await session.scalar(select(RefreshToken).where(
            RefreshToken.token_hash == sha256_hex(plain)))
        if row is None:
            raise HTTPException(401, "Invalid refresh token")
        if row.revoked_at is not None:
            # Reuse of a rotated/revoked token: revoke the whole family.
            rows = (await session.scalars(select(RefreshToken).where(
                RefreshToken.family_id == row.family_id))).all()
            for r in rows:
                r.revoked_at = r.revoked_at or utcnow()
            await session.commit()
            await audit(session, row.user_id, "refresh_reuse_rejected", row.family_id)
            raise HTTPException(401, "Refresh token reuse detected; session revoked")
        if aware(row.expires_at) < datetime.now(timezone.utc):
            raise HTTPException(401, "Refresh token expired")
        user = await session.get(WebUser, row.user_id)
        if user is None or not user.is_active:
            raise HTTPException(403, "Account is suspended")
        row.revoked_at = utcnow()
        await session.commit()
        tokens, new_row = await issue_tokens(session, user, family_id=row.family_id)
        row.replaced_by_id = new_row.id
        await session.commit()
        return token_response(tokens)

    @router.post("/auth/logout")
    async def logout(request: Request, body: RefreshIn | None = None,
                     session=Depends(get_session)):
        plain = (body.refresh_token if body else None) \
            or request.cookies.get(REFRESH_COOKIE)
        if plain:
            row = await session.scalar(select(RefreshToken).where(
                RefreshToken.token_hash == sha256_hex(plain)))
            if row is not None and row.revoked_at is None:
                row.revoked_at = utcnow()
                await session.commit()
                await audit(session, row.user_id, "web_logout", "")
        response = JSONResponse({"ok": True})
        response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth",
                               domain=settings.cookie_domain or None)
        return response

    @router.get("/auth/me")
    async def me(user: WebUser = Depends(current_user)):
        return user_out(user)

    @router.patch("/auth/me")
    async def patch_me(body: ProfileIn, session=Depends(get_session),
                       user: WebUser = Depends(current_user)):
        if body.language is not None:
            if body.language not in LANGUAGES:
                raise HTTPException(422, f"Language must be one of {', '.join(LANGUAGES)}")
            user.language = body.language
        if body.display_name is not None:
            user.display_name = body.display_name[:128]
        await session.commit()
        return user_out(user)

    @router.get("/auth/export")
    async def export_data(session=Depends(get_session),
                          user: WebUser = Depends(current_user)):
        convs = (await session.scalars(select(WebConversation).where(
            WebConversation.user_id == user.id))).all()
        msgs = (await session.scalars(select(WebMessage).where(
            WebMessage.user_id == user.id).order_by(WebMessage.id))).all()
        mems = (await session.scalars(select(WebMemory).where(
            WebMemory.user_id == user.id))).all()
        tasks = (await session.scalars(select(WebTask).where(
            WebTask.user_id == user.id))).all()
        usage = (await session.scalars(select(UsageRecord).where(
            UsageRecord.user_id == user.id))).all()
        docs = (await session.scalars(select(Document).where(
            Document.user_id == user.id))).all()
        runs = (await session.scalars(select(AgentRun).where(
            AgentRun.user_id == user.id))).all()
        integrations = (await session.scalars(select(Integration).where(
            Integration.user_id == user.id))).all()
        hooks = (await session.scalars(select(UserWebhook).where(
            UserWebhook.user_id == user.id))).all()
        return {"user": user_out(user),
                "documents": [{"id": d.id, "filename": d.filename,
                               "chunk_count": d.chunk_count} for d in docs],
                "agent_runs": [{"id": r.id, "agent": r.agent,
                                "status": r.status} for r in runs],
                "integrations": [{"provider": i.provider, "status": i.status,
                                  "account_email": i.account_email}
                                 for i in integrations],
                "webhooks": [{"id": h.id, "url": h.url, "events": h.events}
                             for h in hooks],
                "conversations": [{"id": c.id, "title": c.title} for c in convs],
                "messages": [{"id": m.id, "conversation_id": m.conversation_id,
                              "role": m.role, "content": m.content} for m in msgs],
                "memories": [{"id": m.id, "content": m.content} for m in mems],
                "tasks": [{"id": t.id, "title": t.title, "is_done": t.is_done} for t in tasks],
                "usage": [{"model": u.model, "input_tokens": u.input_tokens,
                           "output_tokens": u.output_tokens, "cost_usd": u.cost_usd}
                          for u in usage]}

    @router.delete("/auth/me")
    async def delete_account(body: DeleteAccountIn, session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        if not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "Password confirmation failed")
        uid = user.id
        for model in (AgentStep, ApprovalRequest, AgentRun, DocumentChunk,
                      Document, WebMessage, WebConversation, WebMemory,
                      WebTask, ApiKey, RefreshToken, Integration, OAuthState,
                      Invoice, Subscription, WebhookDelivery, UserWebhook,
                      EmailToken):
            await session.execute(delete(model).where(model.user_id == uid))
        await session.execute(delete(UsageRecord).where(UsageRecord.user_id == uid))
        await session.delete(user)
        await session.commit()
        return {"ok": True, "deleted_user_id": uid}

    # ---------- API keys ----------
    @router.post("/api-keys", status_code=201)
    async def create_api_key(body: ApiKeyIn, session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        scopes = body.scopes or []
        invalid = [x for x in scopes if x not in API_KEY_SCOPES]
        if invalid:
            raise HTTPException(
                422, f"Unknown scope(s): {', '.join(invalid)}. "
                     f"Allowed: {', '.join(API_KEY_SCOPES)}")
        plain, prefix, key_hash = new_api_key()
        row = ApiKey(user_id=user.id, name=body.name[:128] or "default",
                     prefix=prefix, key_hash=key_hash,
                     scopes=",".join(dict.fromkeys(scopes)))
        session.add(row)
        await session.commit()
        await session.refresh(row)
        await audit(session, user.id, "api_key_created", row.name)
        return {"id": row.id, "name": row.name, "prefix": prefix,
                "scopes": scopes or list(API_KEY_SCOPES),
                "api_key": plain, "note": "Shown once. Store it safely."}

    @router.get("/api-keys")
    async def list_api_keys(session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        rows = (await session.scalars(select(ApiKey).where(
            ApiKey.user_id == user.id).order_by(ApiKey.id))).all()
        return [{"id": r.id, "name": r.name, "prefix": r.prefix,
                 "scopes": [x for x in (r.scopes or "").split(",") if x]
                           or list(API_KEY_SCOPES),
                 "revoked": r.revoked_at is not None,
                 "last_used_at": r.last_used_at.isoformat() if r.last_used_at else None}
                for r in rows]

    @router.delete("/api-keys/{key_id}")
    async def revoke_api_key(key_id: int, session=Depends(get_session),
                             user: WebUser = Depends(current_user)):
        row = await session.scalar(select(ApiKey).where(
            ApiKey.id == key_id, ApiKey.user_id == user.id))
        if row is None:
            raise HTTPException(404, "API key not found")
        row.revoked_at = utcnow()
        await session.commit()
        await audit(session, user.id, "api_key_revoked", str(key_id))
        return {"ok": True}

    # ---------- usage / quotas ----------
    async def month_usage(session, user_id: int) -> dict:
        now = datetime.now(timezone.utc)
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        row = (await session.execute(
            select(func.coalesce(func.sum(UsageRecord.input_tokens), 0),
                   func.coalesce(func.sum(UsageRecord.output_tokens), 0),
                   func.coalesce(func.sum(UsageRecord.cost_usd), 0.0),
                   func.count(UsageRecord.id))
            .where(UsageRecord.user_id == user_id,
                   UsageRecord.created_at >= start))).one()
        return {"input_tokens": int(row[0]), "output_tokens": int(row[1]),
                "total_tokens": int(row[0]) + int(row[1]),
                "cost_usd": round(float(row[2]), 6), "messages": int(row[3]),
                "period_start": start.isoformat()}

    async def enforce_quota(session, user: WebUser):
        token_limit, message_limit = settings.plan_quota(user.plan)
        used = await month_usage(session, user.id)
        if token_limit and used["total_tokens"] >= token_limit:
            raise HTTPException(429, f"Monthly token quota reached for plan '{user.plan}' "
                                     f"({used['total_tokens']}/{token_limit}). Upgrade or wait for next month.")
        if message_limit and used["messages"] >= message_limit:
            raise HTTPException(429, f"Monthly message quota reached for plan '{user.plan}' "
                                     f"({used['messages']}/{message_limit}). Upgrade or wait for next month.")
        return used

    @router.get("/usage")
    async def usage(session=Depends(get_session), user: WebUser = Depends(current_user)):
        token_limit, message_limit = settings.plan_quota(user.plan)
        return {"plan": user.plan, "month": await month_usage(session, user.id),
                "quota": {"tokens": token_limit or None, "messages": message_limit or None},
                "models": settings.allowed_models}

    # ---------- conversations / memory / tasks ----------
    def conv_out(c: WebConversation) -> dict:
        return {"id": c.id, "title": c.title, "model": c.model,
                "created_at": c.created_at.isoformat() if c.created_at else None,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None}

    async def own_conversation(session, user, conv_id) -> WebConversation:
        conv = await session.scalar(select(WebConversation).where(
            WebConversation.id == conv_id, WebConversation.user_id == user.id))
        if conv is None:
            raise HTTPException(404, "Conversation not found")
        return conv

    @router.get("/conversations")
    async def list_conversations(q: str | None = None, session=Depends(get_session),
                                 user: WebUser = Depends(current_user)):
        query = select(WebConversation).where(WebConversation.user_id == user.id)
        if q:
            query = query.where(or_(
                WebConversation.title.ilike(f"%{q}%"),
                WebConversation.id.in_(select(WebMessage.conversation_id).where(
                    WebMessage.user_id == user.id,
                    WebMessage.content.ilike(f"%{q}%")))))
        rows = (await session.scalars(query.order_by(
            WebConversation.updated_at.desc(), WebConversation.id.desc()))).all()
        return [conv_out(c) for c in rows]

    @router.post("/conversations", status_code=201)
    async def create_conversation(body: ConversationIn, session=Depends(get_session),
                                  user: WebUser = Depends(current_user)):
        conv = WebConversation(user_id=user.id, title=body.title[:300] or "New chat")
        session.add(conv); await session.commit(); await session.refresh(conv)
        return conv_out(conv)

    @router.get("/conversations/{conv_id}")
    async def get_conversation(conv_id: int, session=Depends(get_session),
                               user: WebUser = Depends(current_user)):
        conv = await own_conversation(session, user, conv_id)
        msgs = (await session.scalars(select(WebMessage).where(
            WebMessage.conversation_id == conv.id,
            WebMessage.user_id == user.id).order_by(WebMessage.id))).all()
        return {**conv_out(conv), "messages": [
            {"id": m.id, "role": m.role, "content": m.content, "model": m.model}
            for m in msgs]}

    @router.patch("/conversations/{conv_id}")
    async def rename_conversation(conv_id: int, body: ConversationIn,
                                  session=Depends(get_session),
                                  user: WebUser = Depends(current_user)):
        conv = await own_conversation(session, user, conv_id)
        conv.title = body.title[:300]
        await session.commit()
        return conv_out(conv)

    @router.delete("/conversations/{conv_id}")
    async def delete_conversation(conv_id: int, session=Depends(get_session),
                                  user: WebUser = Depends(current_user)):
        conv = await own_conversation(session, user, conv_id)
        await session.execute(delete(WebMessage).where(
            WebMessage.conversation_id == conv.id))
        await session.delete(conv)
        await session.commit()
        return {"ok": True}

    @router.get("/memory")
    async def list_memory(q: str | None = None, session=Depends(get_session),
                          user: WebUser = Depends(current_user)):
        query = select(WebMemory).where(WebMemory.user_id == user.id)
        if q:
            words = [w for w in q.split() if len(w) > 2][:8]
            if words:
                query = query.where(or_(*[WebMemory.content.ilike(f"%{w}%") for w in words]))
        rows = (await session.scalars(query.order_by(WebMemory.id.desc()))).all()
        return [{"id": m.id, "content": m.content} for m in rows]

    async def lazy_embed(mem: WebMemory):
        """Stage 2 semantic memory: embed on write when configured.
        Best-effort — keyword search remains the honest fallback."""
        if embeddings.configured:
            try:
                mem.embedding = encode_vector(
                    await embeddings.embed_one(mem.content))
            except Exception:
                mem.embedding = None

    @router.post("/memory", status_code=201)
    async def create_memory(body: MemoryIn, session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        mem = WebMemory(user_id=user.id, content=body.content[:4000])
        await lazy_embed(mem)
        session.add(mem); await session.commit(); await session.refresh(mem)
        return {"id": mem.id, "content": mem.content}

    @router.patch("/memory/{memory_id}")
    async def update_memory(memory_id: int, body: MemoryIn,
                            session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        mem = await session.scalar(select(WebMemory).where(
            WebMemory.id == memory_id, WebMemory.user_id == user.id))
        if mem is None:
            raise HTTPException(404, "Memory not found")
        mem.content = body.content[:4000]
        await lazy_embed(mem)
        await session.commit()
        return {"id": mem.id, "content": mem.content}

    @router.delete("/memory/{memory_id}")
    async def delete_memory(memory_id: int, session=Depends(get_session),
                            user: WebUser = Depends(current_user)):
        result = await session.execute(delete(WebMemory).where(
            WebMemory.id == memory_id, WebMemory.user_id == user.id))
        await session.commit()
        if not result.rowcount:
            raise HTTPException(404, "Memory not found")
        return {"ok": True}

    def task_out(t: WebTask) -> dict:
        return {"id": t.id, "title": t.title, "is_done": t.is_done}

    @router.get("/tasks")
    async def list_tasks(session=Depends(get_session),
                         user: WebUser = Depends(current_user)):
        rows = (await session.scalars(select(WebTask).where(
            WebTask.user_id == user.id).order_by(WebTask.is_done, WebTask.id))).all()
        return [task_out(t) for t in rows]

    @router.post("/tasks", status_code=201)
    async def create_task(body: TaskIn, session=Depends(get_session),
                          user: WebUser = Depends(current_user)):
        task = WebTask(user_id=user.id, title=body.title[:500])
        session.add(task); await session.commit(); await session.refresh(task)
        return task_out(task)

    @router.patch("/tasks/{task_id}")
    async def patch_task(task_id: int, body: TaskPatch,
                         session=Depends(get_session),
                         user: WebUser = Depends(current_user)):
        task = await session.scalar(select(WebTask).where(
            WebTask.id == task_id, WebTask.user_id == user.id))
        if task is None:
            raise HTTPException(404, "Task not found")
        if body.title is not None:
            task.title = body.title[:500]
        if body.is_done is not None:
            task.is_done = body.is_done
            task.completed_at = utcnow() if body.is_done else None
        await session.commit()
        return task_out(task)

    @router.delete("/tasks/{task_id}")
    async def delete_task(task_id: int, session=Depends(get_session),
                          user: WebUser = Depends(current_user)):
        result = await session.execute(delete(WebTask).where(
            WebTask.id == task_id, WebTask.user_id == user.id))
        await session.commit()
        if not result.rowcount:
            raise HTTPException(404, "Task not found")
        return {"ok": True}

    # ---------- chat ----------
    async def prepare_chat(session, user, body: ChatIn):
        if len(body.message) > settings.max_input_chars:
            raise HTTPException(422, "Message too long")
        if not await flag_enabled(session, "web_chat"):
            raise HTTPException(403, "Web chat is currently disabled")
        await enforce_quota(session, user)
        try:
            model = ai.resolve_model(body.model)
        except ModelNotAllowed as exc:
            raise HTTPException(422, str(exc))
        if body.conversation_id:
            conv = await own_conversation(session, user, body.conversation_id)
        else:
            conv = WebConversation(user_id=user.id, title=body.message[:80], model=model)
            session.add(conv); await session.commit(); await session.refresh(conv)
        history_rows = (await session.scalars(select(WebMessage).where(
            WebMessage.conversation_id == conv.id).order_by(
            WebMessage.id.desc()).limit(settings.ai_history_limit))).all()
        history = [{"role": m.role, "content": m.content}
                   for m in reversed(history_rows)]
        mems = (await session.scalars(select(WebMemory).where(
            WebMemory.user_id == user.id).order_by(WebMemory.id.desc()).limit(20))).all()
        return conv, model, history, [m.content for m in mems]

    async def save_turn(session, user, conv, user_text, result):
        session.add(WebMessage(conversation_id=conv.id, user_id=user.id,
                               role="user", content=user_text))
        session.add(WebMessage(conversation_id=conv.id, user_id=user.id,
                               role="assistant", content=result["text"],
                               model=result["model"]))
        conv.model = result["model"]
        conv.updated_at = utcnow()
        session.add(UsageRecord(
            user_id=user.id, provider=result["provider"], model=result["model"],
            kind="chat", input_tokens=result["input_tokens"],
            output_tokens=result["output_tokens"], cost_usd=result["cost_usd"]))
        await session.commit()

    @router.post("/chat")
    async def chat(body: ChatIn, session=Depends(get_session),
                   user: WebUser = Depends(current_user)):
        conv, model, history, memories = await prepare_chat(session, user, body)
        try:
            result = await ai.chat(session=session, web_user_id=user.id,
                                   language=user.language, history=history,
                                   user_text=body.message, model=model,
                                   memories=memories)
        except ProviderUnavailable as exc:
            raise HTTPException(503, str(exc))
        except Exception as exc:
            raise HTTPException(502, f"AI provider error: {exc}")
        await save_turn(session, user, conv, body.message, result)
        await fire_event(session, settings, user.id, "chat.completed",
                         {"conversation_id": conv.id, "model": result["model"],
                          "input_tokens": result["input_tokens"],
                          "output_tokens": result["output_tokens"]},
                         client=http_client)
        return {"conversation_id": conv.id, "reply": result["text"],
                "model": result["model"], "provider": result["provider"],
                "input_tokens": result["input_tokens"],
                "output_tokens": result["output_tokens"],
                "cost_usd": result["cost_usd"], "tools_used": result["tools_used"],
                "fallback_used": result["fallback_used"]}

    @router.post("/chat/stream")
    async def chat_stream(body: ChatIn, session=Depends(get_session),
                          user: WebUser = Depends(current_user)):
        conv, model, history, memories = await prepare_chat(session, user, body)
        conv_id, user_id, language = conv.id, user.id, user.language

        async def events():
            result = None
            try:
                async for kind, payload in ai.stream_chat(
                        session=session, web_user_id=user_id, language=language,
                        history=history, user_text=body.message, model=model,
                        memories=memories):
                    if kind == "delta":
                        yield f"event: delta\ndata: {json.dumps({'text': payload}, ensure_ascii=False)}\n\n"
                    else:
                        result = payload
                if result is not None:
                    conv_row = await session.get(WebConversation, conv_id)
                    user_row = await session.get(WebUser, user_id)
                    await save_turn(session, user_row, conv_row, body.message, result)
                    await fire_event(session, settings, user_id,
                                     "chat.completed",
                                     {"conversation_id": conv_id,
                                      "model": result["model"]},
                                     client=http_client)
                    yield ("event: done\ndata: " + json.dumps(
                        {"conversation_id": conv_id, "model": result["model"],
                         "input_tokens": result["input_tokens"],
                         "output_tokens": result["output_tokens"],
                         "cost_usd": result["cost_usd"]}, ensure_ascii=False) + "\n\n")
            except Exception as exc:
                yield f"event: error\ndata: {json.dumps({'error': str(exc)})}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache",
                                          "X-Accel-Buffering": "no"})

    # ---------- admin ----------
    @router.get("/admin/users")
    async def admin_list_users(session=Depends(get_session),
                               admin: WebUser = Depends(admin_user)):
        rows = (await session.scalars(select(WebUser).order_by(WebUser.id))).all()
        return [user_out(u) for u in rows]

    @router.patch("/admin/users/{user_id}")
    async def admin_patch_user(user_id: int, body: AdminUserPatch,
                               session=Depends(get_session),
                               admin: WebUser = Depends(admin_user)):
        target = await session.get(WebUser, user_id)
        if target is None:
            raise HTTPException(404, "User not found")
        if body.role is not None:
            if body.role not in ROLES:
                raise HTTPException(422, f"Role must be one of {ROLES}")
            target.role = body.role
        if body.plan is not None:
            if body.plan not in PLANS:
                raise HTTPException(422, f"Plan must be one of {PLANS}")
            target.plan = body.plan
        if body.is_active is not None:
            target.is_active = body.is_active
        await session.commit()
        await audit(session, admin.id, "admin_user_update",
                    f"user={user_id} role={target.role} plan={target.plan} active={target.is_active}")
        return user_out(target)

    @router.get("/admin/stats")
    async def admin_stats(session=Depends(get_session),
                          admin: WebUser = Depends(admin_user)):
        row = (await session.execute(select(
            func.coalesce(func.sum(UsageRecord.input_tokens), 0),
            func.coalesce(func.sum(UsageRecord.output_tokens), 0),
            func.coalesce(func.sum(UsageRecord.cost_usd), 0.0)))).one()
        return {
            "web_users": await session.scalar(select(func.count(WebUser.id))) or 0,
            "conversations": await session.scalar(select(func.count(WebConversation.id))) or 0,
            "messages": await session.scalar(select(func.count(WebMessage.id))) or 0,
            "documents": await session.scalar(select(func.count(Document.id))) or 0,
            "agent_runs": await session.scalar(select(func.count(AgentRun.id))) or 0,
            "input_tokens": int(row[0]), "output_tokens": int(row[1]),
            "total_tokens": int(row[0]) + int(row[1]),
            "cost_usd": round(float(row[2]), 6),
            "models": settings.allowed_models,
            "ai_configured": bool(settings.openai_api_key),
            "jwt_configured": bool(settings.jwt_secret),
        }

    @router.get("/admin/audit-logs")
    async def admin_audit_logs(limit: int = 100, session=Depends(get_session),
                               admin: WebUser = Depends(admin_user)):
        rows = (await session.scalars(select(AuditLog).order_by(
            AuditLog.id.desc()).limit(min(limit, 500)))).all()
        return [{"id": r.id, "web_user_id": r.web_user_id, "action": r.action,
                 "detail": r.detail,
                 "created_at": r.created_at.isoformat() if r.created_at else None}
                for r in rows]

    async def ensure_flags(session):
        existing = {f.key for f in (await session.scalars(select(FeatureFlag))).all()}
        for key, enabled, desc in DEFAULT_FLAGS:
            if key not in existing:
                session.add(FeatureFlag(key=key, enabled=enabled, description=desc))
        await session.commit()

    @router.get("/admin/feature-flags")
    async def admin_flags(session=Depends(get_session),
                          admin: WebUser = Depends(admin_user)):
        await ensure_flags(session)
        rows = (await session.scalars(select(FeatureFlag).order_by(FeatureFlag.key))).all()
        return [{"key": f.key, "enabled": f.enabled, "description": f.description}
                for f in rows]

    @router.put("/admin/feature-flags/{key}")
    async def admin_set_flag(key: str, body: FlagIn, session=Depends(get_session),
                             admin: WebUser = Depends(admin_user)):
        await ensure_flags(session)
        flag = await session.scalar(select(FeatureFlag).where(FeatureFlag.key == key))
        if flag is None:
            flag = FeatureFlag(key=key, enabled=body.enabled, description=body.description)
            session.add(flag)
        else:
            flag.enabled = body.enabled
            if body.description is not None:
                flag.description = body.description
        await session.commit()
        await flags_backend.flag_set(key, body.enabled)
        await audit(session, admin.id, "feature_flag_update", f"{key}={body.enabled}")
        return {"key": flag.key, "enabled": flag.enabled, "description": flag.description}


    # ---------- Stage 5: providers / email / Google login / MFA ----------
    @router.get("/auth/providers")
    async def auth_providers():
        return {
            "password": bool(settings.jwt_secret),
            "google": settings.google_login_configured,
            "email_verification": settings.smtp_configured,
            "email_verification_required":
                settings.require_email_verification,
            "password_reset": settings.smtp_configured,
            "mfa": mfa_svc.mfa_configured(settings),
        }

    async def _consume_email_token(session, plain: str, purpose: str):
        row = await session.scalar(select(EmailToken).where(
            EmailToken.token_hash == sha256_hex(plain or ""),
            EmailToken.purpose == purpose))
        if row is None or row.used_at is not None:
            raise HTTPException(400, "Invalid or already used token")
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            raise HTTPException(400, "Token expired; request a new one")
        user = await session.get(WebUser, row.user_id)
        if user is None:
            raise HTTPException(400, "Invalid token")
        row.used_at = utcnow()
        await session.commit()
        return user

    @router.post("/auth/verify-email")
    async def verify_email(body: TokenIn, session=Depends(get_session)):
        user = await _consume_email_token(session, body.token, "verify")
        user.email_verified = True
        await session.commit()
        await audit(session, user.id, "email_verified", user.email)
        return {"ok": True, "email_verified": True}

    @router.post("/auth/resend-verification")
    async def resend_verification(body: EmailIn,
                                  session=Depends(get_session)):
        if not settings.smtp_configured:
            raise HTTPException(
                503, "Email is not configured: set SMTP_HOST and "
                     "SMTP_FROM. No email was sent.")
        user = await session.scalar(select(WebUser).where(
            WebUser.email == body.email.strip().lower()))
        # Same response whether or not the account exists (no enumeration).
        if user is not None and not user.email_verified:
            try:
                await send_email_token(session, user, "verify")
            except Exception as exc:
                raise HTTPException(502, f"Email sending failed: {exc}")
        return {"ok": True,
                "message": "If that account needs verification, an email "
                           "was sent."}

    @router.post("/auth/forgot-password")
    async def forgot_password(body: EmailIn, session=Depends(get_session)):
        if not settings.smtp_configured:
            raise HTTPException(
                503, "Password reset email is not configured: set "
                     "SMTP_HOST and SMTP_FROM. No email was sent.")
        user = await session.scalar(select(WebUser).where(
            WebUser.email == body.email.strip().lower()))
        if user is not None:
            try:
                await send_email_token(session, user, "reset")
            except Exception as exc:
                raise HTTPException(502, f"Email sending failed: {exc}")
        return {"ok": True,
                "message": "If that account exists, a reset email was sent."}

    @router.post("/auth/reset-password")
    async def reset_password(body: ResetPasswordIn,
                             session=Depends(get_session)):
        err = password_policy_error(body.new_password)
        if err:
            raise HTTPException(422, err)
        user = await _consume_email_token(session, body.token, "reset")
        user.password_hash = hash_password(body.new_password)
        user.email_verified = True  # mailbox control proven
        # Revoke every refresh session after a password reset.
        rows = (await session.scalars(select(RefreshToken).where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None)))).all()
        for r in rows:
            r.revoked_at = utcnow()
        await session.commit()
        await audit(session, user.id, "password_reset", user.email)
        return {"ok": True, "message": "Password updated. Log in again."}

    @router.get("/auth/google/start")
    async def google_login_start(session=Depends(get_session)):
        require_jwt()
        if not settings.google_login_configured:
            raise HTTPException(
                503, "Google login is not configured: set "
                     "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and "
                     "GOOGLE_LOGIN_REDIRECT_URI")
        state = secrets.token_urlsafe(32)
        session.add(OAuthState(
            user_id=None, provider="google_login",
            state_hash=sha256_hex(state),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10)))
        await session.commit()
        return {"authorization_url": google_svc.build_auth_url(
            settings, state,
            redirect_uri=settings.google_login_redirect_uri,
            scopes=google_svc.LOGIN_SCOPES)}

    @router.get("/auth/google/callback")
    async def google_login_callback(code: str | None = None,
                                    state: str | None = None,
                                    error: str | None = None,
                                    session=Depends(get_session)):
        require_jwt()
        if error:
            raise HTTPException(400, f"Google login failed: {error}")
        if not code or not state:
            raise HTTPException(400, "Missing code or state")
        if not settings.google_login_configured:
            raise HTTPException(503, "Google login is not configured")
        row = await session.scalar(select(OAuthState).where(
            OAuthState.state_hash == sha256_hex(state),
            OAuthState.provider == "google_login"))
        if row is None:
            raise HTTPException(400, "Invalid or already used OAuth state")
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        await session.delete(row)
        await session.commit()
        if expires < datetime.now(timezone.utc):
            raise HTTPException(400, "OAuth state expired; try again")
        try:
            tokens = await google_svc.exchange_code(
                settings, code, client=http_client,
                redirect_uri=settings.google_login_redirect_uri)
            access = tokens.get("access_token")
            if not access:
                raise google_svc.IntegrationError(
                    502, "Google returned no access token")
            info = await google_svc.get_userinfo(access, client=http_client)
        except google_svc.IntegrationError as exc:
            raise HTTPException(exc.status, exc.message)
        email = (info.get("email") or "").strip().lower()
        sub = info.get("sub") or ""
        if not email or not sub:
            raise HTTPException(502, "Google returned no email identity")
        if info.get("email_verified") is False:
            raise HTTPException(
                403, "Google account email is not verified")
        user = await session.scalar(select(WebUser).where(
            WebUser.google_sub == sub))
        if user is None:
            user = await session.scalar(select(WebUser).where(
                WebUser.email == email))
        if user is None:
            admins = {e.strip().lower()
                      for e in settings.admin_emails.split(",") if e.strip()}
            user = WebUser(
                email=email,
                # Random unusable password; user can set one via reset.
                password_hash=hash_password(secrets.token_urlsafe(32)),
                display_name=(info.get("name") or "")[:128] or None,
                role="admin" if email in admins else "user",
                email_verified=True, google_sub=sub)
            session.add(user)
            await session.commit()
            await session.refresh(user)
        else:
            user.google_sub = sub
            user.email_verified = True
            await session.commit()
        if not user.is_active:
            raise HTTPException(403, "Account is suspended")
        if user.mfa_enabled:
            # MFA accounts must complete password + TOTP login; Google
            # alone does not bypass the second factor.
            if settings.frontend_url:
                return RedirectResponse(
                    settings.frontend_url.rstrip("/")
                    + "/login?error=mfa_required", status_code=302)
            raise HTTPException(401, {
                "message": "Two-factor authentication is enabled; log in "
                           "with password and code",
                "mfa_required": True})
        await audit(session, user.id, "google_login", email)
        tokens, _ = await issue_tokens(session, user)
        if settings.frontend_url:
            response = RedirectResponse(
                settings.frontend_url.rstrip("/") + "/dashboard",
                status_code=302)
            set_refresh_cookie(response, tokens["refresh_token"])
            return response
        return token_response(tokens)

    @router.get("/auth/mfa/status")
    async def mfa_status(user: WebUser = Depends(current_user)):
        return {"enabled": bool(user.mfa_enabled),
                "configured": mfa_svc.mfa_configured(settings),
                "recovery_codes_remaining": len(
                    [h for h in (user.mfa_recovery_hashes or "").split(",")
                     if h])}

    @router.post("/auth/mfa/setup")
    async def mfa_setup(session=Depends(get_session),
                        user: WebUser = Depends(current_user)):
        if user.mfa_enabled:
            raise HTTPException(409, "MFA is already enabled; disable it first")
        if not mfa_svc.mfa_configured(settings):
            raise HTTPException(
                503, "MFA is not configured: set INTEGRATION_ENCRYPTION_KEY "
                     "(secrets are stored encrypted, never plaintext)")
        secret = mfa_svc.new_secret()
        try:
            user.mfa_secret_enc = mfa_svc.encrypt_secret(settings, secret)
        except EncryptionNotConfigured as exc:
            raise HTTPException(503, str(exc))
        await session.commit()
        return {"secret": secret,
                "otpauth_uri": mfa_svc.provisioning_uri(secret, user.email),
                "note": "Add this to your authenticator app, then confirm "
                        "with a 6-digit code to enable MFA."}

    @router.post("/auth/mfa/enable")
    async def mfa_enable(body: MfaCodeIn, session=Depends(get_session),
                         user: WebUser = Depends(current_user)):
        if user.mfa_enabled:
            raise HTTPException(409, "MFA is already enabled")
        if not user.mfa_secret_enc:
            raise HTTPException(400, "Start MFA setup first")
        try:
            secret = mfa_svc.decrypt_secret(settings, user.mfa_secret_enc)
        except Exception:
            raise HTTPException(503, "MFA secret cannot be decrypted; "
                                     "run setup again")
        if not mfa_svc.verify_code(secret, body.code):
            raise HTTPException(401, "Invalid two-factor code")
        codes = mfa_svc.new_recovery_codes()
        user.mfa_enabled = True
        user.mfa_recovery_hashes = mfa_svc.hash_recovery_codes(codes)
        await session.commit()
        await audit(session, user.id, "mfa_enabled", user.email)
        return {"enabled": True, "recovery_codes": codes,
                "note": "Save these recovery codes now — shown only once."}

    @router.post("/auth/mfa/disable")
    async def mfa_disable(body: MfaDisableIn, session=Depends(get_session),
                          user: WebUser = Depends(current_user)):
        if not user.mfa_enabled:
            raise HTTPException(400, "MFA is not enabled")
        if not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "Password confirmation failed")
        ok = False
        try:
            secret = mfa_svc.decrypt_secret(settings, user.mfa_secret_enc or "")
            ok = mfa_svc.verify_code(secret, body.code)
        except Exception:
            ok = False
        if not ok:
            ok = mfa_svc.consume_recovery_code(
                user.mfa_recovery_hashes, body.code) is not None
        if not ok:
            raise HTTPException(401, "Invalid two-factor code")
        user.mfa_enabled = False
        user.mfa_secret_enc = None
        user.mfa_recovery_hashes = ""
        await session.commit()
        await audit(session, user.id, "mfa_disabled", user.email)
        return {"enabled": False}

    # ---------- V2 Stage 2: RAG + multi-agent ----------
    router.include_router(build_stage2_router(
        settings, ai, current_user, enforce_quota, audit, get_session,
        embedding_client=ai_client, http_client=http_client))
    router.include_router(build_stage4_router(
        settings, ai, current_user, admin_user, audit, get_session,
        http_client=http_client))

    return router
