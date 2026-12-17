from math import ceil

LEAD_DAYS = 3    # assumed delivery time
COVER_DAYS = 14  # how long a restock should last


def predict(readings):
    """readings: [(date, quantity)] oldest first. Rises count as restocks."""
    used = days = 0
    for (d1, q1), (d2, q2) in zip(readings, readings[1:]):
        if q2 <= q1:
            used += q1 - q2
            days += (d2 - d1).days
    stock = readings[-1][1]
    rate = used / days if days else 0
    left = stock / rate if rate else None
    if stock == 0 or (left is not None and left <= LEAD_DAYS):
        level = "Critical"
    elif left is not None and left <= LEAD_DAYS + 4:
        level = "Low"
    else:
        level = "OK" if rate else "Need more data"
    order = max(0, ceil(rate * (LEAD_DAYS + COVER_DAYS) - stock)) if level in ("Critical", "Low") else 0
    return {"used": used, "stock": stock, "rate": round(rate, 1), "left": None if left is None else round(left, 1),
            "level": level, "order": order}
