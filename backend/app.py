import hmac
import json
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import jwt
import requests
from flask import Flask, g, jsonify, redirect, request, session
from sqlalchemy import and_, case, create_engine, exists, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from .azure_sandboxes import AmbiguousOperationError, AzureSandboxError, create_client_from_env
from .database import database_connect_args, require_current_schema
from .configuration import normalize_settings
from .device_codes import DeviceCodeCipher, DeviceCodeError
from .keepalive import candidate_conditions
from .keepalive_rules import RULE_ID, InvalidStoredRules, RulesSnapshot, bounded_rule_lock, normalize_rules, read_rules
from .models import (
    AuditEntry, SandboxConditionalKeepalive, SandboxKeepaliveAttempt, SandboxKeepaliveRules,
    SandboxRequest, SandboxResource, User, WechatBinding, WechatInstance, utcnow,
)
from .wechat_codes import WechatCodeError, WechatQrCipher, aware
from .wechat_service import (
    WechatError, add_block_reason, binding_count, create_binding, find_instance, initialized,
    instance_result, login_capabilities, reconcile_binding, remove_binding, retry_login, serialize_instance,
)
from .service import (
    ADMIN_STATUS_ORDER,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceError,
    audit as append_audit,
    admin_resource_projection,
    admin_status_bucket,
    cancel_activation,
    confirm_readiness,
    decide_request,
    delete_resource,
    enqueue_activation,
    finish_pat_submission,
    finish_pat_update_submission,
    enqueue_resource_operation,
    has_resource_authorization,
    has_pat_update_history,
    has_valid_authorization,
    nonblank_query_value,
    reconcile_created_resource,
    refresh_resource_status,
    retry_resource,
    propose_environment_name,
    reserve_pat_activation,
    reserve_pat_update,
    sandbox_creation_status,
    submit_request,
    withdraw_request,
)


def create_app(config=None):
    from .aca_release_gate import GateError, admit, enabled, finish, verify_gate

    app = Flask(__name__)
    settings = normalize_settings(os.environ)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("APP_SECRET"),
        JWT_SECRET=os.getenv("JWT_SECRET"),
        DEVICE_CODE_KEY=os.getenv("DEVICE_CODE_KEY"),
        DATABASE_URL=os.getenv("DATABASE_URL"),
        GITHUB_CLIENT_ID=os.getenv("GITHUB_CLIENT_ID"),
        GITHUB_CLIENT_SECRET=os.getenv("GITHUB_CLIENT_SECRET"),
        PUBLIC_BASE_URL=settings["PUBLIC_BASE_URL"],
        ADMIN_GITHUB_LOGINS=settings.get("ADMIN_GITHUB_LOGINS", ""),
        COOKIE_SECURE=settings["COOKIE_SECURE"] == "true",
        APPROVAL_ONLY=settings["APPROVAL_ONLY"] == "true",
        ACTIVATION_AVAILABLE=False,
        PAT_ACTIVATION_AVAILABLE=settings["PAT_ACTIVATION_AVAILABLE"] == "true",
        PAT_RENEWAL_AVAILABLE=settings["PAT_RENEWAL_AVAILABLE"] == "true",
        WECHAT_BINDING_AVAILABLE=settings["WECHAT_BINDING_AVAILABLE"] == "true",
        WECHAT_QR_KEY=settings.get("WECHAT_QR_KEY"),
        REQUIRE_MIGRATED_DB=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config:
        app.config.update(config)
    if app.config["ACTIVATION_AVAILABLE"] and not app.testing:
        raise RuntimeError("Sandbox activation is available only in isolated tests until the Azure integration is verified.")
    try:
        app.extensions["device_code_cipher"] = (
            DeviceCodeCipher(app.config["DEVICE_CODE_KEY"]) if app.config["DEVICE_CODE_KEY"] else None
        )
    except DeviceCodeError:
        raise RuntimeError("DEVICE_CODE_KEY is invalid.") from None
    try:
        qr_key = app.config["WECHAT_QR_KEY"]
        app.extensions["wechat_qr_cipher"] = WechatQrCipher(qr_key) if qr_key else None
    except WechatCodeError:
        raise RuntimeError("WECHAT_QR_KEY is invalid.") from None
    if app.config["WECHAT_BINDING_AVAILABLE"] and (
        app.extensions["wechat_qr_cipher"] is None or app.config["APPROVAL_ONLY"]
    ):
        raise RuntimeError("WeChat binding requires WECHAT_QR_KEY outside approval-only mode.")
    if qr_key and qr_key in (app.config[key] for key in ("SECRET_KEY", "JWT_SECRET", "DEVICE_CODE_KEY")):
        raise RuntimeError("WECHAT_QR_KEY must be independent of other secrets.")
    for key in ("SECRET_KEY", "JWT_SECRET"):
        if not app.config[key] or len(app.config[key]) < 32:
            raise RuntimeError(f"{key} must contain at least 32 characters.")
    if not app.config["DATABASE_URL"]:
        raise RuntimeError("DATABASE_URL is required.")
    for key in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"):
        if not app.config[key]:
            raise RuntimeError(f"{key} is required.")
    base_url = urlsplit(app.config["PUBLIC_BASE_URL"])
    if (
        base_url.scheme not in ("http", "https")
        or not base_url.hostname
        or base_url.path not in ("", "/")
        or base_url.query
        or base_url.fragment
        or base_url.username is not None
        or base_url.password is not None
    ):
        raise RuntimeError("PUBLIC_BASE_URL must be an HTTP(S) origin.")
    try:
        base_url.port
    except ValueError:
        raise RuntimeError("PUBLIC_BASE_URL has an invalid port.") from None
    if not app.config["COOKIE_SECURE"] and base_url.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise RuntimeError("Insecure cookies are allowed only for a localhost origin.")
    if base_url.scheme != "https" and base_url.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise RuntimeError("A non-localhost PUBLIC_BASE_URL must use HTTPS.")
    if base_url.scheme == "https" and not app.config["COOKIE_SECURE"]:
        raise RuntimeError("HTTPS origins require secure cookies.")
    if not app.config["ADMIN_GITHUB_LOGINS"].strip():
        raise RuntimeError("ADMIN_GITHUB_LOGINS is required.")
    if app.config["PAT_RENEWAL_AVAILABLE"] and (
        not app.config["PAT_ACTIVATION_AVAILABLE"] or app.config["APPROVAL_ONLY"]
    ):
        raise RuntimeError("PAT_RENEWAL_AVAILABLE requires PAT activation outside approval-only mode.")
    app.config["SESSION_COOKIE_SECURE"] = app.config["COOKIE_SECURE"]
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    app.extensions["db_engine"] = create_engine(
        app.config["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True,
        connect_args=database_connect_args(app.config["DATABASE_URL"]),
    )
    if app.config["REQUIRE_MIGRATED_DB"]:
        require_current_schema(app.extensions["db_engine"])
    release_gate_required = enabled()
    if release_gate_required:
        verify_gate(app.extensions["db_engine"])
    app.extensions["admin_logins"] = {
        item.strip().lower()
        for item in app.config["ADMIN_GITHUB_LOGINS"].replace("，", ",").split(",")
        if item.strip()
    }

    def db():
        if "db" not in g:
            g.db = Session(app.extensions["db_engine"], expire_on_commit=False)
        return g.db

    if release_gate_required:
        @app.before_request
        def release_admission():
            if request.path == "/api/health":
                return None
            try:
                g.release_activity = admit(app.extensions["db_engine"], "api")
            except (SQLAlchemyError, GateError):
                app.logger.error("ACA release gate unavailable")
                return jsonify(error="maintenance_gate_unavailable"), 503
            if g.release_activity is None:
                return jsonify(error="maintenance_in_progress"), 503
            return None

    @app.teardown_appcontext
    def close_db(error):
        database = g.pop("db", None)
        if database is not None:
            database.close()
        identifier = g.pop("release_activity", None)
        if identifier is not None and error is None:
            finish(app.extensions["db_engine"], identifier)

    @app.after_request
    def protect_resource_responses(response):
        if request.path in ("/api/admin/requests", "/api/v1/admin/requests", "/api/v1/admin/resources",
                            "/api/v1/admin/applicants") or request.path.startswith("/api/v1/admin/keepalive/"):
            response.headers["Cache-Control"] = "no-store"
            response.vary.add("Cookie")
            if "db" in g:
                # End the read snapshot after serialization, including error responses.
                # Never commit any incidental mutation in a read-only administrator query.
                g.db.rollback()
        if request.path == "/api/v1/resources" or request.path.startswith((
            "/api/v1/resources/", "/api/v1/admin/resources/",
        )):
            response.headers["Cache-Control"] = "no-store"
            response.vary.add("Cookie")
            if request.path.startswith("/api/v1/resources/") and request.path.endswith("/activation"):
                response.headers["Pragma"] = "no-cache"
        if request.path.startswith("/api/v1/resources/") and "/wechat-" in request.path:
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.vary.add("Cookie")
        return response

    def is_admin(user):
        return bool(user.admin_binding_login and user.admin_binding_login in app.extensions["admin_logins"])

    def bind_admin(user):
        configured_login = user.login.lower()
        if user.admin_binding_login or configured_login not in app.extensions["admin_logins"]:
            return
        existing = db().scalar(select(User.id).where(User.admin_binding_login == configured_login))
        if existing is None:
            user.admin_binding_login = configured_login
            append_audit(db(), user.id, "user", user.id, "admin_binding_created")

    def current_user():
        token = request.cookies.get("sandbox_session")
        if not token:
            return None
        try:
            claims = jwt.decode(
                token,
                app.config["JWT_SECRET"],
                algorithms=["HS256"],
                options={"require": ["exp", "sub", "csrf", "version"]},
            )
            user_id = int(claims["sub"])
        except (jwt.InvalidTokenError, ValueError, TypeError):
            return None
        user = db().get(User, user_id)
        if user is None or type(claims["version"]) is not int or claims["version"] != user.session_version:
            return None
        g.claims = claims
        return user

    def authenticated(admin=False):
        def decorator(func):
            @wraps(func)
            def wrapped(*args, **kwargs):
                user = current_user()
                if user is None:
                    return jsonify(error="authentication_required"), 401
                if admin and not is_admin(user):
                    return jsonify(error="admin_required"), 403
                if request.method not in ("GET", "HEAD", "OPTIONS"):
                    csrf = request.headers.get("X-CSRF-Token", "")
                    expected = g.claims.get("csrf")
                    if not isinstance(expected, str) or not hmac.compare_digest(csrf, expected):
                        return jsonify(error="csrf_invalid"), 403
                g.user = user
                return func(*args, **kwargs)

            return wrapped
        return decorator

    @app.errorhandler(ServiceError)
    def handle_service_error(error):
        if isinstance(error, WechatError):
            return jsonify(error=error.code, message=str(error)), error.status
        if isinstance(error, NotFoundError):
            return jsonify(error="not_found"), 404
        if isinstance(error, ForbiddenError):
            return jsonify(error="forbidden", message=str(error)), 403
        if isinstance(error, ConflictError):
            return jsonify(error="conflict", message=str(error)), 409
        return jsonify(error="invalid_request", message=str(error)), 400

    def page():
        try:
            limit = int(request.args.get("limit", 50))
            offset = int(request.args.get("offset", 0))
        except ValueError as exc:
            raise ServiceError("Invalid pagination.") from exc
        if limit < 1 or limit > 100 or offset < 0:
            raise ServiceError("Pagination limit must be between 1 and 100 and offset cannot be negative.")
        return limit, offset

    def serialize_request(item, admin=False, now=None, projection=None):
        result = {
            "id": item.id,
            "owner": item.owner.login,
            "purpose": item.purpose,
            "sandbox_type": item.sandbox_type,
            "status": item.status,
            "environment_name": item.environment_name,
            "delivery_status": item.delivery_status,
            "delivery_message": item.delivery_message,
            "decision_reason": item.decision_reason,
            "resource_id": item.resource.id if item.resource else None,
            "created_at": item.created_at.isoformat(),
        }
        if admin:
            resource = item.resource
            delivery = serialize_resource(resource, now=now) if resource else None
            result.update(
                owner_user_id=item.user_id,
                sandbox_creation_status=sandbox_creation_status(resource),
                delivery_status=delivery["provisioning_status"] if delivery else None,
                delivery_message=delivery["user_error_message"] if delivery else None,
                raw_status=item.status,
                raw_sandbox_type=item.sandbox_type,
            )
            if projection:
                result.update(projection)
        return result

    def wechat_available():
            return bool(app.config["WECHAT_BINDING_AVAILABLE"] and not app.config["APPROVAL_ONLY"]
                        and app.extensions["wechat_qr_cipher"] is not None)

    def serialize_resource(item, admin=False, now=None, projection=None):
        authorization_valid = has_resource_authorization(item, now)
        requires_reauthorization = not authorization_valid and item.provisioning_status == "completed"
        azure_sandbox_id = item.azure_sandbox_id
        if azure_sandbox_id is not None and not azure_sandbox_id.strip():
            app.logger.warning("resource=%s reason=blank_azure_sandbox_id", item.id)
            azure_sandbox_id = None
        result = {
            "id": item.id,
            "request_id": item.request_id,
            "owner": item.owner.login,
            "environment_name": item.environment_name,
            "azure_sandbox_id": azure_sandbox_id,
            "sandbox_creation_status": sandbox_creation_status(item),
            "provisioning_status": "awaiting_reauthorization" if requires_reauthorization else item.provisioning_status,
            "lifecycle_status": item.lifecycle_status,
            "readiness_status": item.readiness_status if authorization_valid else "not_ready",
            "operation_type": item.operation_type,
            "operation_stage": item.operation_stage,
            "operation_id": item.operation_id,
            "device_auth_status": item.device_auth_status,
            "pat_existing_sandbox": item.azure_sandbox_id is not None and item.device_auth_status == "pat_ready",
            "pat_credential_reusable": item.device_auth_status == "pat_ready" and bool(item.pat_credential_name),
            "pat_update_eligible": has_pat_update_history(item),
            "pat_update_available": (
                app.config["PAT_RENEWAL_AVAILABLE"] and app.config["PAT_ACTIVATION_AVAILABLE"]
                and not app.config["APPROVAL_ONLY"]
            ),
            "can_update_pat": (
                has_pat_update_history(item) and item.operation_type is None
                and item.provisioning_status != "needs_reconciliation" and item.pat_update_status != "unknown"
                and app.config["PAT_RENEWAL_AVAILABLE"] and app.config["PAT_ACTIVATION_AVAILABLE"]
                and not app.config["APPROVAL_ONLY"]
            ),
            "pat_update_status": item.pat_update_status,
            "pat_verification_status": item.pat_verification_status,
            "pat_verification_method": "model_list",
            "pat_updated_at": item.pat_updated_at.isoformat() if item.pat_updated_at else None,
            "pat_verified_at": item.pat_verified_at.isoformat() if item.pat_verified_at else None,
            "identity_status": "not_verified" if item.device_auth_status != "legacy" else (
                "verified" if authorization_valid else "not_verified"
            ),
            "can_resume": authorization_valid or (
                item.failed_operation_type == "activate"
                and item.device_auth_status in ("not_started", "failed", "expired", "cancelled")
            ),
            "can_activate": (
                item.device_auth_status != "legacy"
                and item.lifecycle_status != "deleted"
                and (
                    item.operation_type == "activate"
                    or (
                        item.operation_type is None
                        and (
                            (item.azure_sandbox_id is None and item.provisioning_status in (
                                "awaiting_activation", "awaiting_delivery", "failed"
                            ))
                            or (
                                item.azure_sandbox_id is not None
                                and item.lifecycle_status == "running"
                                and item.provisioning_status in ("failed", "awaiting_reauthorization")
                                and item.failed_operation_type == "activate"
                            )
                        )
                    )
                )
            ),
            "can_refresh_status": (
                item.azure_sandbox_id is not None
                and item.operation_type is None
                and item.provisioning_status != "needs_reconciliation"
                and item.lifecycle_status != "deleted"
            ),
            "last_error_code": (
                "copilot_authorization_required"
                if requires_reauthorization and item.pat_update_status == "not_started" else item.last_error_code
            ),
            "user_error_message": (
                "Copilot reauthorization is required."
                if requires_reauthorization and item.pat_update_status == "not_started" else item.user_error_message
            ),
            "manual_readiness_by": item.manual_readiness_by,
            "manual_readiness_at": item.manual_readiness_at.isoformat() if item.manual_readiness_at else None,
            "created_at": item.created_at.isoformat(),
        }
        if admin:
            result["owner_user_id"] = item.owner_user_id
            result["sandbox_type"] = item.application.sandbox_type if item.application else "unknown"
            result["raw_sandbox_type"] = item.application.sandbox_type if item.application else None
            for field in ("provisioning_status", "lifecycle_status", "readiness_status"):
                result[f"raw_{field}"] = getattr(item, field)
                if result[field] not in ADMIN_STATUS_ORDER[field]:
                    result[field] = "unknown"
            if result["sandbox_type"] not in ADMIN_STATUS_ORDER["sandbox_type"]:
                result["sandbox_type"] = "unknown"
            result["diagnostic_details"] = item.diagnostic_details
            result["failed_operation_type"] = item.failed_operation_type
        if projection:
            result.update(projection)
        if item.owner_user_id == g.user.id:
            count = binding_count(db(), item.id)
            reason = add_block_reason(item, count, wechat_available())
            result.update(
                activation_completed=initialized(item), can_manage_wechat=initialized(item) or count > 0,
                can_add_wechat=reason is None, wechat_add_block_reason=reason, wechat_binding_count=count,
            )
        return result

    def admin_query_parameters(fields, ids=(), extra=()):
        allowed = {"limit", "offset", "sort_by", "sort_order", *fields, *ids, *extra}
        if set(request.args) - allowed:
            raise ServiceError("Unknown query parameter.")
        values = {}
        for key in request.args:
            items = request.args.getlist(key)
            if key not in fields and len(items) != 1:
                raise ServiceError("Repeated single-value query parameter.")
            if any(not item.strip() for item in items):
                raise ServiceError("Empty query parameter.")
            if key in fields:
                if any(item not in (*ADMIN_STATUS_ORDER[key], "unknown") for item in items):
                    raise ServiceError("Invalid query value.")
                values[key] = list(dict.fromkeys(items))
            else:
                values[key] = items[0]
        for key in ("limit", "offset", "owner_user_id", "request_id"):
            if key in values and (not values[key].isascii() or not values[key].isdigit()):
                raise ServiceError("Invalid integer query value.")
        for key in ids:
            if key not in values:
                continue
            if key == "resource_id":
                try:
                    if str(UUID(values[key])) != values[key].lower():
                        raise ValueError()
                    values[key] = str(UUID(values[key]))
                except ValueError as exc:
                    raise ServiceError("Invalid resource ID.") from exc
            elif int(values[key]) < 1:
                raise ServiceError("ID must be a positive integer.")
            else:
                values[key] = int(values[key])
        if "created_only" in values and values["created_only"] not in ("true", "false"):
            raise ServiceError("Invalid created_only value.")
        if ("sort_by" in values) != ("sort_order" in values):
            raise ServiceError("Sort field and order must be supplied together.")
        if "sort_by" in values and (
            values["sort_by"] not in ("owner", "created_at", *fields)
            or values["sort_order"] not in ("asc", "desc")
        ):
            raise ServiceError("Invalid sorting.")
        return values, page()

    def admin_order(model, projection, values, default):
        field = values.get("sort_by")
        if not field:
            return default
        descending = values["sort_order"] == "desc"
        tail = [model.created_at.desc(), model.id.desc()]
        if field == "owner":
            expression = func.lower(User.login)
            return [case((nonblank_query_value(User.login), 0), else_=1), expression.desc() if descending else expression.asc(),
                    User.id.asc(), *tail]
        if field == "created_at":
            return [case((model.created_at.is_(None), 1), else_=0),
                    model.created_at.desc() if descending else model.created_at.asc(), model.id.desc()]
        expression = projection[field]
        rank = case(*[(expression == value, index) for index, value in enumerate(ADMIN_STATUS_ORDER[field])],
                    else_=len(ADMIN_STATUS_ORDER[field]))
        return [case((expression == "unknown", 1), else_=0), rank.desc() if descending else rank.asc(), *tail]

    def admin_list_response(statement, order, pagination, serializer, now):
        # Authentication, COUNT and page share the request Session's short read transaction.
        begin_admin_read()
        total = db().scalar(statement.with_only_columns(func.count(), maintain_column_froms=True))
        limit, offset = pagination
        records = db().execute(statement.order_by(*order).limit(limit).offset(offset)).all()
        items = []
        for record in records:
            projection = dict(list(record._mapping.items())[1:])
            if "unknown" in projection.values():
                app.logger.warning("Unrecognized administrator list projection: record=%s", record[0].id)
            items.append(serializer(record[0], admin=True, now=now, projection=projection))
        response = jsonify(items)
        response.headers["X-Total-Count"] = str(total)
        response.headers["Cache-Control"] = "no-store"
        return response

    def begin_admin_read():
        connection = db().connection()
        # Python sqlite3 legacy transaction mode does not BEGIN for SELECT. Make the
        # short snapshot explicit; MySQL already uses the Session's read transaction.
        if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN")

    def visible_resource(resource_id):
        item = db().get(SandboxResource, resource_id)
        if item is None or (item.owner_user_id != g.user.id and not is_admin(g.user)):
            raise NotFoundError("Resource not found.")
        return item

    def owned_resource(resource_id):
        item = db().get(SandboxResource, resource_id)
        if item is None or item.owner_user_id != g.user.id:
            raise NotFoundError("Resource not found.")
        return item

    def wechat_endpoint(func):
        protected = authenticated()(func)

        @wraps(func)
        def wrapped(*args, **kwargs):
            try:
                return protected(*args, **kwargs)
            except SQLAlchemyError:
                db().rollback()
                app.logger.error("WeChat database operation failed; outcome must be checked before retrying")
                return jsonify(error="status_unavailable"), 503
        return wrapped

    def wechat_items(resource):
        items = db().scalars(select(WechatInstance).join(
            WechatBinding, WechatBinding.instance_id == WechatInstance.id,
        ).where(WechatBinding.resource_id == resource.id).order_by(WechatInstance.created_at)).all()
        return items

    @app.get("/api/v1/resources/<resource_id>/wechat-bindings")
    @wechat_endpoint
    def wechat_list(resource_id):
        resource = owned_resource(resource_id)
        items = wechat_items(resource)
        available = wechat_available()
        reason = add_block_reason(resource, len(items), available)
        return jsonify(items=[serialize_instance(item, login_capabilities(db(), resource, item, available))
                              for item in items], can_add=reason is None,
                       add_block_reason=reason, removed_access_warning=True)

    @app.post("/api/v1/resources/<resource_id>/wechat-bindings")
    @wechat_endpoint
    def wechat_create(resource_id):
        resource = owned_resource(resource_id)
        item = create_binding(db(), resource, g.user.id, request.get_json(silent=True),
                              request.headers.get("Idempotency-Key", ""), available=wechat_available())
        return jsonify(instance_result(item)), 202

    @app.get("/api/v1/resources/<resource_id>/wechat-binding-requests/<create_key>")
    @wechat_endpoint
    def wechat_request_result(resource_id, create_key):
        owned_resource(resource_id)
        item = db().scalar(select(WechatInstance).where(
            WechatInstance.resource_id == resource_id, WechatInstance.create_key == create_key,
        ))
        if item is None:
            raise NotFoundError("Request not found.")
        return jsonify(instance_result(item))

    @app.get("/api/v1/resources/<resource_id>/wechat-bindings/<binding_id>")
    @wechat_endpoint
    def wechat_detail(resource_id, binding_id):
        resource = owned_resource(resource_id)
        item = find_instance(db(), resource_id, binding_id)
        return jsonify(serialize_instance(item, login_capabilities(db(), resource, item, wechat_available())))

    @app.get("/api/v1/resources/<resource_id>/wechat-bindings/<binding_id>/login")
    @wechat_endpoint
    def wechat_login(resource_id, binding_id):
        resource = owned_resource(resource_id)
        item = find_instance(db(), resource_id, binding_id)
        result = {
            "login_status": item.login_status, "qr_generation": item.qr_generation,
            "outcome_status": item.outcome_status,
            "login_deadline": aware(item.login_deadline).isoformat() if item.login_deadline else None,
            "observed_at": aware(item.last_observed_at).isoformat() if item.last_observed_at else None,
            **login_capabilities(db(), resource, item, wechat_available()),
        }
        now = utcnow()
        if item.qr_ciphertext and (
            item.login_status != "waiting" or not item.qr_valid_until
            or aware(item.qr_valid_until) <= now or resource.lifecycle_status != "running"
        ):
            # Retire only the exact observed QR, not a newer publication from the worker.
            db().query(WechatInstance).filter_by(id=item.id, current_attempt_id=item.current_attempt_id,
                                                qr_generation=item.qr_generation,
                                                qr_ciphertext=item.qr_ciphertext).update(
                {"qr_ciphertext": None, "qr_valid_until": None}, synchronize_session=False)
            db().commit()
        elif item.qr_ciphertext:
            cipher = app.extensions["wechat_qr_cipher"]
            if cipher is None:
                return jsonify(error="qr_unavailable"), 503
            try:
                result["qr_payload"] = cipher.decrypt(
                    item.qr_ciphertext, item.resource_id, item.id, item.current_attempt_id,
                    item.qr_generation, item.qr_valid_until, now,
                )
            except WechatCodeError:
                app.logger.warning("WeChat QR could not be decrypted for the requested binding")
                return jsonify(error="qr_unavailable"), 503
            result["valid_until"] = aware(item.qr_valid_until).isoformat()
        return jsonify(result)

    @app.post("/api/v1/resources/<resource_id>/wechat-bindings/<binding_id>/login-retries")
    @wechat_endpoint
    def wechat_retry_login(resource_id, binding_id):
        resource = owned_resource(resource_id)
        attempt = retry_login(db(), resource, binding_id, g.user.id, request.get_json(silent=True),
                              request.headers.get("Idempotency-Key", ""), available=wechat_available())
        return jsonify(attempt_id=attempt.id, state=attempt.stage), 202

    @app.delete("/api/v1/resources/<resource_id>/wechat-bindings/<binding_id>")
    @wechat_endpoint
    def wechat_remove(resource_id, binding_id):
        resource = owned_resource(resource_id)
        return jsonify(remove_binding(db(), resource, binding_id, g.user.id, request.get_json(silent=True)))

    @app.post("/api/v1/resources/<resource_id>/wechat-bindings/<binding_id>/reconcile")
    @wechat_endpoint
    def wechat_reconcile(resource_id, binding_id):
        resource = owned_resource(resource_id)
        reconcile_binding(db(), resource, binding_id)
        return jsonify(outcome="accepted"), 202

    @app.get("/api/health")
    def health():
        try:
            db().execute(text("SELECT 1"))
            require_current_schema(app.extensions["db_engine"], attempts=1)
            if release_gate_required:
                verify_gate(app.extensions["db_engine"])
        except (SQLAlchemyError, RuntimeError):
            app.logger.warning("Database or schema health check failed")
            return jsonify(status="unavailable", database="unavailable_or_schema_outdated"), 503
        return jsonify(status="ok", database="ok")

    @app.get("/api/auth/github")
    def github_login():
        if not app.config["GITHUB_CLIENT_ID"] or not app.config["GITHUB_CLIENT_SECRET"]:
            return jsonify(error="github_oauth_not_configured"), 503
        session.clear()
        state = secrets.token_urlsafe(32)
        session["oauth_state"] = state
        session["oauth_started_at"] = int(time.time())
        params = {
            "client_id": app.config["GITHUB_CLIENT_ID"],
            "redirect_uri": app.config["PUBLIC_BASE_URL"].rstrip("/") + "/api/auth/callback",
            "scope": "read:user",
            "state": state,
        }
        return redirect("https://github.com/login/oauth/authorize?" + urlencode(params))

    @app.get("/api/auth/callback")
    def github_callback():
        expected = session.pop("oauth_state", None)
        started_at = session.pop("oauth_started_at", None)
        state = request.args.get("state", "")
        code = request.args.get("code", "")
        age = int(time.time()) - started_at if type(started_at) is int else -1
        if (
            not isinstance(expected, str)
            or not hmac.compare_digest(expected, state)
            or not code
            or age < 0
            or age > 600
        ):
            app.logger.warning(
                "GitHub OAuth callback rejected: session_state_present=%s, state_matches=%s, code_present=%s, age_valid=%s",
                isinstance(expected, str),
                isinstance(expected, str) and hmac.compare_digest(expected, state),
                bool(code),
                0 <= age <= 600,
            )
            return jsonify(error="oauth_state_or_code_invalid"), 400
        try:
            response = requests.post(
                "https://github.com/login/oauth/access_token",
                data={
                    "client_id": app.config["GITHUB_CLIENT_ID"],
                    "client_secret": app.config["GITHUB_CLIENT_SECRET"],
                    "code": code,
                    "redirect_uri": app.config["PUBLIC_BASE_URL"].rstrip("/") + "/api/auth/callback",
                },
                headers={"Accept": "application/json"},
                timeout=10,
            )
            response.raise_for_status()
            token_response = response.json()
            token = token_response.get("access_token") if isinstance(token_response, dict) else None
            if not isinstance(token, str) or not token:
                return jsonify(error="github_authorization_failed"), 401
            profile_response = requests.get(
                "https://api.github.com/user",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                timeout=10,
            )
            profile_response.raise_for_status()
            profile = profile_response.json()
        except (requests.RequestException, ValueError):
            app.logger.warning("GitHub OAuth or profile request failed")
            return jsonify(error="github_unavailable"), 502
        if not isinstance(profile, dict):
            return jsonify(error="github_profile_invalid"), 502
        github_id, login = profile.get("id"), profile.get("login")
        if type(github_id) is not int or github_id <= 0 or not isinstance(login, str) or not login or len(login) > 255:
            return jsonify(error="github_profile_invalid"), 502
        user = db().scalar(select(User).where(User.github_id == github_id))
        if user is None:
            user = User(github_id=github_id, login=login)
            db().add(user)
        else:
            user.login = login
        try:
            db().flush()
            bind_admin(user)
            db().execute(update(User).where(User.id == user.id).values(session_version=User.session_version + 1))
            db().commit()
        except IntegrityError:
            db().rollback()
            app.logger.warning("GitHub identity or administrator binding conflicted")
            return jsonify(error="identity_binding_conflict"), 409
        db().refresh(user)
        csrf = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        signed = jwt.encode(
            {
                "sub": str(user.id), "csrf": csrf, "version": user.session_version,
                "iat": now, "exp": now + timedelta(hours=8),
            },
            app.config["JWT_SECRET"],
            algorithm="HS256",
        )
        session.clear()
        result = redirect("/")
        result.set_cookie(
            "sandbox_session", signed, max_age=8 * 60 * 60, httponly=True,
            secure=app.config["COOKIE_SECURE"], samesite="Lax", path="/",
        )
        return result

    @app.get("/api/session")
    @app.get("/api/v1/me")
    @authenticated()
    def whoami():
        return jsonify(
            login=g.user.login,
            github_user_id=g.user.github_id,
            is_admin=is_admin(g.user),
            copilot_authorized=has_valid_authorization(g.user),
            authorization_status="not_implemented",
            approval_only=app.config["APPROVAL_ONLY"],
            activation_available=app.config["ACTIVATION_AVAILABLE"],
            pat_activation_available=app.config["PAT_ACTIVATION_AVAILABLE"] and not app.config["APPROVAL_ONLY"],
            copilot_auth_status=g.user.copilot_auth_status,
            csrf=g.claims["csrf"],
        )

    @app.post("/api/auth/logout")
    @authenticated()
    def logout():
        db().execute(update(User).where(User.id == g.user.id).values(session_version=User.session_version + 1))
        db().commit()
        result = jsonify(ok=True)
        result.delete_cookie("sandbox_session", path="/", secure=app.config["COOKIE_SECURE"], httponly=True, samesite="Lax")
        session.clear()
        return result

    @app.get("/api/v1/me/copilot-authorization")
    @authenticated()
    def copilot_authorization():
        return jsonify(
            status=g.user.copilot_auth_status,
            authorized=has_valid_authorization(g.user),
            automatic_flow_available=False,
            token_flow_available=False,
        )

    @app.post("/api/v1/me/copilot-authorization/flows")
    @app.post("/api/v1/me/copilot-authorization/token")
    @authenticated()
    def unavailable_copilot_authorization():
        return jsonify(
            error="copilot_authorization_unavailable",
            message="Copilot entitlement and host authorization cannot yet be verified; no token was stored.",
        ), 503

    @app.delete("/api/v1/me/copilot-authorization")
    @authenticated()
    def remove_copilot_authorization():
        user = g.user
        user.copilot_auth_status = "revoked"
        user.copilot_subject_id = None
        user.copilot_auth_type = None
        user.copilot_token_ciphertext = None
        user.copilot_token_key_version = None
        user.copilot_token_expires_at = None
        user.copilot_token_verified_at = None
        resources = db().scalars(
            select(SandboxResource).where(
                SandboxResource.owner_user_id == user.id,
                SandboxResource.lifecycle_status != "deleted",
                SandboxResource.device_auth_status == "legacy",
            ).with_for_update()
        ).all()
        for item in resources:
            item.readiness_status = "not_ready"
            item.manual_readiness_by = None
            item.manual_readiness_at = None
            if item.operation_type in ("create", "initialize"):
                in_flight = bool(item.operation_stage and item.operation_stage.endswith("_in_flight"))
                item.provisioning_status = "needs_reconciliation" if in_flight else "awaiting_reauthorization"
                if in_flight:
                    item.failed_operation_type = item.operation_type
                    item.operation_stage = "reconciliation_required"
                    item.last_error_code = "operation_outcome_unknown"
                else:
                    item.operation_stage = None
                    item.operation_id = None
                item.operation_type = None
                item.lease_owner = None
                item.lease_expires_at = None
            elif item.provisioning_status != "needs_reconciliation":
                item.provisioning_status = "awaiting_reauthorization"
            item.user_error_message = (
                "The operation outcome is unknown; an administrator must reconcile it."
                if item.provisioning_status == "needs_reconciliation"
                else "Copilot reauthorization is required."
            )
        append_audit(db(), user.id, "user", user.id, "copilot_authorization_removed")
        db().commit()
        return jsonify(
            status="revoked",
            message="Platform credentials were removed; credentials in existing snapshots may remain.",
        )

    @app.get("/api/requests")
    @app.get("/api/v1/requests")
    @authenticated()
    def list_requests():
        limit, offset = page()
        items = db().scalars(
            select(SandboxRequest)
            .where(SandboxRequest.user_id == g.user.id)
            .order_by(SandboxRequest.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return jsonify([serialize_request(item) for item in items])

    @app.post("/api/requests")
    @app.post("/api/v1/requests")
    @authenticated()
    def create_request():
        data = request.get_json()
        if not isinstance(data, dict) or not isinstance(data.get("purpose"), str):
            return jsonify(error="invalid_request"), 400
        item = submit_request(db(), g.user, data["purpose"])
        return jsonify(serialize_request(item)), 201

    @app.get("/api/v1/requests/<int:request_id>")
    @authenticated()
    def request_detail(request_id):
        item = db().get(SandboxRequest, request_id)
        if item is None or (item.user_id != g.user.id and not is_admin(g.user)):
            raise NotFoundError("Request not found.")
        return jsonify(serialize_request(item))

    @app.post("/api/v1/requests/<int:request_id>/withdraw")
    @authenticated()
    def withdraw(request_id):
        item = db().get(SandboxRequest, request_id)
        if item is None or item.user_id != g.user.id:
            raise NotFoundError("Request not found.")
        return jsonify(serialize_request(withdraw_request(db(), g.user, request_id)))

    @app.get("/api/admin/requests")
    @app.get("/api/v1/admin/requests")
    @authenticated(admin=True)
    def admin_requests():
        now = datetime.now(timezone.utc)
        values, pagination = admin_query_parameters(("status", "sandbox_type"), ("owner_user_id", "request_id"))
        projection = {
            "status": admin_status_bucket(SandboxRequest.status, "status"),
            "sandbox_type": admin_status_bucket(SandboxRequest.sandbox_type, "sandbox_type"),
            "delivery_status": case((SandboxResource.id.is_(None), None),
                                    else_=admin_resource_projection(now)["provisioning_status"]),
        }
        statement = select(SandboxRequest, *[expr.label(key) for key, expr in projection.items()]).outerjoin(
            User, User.id == SandboxRequest.user_id
        ).outerjoin(SandboxResource, SandboxResource.request_id == SandboxRequest.id)
        for field in ("status", "sandbox_type"):
            if field in values:
                statement = statement.where(projection[field].in_(values[field]))
        for field, column in (("owner_user_id", SandboxRequest.user_id), ("request_id", SandboxRequest.id)):
            if field in values:
                statement = statement.where(column == values[field])
        statement = statement.options(joinedload(SandboxRequest.owner),
                                      joinedload(SandboxRequest.resource).joinedload(SandboxResource.owner))
        return admin_list_response(statement, admin_order(SandboxRequest, projection, values, [SandboxRequest.id.desc()]),
                                   pagination, serialize_request, now)

    @app.get("/api/v1/admin/applicants")
    @authenticated(admin=True)
    def admin_applicants():
        # Candidate lookup is independent of all business list filters.
        values, (limit, offset) = admin_query_parameters((), extra=("q",))
        if "sort_by" in values:
            raise ServiceError("Candidate sorting is fixed.")
        q = values.get("q", "").strip()
        if len(q) > 255:
            raise ServiceError("Candidate query is too long.")
        statement = select(User).where(or_(
            exists().where(SandboxRequest.user_id == User.id),
            exists().where(SandboxResource.owner_user_id == User.id),
        ))
        if q:
            escaped = q.lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
            statement = statement.where(func.lower(User.login).like(f"%{escaped}%", escape="!"))
        begin_admin_read()
        total = db().scalar(statement.with_only_columns(func.count(), maintain_column_froms=True))
        items = db().scalars(statement.order_by(func.lower(User.login), User.id).limit(limit).offset(offset)).all()
        response = jsonify([{"id": item.id, "login": item.login, "github_user_id": item.github_id} for item in items])
        response.headers["X-Total-Count"] = str(total)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/admin/requests/<int:request_id>/decision")
    @app.post("/api/v1/admin/requests/<int:request_id>/decision")
    @authenticated(admin=True)
    def decision(request_id):
        data = request.get_json()
        if not isinstance(data, dict) or not isinstance(data.get("decision"), str):
            return jsonify(error="invalid_request"), 400
        reason = data.get("reason", "")
        name = data.get("environment_name")
        if not isinstance(reason, str) or (name is not None and not isinstance(name, str)):
            return jsonify(error="invalid_request"), 400
        item = decide_request(db(), g.user, request_id, data["decision"], reason, name)
        return jsonify(serialize_request(item))

    @app.get("/api/v1/admin/requests/<int:request_id>/environment-name-suggestion")
    @authenticated(admin=True)
    def environment_name_suggestion(request_id):
        item = db().get(SandboxRequest, request_id)
        if item is None:
            raise NotFoundError("Request not found.")
        if item.status != "pending":
            raise ConflictError("Only a pending request can be reviewed.")
        return jsonify(environment_name=propose_environment_name(db(), item.owner.login))

    @app.get("/api/admin/audit")
    @app.get("/api/v1/admin/audit-events")
    @authenticated(admin=True)
    def audit_events():
        limit, offset = page()
        entries = db().scalars(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit).offset(offset)).all()
        return jsonify([
            {
                "id": entry.id, "request_id": entry.request_id,
                "actor": entry.actor.login if entry.actor else "system", "action": entry.action,
                "target_type": entry.target_type, "target_id": entry.target_id,
                "reason": entry.reason, "created_at": entry.created_at.isoformat(),
            }
            for entry in entries
        ])

    @authenticated(admin=True)
    def manage_keepalive_rules():
        if request.method in ("GET", "HEAD"):
            snapshot = read_rules(db())
        else:
            body = request.get_json(silent=True)
            if (not isinstance(body, dict) or set(body) != {"expected_version", "rules"}
                    or type(body["expected_version"]) is not int or body["expected_version"] < 1):
                raise ServiceError("An expected rule version and an ordered list of rules are required.")
            try:
                rules = normalize_rules(body["rules"])
            except ValueError as error:
                raise ServiceError(str(error)) from None
            database = db()
            with bounded_rule_lock(database.connection()):
                current = read_rules(database, lock=True)
                if current.version != body["expected_version"]:
                    raise ConflictError("Keepalive rules changed. Reload the current configuration.")
                snapshot = RulesSnapshot(current.version + 1, rules, utcnow())
                updated = database.execute(update(SandboxKeepaliveRules).where(
                    SandboxKeepaliveRules.id == RULE_ID, SandboxKeepaliveRules.version == current.version,
                ).values(version=snapshot.version, rules=rules, updated_at=snapshot.updated_at))
                if updated.rowcount != 1:
                    raise ConflictError("Keepalive rules changed. Reload the current configuration.")
                append_audit(database, g.user.id, "keepalive_rules", RULE_ID, "keepalive_rules_updated",
                             reason=json.dumps({
                                 "old_version": current.version, "new_version": snapshot.version,
                                 "old_rules": current.rules, "new_rules": rules,
                             }, separators=(",", ":")))
                database.flush()
            database.commit()
        return jsonify(version=snapshot.version, rules=snapshot.rules,
                       updated_at=snapshot.updated_at.replace(tzinfo=timezone.utc).isoformat())

    @app.route("/api/v1/admin/keepalive/rules", methods=["GET", "PUT"])
    def keepalive_rules():
        try:
            return manage_keepalive_rules()
        except (SQLAlchemyError, InvalidStoredRules):
            app.logger.warning("Keepalive rules could not be read or saved.")
            return jsonify(error="keepalive_rules_unavailable",
                           message="Keepalive rules are temporarily unavailable. Reload before retrying."), 503

    @app.get("/api/v1/admin/keepalive/sandboxes")
    @authenticated(admin=True)
    def keepalive_sandboxes():
        limit, offset = page()
        statement = select(SandboxConditionalKeepalive, SandboxResource).select_from(SandboxResource).join(
            SandboxRequest, SandboxRequest.id == SandboxResource.request_id
        ).outerjoin(
            SandboxConditionalKeepalive, SandboxConditionalKeepalive.resource_id == SandboxResource.id
        ).where(
            SandboxRequest.sandbox_type == "copilot",
            or_(and_(*candidate_conditions()), SandboxConditionalKeepalive.status == "disabled",
                and_(SandboxResource.provisioning_status == "completed",
                     SandboxResource.lifecycle_status.not_in(("deleting", "deleted")),
                     or_(SandboxResource.azure_sandbox_id.is_(None), SandboxResource.azure_sandbox_id == ""))),
        )
        total = db().scalar(select(func.count()).select_from(statement.subquery()))
        entries = db().execute(statement.order_by(SandboxConditionalKeepalive.enabled_at.desc(),
                                                   SandboxResource.id.desc())
                               .limit(limit).offset(offset)).all()
        response = jsonify([{
            "id": resource.id, "azure_sandbox_id": resource.azure_sandbox_id,
            "environment_name": resource.environment_name,
            "status": ("identity_unverified" if not resource.azure_sandbox_id or
                       (plan and plan.last_outcome == "identity_unverified") else
                       plan.status if plan else "pending_enrollment"),
            "interval_seconds": plan.interval_seconds if plan else None,
            "generation": plan.generation if plan else None,
            "next_check_at": plan.next_check_at.isoformat() if plan else None,
            "last_outcome": plan.last_outcome if plan else None,
            "last_error_code": plan.last_error_code if plan else None,
        } for plan, resource in entries])
        response.headers["X-Total-Count"] = str(total)
        return response

    @app.patch("/api/v1/admin/keepalive/sandboxes/<resource_id>")
    @authenticated(admin=True)
    def update_keepalive_sandbox(resource_id):
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {"interval_seconds", "expected_generation"}:
            raise ServiceError("An interval and expected generation are required.")
        interval = body["interval_seconds"]
        expected = body["expected_generation"]
        if type(interval) is not int or not 150 <= interval <= 600 or type(expected) is not int or expected < 0:
            raise ServiceError("The interval must be an integer between 150 and 600.")
        now = utcnow()
        old_interval = db().scalar(select(SandboxConditionalKeepalive.interval_seconds).where(
            SandboxConditionalKeepalive.resource_id == resource_id,
            SandboxConditionalKeepalive.generation == expected,
        ))
        updated = db().execute(update(SandboxConditionalKeepalive).where(
            SandboxConditionalKeepalive.resource_id == resource_id,
            SandboxConditionalKeepalive.status == "active",
            SandboxConditionalKeepalive.generation == expected,
            or_(SandboxConditionalKeepalive.last_outcome.is_(None),
                SandboxConditionalKeepalive.last_outcome != "identity_unverified"),
            exists(select(SandboxResource.id).join(SandboxRequest).where(
                SandboxResource.id == resource_id, *candidate_conditions(),
            )),
        ).values(interval_seconds=interval, configured_at=now,
                 next_check_at=now + timedelta(seconds=interval),
                 generation=SandboxConditionalKeepalive.generation + 1,
                 lease_owner=None, lease_expires_at=None))
        if updated.rowcount != 1:
            db().rollback()
            plan = db().get(SandboxConditionalKeepalive, resource_id)
            if plan is None:
                raise NotFoundError("Keepalive plan not found.")
            raise ConflictError("The keepalive configuration changed; reload it.")
        append_audit(db(), g.user.id, "resource", resource_id, "keepalive_interval_updated",
                     reason=f"interval_seconds: {old_interval} -> {interval}")
        db().commit()
        return jsonify(id=resource_id, interval_seconds=interval, generation=expected + 1,
                       configured_at=now.isoformat(),
                       next_check_at=(now + timedelta(seconds=interval)).isoformat())

    @app.get("/api/v1/admin/keepalive/attempts")
    @authenticated(admin=True)
    def keepalive_attempts():
        limit, offset = page()
        resource_id = request.args.get("resource_id")
        if resource_id is not None and (not resource_id or len(resource_id) > 36):
            raise ServiceError("Invalid resource ID.")
        def parse_bound(name):
            value = request.args.get(name)
            if value is None:
                return None
            try:
                date = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                raise ServiceError("Invalid UTC time range.") from None
            if date.tzinfo is None or date.utcoffset() != timedelta(0):
                raise ServiceError("Time range must use UTC.")
            return date
        start, end = parse_bound("from"), parse_bound("to")
        if start and end and start > end:
            raise ServiceError("Invalid time range.")
        cutoff = utcnow() - timedelta(days=90)
        statement = select(SandboxKeepaliveAttempt).where(SandboxKeepaliveAttempt.recorded_at >= cutoff)
        if resource_id:
            statement = statement.where(SandboxKeepaliveAttempt.resource_id == resource_id)
        if start:
            statement = statement.where(SandboxKeepaliveAttempt.recorded_at >= start)
        if end:
            statement = statement.where(SandboxKeepaliveAttempt.recorded_at <= end)
        total = db().scalar(select(func.count()).select_from(statement.subquery()))
        entries = db().scalars(statement.order_by(SandboxKeepaliveAttempt.recorded_at.desc(),
                                                 SandboxKeepaliveAttempt.id.desc())
                               .limit(limit).offset(offset)).all()
        response = jsonify([{
            "id": item.id, "resource_id": item.resource_id,
            "sandbox_id": item.sandbox_id_snapshot, "recorded_at": item.recorded_at.isoformat(),
            "interval_seconds": item.interval_seconds, "status": item.status,
            "error_code": item.error_code,
            "matched_host": item.matched_host, "decision_type": item.decision_type,
            "rule_version": item.rule_version,
        } for item in entries])
        response.headers["X-Total-Count"] = str(total)
        return response

    @app.get("/api/v1/resources")
    @authenticated()
    def resources():
        limit, offset = page()
        items = db().scalars(
            select(SandboxResource)
            .where(SandboxResource.owner_user_id == g.user.id)
            .order_by(SandboxResource.created_at.desc(), SandboxResource.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return jsonify([serialize_resource(item) for item in items])

    @app.get("/api/v1/resources/<resource_id>")
    @authenticated()
    def resource_detail(resource_id):
        return jsonify(serialize_resource(visible_resource(resource_id), admin=is_admin(g.user)))

    @app.get("/api/v1/resources/<resource_id>/activation")
    @authenticated()
    def activation_status(resource_id):
        item = owned_resource(resource_id)
        if item.operation_stage == "pat_credential_in_flight":
            db().execute(
                update(SandboxResource)
                .where(
                    SandboxResource.id == item.id,
                    SandboxResource.operation_stage == "pat_credential_in_flight",
                    SandboxResource.operation_type.is_(None),
                    SandboxResource.updated_at < datetime.now(timezone.utc) - timedelta(minutes=10),
                )
                .values(
                    provisioning_status="needs_reconciliation",
                    operation_stage="reconciliation_required",
                    device_auth_status="unknown",
                    last_error_code="operation_outcome_unknown",
                    user_error_message="Credential outcome is unknown; an administrator must reconcile it.",
                    updated_at=datetime.now(timezone.utc),
                )
                .execution_options(synchronize_session=False)
            )
            db().commit()
            db().refresh(item)
        resource_state = serialize_resource(item)
        result = {
            "device_auth_status": item.device_auth_status,
            "pat_existing_sandbox": resource_state["pat_existing_sandbox"],
            "pat_credential_reusable": resource_state["pat_credential_reusable"],
            "identity_status": "not_verified",
            "provisioning_status": item.provisioning_status,
            "operation_type": item.operation_type,
            "operation_stage": item.operation_stage,
            "last_error_code": item.last_error_code,
            "can_activate": resource_state["can_activate"],
            "can_cancel": (
                item.operation_type == "activate"
                and item.operation_stage in ("queued", "device_start", "device_poll")
                and item.device_auth_status not in ("pat_pending", "pat_ready")
            ),
        }
        expires_at = item.device_code_expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if item.device_auth_status == "awaiting_user" and expires_at is not None and expires_at > datetime.now(timezone.utc):
            cipher = app.extensions["device_code_cipher"]
            if cipher is None or not item.device_user_code_ciphertext or not item.operation_id:
                return jsonify(error="device_code_unavailable"), 503
            try:
                user_code = cipher.decrypt(item.device_user_code_ciphertext, item.id, item.operation_id)
            except DeviceCodeError:
                app.logger.warning("The device code could not be decrypted for its activation")
                return jsonify(error="device_code_unavailable"), 503
            result.update(
                user_code=user_code,
                verification_uri="https://github.com/login/device",
                expires_at=expires_at.isoformat(),
            )
        elif item.device_auth_status == "awaiting_user" and (
            expires_at is None or expires_at <= datetime.now(timezone.utc)
        ):
            result["device_auth_status"] = "expired"
            if item.device_user_code_ciphertext is not None:
                db().execute(
                    update(SandboxResource)
                    .where(
                        SandboxResource.id == item.id,
                        SandboxResource.device_auth_status == "awaiting_user",
                        or_(
                            SandboxResource.device_code_expires_at.is_(None),
                            SandboxResource.device_code_expires_at <= datetime.now(timezone.utc),
                        ),
                    )
                    .values(device_user_code_ciphertext=None)
                    .execution_options(synchronize_session=False)
                )
                db().commit()
        return jsonify(result)

    @app.post("/api/v1/resources/<resource_id>/activation")
    @authenticated()
    def activate_resource(resource_id):
        resource = owned_resource(resource_id)
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("confirmed") is not True:
            return jsonify(error="confirmation_required"), 400
        if app.config["PAT_ACTIVATION_AVAILABLE"] and not app.config["APPROVAL_ONLY"]:
            if resource.pat_credential_name and resource.device_auth_status == "pat_ready":
                item = enqueue_activation(db(), g.user, resource_id)
                return jsonify(serialize_resource(item)), 202
            pat = data.get("pat")
            if (
                not isinstance(pat, str) or not pat.startswith("github_pat_")
                or len(pat) <= len("github_pat_") or len(pat) > 4096
                or any(c.isspace() for c in pat)
            ):
                return jsonify(error="invalid_pat"), 400
            try:
                azure = app.extensions.get("pat_azure_client") or create_client_from_env()
            except (KeyError, ValueError):
                return jsonify(error="azure_configuration_invalid"), 503
            item = reserve_pat_activation(db(), g.user, resource_id)
            operation_id = item.operation_id
            credential_name = item.pat_credential_name
            try:
                azure.create_pat_credential(credential_name, pat)
            except AmbiguousOperationError:
                finish_pat_submission(db(), resource_id, operation_id, outcome="unknown")
                return jsonify(error="credential_outcome_unknown"), 503
            except AzureSandboxError:
                finish_pat_submission(db(), resource_id, operation_id, outcome="failed")
                return jsonify(error="pat_credential_failed"), 502
            finish_pat_submission(db(), resource_id, operation_id, outcome="accepted")
            db().expire_all()
            return jsonify(serialize_resource(owned_resource(resource_id))), 202
        if not app.config["ACTIVATION_AVAILABLE"] or app.extensions["device_code_cipher"] is None:
            return jsonify(
                error="activation_unavailable",
                message="Azure delivery and the Sandbox device authorization integration are not yet available.",
            ), 503
        item = enqueue_activation(db(), g.user, resource_id)
        return jsonify(serialize_resource(item)), 202

    @app.get("/api/v1/resources/<resource_id>/pat")
    @authenticated()
    def pat_update_status(resource_id):
        return jsonify(serialize_resource(owned_resource(resource_id)))

    @app.post("/api/v1/resources/<resource_id>/pat")
    @authenticated()
    def update_resource_pat(resource_id):
        owned_resource(resource_id)
        if not (
            app.config["PAT_RENEWAL_AVAILABLE"] and app.config["PAT_ACTIVATION_AVAILABLE"]
            and not app.config["APPROVAL_ONLY"]
        ):
            return jsonify(error="pat_update_unavailable"), 503
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("confirmed") is not True:
            return jsonify(error="confirmation_required"), 400
        pat = data.get("pat")
        if (
            not isinstance(pat, str) or not pat.startswith("github_pat_") or len(pat) <= len("github_pat_")
            or len(pat) > 4096 or any(c.isspace() for c in pat)
        ):
            return jsonify(error="invalid_pat"), 400
        try:
            azure = app.extensions.get("pat_azure_client") or create_client_from_env()
        except (KeyError, ValueError):
            return jsonify(error="azure_configuration_invalid"), 503
        item = reserve_pat_update(db(), g.user, resource_id)
        operation_id, credential_name = item.operation_id, item.pat_credential_name
        try:
            remote = azure.get(item.azure_sandbox_id)
            if (
                remote.get("id") != item.azure_sandbox_id
                or remote.get("credentialRefs") != [credential_name]
                or not isinstance(remote.get("labels"), dict)
                or remote["labels"].get("platform-resource") != item.id
            ):
                finish_pat_update_submission(db(), resource_id, operation_id, outcome="failed")
                return jsonify(error="pat_update_binding_invalid"), 409
            azure.get_credential_state(credential_name)
        except (AzureSandboxError, ValueError):
            finish_pat_update_submission(db(), resource_id, operation_id, outcome="failed")
            return jsonify(error="pat_update_preflight_failed"), 502
        try:
            azure.create_pat_credential(credential_name, pat)
        except AmbiguousOperationError:
            finish_pat_update_submission(db(), resource_id, operation_id, outcome="unknown")
            return jsonify(error="credential_outcome_unknown"), 503
        except AzureSandboxError:
            finish_pat_update_submission(db(), resource_id, operation_id, outcome="failed")
            return jsonify(error="pat_update_failed"), 502
        finish_pat_update_submission(db(), resource_id, operation_id, outcome="accepted")
        db().expire_all()
        return jsonify(serialize_resource(owned_resource(resource_id))), 202

    @app.post("/api/v1/resources/<resource_id>/activation/cancel")
    @authenticated()
    def cancel_resource_activation(resource_id):
        owned_resource(resource_id)
        item = cancel_activation(db(), g.user, resource_id)
        return jsonify(serialize_resource(item)), 202

    @app.post("/api/v1/resources/<resource_id>/stop")
    @app.post("/api/v1/resources/<resource_id>/resume")
    @authenticated()
    def resource_operation(resource_id):
        visible_resource(resource_id)
        operation = request.path.rsplit("/", 1)[-1]
        item = enqueue_resource_operation(db(), g.user, resource_id, operation)
        return jsonify(serialize_resource(item)), 202

    @app.post("/api/v1/resources/<resource_id>/readiness-confirmation")
    @authenticated()
    def resource_readiness(resource_id):
        visible_resource(resource_id)
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("confirmed") is not True:
            return jsonify(error="confirmation_required"), 400
        reason = data.get("reason", "")
        if not isinstance(reason, str):
            return jsonify(error="invalid_request"), 400
        item = confirm_readiness(db(), g.user, resource_id, reason, is_admin=is_admin(g.user))
        return jsonify(serialize_resource(item, admin=is_admin(g.user)))

    @app.post("/api/v1/resources/<resource_id>/refresh")
    @authenticated()
    def resource_refresh(resource_id):
        visible_resource(resource_id)
        item = refresh_resource_status(db(), g.user, resource_id, is_admin=is_admin(g.user))
        return jsonify(serialize_resource(item, admin=is_admin(g.user))), 202

    @app.get("/api/v1/admin/resources")
    @authenticated(admin=True)
    def admin_resources():
        now = datetime.now(timezone.utc)
        fields = ("provisioning_status", "lifecycle_status", "readiness_status", "sandbox_type")
        values, pagination = admin_query_parameters(fields, ("owner_user_id", "resource_id"), ("created_only",))
        projection = admin_resource_projection(now)
        statement = select(SandboxResource, *[expr.label(key) for key, expr in projection.items()]).outerjoin(
            SandboxRequest, SandboxRequest.id == SandboxResource.request_id
        ).outerjoin(User, User.id == SandboxResource.owner_user_id)
        for field in fields:
            if field in values:
                statement = statement.where(projection[field].in_(values[field]))
        for field, column in (("owner_user_id", SandboxResource.owner_user_id), ("resource_id", SandboxResource.id)):
            if field in values:
                statement = statement.where(column == values[field])
        if values.get("created_only") == "true":
            statement = statement.where(nonblank_query_value(SandboxResource.azure_sandbox_id))
        statement = statement.options(joinedload(SandboxResource.owner), joinedload(SandboxResource.application))
        return admin_list_response(
            statement, admin_order(SandboxResource, projection, values,
                                   [SandboxResource.created_at.desc(), SandboxResource.id.desc()]),
            pagination, serialize_resource, now,
        )

    @app.post("/api/v1/admin/resources/<resource_id>/retry")
    @authenticated(admin=True)
    def admin_retry_resource(resource_id):
        item = retry_resource(db(), g.user, resource_id)
        return jsonify(serialize_resource(item, admin=True)), 202

    @app.post("/api/v1/admin/resources/<resource_id>/reconcile-create")
    @authenticated(admin=True)
    def admin_reconcile_create(resource_id):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("confirmed") is not True:
            return jsonify(error="confirmation_required"), 400
        candidate_id = data.get("azure_sandbox_id")
        if not isinstance(candidate_id, str):
            return jsonify(error="invalid_request"), 400
        item = reconcile_created_resource(db(), g.user, resource_id, candidate_id.strip())
        return jsonify(serialize_resource(item, admin=True)), 202

    @app.delete("/api/v1/admin/resources/<resource_id>")
    @authenticated(admin=True)
    def admin_delete_resource(resource_id):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("confirmed") is not True:
            return jsonify(error="confirmation_required"), 400
        item = delete_resource(db(), g.user, resource_id)
        return jsonify(serialize_resource(item, admin=True)), 202 if item.operation_type else 200

    return app
