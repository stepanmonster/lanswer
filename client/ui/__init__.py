"""Tkinter presentation layer for the LANswer client (frontend team).

UI code must not open sockets, start threads, or import wire-protocol modules
directly. It sends actions through ``client.network`` and renders events from
its queue. This keeps visual work independent from transport and backend
changes, and it is enforced by ``tests/test_architecture.py``.
"""
