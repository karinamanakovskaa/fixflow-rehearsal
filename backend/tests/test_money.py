"""Money helpers (EST-05): integer tyiyn, KGS formatting, half-up labor rounding.

These are the checks from the author's draft (`__main__`), plus the error cases.
"""

import pytest

from app.domain.money import format_kgs, labor_cost, line_total


@pytest.mark.parametrize(
    ("tyiyn", "expected"),
    [
        (123456, "1 234,56 KGS"),
        (0, "0,00 KGS"),
        (5, "0,05 KGS"),
        (-500, "-5,00 KGS"),
        (100000000, "1 000 000,00 KGS"),
    ],
)
def test_format_kgs(tyiyn: int, expected: str) -> None:
    assert format_kgs(tyiyn) == expected


def test_labor_cost_one_and_a_half_hours() -> None:
    # 1.5 h x 1200 KGS/h = 1800 KGS
    assert labor_cost(90, 120000) == 180000


def test_labor_cost_rounds_half_up() -> None:
    # 1 minute at 1 KGS/h = 1.67 tyiyn -> 2
    assert labor_cost(1, 100) == 2
    # 0.5 tyiyn rounds up: 1 minute at 30 tyiyn/h
    assert labor_cost(1, 30) == 1
    # 0.48 tyiyn rounds down: 1 minute at 29 tyiyn/h
    assert labor_cost(1, 29) == 0


def test_labor_cost_zero() -> None:
    assert labor_cost(0, 120000) == 0
    assert labor_cost(60, 0) == 0


@pytest.mark.parametrize(("minutes", "rate"), [(-1, 100), (10, -1)])
def test_labor_cost_rejects_negative(minutes: int, rate: int) -> None:
    with pytest.raises(ValueError):
        labor_cost(minutes, rate)


def test_line_total() -> None:
    assert line_total(3, 2550) == 7650
    assert line_total(1, 0) == 0


@pytest.mark.parametrize(("quantity", "price"), [(0, 100), (-2, 100), (1, -1)])
def test_line_total_rejects_bad_input(quantity: int, price: int) -> None:
    with pytest.raises(ValueError):
        line_total(quantity, price)


def test_results_are_integers() -> None:
    assert type(labor_cost(7, 333)) is int
    assert type(line_total(2, 5)) is int
