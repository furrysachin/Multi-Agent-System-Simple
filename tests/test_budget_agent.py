from budget_agent import calculate_budget


def test_sample_two_travellers_one_room_five_days():
    result = calculate_budget(
        days=5, travelers=2, rooms=1,
        outbound_fare=5000, return_fare=5000,
        room_night_price=3000,
    )
    assert result["items"] == {
        "Jaane ka ticket": 10000,
        "Wapsi ka ticket": 10000,
        "Hotel (4 raat)": 12000,
        "Food": 9000,
        "Local": 4000,
        "Ghoomna": 3000,
    }
    assert result["buffer"] == 4800
    assert result["known_total"] == 52800
    assert result["complete"]


def test_missing_return_and_hotel_prices_are_not_zero():
    result = calculate_budget(
        days=5, travelers=2, rooms=1,
        outbound_fare=5000, return_fare=None,
        room_night_price=None,
    )
    assert result["items"]["Wapsi ka ticket"] is None
    assert result["items"]["Hotel (4 raat)"] is None
    assert result["missing"] == ["Wapsi ka ticket", "Hotel (4 raat)"]
    assert not result["complete"]


def test_one_day_trip_has_no_hotel_cost():
    result = calculate_budget(
        days=1, travelers=1, rooms=1,
        outbound_fare=1000, return_fare=1000,
        room_night_price=None,
    )
    assert result["items"]["Hotel (0 raat)"] == 0
    assert result["complete"]


def test_rejects_invalid_group_size_and_negative_prices():
    import pytest

    with pytest.raises(ValueError):
        calculate_budget(
            days=2, travelers=0, rooms=1,
            outbound_fare=1, return_fare=1, room_night_price=1,
        )
    with pytest.raises(ValueError):
        calculate_budget(
            days=2, travelers=1, rooms=1,
            outbound_fare=-1, return_fare=1, room_night_price=1,
        )
