"""Provider contracts and domain types for transactional hotel booking.

A provider implementation must be backed by an authorized supplier API.
Search-engine results are not a booking provider.
"""
from dataclasses import dataclass
from datetime import date
from typing import Protocol


class BookingError(Exception):
    """Base class for safe, user-displayable booking failures."""


class ProviderNotConfigured(BookingError):
    """No authorized hotel booking provider is configured."""


class AvailabilityChanged(BookingError):
    """The selected rate is no longer available or has changed."""


class ConfirmationRequired(BookingError):
    """The user has not explicitly confirmed the displayed booking summary."""


@dataclass(frozen=True)
class HotelSearchRequest:
    destination: str
    check_in: date
    check_out: date
    adults: int
    rooms: int = 1


@dataclass(frozen=True)
class HotelOffer:
    provider: str
    offer_id: str
    hotel_name: str
    room_name: str
    check_in: date
    check_out: date
    adults: int
    currency: str
    total_amount: str
    cancellation_policy: str
    expires_at: str


@dataclass(frozen=True)
class BookingRequest:
    offer_id: str
    guest_name: str
    guest_email: str
    idempotency_key: str
    user_confirmed: bool


@dataclass(frozen=True)
class BookingConfirmation:
    provider: str
    provider_booking_id: str
    status: str
    hotel_name: str
    check_in: date
    check_out: date
    currency: str
    total_amount: str


class HotelBookingProvider(Protocol):
    """Implement using a contracted supplier's official booking API."""

    name: str

    def search(self, request: HotelSearchRequest) -> list[HotelOffer]: ...
    def recheck(self, offer_id: str) -> HotelOffer: ...
    def book(self, request: BookingRequest) -> BookingConfirmation: ...
    def retrieve(self, provider_booking_id: str) -> BookingConfirmation: ...
    def cancel(self, provider_booking_id: str) -> dict: ...
