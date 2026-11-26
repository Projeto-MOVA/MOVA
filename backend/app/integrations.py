from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.services import DomainError


@dataclass(frozen=True)
class PaymentInstructions:
    provider_reference: str
    status: str
    client_payload: dict


class PaymentGateway(Protocol):
    def create_payment(
        self, order_reference: str, amount: Decimal, method: str, installments: int,
    ) -> PaymentInstructions: ...


class FreightProvider(Protocol):
    def quote(self, postal_code: str, weight_kg: Decimal, dimensions_cm: tuple[Decimal, Decimal, Decimal]) -> dict: ...


class UnconfiguredPaymentGateway:
    def create_payment(self, order_reference, amount, method, installments) -> PaymentInstructions:
        raise DomainError(
            503, "payment_provider_not_configured",
            "A payment gateway was not selected or configured. Pix/card/boleto cannot be charged yet.",
        )


class UnconfiguredFreightProvider:
    def quote(self, postal_code, weight_kg, dimensions_cm) -> dict:
        raise DomainError(
            503, "shipping_provider_not_configured",
            "Correios/carrier quote requires a selected provider and approved credentials.",
        )


payment_gateway: PaymentGateway = UnconfiguredPaymentGateway()
freight_provider: FreightProvider = UnconfiguredFreightProvider()
