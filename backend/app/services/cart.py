"""One cart per user, one restaurant per cart, only dishes that are safe for them."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.domain import MAX_QUANTITY
from app.errors import Conflict, InvalidInput, NotFound
from app.models import Cart, CartItem, Dish, Restaurant, User
from app.schemas import CartLine, CartOut
from app.services.catalog import restaurant_out
from app.services.confirmations import cancel_open_confirmations, lock_user
from app.services.dietary import blocked_reasons
from app.services.eta import distance_km, eta_minutes
from app.services.hours import is_open_now


def check_can_order(
    user: User, restaurant: Restaurant, dishes: list[Dish], now: datetime
) -> None:
    """The guardrails. Run when adding, when previewing and again when ordering."""
    for dish in dishes:
        reasons = blocked_reasons(dish, user.diet, user.allergens)
        if reasons:
            raise Conflict(
                f"{dish.name} ({dish.id}) doesn't fit your profile: "
                f"{', '.join(reasons)}.",
                code="dish_blocked",
                dish_id=dish.id,
                reasons=reasons,
            )
    if restaurant.city != user.city:
        raise Conflict(
            f"{restaurant.name} doesn't deliver to {user.city}.", code="out_of_city"
        )
    if not is_open_now(restaurant, now):
        raise Conflict(f"{restaurant.name} is closed now.", code="restaurant_closed")


def cart_eta(user: User, cart: Cart) -> int:
    """The slowest dish decides when the order can leave."""
    km = distance_km(user.lat, user.lng, cart.restaurant.lat, cart.restaurant.lng)
    return eta_minutes(max(i.dish.prep_minutes for i in cart.items), km)


def cart_total(cart: Cart) -> int:
    return sum(i.dish.price * i.quantity for i in cart.items)


def view_cart(db: Session, user: User, now: datetime) -> CartOut:
    cart = db.get(Cart, user.id)
    if cart is None:
        return CartOut(restaurant=None, items=[], total=0, eta_minutes=None)
    return CartOut(
        restaurant=restaurant_out(cart.restaurant, now),
        items=[
            CartLine(
                dish_id=item.dish_id,
                name=item.dish.name,
                price=item.dish.price,
                quantity=item.quantity,
                line_total=item.dish.price * item.quantity,
                blocked_reasons=blocked_reasons(item.dish, user.diet, user.allergens),
            )
            for item in cart.items
        ],
        total=cart_total(cart),
        eta_minutes=(
            cart_eta(user, cart) if cart.restaurant.city == user.city else None
        ),
    )


def _save(db: Session, user: User, now: datetime) -> CartOut:
    cancel_open_confirmations(db, user)
    db.commit()
    return view_cart(db, user, now)


def add_item(
    db: Session, user: User, dish_id: str, quantity: int, now: datetime
) -> CartOut:
    """Adds to the quantity already in the cart."""
    lock_user(db, user)
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise NotFound("Dish not found.")
    check_can_order(user, dish.restaurant, [dish], now)

    cart = db.get(Cart, user.id)
    if cart is not None and cart.restaurant_id != dish.restaurant_id:
        raise Conflict(
            f"Your cart has dishes from {cart.restaurant.name}. "
            "Clear it before ordering from another restaurant.",
            code="different_restaurant",
            cart_restaurant_id=cart.restaurant_id,
        )
    item = db.get(CartItem, (user.id, dish_id))
    new_quantity = quantity + (item.quantity if item else 0)
    if new_quantity > MAX_QUANTITY:
        raise InvalidInput(
            f"You can order at most {MAX_QUANTITY} of one dish.", code="quantity_limit"
        )
    if cart is None:
        cart = Cart(user_id=user.id, restaurant_id=dish.restaurant_id)
        db.add(cart)
    if item is None:
        cart.items.append(CartItem(dish_id=dish_id, quantity=quantity))
    else:
        item.quantity = new_quantity
    return _save(db, user, now)


def _get_item(db: Session, user: User, dish_id: str) -> CartItem:
    item = db.get(CartItem, (user.id, dish_id))
    if item is None:
        raise NotFound("That dish isn't in your cart.")
    return item


def set_quantity(
    db: Session, user: User, dish_id: str, quantity: int, now: datetime
) -> CartOut:
    lock_user(db, user)
    item = _get_item(db, user, dish_id)
    check_can_order(user, item.dish.restaurant, [item.dish], now)
    item.quantity = quantity
    return _save(db, user, now)


def remove_item(db: Session, user: User, dish_id: str, now: datetime) -> CartOut:
    """Always allowed, so an unsafe or closed cart can be fixed."""
    lock_user(db, user)
    item = _get_item(db, user, dish_id)
    cart = db.get(Cart, user.id)
    cart.items.remove(item)
    if not cart.items:
        db.delete(cart)
    return _save(db, user, now)


def clear_cart(db: Session, user: User, now: datetime) -> CartOut:
    lock_user(db, user)
    cart = db.get(Cart, user.id)
    if cart is not None:
        db.delete(cart)
    return _save(db, user, now)
