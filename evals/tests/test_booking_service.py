from datetime import date
import pytest

from booking.contracts import (
    BookingConfirmation,
    BookingRequest,
    ConfirmationRequired,
    HotelOffer,
    ProviderNotConfigured,
)
from booking.service import HotelBookingService


class FakeProvider:
    name = "test-provider"

    def __init__(self):
        self.calls = []

    def search(self, request):
        self.calls.append("search")
        return []

    def recheck(self, offer_id):
        self.calls.append("recheck")
        return HotelOffer(
            provider=self.name, offer_id=offer_id, hotel_name="Test Hotel",
            room_name="Standard", check_in=date(2027, 1, 1),
            check_out=date(2027, 1, 2), adults=1, currency="INR",
            total_amount="5000.00", cancellation_policy="Test policy",
            expires_at="2026-12-10T00:00:00Z",
        )

    def book(self, request):
        self.calls.append("book")
        return BookingConfirmation(
            provider=self.name, provider_booking_id="booking-123",
            status="confirmed", hotel_name="Test Hotel",
            check_in=date(2027, 1, 1), check_out=date(2027, 1, 2),
            currency="INR", total_amount="5000.00",
        )

    def retrieve(self, provider_booking_id):
        self.calls.append("retrieve")
        return BookingConfirmation(
            provider=self.name, provider_booking_id=provider_booking_id,
            status="confirmed", hotel_name="Test Hotel",
            check_in=date(2027, 1, 1), check_out=date(2027, 1, 2),
            currency="INR", total_amount="5000.00",
        )

    def cancel(self, provider_booking_id):
        self.calls.append("cancel")
        return {"status": "cancelled"}


def request(confirmed=True):
    return BookingRequest(
        offer_id="offer-1", guest_name="Test Guest",
        guest_email="guest@example.test", idempotency_key="idem-001",
        user_confirmed=confirmed,
    )


def test_booking_requires_explicit_confirmation_before_provider_calls():
    provider = FakeProvider()
    with pytest.raises(ConfirmationRequired):
        HotelBookingService(provider).book(request(confirmed=False))
    assert provider.calls == []


def test_booking_rechecks_then_books_then_verifies():
    provider = FakeProvider()
    result = HotelBookingService(provider).book(request())
    assert result.status == "confirmed"
    assert provider.calls == ["recheck", "book", "retrieve"]


def test_missing_provider_never_fakes_a_booking():
    with pytest.raises(ProviderNotConfigured):
        HotelBookingService().book(request())


def test_idempotency_key_is_required():
    provider = FakeProvider()
    bad = BookingRequest(
        offer_id="offer-1", guest_name="Test Guest",
        guest_email="guest@example.test", idempotency_key=" ",
        user_confirmed=True,
    )
    with pytest.raises(ValueError):
        HotelBookingService(provider).book(bad)
    assert provider.calls == []
