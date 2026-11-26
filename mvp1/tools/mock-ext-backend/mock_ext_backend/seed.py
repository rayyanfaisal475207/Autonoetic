"""Synthetic starting data (no real person or browsing data)."""

from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.enums import RetentionTier
from autonoetic_contracts.ext.review import (
    CorrectionState,
    IdentityCandidate,
    IdentityReview,
    MemoryEvidence,
    MemoryItem,
)
from autonoetic_contracts.ext.sync import ExtConfig, ScoringContext, ScoringTopic
from autonoetic_contracts.ids import content_hash

from mock_ext_backend.state import MockState


def _uuid(n: int) -> UUID:
    return UUID(int=(n << 64) | 0x4000_8000_0000_0000, version=4)


def scoring_context(now: datetime) -> ScoringContext:
    def topic(n: int, label: str, keywords: list[str]) -> ScoringTopic:
        return ScoringTopic(topic_id=_uuid(n), label=label, keywords=keywords)

    return ScoringContext(
        context_version="ctx_1",
        generated_at=now,
        goals=[
            topic(1, "Complete the Autonoetic FYP", ["autonoetic", "personal", "world", "model"]),
            topic(2, "Build a RAG pipeline", ["rag", "retrieval", "embeddings", "chroma"]),
        ],
        projects=[
            topic(3, "Browser extension", ["chrome", "extension", "manifest", "privacy"]),
            topic(4, "Knowledge graph", ["neo4j", "knowledge", "graph"]),
        ],
        interests=[
            topic(5, "Large language models", ["llm", "language", "model", "transformer"]),
            topic(6, "AI agents", ["agent", "agents", "langgraph"]),
        ],
    )


def memory(now: datetime) -> dict[UUID, MemoryItem]:
    evidence = [
        MemoryEvidence(
            url_id=content_hash("https://arxiv.org/abs/2501.00001"),
            title="Personal World Models",
            observed_at=now - timedelta(days=3),
        )
    ]
    items = [
        MemoryItem(
            memory_id=_uuid(11),
            tier=RetentionTier.TEMPORARY,
            label="Read about asyncio",
            confidence=0.4,
            correction_state=CorrectionState.NONE,
            saved=False,
            evidence=evidence,
            updated_at=now - timedelta(days=1),
        ),
        MemoryItem(
            memory_id=_uuid(12),
            tier=RetentionTier.POSSIBLE_INTEREST,
            label="Interested in knowledge graphs",
            confidence=0.65,
            correction_state=CorrectionState.NONE,
            saved=False,
            evidence=evidence,
            updated_at=now - timedelta(days=2),
        ),
        MemoryItem(
            memory_id=_uuid(13),
            tier=RetentionTier.DURABLE,
            label="Researches retrieval-augmented generation",
            confidence=0.9,
            correction_state=CorrectionState.NONE,
            saved=True,
            evidence=evidence,
            updated_at=now - timedelta(days=5),
        ),
    ]
    return {item.memory_id: item for item in items}


def identity_reviews(now: datetime) -> dict[UUID, IdentityReview]:
    review = IdentityReview(
        review_id=_uuid(21),
        candidates=[
            IdentityCandidate(
                candidate_id=_uuid(22), display_name="Ali", context="Supervisor", source="calendar"
            ),
            IdentityCandidate(
                candidate_id=_uuid(23), display_name="Ali", context="Friend", source="browser"
            ),
        ],
        confidence=0.7,
        created_at=now - timedelta(hours=6),
    )
    return {review.review_id: review}


def new_state(now: datetime) -> MockState:
    return MockState(
        config=ExtConfig(config_version="cfg_mock_1", weights_version="extw_1"),
        scoring_context=scoring_context(now),
        memory=memory(now),
        identity_reviews=identity_reviews(now),
    )
