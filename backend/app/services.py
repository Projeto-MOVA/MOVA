import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AuditLog, InventoryMovement, Order, OrderItem, OrderStatusHistory, Payment,
    PaymentEvent, Product, User, Variant, utcnow,
)
from app.repositories import order_by_public_id, product_by_id, variant_by_id
from app.schemas import CheckoutRequest, ProductCreate, StockAdjustment, VariantCreate


class DomainError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        super().__init__(message)


def audit(
    db: Session, actor_id: int | None, action: str, entity_type: str, entity_id: Any,
    old: Any = None, new: Any = None, source: str = "admin",
) -> None:
    db.add(AuditLog(
        actor_user_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        old_value=json.dumps(old, default=str, ensure_ascii=False) if old is not None else None,
        new_value=json.dumps(new, default=str, ensure_ascii=False) if new is not None else None,
        source=source,
    ))


def effective_price(variant: Variant, now: datetime | None = None) -> Decimal:
    now = now or utcnow()
    starts = variant.promo_starts_at
    ends = variant.promo_ends_at
    if starts and starts.tzinfo is None:
        starts = starts.replace(tzinfo=timezone.utc)
    if ends and ends.tzinfo is None:
        ends = ends.replace(tzinfo=timezone.utc)
    if (
        variant.promotional_price is not None
        and (starts is None or starts <= now)
        and (ends is None or ends >= now)
    ):
        return variant.promotional_price
    return variant.price


def create_product(db: Session, actor: User, payload: ProductCreate) -> Product:
    data = payload.model_dump(exclude={"variants"})
    product = Product(**data)
    db.add(product)
    db.flush()
    for spec in payload.variants:
        create_variant(db, actor, product, spec, record_initial_stock=True)
    audit(db, actor.id, "product.created", "product", product.id, new={"name": product.name})
    db.commit()
    return product_by_id(db, product.id)


def create_variant(
    db: Session, actor: User, product: Product, spec: VariantCreate,
    record_initial_stock: bool = True,
) -> Variant:
    if product.size_scale == "one_size" and spec.size.lower() not in ("u", "único", "unico"):
        raise DomainError(422, "invalid_size_scale", "Variant size must match the product size scale.")
    if product.size_scale == "letters" and spec.size.isdigit():
        raise DomainError(422, "invalid_size_scale", "Letter-size products cannot use numeric sizes.")
    if product.size_scale == "numeric_br" and not spec.size.isdigit():
        raise DomainError(422, "invalid_size_scale", "Numeric-size products must use numeric sizes.")
    if spec.stock and not record_initial_stock:
        raise DomainError(422, "initial_stock_not_allowed", "Use a stock movement to add initial inventory.")
    values = spec.model_dump()
    initial_stock = values.pop("stock")
    variant = Variant(product_id=product.id, stock=initial_stock, **values)
    db.add(variant)
    db.flush()
    if initial_stock:
        db.add(InventoryMovement(
            variant_id=variant.id,
            user_id=actor.id,
            movement_type="receipt",
            quantity_delta=initial_stock,
            reason="Initial stock entered during SKU creation",
            source="admin",
        ))
        audit(db, actor.id, "stock.received", "variant", variant.id, old=0, new=initial_stock)
    audit(
        db, actor.id, "variant.created", "variant", variant.id,
        new={"sku": variant.sku, "price": variant.price},
    )
    audit(db, actor.id, "price.created", "variant", variant.id, new={"price": variant.price})
    return variant


def set_stock_movement(
    db: Session, actor: User, variant_id: int, adjustment: StockAdjustment,
    order_id: int | None = None, source: str = "admin", commit: bool = True,
) -> InventoryMovement:
    variant = variant_by_id(db, variant_id)
    if not variant or not variant.active:
        raise DomainError(404, "variant_not_found", "Active variant was not found.")
    old_stock = variant.stock
    if adjustment.movement_type in ("receipt", "return") and adjustment.quantity_delta < 0:
        raise DomainError(422, "invalid_movement", "Receipt and return movements must increase stock.")
    if adjustment.movement_type == "outbound" and adjustment.quantity_delta > 0:
        raise DomainError(422, "invalid_movement", "Outbound movements must decrease stock.")
    result = db.execute(
        update(Variant)
        .where(Variant.id == variant_id, Variant.stock + adjustment.quantity_delta >= 0)
        .values(stock=Variant.stock + adjustment.quantity_delta)
    )
    if result.rowcount != 1:
        db.rollback()
        raise DomainError(409, "insufficient_stock", "Movement would make stock negative.")
    movement = InventoryMovement(
        variant_id=variant_id,
        order_id=order_id,
        user_id=actor.id,
        movement_type=adjustment.movement_type,
        quantity_delta=adjustment.quantity_delta,
        reason=adjustment.reason,
        source=source,
    )
    db.add(movement)
    audit(db, actor.id, f"stock.{adjustment.movement_type}", "variant", variant_id,
          old=old_stock, new=old_stock + adjustment.quantity_delta, source=source)
    if commit:
        db.commit()
        db.refresh(movement)
    else:
        db.flush()
    return movement


def merge_lines(lines) -> dict[int, int]:
    merged: dict[int, int] = {}
    for line in lines:
        merged[line.variant_id] = merged.get(line.variant_id, 0) + line.quantity
    if any(quantity > 100 for quantity in merged.values()):
        raise DomainError(422, "quantity_limit", "Combined quantity for a SKU cannot exceed 100.")
    return merged


def _shipping_for(option: str) -> Decimal:
    if option == "pickup":
        return Decimal("0.00")
    raise DomainError(
        503,
        "shipping_provider_not_configured",
        "Correios/carrier quotes require a shipping provider and approved credentials.",
    )


def create_site_order(db: Session, customer: User, payload: CheckoutRequest) -> Order:
    items = merge_lines(payload.items)
    shipping = _shipping_for(payload.shipping_option)
    variants = {}
    subtotal = Decimal("0.00")
    for variant_id, quantity in items.items():
        variant = db.scalar(
            select(Variant).options(selectinload(Variant.product)).where(
                Variant.id == variant_id, Variant.active.is_(True)
            )
        )
        if not variant or not variant.product.active:
            raise DomainError(404, "variant_not_found", f"Variant {variant_id} is unavailable.")
        if variant.stock < quantity:
            raise DomainError(409, "insufficient_stock", f"SKU {variant.sku} has insufficient stock.")
        variants[variant_id] = variant
        subtotal += effective_price(variant) * quantity
    address = (
        f"{customer.address_line}, {customer.address_number}"
        f"{', ' + customer.address_complement if customer.address_complement else ''}; "
        f"{customer.neighborhood}; {customer.city}/{customer.state}; CEP {payload.shipping_postal_code}"
    )
    order = Order(
        public_id=str(uuid.uuid4()),
        user_id=customer.id,
        channel="site",
        status="awaiting_payment",
        subtotal=subtotal,
        shipping_amount=shipping,
        total=subtotal + shipping,
        shipping_postal_code=payload.shipping_postal_code,
        shipping_address_snapshot=address,
    )
    db.add(order)
    db.flush()
    for variant_id, quantity in items.items():
        variant = variants[variant_id]
        db.add(OrderItem(
            order_id=order.id,
            variant_id=variant.id,
            sku_snapshot=variant.sku,
            product_snapshot=variant.product.name,
            color_snapshot=variant.color_name,
            size_snapshot=variant.size,
            unit_price=effective_price(variant),
            quantity=quantity,
        ))
    db.add(OrderStatusHistory(
        order_id=order.id, user_id=customer.id, old_status="created", new_status=order.status
    ))
    audit(db, customer.id, "order.created", "order", order.public_id,
          new={"channel": "site", "total": order.total}, source="site")
    db.commit()
    return order_by_public_id(db, order.public_id)


def validate_before_payment(db: Session, order: Order) -> None:
    if order.status != "awaiting_payment":
        raise DomainError(409, "order_not_payable", "Order is not awaiting payment.")
    for item in order.items:
        variant = db.get(Variant, item.variant_id)
        if not variant or not variant.active or variant.stock < item.quantity:
            raise DomainError(
                409, "insufficient_stock", f"SKU {item.sku_snapshot} is no longer available.",
                {"variant_id": item.variant_id},
            )
        current = effective_price(variant)
        if current != item.unit_price:
            raise DomainError(
                409, "price_changed", "A product price changed; review the order before paying.",
                {"variant_id": variant.id, "old_price": str(item.unit_price), "current_price": str(current)},
            )


def create_pos_sale(db: Session, actor: User, lines, payment_method: str) -> Order:
    items = merge_lines(lines)
    loaded: dict[int, Variant] = {}
    subtotal = Decimal("0.00")
    for variant_id, quantity in items.items():
        variant = db.scalar(
            select(Variant).options(selectinload(Variant.product)).where(
                Variant.id == variant_id, Variant.active.is_(True)
            )
        )
        if not variant or not variant.product.active:
            raise DomainError(404, "variant_not_found", f"Variant {variant_id} is unavailable.")
        loaded[variant_id] = variant
        subtotal += effective_price(variant) * quantity
    order = Order(
        public_id=str(uuid.uuid4()),
        user_id=actor.id,
        responsible_user_id=actor.id,
        channel="physical_store",
        status="paid",
        payment_method=payment_method,
        subtotal=subtotal,
        shipping_amount=Decimal("0.00"),
        total=subtotal,
        shipping_postal_code="",
        shipping_address_snapshot="Physical store",
    )
    db.add(order)
    db.flush()
    for variant_id, quantity in items.items():
        variant = loaded[variant_id]
        result = db.execute(
            update(Variant)
            .where(Variant.id == variant_id, Variant.stock >= quantity)
            .values(stock=Variant.stock - quantity)
        )
        if result.rowcount != 1:
            db.rollback()
            raise DomainError(409, "insufficient_stock", f"SKU {variant.sku} is no longer available.")
        db.add(OrderItem(
            order_id=order.id,
            variant_id=variant.id,
            sku_snapshot=variant.sku,
            product_snapshot=variant.product.name,
            color_snapshot=variant.color_name,
            size_snapshot=variant.size,
            unit_price=effective_price(variant),
            quantity=quantity,
        ))
        db.add(InventoryMovement(
            variant_id=variant.id,
            order_id=order.id,
            user_id=actor.id,
            movement_type="sale_physical_store",
            quantity_delta=-quantity,
            reason="Paid point-of-sale order",
            source="admin",
        ))
    db.add(OrderStatusHistory(
        order_id=order.id, user_id=actor.id, old_status="created", new_status="paid"
    ))
    audit(db, actor.id, "pos.sale_created", "order", order.public_id,
          new={"channel": order.channel, "total": order.total})
    db.commit()
    return order_by_public_id(db, order.public_id)


class _PaymentStockUnavailable(Exception):
    pass


def confirm_payment(
    db: Session, payment: Payment, event_id: str, outcome: str,
) -> str:
    if db.scalar(select(PaymentEvent.id).where(PaymentEvent.provider_event_id == event_id)):
        return "duplicate"
    order = db.scalar(
        select(Order).options(selectinload(Order.items)).where(Order.id == payment.order_id)
    )
    if not order:
        raise DomainError(404, "order_not_found", "Payment order was not found.")
    db.add(PaymentEvent(
        provider_event_id=event_id, payment_id=payment.id, outcome=outcome
    ))
    if outcome == "failed":
        if order.status == "awaiting_payment":
            old = order.status
            order.status = "payment_failed"
            payment.status = "failed"
            db.add(OrderStatusHistory(order_id=order.id, old_status=old, new_status=order.status))
        db.commit()
        return "failed"
    payment.status = "paid"
    claimed = db.execute(
        update(Order)
        .where(Order.id == order.id, Order.status == "awaiting_payment")
        .values(status="paid")
    )
    if claimed.rowcount != 1:
        db.refresh(order, attribute_names=["status"])
        if order.status in ("cancelled", "payment_failed", "payment_confirmed_stock_unavailable"):
            payment.status = "refund_required"
            audit(
                db, None, "payment.late_confirmation_refund_required", "order", order.public_id,
                old={"status": order.status}, new={"payment_status": "refund_required"},
                source="system",
            )
            db.commit()
            return "refund_required"
        db.commit()
        return "already_processed"

    old_status = "awaiting_payment"
    stock_ok = True
    try:
        with db.begin_nested():
            for item in order.items:
                result = db.execute(
                    update(Variant)
                    .where(Variant.id == item.variant_id, Variant.stock >= item.quantity)
                    .values(stock=Variant.stock - item.quantity)
                )
                if result.rowcount != 1:
                    raise _PaymentStockUnavailable
                db.add(InventoryMovement(
                    variant_id=item.variant_id,
                    order_id=order.id,
                    user_id=order.user_id,
                    movement_type="sale_site",
                    quantity_delta=-item.quantity,
                    reason="Online order payment confirmed",
                    source="site",
                ))
    except _PaymentStockUnavailable:
        stock_ok = False
    if not stock_ok:
        db.execute(
            update(Order).where(Order.id == order.id).values(status="payment_confirmed_stock_unavailable")
        )
        payment.status = "refund_required"
        outcome_status = "payment_confirmed_stock_unavailable"
        audit(
            db, None, "payment.confirmed_without_stock", "order", order.public_id,
            old={"status": old_status}, new={"status": outcome_status, "refund_required": True},
            source="system",
        )
    else:
        outcome_status = "paid"
        audit(db, None, "payment.confirmed", "order", order.public_id,
              old={"status": old_status}, new={"status": outcome_status}, source="system")
    db.add(OrderStatusHistory(
        order_id=order.id, old_status=old_status, new_status=outcome_status
    ))
    db.commit()
    return outcome_status


def create_workbook_export(db: Session) -> bytes:
    workbook = Workbook()
    products_sheet = workbook.active
    products_sheet.title = "products"
    products_sheet.append([
        "id", "name", "description", "composition", "category", "audience",
        "size_scale", "active",
    ])
    for product in db.scalars(select(Product).order_by(Product.id)):
        products_sheet.append([
            product.id, product.name, product.description, product.composition,
            product.category, product.audience, product.size_scale, product.active,
        ])
    variants_sheet = workbook.create_sheet("variants")
    variants_sheet.append([
        "product_id", "sku", "barcode", "color_name", "color_hex", "color_family",
        "size", "size_order", "price", "promotional_price", "stock", "min_stock",
    ])
    for variant in db.scalars(select(Variant).order_by(Variant.id)):
        variants_sheet.append([
            variant.product_id, variant.sku, variant.barcode, variant.color_name,
            variant.color_hex, variant.color_family, variant.size, variant.size_order,
            float(variant.price), float(variant.promotional_price) if variant.promotional_price else None,
            variant.stock, variant.min_stock,
        ])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def import_workbook(db: Session, actor: User, content: bytes) -> dict:
    try:
        workbook = load_workbook(io.BytesIO(content), data_only=True)
        products_sheet = workbook["products"]
        variants_sheet = workbook["variants"]
        products_rows = list(products_sheet.iter_rows(values_only=True))
        variants_rows = list(variants_sheet.iter_rows(values_only=True))
    except (ValueError, KeyError, OSError, InvalidFileException, zipfile.BadZipFile) as exc:
        raise DomainError(422, "invalid_workbook", "Workbook must contain products and variants sheets.") from exc
    if not products_rows or not variants_rows:
        raise DomainError(422, "invalid_workbook", "Both workbook sheets need a header row.")
    product_headers = [str(x).strip() if x is not None else "" for x in products_rows[0]]
    variant_headers = [str(x).strip() if x is not None else "" for x in variants_rows[0]]
    if not {"name", "category", "audience", "size_scale"}.issubset(product_headers):
        raise DomainError(422, "invalid_headers", "Products sheet is missing required columns.")
    if not {"product_id", "sku", "color_name", "color_hex", "color_family", "size",
            "size_order", "price", "stock"}.issubset(variant_headers):
        raise DomainError(422, "invalid_headers", "Variants sheet is missing required columns.")
    created_products = 0
    created_variants = 0
    id_map: dict[str, int] = {}
    with db.begin_nested():
        for row_number, values in enumerate(products_rows[1:], start=2):
            row = dict(zip(product_headers, values))
            if not row.get("name"):
                continue
            try:
                product_data = ProductCreate(
                    name=str(row["name"]), description=str(row.get("description") or ""),
                    composition=str(row.get("composition") or ""), category=str(row["category"]),
                    audience=str(row["audience"]), size_scale=str(row["size_scale"]),
                ).model_dump(exclude={"variants"})
            except ValidationError as exc:
                raise DomainError(
                    422, "invalid_product_row", f"Invalid product data on row {row_number}.",
                    {"fields": exc.errors()},
                ) from exc
            product = Product(**product_data, active=bool(row.get("active", True)))
            db.add(product)
            db.flush()
            if row.get("id") is not None:
                id_map[str(row["id"])] = product.id
            created_products += 1
            audit(db, actor.id, "product.imported", "product", product.id, new={"row": row_number})
        existing_ids = {str(p.id): p.id for p in db.scalars(select(Product))}
        existing_ids.update(id_map)
        for row_number, values in enumerate(variants_rows[1:], start=2):
            row = dict(zip(variant_headers, values))
            if not row.get("sku"):
                continue
            source_product_id = str(row.get("product_id"))
            product_id = existing_ids.get(
                source_product_id,
                int(source_product_id) if source_product_id.isdigit() else None,
            )
            product = db.get(Product, product_id) if product_id else None
            if not product:
                raise DomainError(422, "unknown_product", f"Unknown product_id on variants row {row_number}.")
            try:
                variant_data = VariantCreate(
                    sku=str(row["sku"]), barcode=str(row["barcode"]) if row.get("barcode") else None,
                    color_name=str(row["color_name"]), color_hex=str(row["color_hex"]),
                    color_family=str(row["color_family"]), size=str(row["size"]),
                    size_order=int(row["size_order"]), price=Decimal(str(row["price"])),
                    promotional_price=Decimal(str(row["promotional_price"])) if row.get("promotional_price") else None,
                    stock=int(row.get("stock") or 0), min_stock=int(row.get("min_stock") or 0),
                )
            except (ValidationError, ValueError, TypeError) as exc:
                raise DomainError(
                    422, "invalid_variant_row", f"Invalid variant data on row {row_number}.",
                ) from exc
            create_variant(db, actor, product, variant_data)
            created_variants += 1
    db.commit()
    return {
        "products_created": created_products,
        "variants_created": created_variants,
        "rows_processed": created_products + created_variants,
    }


def inventory_report(db: Session) -> list[dict]:
    rows = db.execute(
        select(Variant, Product.name)
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.active.is_(True))
        .order_by(Product.name, Variant.color_name, Variant.size_order)
    )
    return [
        {
            "variant_id": variant.id, "product": name, "sku": variant.sku,
            "color": variant.color_name, "size": variant.size, "stock": variant.stock,
            "min_stock": variant.min_stock, "low_stock": variant.stock <= variant.min_stock,
        }
        for variant, name in rows
    ]


def sales_by_channel(db: Session, start: datetime, end: datetime) -> list[dict]:
    rows = db.execute(
        select(
            Order.channel,
            func.count(Order.id),
            func.coalesce(func.sum(Order.total), 0),
        )
        .where(Order.status.in_(("paid", "preparing", "shipped", "delivered")))
        .where(Order.created_at >= start, Order.created_at < end)
        .group_by(Order.channel)
    )
    return [
        {
            "channel": channel, "orders": count, "revenue": revenue,
            "average_ticket": (revenue / count) if count else Decimal("0"),
        }
        for channel, count, revenue in rows
    ]


def turnover_report(db: Session, start: datetime, end: datetime) -> list[dict]:
    output = []
    variants = list(db.scalars(select(Variant).where(Variant.active.is_(True))))
    for variant in variants:
        movement_rows = db.execute(
            select(InventoryMovement.movement_type, func.sum(InventoryMovement.quantity_delta))
            .where(
                InventoryMovement.variant_id == variant.id,
                InventoryMovement.occurred_at >= start,
                InventoryMovement.occurred_at < end,
            )
            .group_by(InventoryMovement.movement_type)
        ).all()
        movement_totals = {movement_type: int(total or 0) for movement_type, total in movement_rows}
        sold = -(movement_totals.get("sale_site", 0) + movement_totals.get("sale_physical_store", 0))
        net_change = sum(movement_totals.values())
        opening = variant.stock - net_change
        average_stock = Decimal(opening + variant.stock) / Decimal(2)
        rate = Decimal(sold) / average_stock if average_stock > 0 else Decimal("0")
        output.append({
            "variant_id": variant.id, "sku": variant.sku, "units_sold": sold,
            "opening_stock": opening, "closing_stock": variant.stock,
            "turnover_rate": round(rate, 4),
        })
    return output


def stockouts_report(db: Session) -> list[dict]:
    rows = db.execute(
        select(Variant, Product.name)
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.active.is_(True), Variant.stock == 0)
        .order_by(Product.name, Variant.color_name, Variant.size_order)
    )
    return [
        {"variant_id": variant.id, "product": name, "sku": variant.sku,
         "color": variant.color_name, "size": variant.size}
        for variant, name in rows
    ]
