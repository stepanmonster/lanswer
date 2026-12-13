# LANswer — UPV Edition

A Python standard-library-only LAN multiplayer quiz game (Kahoot-style) built over raw TCP sockets with newline-delimited JSON framing and a UPV-themed Tkinter client and projector host display.

## Prerequisites

- **Python 3.10+** (standard library only; no `pip install` required)
- **Tkinter** (included with standard Python on Windows/macOS) for the GUI client and host display

## Quick Start (Local)

1. **Start the server** in a terminal:
   ```powershell
   python server.py
   ```
   By default, the server binds `0.0.0.0:5555`, loads `data/questions.json`, and requires at least `1` player (`--min-players 1`; pass `--min-players 2` for multi-player minimum enforcement).

2. **Connect one or more clients** in separate terminals:
   - **GUI client:**
     ```powershell
     python client.py
     ```
     Defaults to `127.0.0.1:5555`; enter a unique nickname (1–20 characters) and click **Join Game** (or press `Enter`).
   - **Console test client (no GUI):**
     ```powershell
     python -m tools.console_client --host 127.0.0.1 --port 5555 --nickname alice
     ```

3. *(Optional)* **Launch the host projector display**:
   ```powershell
   python host_display.py --host 127.0.0.1 --port 5555
   ```
   Click **Connect Display** (or press `Enter`). When connected from the server machine (`127.0.0.1`), the host display enables **Start Game** in the lobby and a **Terminate Game** bar during active rounds.

4. **Start the game** either from the local Host Display lobby (**Start Game**) or from the server console:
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

## Controls & Keyboard Shortcuts

| Screen | Shortcut / Control | Action |
| --- | --- | --- |
| Connect / Host Connect | `Enter` | Validate inputs and connect |
| Connect / Host Connect | `Tab` / `Shift+Tab` | Navigate fields with visible gold focus ring |
| Question (Player) | `1`–`4` | Immediately lock in choice 1–4 |
| Question (Player) | Click anywhere on a tile (or `Tab` + `Space`) | Lock in the selected choice |
| Question / Leaderboard (Host) | **Terminate Game** → **Confirm Terminate** | Safely end the current round early for all players |
| Game Over | **Back to Lobby** | Return to the lobby for the next round |

## Host Console Commands

| Command | Description |
| --- | --- |
| `help` | List available console commands |
| `start` | Start a quiz round once `--min-players` have joined |
| `stop` / `terminate` | End the currently running game early and return everyone to the lobby |
| `status` | Show server address, uptime, phase, and connected player count |
| `quit` / `exit` | Gracefully disconnect clients and shut down the server |

## Server & Client Options

- **Server:** `python server.py [--host HOST] [--port PORT] [--min-players N] [--questions PATH] [--verbose]`
- **GUI Client:** `python client.py [--host HOST] [--port PORT]`
- **Host Display:** `python host_display.py [--host HOST] [--port PORT]`
- **Console Client:** `python -m tools.console_client [--host HOST] [--port PORT] [--nickname NAME]`

## Project Structure

- `common/` — Shared configuration (`config.py`), wire message constants and validation (`messages.py`), and newline-delimited JSON framing (`protocol.py`)
- `server/` — TCP accept loop and console (`app.py`), per-client framed sockets (`connection.py`), game state machine (`game.py`), player registry (`registry.py`), question bank loader (`questions.py`), and speed-based scoring (`scoring.py`)
- `client/network.py` — Background TCP receiver/sender threads and thread-safe event queue (no Tkinter imports)
- `client/ui/` — UPV theme tokens and canvas widgets (`theme.py`), client screens (`screens.py`), client shell (`app.py`), and projector host display (`host_display.py`)
- `data/questions.json` — Default quiz question bank
- `tests/` — Unit, architecture boundary, UI, and live TCP integration test suite

## Running Tests

Run the full unit, architecture, UI, and socket integration test suite (150 tests):

```powershell
python -m unittest discover -s tests
```

## Troubleshooting

- **Port already in use:** Another process (or a previous `server.py` instance) is bound to port `5555`. Stop the other process or pass `--port 5556` to both server and clients.
- **LAN clients time out when connecting:** Verify both devices are on the same network, the client is using the LAN IP shown by the server (not `127.0.0.1` or `0.0.0.0`), and Windows Firewall allows inbound TCP on the server port.
- **Nickname rejected (`join_error`):** Nicknames must be 1–20 characters, cannot be blank or contain control characters, and are checked case-insensitively across currently connected players.
- **Host Display Start/Terminate rejected (`start_error` / `terminate_error`):** Starting or terminating rounds from the Host Display is restricted to localhost (`127.0.0.1`) displays. Starting requires at least `--min-players` players; terminating requires an active round.

## UI Polish & Screenshots

### Design & Hardening Highlights

- **UPV Maroon, Forest Green, and Gold Design System (`client/ui/theme.py`):** Warm charcoal surfaces (`#1E1B1D` / `#2A2528`), dark recessed inputs (`#171416`) with UP Gold (`#EFC978`) focus rings, UP Maroon (`#7E2E35`) primary actions, and UP Forest Green (`#2F5D46`) host start and correct-answer highlights. Every text and UI boundary pair meets WCAG 2.1 AA contrast (`>= 4.5:1` for text, `>= 3.0:1` for boundaries) across resting, hover, pressed, and disabled states.
- **Accessible 2×2 Answer Tiles (`client/ui/screens.py`):** Each choice combines color, geometric shape (`▲`, `◆`, `●`, `■`), and a high-contrast dark pill key badge (`1`–`4` on player clients, `A`–`D` on the projector display) so meaning never relies on color alone. All choices render simultaneously on question arrival with full-tile click targets, visible keyboard focus borders, tactile press states, a `✓` confirmation marker on lock-in, and automatic local lock-out when the timer hits `0s`.
- **Smooth Motion & Clean Lifecycle:** `CountdownBar` smoothly interpolates from UP Gold to soft crimson with a tabular-digit countdown that shifts to urgent crimson at `<= 5s`; `PulseBeacon` automatically pauses when unmapped; and all `after()` timers cancel cleanly on screen transitions and window shutdown.
- **Layout Stability & Edge-Case Hardening:** Fixed initial window dimensions (`780×680` client, `920×680` host display), reserved validation/status slots, dynamic resize-aware text wrapping with adaptive font scaling for long questions/choices, dark-themed scrollbars for up to 16-player rosters and leaderboards, non-blocking inline confirmation on Host Display **Terminate Game**, empty-state messages, personal rank gap callouts, and champion/co-champion or terminated-round banners.

### Screenshots

#### Player Connect Screen
![LANswer Player Connect Screen](docs/screenshots/client_connect.png)

#### Player Question Screen (2×2 UPV Tiles & Countdown Bar)
![LANswer Player Question Screen](docs/screenshots/client_question.png)

#### Round Result & Leaderboard
![LANswer Round Result and Leaderboard](docs/screenshots/client_result.png)

#### Game Over & Champion Spotlight
![LANswer Final Standings Screen](docs/screenshots/client_game_over.png)

#### Host Projector Display
![LANswer UPV Host Display](docs/screenshots/host_question.png)
