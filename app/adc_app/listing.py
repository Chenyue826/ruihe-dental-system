from datetime import timedelta
from .db import BusinessError, rows


def filters(where, args, q, columns, date_column, date_from=None, date_to=None):
    if len(q) > 100:
        raise BusinessError("检索内容不能超过100字。")
    if date_from and date_to and date_from > date_to:
        raise BusinessError("开始日期不能晚于结束日期。")
    if q.strip():
        where += " AND (" + " OR ".join(f"{c} LIKE ?" for c in columns) + ")"
        args += ["%" + q.strip() + "%"] * len(columns)
    if date_from:
        where += f" AND {date_column}>=?"
        args.append(date_from.isoformat())
    if date_to:
        where += f" AND {date_column}<?"
        args.append((date_to + timedelta(days=1)).isoformat())
    return where


def paginate(c, sql, args, page, page_size, order):
    page, page_size = max(page, 1), min(max(page_size, 1), 100)
    total = c.execute("SELECT COUNT(*) FROM (" + sql + ")", args).fetchone()[0]
    # A deletion/change can reduce the page count between refreshes.
    page = min(page, max(1, (total + page_size - 1) // page_size))
    items = rows(c, sql + " ORDER BY " + order + " LIMIT ? OFFSET ?", [*args, page_size, (page-1)*page_size])
    return {"items": items, "total": total, "page": page, "page_size": page_size}
