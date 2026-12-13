"""Feedback handlers (MVP2 10; SDS C27): relevance reranking and explanation trust.

* :mod:`autonoetic.feedback.model`: the rules, pure and deterministic (query signatures,
  Beta-smoothed weights, one-hop generalization, trust aggregates, the rebuild comparison).
* :mod:`autonoetic.feedback.store`: the same rules on PostgreSQL: applying one event as it is
  given, replaying the feedback log, and the nightly rebuild-and-compare (TC-4.17-05).
* :mod:`autonoetic.feedback.rerank`: the reranker applied after retrieval's fusion (PERF-11).
"""
