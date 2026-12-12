"""Backend-owned identity resolution (C14, MVP2 1).

Mentions (raw observations) → blocking → features → logistic score → per-source policy →
decision. Merges are append-only decisions plus redirects, and every merge can be undone.
Identity is never decided by a model.
"""
