"""Safe orchestration for a real hotel-booking provider."""
from booking.contracts import (
    AvailabilityChanged,
    BookingRequest,
    ConfirmationRequired,
    HotelBookingProvider,
    ProviderNotConfigured,
)


class HotelBookingService:
    def __init__(self, provider: HotelBookingProvider | None = None):
        self.provider = provider

    def _provider(self) -> HotelBookingProvider:
        if self.provider is None:
            raise ProviderNotConfigured(
                "Hotel booking is not enabled: configure an authorized supplier API."
            )
        return self.provider

    def search(self, request):
        return self._provider().search(request)

    def book(self, request: BookingRequest):
        if not request.user_confirmed:
            raise ConfirmationRequired(
                "Explicit user confirmation is required before booking."
            )
        if not request.idempotency_key.strip():
            raise ValueError("A non-empty idempotency key is required.")
        provider = self._provider()

        # Always revalidate the selected offer immediately before purchase.
        current_offer = provider.recheck(request.offer_id)
        if current_offer.offer_id != request.offer_id:
            raise AvailabilityChanged("The selected offer changed; ask the user to review it.")
        confirmation = provider.book(request)

        # A provider response alone is not enough: verify persisted booking state.
        verified = provider.retrieve(confirmation.provider_booking_id)
        if verified.provider_booking_id != confirmation.provider_booking_id:
            raise AvailabilityChanged("Booking confirmation could not be verified.")
        if verified.status.casefold() not in {"confirmed", "booked"}:
            raise AvailabilityChanged("The provider has not confirmed this reservation.")
        return verified

    def cancel(self, provider_booking_id: str):
        if not provider_booking_id.strip():
            raise ValueError("provider_booking_id is required.")
        return self._provider().cancel(provider_booking_id)
