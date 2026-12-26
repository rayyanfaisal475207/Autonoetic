"""The Timing Engine (C24, MVP3 M3-12): when and where a suggestion is delivered.

``engine.decide`` is the pure decision, ``windows`` the quiet hours and busy blocks it steps
over, ``config`` its versioned values (``config/proactive/timing-v1.yaml``), ``store`` its
inputs and records, and ``reentry`` the scheduler hook that brings a snoozed item back to this
stage when its snooze ends (REQ-4.16-05).
"""
