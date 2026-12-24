"""Diet and allergen rules. The only place that decides if a dish is safe."""

import re
from collections.abc import Iterable

from app.domain import ALLERGENS, Diet, VegType
from app.errors import InvalidInput
from app.models import Dish

_ALIASES: dict[str, tuple[str, ...]] = {
    "milk": ("dairy",),
    "lactose": ("dairy",),
    "eggs": ("egg",),
    "wheat": ("gluten",),
    "peanuts": ("peanut",),
    "groundnut": ("peanut",),
    "groundnuts": ("peanut",),
    "tree_nuts": ("tree_nut",),
    "treenut": ("tree_nut",),
    "treenuts": ("tree_nut",),
    # Ambiguous, so take the safe reading and block both.
    "nut": ("peanut", "tree_nut"),
    "nuts": ("peanut", "tree_nut"),
    "soya": ("soy",),
    "soybean": ("soy",),
    "soybeans": ("soy",),
    "shrimp": ("shellfish",),
    "prawn": ("shellfish",),
    "prawns": ("shellfish",),
    "crab": ("shellfish",),
}


def normalise_allergens(values: Iterable[str]) -> list[str]:
    """Map to the dataset vocabulary. Unknown values are an error, never dropped."""
    result: set[str] = set()
    for value in values:
        key = re.sub(r"[\s_-]+", "_", value.strip().lower())
        if key in ALLERGENS:
            result.add(key)
        elif key in _ALIASES:
            result.update(_ALIASES[key])
        else:
            raise InvalidInput(
                f"Unknown allergen {value[:40]!r}. Supported: {', '.join(ALLERGENS)}."
            )
    return sorted(result)


def _diet_allows(dish: Dish, diet: Diet) -> bool:
    match diet:
        case Diet.NONVEG:
            return True
        case Diet.EGGETARIAN:
            return dish.veg_type in (VegType.VEG, VegType.EGG)
        case Diet.VEG:
            return dish.veg_type == VegType.VEG
        case Diet.JAIN:
            return dish.veg_type == VegType.VEG and dish.jain_friendly


def blocked_reasons(dish: Dish, diet: str, allergens: Iterable[str]) -> list[str]:
    """Why this user can't have this dish. Empty means it is safe."""
    diet = Diet(diet)  # an unknown diet raises instead of passing
    reasons = [] if _diet_allows(dish, diet) else [f"diet:{diet}"]
    reasons += [f"allergen:{a}" for a in sorted(set(dish.allergens) & set(allergens))]
    return reasons
