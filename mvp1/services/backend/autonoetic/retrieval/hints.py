"""Entity hints: the people, projects, organizations and topics a question names (MVP2 6;
mvp2/README.md §8 MVP2 6, "query understanding"; main plan "Retrieval plan" step 1).

Deterministic, like the rest of query understanding: a name the user's memory knows (an
entity's display name or one of its name aliases, MVP2 1) is a hint when every word of it is
in the question, after the same folding identity resolution uses (titles such as "Dr." and
punctuation dropped, case and diacritics folded). Hints follow merge redirects
(``entity_canonical_id``), so a name learned before a merge points at the surviving entity.

The user's own entity is never a hint ("I", "my"): it is linked to nearly everything, and the
graph would answer with all of it. Everything is read in a tenant transaction, so only the
user's own names can match.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.extraction.verify import name_key
from autonoetic.identity.normalize import strip_diacritics
from autonoetic.projection.graph.model import NodeLabel
from autonoetic.projection.graph.source import ENTITY_LABEL
from autonoetic.retrieval.query import STOPWORDS, QueryPlan

MAX_HINTS = 3


@dataclass(frozen=True)
class EntityHint:
    entity_id: UUID  # canonical (redirects followed)
    label: NodeLabel
    name: str  # the entity's display name
    matched: str  # the folded name the question contains
    words: int  # how many words matched: longer names are more specific


def _words(value: str) -> list[str]:
    folded = (w.strip(".-'") for w in name_key(strip_diacritics(value)).split())
    return [w for w in folded if w]


def _meaningful(words: list[str]) -> bool:
    """A name of stopwords or one- and two-letter words alone would match most questions."""
    return any(len(w) >= 3 and w not in STOPWORDS for w in words)


def entity_hints(session: Session, plan: QueryPlan, limit: int = MAX_HINTS) -> list[EntityHint]:
    """The entities the question names, most specific first (more words, then name)."""
    asked = set(_words(plan.question))
    if not asked:
        return []
    rows = session.execute(
        text(
            "SELECT e.id, e.entity_type, e.display_name, n.name FROM ("
            "  SELECT entity_canonical_id(a.entity_id) AS id, a.value_display AS name"
            "  FROM entity_aliases a WHERE a.alias_type = 'name'"
            "  UNION SELECT x.id, x.display_name FROM entities x WHERE x.status = 'active'"
            ") n JOIN entities e ON e.id = n.id"
            " WHERE e.status = 'active' AND NOT e.is_self AND e.entity_type = ANY(:types)"
        ),
        {"types": list(ENTITY_LABEL)},
    ).all()
    best: dict[UUID, EntityHint] = {}
    for entity_id, entity_type, display, name in rows:
        words = _words(name or "")
        if not words or not _meaningful(words) or not set(words) <= asked:
            continue
        hint = EntityHint(
            entity_id, ENTITY_LABEL[entity_type], display, " ".join(words), len(words)
        )
        known = best.get(entity_id)
        if known is None or (hint.words, hint.matched) > (known.words, known.matched):
            best[entity_id] = hint
    ordered = sorted(best.values(), key=lambda h: (-h.words, h.name, str(h.entity_id)))
    return ordered[:limit]
