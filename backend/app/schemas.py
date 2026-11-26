from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


SizeScale = Literal["letters", "numeric_br", "one_size"]
Audience = Literal["female", "male", "unisex"]


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    phone: str = Field(min_length=8, max_length=32)
    cpf: str = Field(min_length=11, max_length=14)
    password: str = Field(min_length=12, max_length=128)
    marketing_consent: bool = False
    address_line: str = Field(min_length=2, max_length=240)
    address_number: str = Field(min_length=1, max_length=24)
    address_complement: str | None = Field(default=None, max_length=120)
    neighborhood: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=120)
    state: str = Field(min_length=2, max_length=2)
    postal_code: str = Field(min_length=8, max_length=9)

    @field_validator("cpf")
    @classmethod
    def normalize_cpf(cls, value: str) -> str:
        normalized = "".join(char for char in value if char.isdigit())
        if len(normalized) != 11:
            raise ValueError("CPF must contain 11 digits.")
        return normalized

    @field_validator("postal_code")
    @classmethod
    def normalize_postal_code(cls, value: str) -> str:
        normalized = "".join(char for char in value if char.isdigit())
        if len(normalized) != 8:
            raise ValueError("CEP must contain 8 digits.")
        return normalized

    @field_validator("state")
    @classmethod
    def uppercase_state(cls, value: str) -> str:
        return value.upper()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    totp_code: str | None = Field(default=None, min_length=6, max_length=8)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class VariantCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    barcode: str | None = Field(default=None, max_length=32)
    color_name: str = Field(min_length=1, max_length=80)
    color_hex: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    color_family: str = Field(min_length=1, max_length=40)
    size: str = Field(min_length=1, max_length=16)
    size_order: int = Field(ge=0, le=999)
    price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    promotional_price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    promo_starts_at: datetime | None = None
    promo_ends_at: datetime | None = None
    stock: int = Field(default=0, ge=0)
    min_stock: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_promotion(self):
        for value in (self.promo_starts_at, self.promo_ends_at):
            if value is not None and value.tzinfo is None:
                raise ValueError("Promotion timestamps must include a timezone.")
        if self.promotional_price is not None and self.promotional_price >= self.price:
            raise ValueError("Promotional price must be lower than regular price.")
        if (self.promo_starts_at is None) != (self.promo_ends_at is None):
            raise ValueError("Both promotion start and end dates are required.")
        if self.promo_starts_at and self.promo_ends_at <= self.promo_starts_at:
            raise ValueError("Promotion end must be later than its start.")
        return self


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    description: str = ""
    composition: str = ""
    category: str = Field(min_length=1, max_length=100)
    audience: Audience
    size_scale: SizeScale
    fabric_technology: str | None = None
    opacity: str | None = None
    workout: str | None = None
    support_level: str | None = None
    care_instructions: str | None = None
    fit: Literal["tight", "regular", "loose"] | None = None
    compression: str | None = None
    model_height_cm: int | None = Field(default=None, gt=0, le=250)
    model_size: str | None = None
    shipping_weight_kg: Decimal = Field(default=Decimal("0.3"), gt=0, max_digits=8, decimal_places=3)
    shipping_length_cm: Decimal = Field(default=Decimal("30"), gt=0, max_digits=8, decimal_places=2)
    shipping_width_cm: Decimal = Field(default=Decimal("20"), gt=0, max_digits=8, decimal_places=2)
    shipping_height_cm: Decimal = Field(default=Decimal("5"), gt=0, max_digits=8, decimal_places=2)
    variants: list[VariantCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def enforce_one_size_scale(self):
        if self.size_scale == "one_size" and any(v.size.lower() not in ("único", "unico", "u") for v in self.variants):
            raise ValueError("Products with one_size scale must use size U/Único.")
        return self


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    description: str | None = None
    composition: str | None = None
    category: str | None = None
    audience: Audience | None = None
    active: bool | None = None


class VariantPatch(BaseModel):
    price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    promotional_price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    promo_starts_at: datetime | None = None
    promo_ends_at: datetime | None = None
    min_stock: int | None = Field(default=None, ge=0)
    active: bool | None = None

    @model_validator(mode="after")
    def validate_promotion_window(self):
        for value in (self.promo_starts_at, self.promo_ends_at):
            if value is not None and value.tzinfo is None:
                raise ValueError("Promotion timestamps must include a timezone.")
        if self.promo_starts_at and self.promo_ends_at and self.promo_ends_at <= self.promo_starts_at:
            raise ValueError("Promotion end must be later than its start.")
        return self


class StockAdjustment(BaseModel):
    quantity_delta: int = Field(ne=0)
    reason: str = Field(min_length=3, max_length=300)
    movement_type: Literal["receipt", "adjustment", "return", "outbound", "inventory_count"]


class OrderLineRequest(BaseModel):
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100)


class CheckoutRequest(BaseModel):
    items: list[OrderLineRequest] = Field(min_length=1, max_length=100)
    shipping_postal_code: str = Field(min_length=8, max_length=9)
    shipping_option: Literal["pickup", "correios", "carrier"]

    @field_validator("shipping_postal_code")
    @classmethod
    def normalize_cep(cls, value: str) -> str:
        normalized = "".join(char for char in value if char.isdigit())
        if len(normalized) != 8:
            raise ValueError("CEP must contain 8 digits.")
        return normalized


class PaymentRequest(BaseModel):
    method: Literal["pix", "card", "boleto"]
    installments: int = Field(default=1, ge=1, le=12)

    @model_validator(mode="after")
    def validate_installments(self):
        if self.method != "card" and self.installments != 1:
            raise ValueError("Installments are only valid for card payments.")
        return self


class POSRequest(BaseModel):
    items: list[OrderLineRequest] = Field(min_length=1, max_length=100)
    payment_method: Literal["cash", "pix", "card"]


class StaffCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    role: Literal["manager", "inventory", "sales", "marketing"]
    temporary_password: str = Field(min_length=12, max_length=128)


class ReturnLineRequest(BaseModel):
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100)


class ReturnRequest(BaseModel):
    items: list[ReturnLineRequest] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=300)


class OrderStatusRequest(BaseModel):
    status: Literal["paid", "preparing", "shipped", "delivered", "cancelled", "return_requested"]


class PaymentWebhook(BaseModel):
    event_id: str = Field(min_length=1, max_length=160)
    provider_reference: str = Field(min_length=1, max_length=120)
    outcome: Literal["paid", "failed"]
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    currency: Literal["BRL"]


class ImportResult(BaseModel):
    products_created: int
    variants_created: int
    rows_processed: int


class AvailabilityItem(BaseModel):
    variant_id: int
    sku: str
    color_name: str
    color_hex: str
    color_family: str
    size: str
    size_order: int
    stock: int
    available: bool
    last_units: bool
    price: Decimal
    promotional_price: Decimal | None
    current_price: Decimal


class OrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    public_id: str
    channel: str
    status: str
    subtotal: Decimal
    shipping_amount: Decimal
    total: Decimal
    created_at: datetime


class ErrorResponse(BaseModel):
    error: str
    message: str
    details: dict | None = None
