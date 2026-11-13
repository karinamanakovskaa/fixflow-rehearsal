"""Money helpers. All amounts are integers in tyiyn (1 KGS = 100 tyiyn). No floats.

Written by the project author (moved from her draft without changing the logic).
The checks that used to live in `if __name__ == "__main__"` are now pytest tests in
`tests/test_money.py`.
"""


def format_kgs(tyiyn: int) -> str:
    """123456 -> '1 234,56 KGS'; 0 -> '0,00 KGS'; -500 -> '-5,00 KGS'."""
    sign = "-" if tyiyn < 0 else ""
    som, rest = divmod(abs(tyiyn), 100)
    som_text = f"{som:,}".replace(",", " ")
    return f"{sign}{som_text},{rest:02d} KGS"


def labor_cost(minutes: int, rate_per_hour: int) -> int:
    """Labor cost in tyiyn, rounded half up. Negative input -> ValueError."""
    if minutes < 0 or rate_per_hour < 0:
        raise ValueError("minutes and rate_per_hour must be non-negative")
    return (minutes * rate_per_hour + 30) // 60


def line_total(quantity: int, unit_price: int) -> int:
    """quantity must be > 0, unit_price >= 0, otherwise ValueError."""
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    if unit_price < 0:
        raise ValueError("unit_price must be non-negative")
    return quantity * unit_price
