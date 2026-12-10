"""Shared wire protocol and configuration for LANswer.

This package is the only code both sides share. It must not import from
``server`` or ``client``, and it must stay UI-agnostic (no tkinter). Both
boundaries are enforced by ``tests/test_architecture.py``.
"""
