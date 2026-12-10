"""Unit tests for the thread-safe player registry."""

from __future__ import annotations

import threading
import unittest

from server.registry import PlayerRegistry


class FakeConnection:
    """The registry only compares connection identity."""


class PlayerRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = PlayerRegistry()

    def test_register_and_snapshot(self) -> None:
        connection = FakeConnection()

        self.assertTrue(self.registry.try_register("alice", connection))
        self.assertEqual(self.registry.count, 1)

        players = self.registry.snapshot()
        self.assertEqual([player.nickname for player in players], ["alice"])
        self.assertIs(players[0].connection, connection)
        self.assertIs(self.registry.player_for(connection), players[0])

    def test_duplicate_nickname_is_case_insensitive(self) -> None:
        self.assertTrue(self.registry.try_register("Alice", FakeConnection()))

        self.assertFalse(self.registry.try_register("alice", FakeConnection()))
        self.assertEqual(self.registry.count, 1)
        self.assertEqual(self.registry.snapshot()[0].nickname, "Alice")

    def test_same_connection_cannot_register_twice(self) -> None:
        connection = FakeConnection()
        self.assertTrue(self.registry.try_register("alice", connection))

        self.assertFalse(self.registry.try_register("alice2", connection))
        self.assertEqual(self.registry.count, 1)

    def test_remove_is_idempotent(self) -> None:
        connection = FakeConnection()
        self.registry.try_register("alice", connection)

        removed = self.registry.remove(connection)

        self.assertIsNotNone(removed)
        if removed is not None:
            self.assertEqual(removed.nickname, "alice")
        self.assertIsNone(self.registry.player_for(connection))
        self.assertEqual(self.registry.count, 0)
        self.assertIsNone(self.registry.remove(connection))

    def test_snapshot_cannot_mutate_registry(self) -> None:
        self.registry.try_register("alice", FakeConnection())

        snapshot = self.registry.snapshot()
        snapshot.clear()

        self.assertEqual(self.registry.count, 1)

    def test_concurrent_duplicate_registration(self) -> None:
        barrier = threading.Barrier(2)
        results: list[bool] = []

        def attempt(nickname: str) -> None:
            barrier.wait()
            results.append(
                self.registry.try_register(nickname, FakeConnection())
            )

        threads = [
            threading.Thread(target=attempt, args=("alice",)),
            threading.Thread(target=attempt, args=("ALICE",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(results), 2)
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self.registry.count, 1)
