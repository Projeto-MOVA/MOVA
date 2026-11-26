import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
import pyotp
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db import get_db, initialize_database
from app.dependencies import current_user, roles_allowed
from app.integrations import freight_provider, payment_gateway
from app.models import (
    AuditLog, InventoryMovement, Order, OrderStatusHistory, Payment, Product, User, Variant, utcnow,
)
from app.repositories import order_by_public_id, product_by_id
from app.schemas import (
    CheckoutRequest, LoginRequest, OrderStatusRequest, POSRequest, PaymentRequest,
    PaymentWebhook, ProductCreate, ProductPatch, RegisterRequest, ReturnRequest,
    StaffCreateRequest, StockAdjustment, TokenResponse, VariantCreate, VariantPatch,
)
from app.security import (
    SecurityConfigurationError, create_access_token, encrypt_sensitive, hash_password,
    verify_password, verify_totp,
)
from app.services import (
    DomainError,     audit, confirm_payment, create_pos_sale, create_product, create_site_order,
    create_variant, create_workbook_export, effective_price, import_workbook,
    inventory_report, sales_by_channel, set_stock_movement, stockouts_report,
    turnover_report, validate_before_payment,
)

app = FastAPI(
    title="Fitness Fashion Store API",
    version="1.0.0",
    description="Backend API for a shared-stock fitness fashion store. OpenAPI is available at /docs.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Payment-Signature"],
)


@app.middleware("http")
async def disable_catalog_stock_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/products"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.on_event("startup")
def startup() -> None:
    initialize_database()


@app.get("/health", tags=["operations"])
def health():
    return {"status": "ok"}


@app.exception_handler(DomainError)
async def domain_error_handler(_request: Request, exc: DomainError):
    return Response(
        content=json.dumps({
            "error": exc.code, "message": exc.message, "details": exc.details,
        }, ensure_ascii=False),
        status_code=exc.status_code,
        media_type="application/json",
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request: Request, exc: RequestValidationError):
    fields = [
        {key: value for key, value in error.items() if key not in ("input", "ctx")}
        for error in exc.errors()
    ]
    return Response(
        content=json.dumps({
            "error": "validation_error",
            "message": "Request data is invalid.",
            "details": {"fields": fields},
        }, ensure_ascii=False, default=str),
        status_code=422,
        media_type="application/json",
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(_request: Request, _exc: IntegrityError):
    return Response(
        content=json.dumps({
            "error": "integrity_conflict",
            "message": "A unique value or data integrity rule was violated.",
            "details": None,
        }),
        status_code=409,
        media_type="application/json",
    )


@app.post("/auth/register", response_model=TokenResponse, status_code=201, tags=["authentication"])
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.email == payload.email.lower())):
        raise DomainError(409, "email_already_registered", "This email is already registered.")
    try:
        user = User(
            name=payload.name,
            email=payload.email.lower(),
            phone=payload.phone,
            cpf_ciphertext=encrypt_sensitive(payload.cpf),
            password_hash=hash_password(payload.password),
            role="customer",
            marketing_consent=payload.marketing_consent,
            address_line=payload.address_line,
            address_number=payload.address_number,
            address_complement=payload.address_complement,
            neighborhood=payload.neighborhood,
            city=payload.city,
            state=payload.state,
            postal_code=payload.postal_code,
        )
    except SecurityConfigurationError as exc:
        raise DomainError(503, "security_configuration_error", str(exc)) from exc
    db.add(user)
    db.flush()
    audit(db, user.id, "customer.registered", "user", user.id, source="site")
    db.commit()
    return TokenResponse(
        access_token=create_access_token(user.id, user.role),
        expires_in=settings.access_token_minutes * 60,
    )


@app.post("/auth/login", response_model=TokenResponse, tags=["authentication"])
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise DomainError(401, "invalid_credentials", "Email or password is incorrect.")
    if user.role != "customer":
        if not user.totp_ciphertext:
            raise DomainError(403, "admin_2fa_required", "Administrator account has no configured 2FA.")
        try:
            valid = verify_totp(user.totp_ciphertext, payload.totp_code)
        except SecurityConfigurationError as exc:
            raise DomainError(503, "security_configuration_error", str(exc)) from exc
        if not valid:
            raise DomainError(401, "invalid_2fa_code", "A valid administrator TOTP code is required.")
    return TokenResponse(
        access_token=create_access_token(user.id, user.role),
        expires_in=settings.access_token_minutes * 60,
    )


@app.get("/auth/me", tags=["authentication"])
def me(user: User = Depends(current_user)):
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role}


@app.post("/admin/users", status_code=201, tags=["administration"])
def create_staff_user(
    payload: StaffCreateRequest,
    _actor: User = Depends(roles_allowed("owner")),
    db: Session = Depends(get_db),
):
    email = payload.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise DomainError(409, "email_already_registered", "This email is already registered.")
    secret = pyotp.random_base32()
    try:
        user = User(
            name=payload.name,
            email=email,
            phone="",
            cpf_ciphertext=encrypt_sensitive(""),
            password_hash=hash_password(payload.temporary_password),
            role=payload.role,
            totp_ciphertext=encrypt_sensitive(secret),
            address_line="",
            address_number="",
            neighborhood="",
            city="",
            state="",
            postal_code="",
        )
    except SecurityConfigurationError as exc:
        raise DomainError(503, "security_configuration_error", str(exc)) from exc
    db.add(user)
    db.flush()
    audit(db, _actor.id, "staff.created", "user", user.id, new={"role": user.role})
    db.commit()
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "totp_provisioning_uri": pyotp.TOTP(secret).provisioning_uri(
            name=user.email, issuer_name="Fitness Store"
        ),
        "warning": "Show this provisioning URI once to the staff member; use a temporary password.",
    }


@app.get("/privacy/me", tags=["privacy"])
def export_personal_data(
    user: User = Depends(roles_allowed("customer")),
):
    try:
        from app.security import decrypt_sensitive
        cpf = decrypt_sensitive(user.cpf_ciphertext)
    except SecurityConfigurationError as exc:
        raise DomainError(503, "security_configuration_error", str(exc)) from exc
    return {
        "name": user.name, "email": user.email, "phone": user.phone, "cpf": cpf,
        "marketing_consent": user.marketing_consent,
        "address": {
            "line": user.address_line, "number": user.address_number,
            "complement": user.address_complement, "neighborhood": user.neighborhood,
            "city": user.city, "state": user.state, "postal_code": user.postal_code,
        },
    }


@app.delete("/privacy/me", status_code=204, tags=["privacy"])
def anonymize_personal_data(
    user: User = Depends(roles_allowed("customer")),
    db: Session = Depends(get_db),
):
    user.email = f"deleted-{user.id}-{secrets.token_hex(8)}@anonymized.invalid"
    user.name = "Anonymized customer"
    user.phone = ""
    try:
        user.cpf_ciphertext = encrypt_sensitive("")
    except SecurityConfigurationError as exc:
        raise DomainError(503, "security_configuration_error", str(exc)) from exc
    user.marketing_consent = False
    user.address_line = ""
    user.address_number = ""
    user.address_complement = None
    user.neighborhood = ""
    user.city = ""
    user.state = ""
    user.postal_code = ""
    user.is_active = False
    audit(db, user.id, "privacy.personal_data_anonymized", "user", user.id,
          new={"anonymized": True}, source="site")
    db.commit()
    return Response(status_code=204)


@app.get("/products", tags=["catalog"])
def list_products(
    audience: str | None = None,
    size: str | None = None,
    color_family: str | None = None,
    db: Session = Depends(get_db),
):
    query = select(Product).options(selectinload(Product.variants)).where(Product.active.is_(True))
    products = db.scalars(query.order_by(Product.name)).all()
    results = []
    for product in products:
        variants = [v for v in product.variants if v.active]
        if audience and product.audience != audience:
            continue
        if size:
            variants = [v for v in variants if v.size.casefold() == size.casefold() and v.stock > 0]
            if not variants:
                continue
        if color_family:
            variants = [v for v in variants if v.color_family.casefold() == color_family.casefold()]
            if not variants:
                continue
        results.append({
            "id": product.id, "name": product.name, "description": product.description,
            "composition": product.composition, "category": product.category,
            "audience": product.audience, "size_scale": product.size_scale,
            "variants": [availability(v) for v in sorted(variants, key=lambda x: (x.color_name, x.size_order))],
        })
    return results


def availability(variant: Variant) -> dict:
    return {
        "variant_id": variant.id, "sku": variant.sku, "color_name": variant.color_name,
        "color_hex": variant.color_hex, "color_family": variant.color_family,
        "size": variant.size, "size_order": variant.size_order, "stock": variant.stock,
        "available": variant.stock > 0, "last_units": 0 < variant.stock <= 3,
        "price": variant.price, "promotional_price": variant.promotional_price,
        "current_price": effective_price(variant),
    }


@app.post("/products", status_code=201, tags=["catalog"])
def add_product(
    payload: ProductCreate,
    actor: User = Depends(roles_allowed("owner", "manager", "inventory")),
    db: Session = Depends(get_db),
):
    product = create_product(db, actor, payload)
    return {"id": product.id, "name": product.name}


@app.get("/products/{product_id}", tags=["catalog"])
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = product_by_id(db, product_id)
    if not product or not product.active:
        raise DomainError(404, "product_not_found", "Product was not found.")
    return {
        "id": product.id, "name": product.name, "description": product.description,
        "composition": product.composition, "category": product.category,
        "audience": product.audience, "size_scale": product.size_scale,
        "variants": [availability(v) for v in sorted(product.variants, key=lambda x: (x.color_name, x.size_order)) if v.active],
    }


@app.patch("/products/{product_id}", tags=["catalog"])
def patch_product(
    product_id: int,
    payload: ProductPatch,
    actor: User = Depends(roles_allowed("owner", "manager", "inventory", "marketing")),
    db: Session = Depends(get_db),
):
    product = db.get(Product, product_id)
    if not product:
        raise DomainError(404, "product_not_found", "Product was not found.")
    updates = payload.model_dump(exclude_unset=True)
    old = {key: getattr(product, key) for key in updates}
    for key, value in updates.items():
        setattr(product, key, value)
    audit(db, actor.id, "product.updated", "product", product.id, old=old, new=updates)
    db.commit()
    return {"id": product.id, "updated": sorted(updates)}


@app.post("/products/{product_id}/variants", status_code=201, tags=["catalog"])
def add_variant(
    product_id: int,
    payload: VariantCreate,
    actor: User = Depends(roles_allowed("owner", "manager", "inventory")),
    db: Session = Depends(get_db),
):
    product = db.get(Product, product_id)
    if not product:
        raise DomainError(404, "product_not_found", "Product was not found.")
    variant = create_variant(db, actor, product, payload)
    db.commit()
    return {"id": variant.id, "sku": variant.sku, "stock": variant.stock}


@app.patch("/variants/{variant_id}", tags=["catalog"])
def patch_variant(
    variant_id: int,
    payload: VariantPatch,
    actor: User = Depends(roles_allowed("owner", "manager", "inventory")),
    db: Session = Depends(get_db),
):
    variant = db.get(Variant, variant_id)
    if not variant:
        raise DomainError(404, "variant_not_found", "Variant was not found.")
    updates = payload.model_dump(exclude_unset=True)
    new_price = updates.get("price", variant.price)
    promo_price = updates.get("promotional_price", variant.promotional_price)
    if promo_price is not None and promo_price >= new_price:
        raise DomainError(422, "invalid_promotion", "Promotional price must be lower than regular price.")
    if (updates.get("promo_starts_at", variant.promo_starts_at) is None) != (
        updates.get("promo_ends_at", variant.promo_ends_at) is None
    ):
        raise DomainError(422, "invalid_promotion", "Both promotion dates must be supplied.")
    starts_at = updates.get("promo_starts_at", variant.promo_starts_at)
    ends_at = updates.get("promo_ends_at", variant.promo_ends_at)
    if starts_at and ends_at and ends_at <= starts_at:
        raise DomainError(422, "invalid_promotion", "Promotion end must be later than its start.")
    old = {key: getattr(variant, key) for key in updates}
    old_price = variant.price
    old_promotional_price = variant.promotional_price
    for key, value in updates.items():
        setattr(variant, key, value)
    audit(db, actor.id, "variant.updated", "variant", variant.id, old=old, new=updates)
    if "price" in updates or "promotional_price" in updates:
        audit(db, actor.id, "price.changed", "variant", variant.id,
              old={"price": old_price, "promo": old_promotional_price},
              new={"price": variant.price, "promo": variant.promotional_price})
    db.commit()
    return {"variant_id": variant.id, "updated": sorted(updates)}


@app.get("/products/{product_id}/availability", tags=["catalog"])
def get_availability(product_id: int, db: Session = Depends(get_db)):
    product = product_by_id(db, product_id)
    if not product or not product.active:
        raise DomainError(404, "product_not_found", "Product was not found.")
    return {
        "product_id": product.id,
        "variants": [availability(v) for v in sorted(product.variants, key=lambda x: (x.color_name, x.size_order)) if v.active],
    }


@app.post("/variants/{variant_id}/stock-movements", status_code=201, tags=["inventory"])
def stock_movement(
    variant_id: int,
    payload: StockAdjustment,
    actor: User = Depends(roles_allowed("owner", "manager", "inventory")),
    db: Session = Depends(get_db),
):
    movement = set_stock_movement(db, actor, variant_id, payload)
    return {"id": movement.id, "variant_id": variant_id, "quantity_delta": movement.quantity_delta}


@app.post("/inventory/import", tags=["inventory"])
async def import_inventory(
    request: Request,
    actor: User = Depends(roles_allowed("owner", "manager", "inventory")),
    db: Session = Depends(get_db),
):
    content = await request.body()
    if not content:
        raise DomainError(400, "empty_upload", "Attach an XLSX workbook in the request body.")
    return import_workbook(db, actor, content)


@app.get("/inventory/export", tags=["inventory"])
def export_inventory(
    _actor: User = Depends(roles_allowed("owner", "manager", "inventory")),
    db: Session = Depends(get_db),
):
    return Response(
        content=create_workbook_export(db),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="inventory.xlsx"'},
    )


@app.get("/shipping/quote", tags=["shipping"])
def shipping_quote(
    postal_code: str = Query(min_length=8, max_length=9),
    variant_id: int = Query(gt=0),
    quantity: int = Query(default=1, ge=1, le=100),
    option: str = Query(pattern="^(pickup|correios|carrier)$"),
    db: Session = Depends(get_db),
):
    normalized_postal_code = "".join(x for x in postal_code if x.isdigit())
    if len(normalized_postal_code) != 8:
        raise DomainError(422, "invalid_postal_code", "CEP must contain 8 digits.")
    if option == "pickup":
        return {"option": "pickup", "amount": "0.00", "currency": "BRL", "estimated_days": 0}
    variant = db.scalar(select(Variant).options(selectinload(Variant.product)).where(Variant.id == variant_id))
    if not variant:
        raise DomainError(404, "variant_not_found", "Variant was not found.")
    product = variant.product
    return freight_provider.quote(
        normalized_postal_code,
        product.shipping_weight_kg * quantity,
        (product.shipping_length_cm, product.shipping_width_cm, product.shipping_height_cm),
    )


@app.post("/orders", status_code=201, tags=["orders"])
def create_order(
    payload: CheckoutRequest,
    customer: User = Depends(roles_allowed("customer")),
    db: Session = Depends(get_db),
):
    order = create_site_order(db, customer, payload)
    return order_response(order)


def order_response(order: Order) -> dict:
    return {
        "order_id": order.public_id, "channel": order.channel, "status": order.status,
        "subtotal": order.subtotal, "shipping_amount": order.shipping_amount,
        "total": order.total, "created_at": order.created_at,
        "items": [
            {"sku": item.sku_snapshot, "product": item.product_snapshot,
             "color": item.color_snapshot, "size": item.size_snapshot,
             "unit_price": item.unit_price, "quantity": item.quantity}
            for item in order.items
        ],
    }


@app.get("/orders", tags=["orders"])
def list_orders(
    status: str | None = None,
    channel: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("customer", "owner", "manager", "sales", "inventory"):
        raise DomainError(403, "permission_denied", "Your role cannot list orders.")
    query = select(Order)
    if user.role == "customer":
        query = query.where(Order.user_id == user.id)
    if status:
        query = query.where(Order.status == status)
    if channel:
        if channel not in ("site", "physical_store"):
            raise DomainError(422, "invalid_channel", "Channel must be site or physical_store.")
        query = query.where(Order.channel == channel)
    rows = db.scalars(
        query.order_by(Order.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return [
        {
            "order_id": order.public_id, "channel": order.channel, "status": order.status,
            "subtotal": order.subtotal, "shipping_amount": order.shipping_amount,
            "total": order.total, "created_at": order.created_at,
        }
        for order in rows
    ]


@app.get("/orders/{public_id}", tags=["orders"])
def get_order(
    public_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    order = order_by_public_id(db, public_id)
    if not order:
        raise DomainError(404, "order_not_found", "Order was not found.")
    if user.role not in ("customer", "owner", "manager", "sales", "inventory"):
        raise DomainError(403, "permission_denied", "Your role cannot view orders.")
    if user.role == "customer" and order.user_id != user.id:
        raise DomainError(403, "permission_denied", "You can only view your own orders.")
    if user.role == "sales" and order.channel == "site" and order.user_id != user.id:
        raise DomainError(403, "permission_denied", "Sales role cannot view another customer's site order.")
    return order_response(order)


@app.post("/orders/{public_id}/payments", status_code=201, tags=["payments"])
def start_payment(
    public_id: str,
    payload: PaymentRequest,
    customer: User = Depends(roles_allowed("customer")),
    db: Session = Depends(get_db),
):
    order = order_by_public_id(db, public_id)
    if not order or order.user_id != customer.id or order.channel != "site":
        raise DomainError(404, "order_not_found", "Payable site order was not found.")
    validate_before_payment(db, order)
    if payload.method == "card" and payload.installments > 1 and order.total / payload.installments < Decimal("5"):
        raise DomainError(422, "installment_minimum", "Each installment must be at least R$ 5,00.")
    result = payment_gateway.create_payment(
        order.public_id, order.total, payload.method, payload.installments
    )
    payment = Payment(
        order_id=order.id,
        provider_reference=result.provider_reference,
        method=payload.method,
        status=result.status,
        installments=payload.installments,
    )
    order.payment_method = payload.method
    db.add(payment)
    audit(db, customer.id, "payment.created", "order", order.public_id,
          new={"method": payload.method}, source="site")
    db.commit()
    return {"order_id": order.public_id, "provider_reference": result.provider_reference,
            "status": result.status, "instructions": result.client_payload}


@app.post("/integrations/payments/webhook", tags=["payments"])
async def payment_webhook(
    request: Request,
    x_payment_signature: str = Header(default=""),
    db: Session = Depends(get_db),
):
    if not settings.payment_webhook_secret:
        raise DomainError(503, "webhook_not_configured", "Payment webhook secret is not configured.")
    raw_body = await request.body()
    expected = hmac.new(
        settings.payment_webhook_secret.encode(), raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, x_payment_signature):
        raise DomainError(401, "invalid_webhook_signature", "Webhook signature is invalid.")
    try:
        payload = PaymentWebhook.model_validate_json(raw_body)
    except ValidationError as exc:
        raise DomainError(422, "invalid_webhook_payload", "Payment webhook payload is invalid.") from exc
    payment = db.scalar(select(Payment).where(Payment.provider_reference == payload.provider_reference))
    if not payment:
        raise DomainError(404, "payment_not_found", "Provider reference was not found.")
    order = db.get(Order, payment.order_id)
    if not order:
        raise DomainError(404, "order_not_found", "Payment order was not found.")
    if payload.amount != order.total:
        audit(
            db, None, "payment.amount_mismatch", "order", order.public_id,
            old={"expected_amount": order.total},
            new={"received_amount": payload.amount, "currency": payload.currency},
            source="system",
        )
        db.commit()
        raise DomainError(409, "payment_amount_mismatch", "Provider amount does not match the order total.")
    result = confirm_payment(db, payment, payload.event_id, payload.outcome)
    return {"accepted": True, "result": result}


@app.post("/pos/sales", status_code=201, tags=["point-of-sale"])
def pos_sale(
    payload: POSRequest,
    actor: User = Depends(roles_allowed("owner", "manager", "sales")),
    db: Session = Depends(get_db),
):
    order = create_pos_sale(db, actor, payload.items, payload.payment_method)
    return order_response(order)


_ALLOWED_STATUS_TRANSITIONS = {
    "paid": {"preparing"},
    "preparing": {"shipped"},
    "shipped": {"delivered", "return_requested"},
    "delivered": {"return_requested"},
    "awaiting_payment": {"cancelled"},
    "payment_failed": {"cancelled"},
    "payment_confirmed_stock_unavailable": {"cancelled"},
}


@app.patch("/orders/{public_id}/status", tags=["orders"])
def update_order_status(
    public_id: str,
    payload: OrderStatusRequest,
    actor: User = Depends(roles_allowed("owner", "manager", "sales")),
    db: Session = Depends(get_db),
):
    order = order_by_public_id(db, public_id)
    if not order:
        raise DomainError(404, "order_not_found", "Order was not found.")
    if payload.status not in _ALLOWED_STATUS_TRANSITIONS.get(order.status, set()):
        raise DomainError(409, "invalid_status_transition", "Requested order status transition is not allowed.")
    previous = order.status
    order.status = payload.status
    db.add(OrderStatusHistory(
        order_id=order.id, user_id=actor.id, old_status=previous, new_status=order.status
    ))
    audit(db, actor.id, "order.status_changed", "order", order.public_id,
          old={"status": previous}, new={"status": order.status})
    db.commit()
    return {"order_id": order.public_id, "status": order.status}


@app.get("/orders/{public_id}/history", tags=["orders"])
def order_history(
    public_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    order = order_by_public_id(db, public_id)
    if not order:
        raise DomainError(404, "order_not_found", "Order was not found.")
    if user.role == "customer" and order.user_id != user.id:
        raise DomainError(403, "permission_denied", "You can only view your own order history.")
    rows = db.scalars(
        select(OrderStatusHistory).where(OrderStatusHistory.order_id == order.id)
        .order_by(OrderStatusHistory.changed_at)
    )
    return [
        {"old_status": row.old_status, "new_status": row.new_status,
         "changed_at": row.changed_at, "user_id": row.user_id}
        for row in rows
    ]


@app.post("/orders/{public_id}/returns", tags=["orders"])
def receive_return(
    public_id: str,
    payload: ReturnRequest,
    actor: User = Depends(roles_allowed("owner", "manager", "sales", "inventory")),
    db: Session = Depends(get_db),
):
    order = order_by_public_id(db, public_id)
    if not order:
        raise DomainError(404, "order_not_found", "Order was not found.")
    if order.status not in ("return_requested", "delivered", "in_exchange"):
        raise DomainError(409, "return_not_receivable", "Only delivered or return-requested orders can be received.")
    db.scalar(
        select(Order).where(Order.id == order.id).with_for_update()
    )
    requested: dict[int, int] = {}
    for line in payload.items:
        requested[line.variant_id] = requested.get(line.variant_id, 0) + line.quantity
    for variant_id, quantity in requested.items():
        ordered = sum(item.quantity for item in order.items if item.variant_id == variant_id)
        already_returned = db.scalar(
            select(func.coalesce(func.sum(InventoryMovement.quantity_delta), 0)).where(
                InventoryMovement.order_id == order.id,
                InventoryMovement.variant_id == variant_id,
                InventoryMovement.movement_type == "return",
            )
        ) or 0
        if ordered == 0 or quantity + already_returned > ordered:
            raise DomainError(422, "return_quantity_exceeded", "Return quantity exceeds items in this order.")
    for variant_id, quantity in requested.items():
        movement_payload = StockAdjustment(
            quantity_delta=quantity, reason=payload.reason, movement_type="return"
        )
        set_stock_movement(
            db, actor, variant_id, movement_payload, order_id=order.id, commit=False
        )
    previous = order.status
    order.status = "in_exchange"
    db.add(OrderStatusHistory(
        order_id=order.id, user_id=actor.id, old_status=previous, new_status=order.status
    ))
    audit(db, actor.id, "order.return_received", "order", order.public_id,
          old={"status": previous}, new={"status": order.status})
    db.commit()
    return {"order_id": order.public_id, "status": order.status, "returned": requested}


@app.get("/reports/inventory", tags=["reports"])
def report_inventory(
    _actor: User = Depends(roles_allowed("owner", "manager", "inventory", "sales")),
    db: Session = Depends(get_db),
):
    return inventory_report(db)


def report_period(start: datetime | None, end: datetime | None):
    end = end or utcnow()
    start = start or end - timedelta(days=30)
    if start.tzinfo is None or end.tzinfo is None:
        raise DomainError(422, "timezone_required", "Report datetimes must include a timezone.")
    if start >= end:
        raise DomainError(422, "invalid_period", "Start must precede end.")
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


@app.get("/reports/sales-by-channel", tags=["reports"])
def report_sales_by_channel(
    start: datetime | None = None,
    end: datetime | None = None,
    _actor: User = Depends(roles_allowed("owner", "manager", "sales")),
    db: Session = Depends(get_db),
):
    start, end = report_period(start, end)
    return sales_by_channel(db, start, end)


@app.get("/reports/turnover", tags=["reports"])
def report_turnover(
    start: datetime | None = None,
    end: datetime | None = None,
    _actor: User = Depends(roles_allowed("owner", "manager", "inventory")),
    db: Session = Depends(get_db),
):
    start, end = report_period(start, end)
    return turnover_report(db, start, end)


@app.get("/reports/stockouts", tags=["reports"])
def report_stockouts(
    _actor: User = Depends(roles_allowed("owner", "manager", "inventory", "sales")),
    db: Session = Depends(get_db),
):
    return stockouts_report(db)


@app.get("/reports/cancellations", tags=["reports"])
def report_cancellations(
    _actor: User = Depends(roles_allowed("owner", "manager", "sales")),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(Order.status, func.count(Order.id))
        .where(Order.status.in_(("cancelled", "payment_confirmed_stock_unavailable")))
        .group_by(Order.status)
    )
    totals = {status: count for status, count in rows}
    return {
        "cancelled": totals.get("cancelled", 0),
        "payment_confirmed_without_stock": totals.get("payment_confirmed_stock_unavailable", 0),
    }


@app.get("/audit", tags=["audit"])
def audit_history(
    since: datetime | None = None,
    actor: User = Depends(roles_allowed("owner")),
    db: Session = Depends(get_db),
):
    retention_floor = utcnow() - timedelta(days=365)
    if since is not None and since.tzinfo is None:
        raise DomainError(422, "timezone_required", "Audit timestamp must include a timezone.")
    if since is None or since < retention_floor:
        since = retention_floor
    rows = db.scalars(
        select(AuditLog).where(AuditLog.occurred_at >= since)
        .order_by(AuditLog.occurred_at.desc()).limit(1000)
    )
    return [
        {
            "id": row.id, "actor_user_id": row.actor_user_id, "action": row.action,
            "entity_type": row.entity_type, "entity_id": row.entity_id,
            "old_value": row.old_value, "new_value": row.new_value,
            "source": row.source, "occurred_at": row.occurred_at,
        }
        for row in rows
    ]
