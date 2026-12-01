"""Public-demo privacy rule shared by the modules: a row's `owner` is the visitor who made it;
no owner = a shipped sample, which everyone sees. Without PUBLIC_DEMO nothing is filtered."""
from contextvars import ContextVar

from opsdesk.config import settings

# ref of the pending action an approved tool is running for (e.g. "ticket:12"); set by tools.approve
NOBODY = "?"  # an owner no visitor id can equal (ids are url-safe tokens)
acting_ref: ContextVar[str | None] = ContextVar("acting_ref", default=None)


def of(request) -> str | None:
    """The visitor of this request in public demo, else None (also None for code with no request, e.g. agent tools)."""
    return getattr(request.state, "visitor", None) if settings.PUBLIC_DEMO and request is not None else None


def where(request, col: str = "owner") -> tuple[str, tuple]:
    """SQL condition and args selecting the rows this request may see. No visitor in demo: samples only."""
    if not settings.PUBLIC_DEMO:
        return "1", ()
    v = of(request)
    return (f"({col} IS NULL OR {col}=?)", (v,)) if v else (f"{col} IS NULL", ())


def sees(request, owner: str | None) -> bool:
    return not settings.PUBLIC_DEMO or owner is None or owner == of(request)


def acting_owner(conn) -> str | None:
    """Owner for rows an approved agent tool creates: the visitor whose ticket asked for it.
    In demo anything not provably a visitor's or a sample ticket's gets NOBODY, so its rows stay hidden."""
    if not settings.PUBLIC_DEMO:
        return None
    ref = acting_ref.get() or ""
    row = conn.execute("SELECT owner, source FROM tickets WHERE CAST(id AS TEXT)=?", (ref[7:],)).fetchone() \
        if ref.startswith("ticket:") else None
    if row is None:
        return NOBODY
    return row["owner"] if row["owner"] or row["source"] == "seed" else NOBODY
