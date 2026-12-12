import pytest
from utils import calculate_average, get_user_name


class TestCalculateAverage:
    def test_integers(self):
        assert calculate_average([1, 2, 3, 4]) == 2.5

    def test_floats(self):
        assert calculate_average([0.1, 0.2, 0.3]) == pytest.approx(0.2)

    def test_single_value(self):
        assert calculate_average([7]) == 7.0

    def test_negative_and_mixed(self):
        assert calculate_average([-5, 5, -10, 10]) == 0.0

    def test_tuple_input(self):
        assert calculate_average((2, 4, 6)) == 4.0

    def test_returns_float(self):
        result = calculate_average([2, 4])
        assert result == 3.0
        assert isinstance(result, float)

    def test_empty_list_returns_zero(self):
        result = calculate_average([])
        assert result == 0.0
        assert isinstance(result, float)

    def test_empty_tuple_returns_zero(self):
        assert calculate_average(()) == 0.0

    def test_none_returns_zero(self):
        result = calculate_average(None)
        assert result == 0.0
        assert isinstance(result, float)

    def test_does_not_mutate_input(self):
        numbers = [3, 1, 2]
        calculate_average(numbers)
        assert numbers == [3, 1, 2]


class TestGetUserName:
    def test_uppercases_name(self):
        assert get_user_name({"name": "alice"}) == "ALICE"

    def test_already_uppercase(self):
        assert get_user_name({"name": "BOB"}) == "BOB"

    def test_mixed_case_with_spaces(self):
        assert get_user_name({"name": "Ada Lovelace"}) == "ADA LOVELACE"

    def test_ignores_other_keys(self):
        assert get_user_name({"name": "carol", "age": 30}) == "CAROL"

    def test_unicode_name(self):
        assert get_user_name({"name": "zoë"}) == "ZOË"

    def test_none_user_returns_empty(self):
        assert get_user_name(None) == ""

    def test_empty_dict_returns_empty(self):
        assert get_user_name({}) == ""

    def test_missing_name_key_returns_empty(self):
        assert get_user_name({"email": "x@example.com"}) == ""

    def test_empty_name_returns_empty(self):
        assert get_user_name({"name": ""}) == ""

    def test_none_name_returns_empty(self):
        assert get_user_name({"name": None}) == ""

    def test_does_not_mutate_input(self):
        user = {"name": "dave"}
        get_user_name(user)
        assert user == {"name": "dave"}
