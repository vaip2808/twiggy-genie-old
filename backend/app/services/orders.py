"""Preview, place, track and cancel orders.

place_order only accepts a confirmation id created by preview_order. That rule,
and the second confirmation for expensive orders, are enforced here so that no
prompt or client can skip them.
"""

import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.domain import HIGH_VALUE_LIMIT, OrderStatus
from app.errors import Conflict, DomainError, NotFound
from app.models import Cart, Confirmation, Order, OrderEvent, OrderItem, User
from app.schemas import LineItem, OrderEventOut, OrderOut, OrdersOut, PreviewOut
from app.services.cart import cart_eta, cart_total, check_can_order
from app.services.catalog import restaurant_out
from app.services.confirmations import cancel_open_confirmations, lock_user

ACCEPTED_AFTER = 1  # minutes
PREPARING_AFTER = 5
CANCELLABLE = (OrderStatus.PLACED, OrderStatus.ACCEPTED)


def _orderable_cart(db: Session, user: User, now: datetime) -> Cart:
    cart = db.get(Cart, user.id)
    if cart is None:
        raise Conflict("Your cart is empty.", code="cart_empty")
    check_can_order(user, cart.restaurant, [i.dish for i in cart.items], now)
    if not user.address:
        raise Conflict(
            "Add a delivery address to your profile first.", code="address_missing"
        )
    return cart


def _snapshot(user: User, cart: Cart) -> dict:
    """Everything the user agrees to. JSON types only, so it compares after storage."""
    return {
        "restaurant_id": cart.restaurant_id,
        "items": [[i.dish_id, i.quantity, i.dish.price] for i in cart.items],
        "total": cart_total(cart),
        "address": user.address,
        "eta_minutes": cart_eta(user, cart),
    }


def preview_order(db: Session, user: User, now: datetime) -> PreviewOut:
    lock_user(db, user)
    cart = _orderable_cart(db, user, now)
    snapshot = _snapshot(user, cart)

    cancel_open_confirmations(db, user)  # only the latest preview counts
    confirmation = Confirmation(
        id=secrets.token_urlsafe(24),
        user_id=user.id,
        snapshot=snapshot,
        expires_at=now + timedelta(minutes=get_settings().confirmation_minutes),
    )
    db.add(confirmation)
    db.commit()
    return _preview_out(user, cart, confirmation, now)


def waiting_preview(
    db: Session, user: User, confirmation_id: str, now: datetime
) -> PreviewOut | None:
    """An earlier preview, but only if it could still be ordered as shown."""
    try:
        confirmation = _usable_confirmation(db, user, confirmation_id, now)
        cart = _orderable_cart(db, user, now)
    except DomainError:
        return None
    if _snapshot(user, cart) != confirmation.snapshot:
        return None
    return _preview_out(user, cart, confirmation, now)


def _preview_out(
    user: User, cart: Cart, confirmation: Confirmation, now: datetime
) -> PreviewOut:
    total = confirmation.snapshot["total"]
    over_budget = user.budget is not None and total > user.budget
    high_value = total > HIGH_VALUE_LIMIT
    warnings = []
    if over_budget:
        warnings.append(f"The total ₹{total} is over your budget of ₹{user.budget}.")
    if high_value:
        warnings.append(
            f"The total ₹{total} is above ₹{HIGH_VALUE_LIMIT}, "
            "so you will be asked to confirm twice."
        )
    return PreviewOut(
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        restaurant=restaurant_out(cart.restaurant, now),
        items=[
            _line(i.dish_id, i.dish.name, i.dish.price, i.quantity) for i in cart.items
        ],
        total=total,
        address=user.address,
        eta_minutes=confirmation.snapshot["eta_minutes"],
        over_budget=over_budget,
        needs_second_confirmation=high_value,
        warnings=warnings,
    )


def _usable_confirmation(
    db: Session, user: User, confirmation_id: str, now: datetime
) -> Confirmation:
    confirmation = db.get(Confirmation, confirmation_id)
    # Same answer for "doesn't exist" and "someone else's".
    if confirmation is None or confirmation.user_id != user.id:
        raise NotFound(
            "Unknown confirmation id. Preview the order first.",
            code="confirmation_invalid",
        )
    if confirmation.used_at is not None:
        raise Conflict(
            "This confirmation id was already used.", code="confirmation_used"
        )
    if confirmation.cancelled:
        raise Conflict(
            "Your cart, profile or preview changed. Preview the order again.",
            code="confirmation_outdated",
        )
    if confirmation.expires_at <= now:
        raise Conflict(
            "This confirmation id has expired. Preview the order again.",
            code="confirmation_expired",
        )
    return confirmation


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    confirm_high_value: bool,
    now: datetime,
) -> OrderOut:
    lock_user(db, user)
    confirmation = _usable_confirmation(db, user, confirmation_id, now)
    cart = _orderable_cart(db, user, now)
    snapshot = _snapshot(user, cart)
    if snapshot != confirmation.snapshot:  # for example, a price changed
        raise Conflict(
            "The order changed since the preview. Preview it again.",
            code="confirmation_outdated",
        )

    if snapshot["total"] > HIGH_VALUE_LIMIT:
        asked = confirmation.high_value_asked_at is not None
        if not asked:
            confirmation.high_value_asked_at = now
            db.commit()
        # The flag is ignored on the first attempt, so it can't be sent up front.
        if not asked or not confirm_high_value:
            raise Conflict(
                f"The total ₹{snapshot['total']} is above ₹{HIGH_VALUE_LIMIT}. "
                "Ask the user to confirm again, then retry with confirm_high_value.",
                code="high_value_confirmation_required",
                total=snapshot["total"],
            )

    order = Order(
        user_id=user.id,
        confirmation_id=confirmation.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant.name,
        address=user.address,
        total=snapshot["total"],
        eta_minutes=snapshot["eta_minutes"],
        placed_at=now,
        items=[
            OrderItem(
                dish_id=i.dish_id,
                name=i.dish.name,
                price=i.dish.price,
                quantity=i.quantity,
            )
            for i in cart.items
        ],
        events=_timeline(
            now, max(i.dish.prep_minutes for i in cart.items), snapshot["eta_minutes"]
        ),
    )
    db.add(order)
    confirmation.used_at = now
    db.delete(cart)
    db.commit()
    return _order_out(order, now)


def _timeline(placed_at: datetime, prep_minutes: int, eta: int) -> list[OrderEvent]:
    """The simulator: when each status will be reached, fixed at order time."""
    ready = max(prep_minutes, PREPARING_AFTER + 1)
    minutes = {
        OrderStatus.PLACED: 0,
        OrderStatus.ACCEPTED: ACCEPTED_AFTER,
        OrderStatus.PREPARING: PREPARING_AFTER,
        OrderStatus.OUT_FOR_DELIVERY: ready,
        OrderStatus.DELIVERED: max(eta, ready + 1),
    }
    speed = get_settings().simulator_speed
    return [
        OrderEvent(status=status, at=placed_at + timedelta(minutes=m / speed))
        for status, m in minutes.items()
    ]


def _status(order: Order, now: datetime) -> OrderStatus:
    if any(e.status == OrderStatus.CANCELLED for e in order.events):
        return OrderStatus.CANCELLED
    # An order always has its PLACED event, even if server clocks differ slightly.
    reached = [e for e in order.events if e.at <= now] or order.events[:1]
    return OrderStatus(reached[-1].status)


def _line(dish_id: str, name: str, price: int, quantity: int) -> LineItem:
    return LineItem(
        dish_id=dish_id,
        name=name,
        price=price,
        quantity=quantity,
        line_total=price * quantity,
    )


def _order_out(order: Order, now: datetime) -> OrderOut:
    status = _status(order, now)
    delivery = next(
        (e.at for e in order.events if e.status == OrderStatus.DELIVERED), None
    )
    return OrderOut(
        id=order.id,
        status=status,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        items=[_line(i.dish_id, i.name, i.price, i.quantity) for i in order.items],
        total=order.total,
        address=order.address,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        estimated_delivery_at=delivery,
        can_cancel=status in CANCELLABLE,
        events=[
            OrderEventOut(status=e.status, at=e.at) for e in order.events if e.at <= now
        ],
    )


def _own_order(db: Session, user: User, order_id: uuid.UUID) -> Order:
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise NotFound("Order not found.")
    return order


def track_order(
    db: Session, user: User, order_id: uuid.UUID, now: datetime
) -> OrderOut:
    return _order_out(_own_order(db, user, order_id), now)


def track_latest_order(db: Session, user: User, now: datetime) -> OrderOut:
    latest = list_orders(db, user, limit=1, offset=0, now=now).orders
    if not latest:
        raise NotFound("You haven't placed any orders yet.")
    return latest[0]


def list_orders(
    db: Session, user: User, limit: int, offset: int, now: datetime
) -> OrdersOut:
    mine = Order.user_id == user.id
    orders = db.scalars(
        select(Order)
        .where(mine)
        .options(selectinload(Order.items), selectinload(Order.events))
        .order_by(Order.placed_at.desc(), Order.id)
        .limit(limit)
        .offset(offset)
    )
    return OrdersOut(
        total=db.scalar(select(func.count()).select_from(Order).where(mine)),
        limit=limit,
        offset=offset,
        orders=[_order_out(o, now) for o in orders],
    )


def cancel_order(
    db: Session, user: User, order_id: uuid.UUID, now: datetime
) -> OrderOut:
    lock_user(db, user)
    order = _own_order(db, user, order_id)
    status = _status(order, now)
    if status not in CANCELLABLE:
        raise Conflict(
            f"This order can't be cancelled: it is {status}.",
            code="cannot_cancel",
            status=status,
        )
    order.events = [e for e in order.events if e.at <= now]
    order.events.append(OrderEvent(status=OrderStatus.CANCELLED, at=now))
    db.commit()
    return _order_out(order, now)
