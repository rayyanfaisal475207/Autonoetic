"""What the user sees for a commitment, and when a reminder may ever be made for it.

State, in order:

* ``not_mine``: the user said it is not theirs and named no owner;
* ``owner_unclear``: the owner is uncertain (none, below the threshold, or sources disagree)
  and the user has not confirmed one: shown as "Owner unclear", never assigned;
* ``mine``: the user owns it;
* ``awaiting_others``: someone else owns it. Tracked for the user only: nobody is contacted
  (REQ-4.19-05).

A reminder (the ``commitment_due`` suggestion rule) is allowed only for a confirmed, open
commitment of the user's own whose owner is not uncertain (REQ-4.19-05: none for an
unconfirmed owner; MVP 2 plan §8 MVP2 7: none for third parties' commitments either).
"""

from typing import Literal

from autonoetic.db.models import Commitment

State = Literal["not_mine", "owner_unclear", "mine", "awaiting_others"]
STATES: tuple[State, ...] = ("not_mine", "owner_unclear", "mine", "awaiting_others")

# The same gate in SQL, for the suggestion detector (``c`` the commitment, ``o`` its canonical
# owner entity, joined LEFT).
REMINDER_SQL = (
    "c.confirmation = 'confirmed' AND NOT c.uncertain AND coalesce(o.is_self, false)"
    " AND coalesce(c.responsibility, 'mine') = 'mine'"
)


def state(commitment: Commitment, owner_is_self: bool) -> State:
    if commitment.responsibility == "not_mine":
        return "not_mine"
    if commitment.uncertain or commitment.owner_entity_id is None:
        return "owner_unclear"
    if commitment.responsibility == "awaiting_others" or not owner_is_self:
        return "awaiting_others"
    return "mine"


def reminder_allowed(commitment: Commitment, owner_is_self: bool) -> bool:
    return (
        commitment.confirmation == "confirmed"
        and commitment.status == "open"
        and state(commitment, owner_is_self) == "mine"
    )
