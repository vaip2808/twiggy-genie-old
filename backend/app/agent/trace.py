"""Short, readable descriptions of what Genie did, for the chat's tool trace."""

_ERRORS = {
    "dish_blocked": "Skipped a dish that doesn't fit your profile",
    "restaurant_closed": "The restaurant is closed",
    "out_of_city": "The restaurant doesn't deliver to your city",
    "different_restaurant": "Your cart has dishes from another restaurant",
    "cart_empty": "Your cart is empty",
    "not_confirmed": "Waiting for your yes before ordering",
    "high_value_confirmation_required": "Needs a second yes",
    "confirmation_outdated": "The preview was out of date",
    "confirmation_expired": "The preview had expired",
    "cannot_cancel": "It's too late to cancel",
    "address_missing": "Your profile has no delivery address",
}


def describe(name: str, arguments: dict, result: dict, error: str | None) -> str:
    if error:
        return _ERRORS.get(error, "That didn't work")
    match name:
        case "search_restaurants":
            wanted = (
                arguments.get("dish")
                or arguments.get("restaurant")
                or arguments.get("cuisine")
                or "restaurants"
            )
            return f"Searched for {str(wanted)[:60]}: {result['total']} found"
        case "get_menu":
            return f"Read the menu of {result['restaurant']['name']}"
        case "add_to_cart" | "update_cart_item":
            return f"Updated the cart: ₹{result['total']}"
        case "view_cart":
            return "Checked the cart"
        case "preview_order":
            return f"Prepared a preview: ₹{result['total']}"
        case "place_order":
            return "Placed the order"
        case "track_order":
            return f"Checked the order: {result['status']}"
        case "cancel_order":
            return "Cancelled the order"
        case _:
            return "Used a tool"
