# Travel report correctness rules

## Date and duration semantics

- User-provided departure and return dates are inclusive itinerary dates.
- Calendar days = (return date - departure date) + 1.
- Nights = return date - departure date.
- A natural-language duration that conflicts with explicit dates is retained as the declared duration for transparency, but the itinerary follows the date range and displays a warning.
- When only a duration and departure date are provided, checkout/return date is departure date + (days - 1).
- A return date equal to or earlier than departure is invalid. Date-specific provider calls must be skipped until corrected.

## Budget semantics

- Provider-verified numeric costs are the only values included in actual cost totals.
- Remaining budget is shown only when all required cost categories have comparable, valid evidence.
- Budget envelopes are planning targets for user allocation, not quotes, forecasts, or cost evidence.
- Planning targets must never be added to verified cost totals.

## Accommodation research

- Match the requested guest count and exact check-in/check-out dates.
- Distinguish nightly rates from full-stay totals.
- Do not calculate a full-stay total unless exact nights, occupancy, currency and applicable taxes/fees are known.
- A property name or search snippet does not establish live room availability.

## Transport and geography

- Keep flight status separate from ticket fares and train timetables separate from seat availability.
- Search relevant multi-terminal rail destinations when returned by the provider; for Goa, prefer provider-returned Madgaon (MAO), Thivim (THVM), and Karmali (KRMI) station records.
- Baga and Calangute are North Goa. Keep regional labels and daily activity clusters geographically accurate.
- OSRM driving estimates are not public transport directions or guaranteed traffic ETAs.

## Evidence and bookings

- Preserve source URLs, provider identity, retrieval timestamps, cache/live status and currency where available.
- Search snippets are research, not confirmed inventory.
- The planner is read-only: it does not reserve, purchase, hold seats, or process payments.
