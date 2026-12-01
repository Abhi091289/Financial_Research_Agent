"""Small helpers shared by the other modules."""
import json
import math
import re

_SYMBOL = re.compile(r"^[A-Z0-9&-]{1,20}$")


def normalize_symbol(text: str) -> str:
    """'tcs' or 'TCS.NS' -> 'TCS'. Rejects anything that is not a plain NSE symbol
    (the symbol ends up in URLs and file names, so it must never contain '/' or '..')."""
    symbol = text.strip().upper().removesuffix(".NS")
    if not _SYMBOL.match(symbol):
        raise ValueError(f"Invalid NSE symbol: {text!r}")
    return symbol


def clean(value):
    """Make data JSON-safe: numpy -> python types, NaN / inf -> None."""
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if hasattr(value, "item"):                    # numpy scalar
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def save_json(path, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(clean(data), f, indent=2, ensure_ascii=False)


def indian(number: float, decimals: int = 0) -> str:
    """Indian digit grouping: 190782 -> '1,90,782'."""
    text = f"{abs(number):.{decimals}f}"
    whole, _, fraction = text.partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    result = ",".join(groups + [tail]) if len(whole) > 3 else whole
    if fraction:
        result += "." + fraction
    return ("-" if number < 0 else "") + result
