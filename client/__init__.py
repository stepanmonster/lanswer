"""LANswer client application package.

Layering:
- ``client.network`` owns sockets, threads, and the event queue. It is written
  and maintained by the backend owner.
- ``client.ui`` owns Tkinter presentation only. The frontend team polishes it.

Client code must not import server code, and the UI must not touch sockets or
threads directly. Both boundaries are enforced by ``tests/test_architecture.py``.
"""
