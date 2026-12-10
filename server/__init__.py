"""LANswer authoritative backend package.

Backend code may import from ``common`` only. Client and UI code must never
be imported here, so the server stays independently testable and runnable.
The boundary is enforced by ``tests/test_architecture.py``.
"""
