# LANswer

A Python standard-library-only LAN multiplayer quiz game (Kahoot-style) built over raw TCP sockets with newline-delimited JSON framing and a Tkinter client UI.

## Prerequisites

- **Python 3.10+** (standard library only; no `pip install` required)
- **Tkinter** (included with standard Python on Windows/macOS) for the GUI client and host display

## Quick Start (Local)

1. **Start the server** in a terminal:
   ```powershell
   python server.py
   ```
   By default, the server binds `0.0.0.0:5555`, loads `data/questions.json`, and requires at least `2` players (`--min-players 2`).

2. **Connect two or more clients** in separate terminals:
   - **GUI client:**
     ```powershell
     python client.py
     ```
     (Defaults to `127.0.0.1:5555`; enter a unique nickname and click **Connect**.)
   - **Console test client (no GUI):**
     ```powershell
     python -m tools.console_client --host 127.0.0.1 --port 5555 --nickname alice
     ```

3. *(Optional)* **Launch the read-only host scoreboard/display** (projector view):
   ```powershell
   python host_display.py --host 127.0.0.1 --port 5555
   ```

4. **Start the game** from the server console:
   ```text
   start
   ```

## Playing Across a LAN

1. On the host machine, start the server:
   ```powershell
   python server.py
   ```
   The startup banner prints the host's detected LAN IP address(es), for example:
   ```text
   Players can connect to:
     192.168.1.42:5555
   ```
   If needed, you can also check your IPv4 address on Windows with `ipconfig`.

2. **Windows Firewall:** On first launch, allow Python access on **Private networks** when prompted, or allow inbound TCP traffic on port `5555`.

3. On each player's device on the same network, launch the client pointing to the host's LAN IP:
   ```powershell
   python client.py --host 192.168.1.42 --port 5555
   ```

## Host Console Commands

| Command | Description |
| --- | --- |
| `help` | List available console commands |
| `start` | Start a quiz round once `--min-players` have joined |
| `status` | Show server address, uptime, phase, and connected player count |
| `quit` / `exit` | Gracefully disconnect clients and shut down the server |

## Server & Client Options

- **Server:** `python server.py [--host HOST] [--port PORT] [--min-players N] [--questions PATH] [--verbose]`
- **GUI Client:** `python client.py [--host HOST] [--port PORT]`
- **Host Display:** `python host_display.py [--host HOST] [--port PORT]`
- **Console Client:** `python -m tools.console_client [--host HOST] [--port PORT] [--nickname NAME]`

## Running Tests

Run the full unit, architecture, UI, and socket integration test suite:

```powershell
python -m unittest discover -s tests
```

## Troubleshooting

- **Port already in use:** Another process (or a previous `server.py` instance) is bound to port `5555`. Stop the other process or pass `--port 5556` to both server and clients.
- **LAN clients time out when connecting:** Verify both devices are on the same network, the client is using the LAN IP shown by the server (not `127.0.0.1` or `0.0.0.0`), and Windows Firewall allows inbound TCP on the server port.
- **Nickname rejected (`join_error`):** Nicknames must be 1–20 characters, cannot be blank, and are checked case-insensitively across currently connected players.

## UI Polish & Screenshots

*Frontend team notes and UI screenshots will be added here after Phase 4/7 polish.*
