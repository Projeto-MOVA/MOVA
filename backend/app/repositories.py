from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Order, Product, Variant


def product_by_id(db: Session, product_id: int) -> Product | None:
    return db.scalar(
        select(Product).options(selectinload(Product.variants)).where(Product.id == product_id)
    )


def variant_by_id(db: Session, variant_id: int) -> Variant | None:
    return db.get(Variant, variant_id)


def order_by_public_id(db: Session, public_id: str) -> Order | None:
    return db.scalar(
        select(Order).options(selectinload(Order.items)).where(Order.public_id == public_id)
    )
