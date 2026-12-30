# cswap-tray

*[Léeme en español](README.es.md)*

A Windows tray icon that shows which Claude Code account is active and how much
quota it has left, and switches accounts in one click.

It is a thin layer over [claude-swap](https://github.com/realiti4/claude-swap):
`cswap` stays the owner of the credentials, the quota readings and the switch.
This app only reads `cswap list --json` and runs `cswap switch`. claude-swap
ships a `menubar` for macOS; this fills the gap on Windows.

## The icon

```
┌──────────────┐
│▞██████    ▓ ░│   red pip   = an account needs re-login
│ ██  ██    ▓ ░│   letter    = the account in use, in its own colour
│ ██████    ▓ ▓│   left bar  = last 5 hours
│ ██        ▓ ▓│   right bar = last 7 days
│ ██        ▓ ▓│   filled from the bottom up
└──────────────┘   green <70%, amber 70-90%, red ≥90%
```

- **Left click**: rotate to the next account. With two accounts, it toggles.
- **Right click**: menu with every account and its usage (including when each
  window resets), auto-switch, prewarming, the icon legend and the actions,
  plus the DeepSeek command when it is configured.
- **Hover**: a summary of all accounts.

When an account's refresh token dies, `cswap` can no longer read its quota and
auto-switch stops considering it as a target. That used to be silent, so the pip
appears on the icon whichever account you are on, the menu entry says
`re-login needed`, and a notification fires — on the transition and again on
every launch, since the fix (`/login` in Claude Code, then `cswap add`) is
something only you can do and a machine you switched off forgets it happened.

Naming a problem is not fixing it, and the commands are the part people forget,
so **clicking that notification opens a console that walks through the repair**.
The dead account's own menu entry opens the same guide, which is the way back
once a toast is gone. It starts by asking `cswap` which account Claude Code is
signed in as *right now*: if you already logged in and simply never ran
`cswap add`, saving the token is all that is left and the login step is skipped.
Otherwise it makes the account active first — so the new credential lands in
that slot instead of over a live account's — waits while you do the `/login`,
saves it, and checks the account actually came back.

You do not have to quit Claude Code for the repair to finish: the guide runs its
own `cswap add` once `claude` exits, but the tray gets there first. From the
moment the guide opens it watches the credential store's timestamp — the
timestamp only, never the contents — and the instant a login lands it saves the
token itself and tells you. The guide's own call then finds the work already
done and just confirms it.

Percentages honour the reset time. `cswap` refreshes usage only when something
asks the API, so after hitting the cap a reading stays pinned at 100% long past
the window rolling over; any window whose reset has passed is read as 0%.

Everything is drawn at runtime: no image assets, no external font.

## Requirements

- Windows 10/11
- [claude-swap](https://github.com/realiti4/claude-swap) installed with at least
  one account added (`uv tool install claude-swap`, then `cswap add`)

## luvus module (bar widget)

`luvus-module/` is a [luvus](https://github.com/RizRiyz/luvus) module that shows the
active account (alias or "account N"), its 5h/7d usage and a re-login badge in the
luvus top bar, on Linux and Windows. Click the account to rotate to the next one;
click the badge to open the re-login guide (the same steps as `scripts/relogin.ps1`,
in Spanish, written once in Python for both systems). Needs `cswap` and, on
Windows, the `py` launcher.

```
luvus module install Alex-Blanes/cswap-tray/luvus-module
luvus module update  Alex-Blanes/cswap-tray/luvus-module   # later; add --ref <branch> to try a branch
```

A background process re-reads `cswap list --json` every minute. It steps aside when
a newer luvus session starts one, and exits on its own if luvus stops answering for
10 minutes. The guide warns that switching accounts affects every Claude Code open on
the machine; if the tray already saved the new token it accepts that and stops.
`python3 luvus-module/cswap.py --selftest` runs the tests (no network, no cswap).

## Build

```powershell
cargo build --release
# target\release\cswap-tray.exe  (~0.5 MB, no runtime)
```

From Linux (the NAS), with Docker: `scripts/build-windows.sh` runs the tests under Wine and
leaves `dist/cswap-tray.exe`. On Windows, fetch that `.exe` and install it with
`install-autostart.ps1 -ExePath` (the commands are in the script's header).

## Run at startup

```powershell
.\scripts\install-autostart.ps1            # install
.\scripts\install-autostart.ps1 -Uninstall # remove
```

Windows 11 hides new icons in the overflow (the `^` arrow in the tray). To pin
it: *Settings → Personalization → Taskbar → Other system tray icons* and turn
`cswap-tray` on.

## Auto-switch

You live on your preferred account; when it runs out the app moves on its own
to another one with room; and it returns as soon as the preferred one recovers.

```
       preferred at 95 %  ──────────────►  another account with room
       preferred < 80 %   ◄──────────────
```

Turn it on from the *Auto-switch* submenu, which also spells the rule out in
place. The values live in `config.json`:

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `false` | Master switch |
| `preferred` | first personal account detected | Where you want to be by default |
| `switch_at_pct` | `95` | The active account is left at this point (90, 95 or 100 from the menu; per container on the NAS) |
| `return_below_pct` | `80` | Return to the preferred one below this |
| `cooldown_seconds` | `300` | Minimum wait between switches |

Whichever window binds **first** is the one that counts, be it the 5h or the 7d
one. If every account is spent it does nothing, and an account whose usage
cannot be read is never picked as a target.

The gap between `switch_at_pct` and `return_below_pct` is the hysteresis:
without it, an account hovering around the threshold would flap constantly.

An account also counts as 100% spent, on the icon too, as soon as Claude Code
reports its 5h or 7d limit in a transcript (`~/.claude/projects`): `cswap` can lag
at 99% for minutes while the usage API throttles it.

> **Do not combine it with `cswap auto`.** That engine has no preferred
> account: its `best` strategy jumps to whichever has the most quota and stays
> there. With both running, each would undo the other's switches.

> **A switch can catch you mid-conversation.** Claude Code picks up the new
> credentials on the next message, so that session will continue against the
> other account without warning. That is the point of turning it on, but it is
> worth knowing: it mixes personal and work spend.

## DeepSeek as a last resort

Optional, off unless you fill it in, and the only part of the tray that can
spend money. DeepSeek serves an Anthropic-compatible API, so Claude Code can
talk to it with nothing else — but it is a **session**, not a third account to
switch to.

```json
"deepseek": {
  "python": "C:/Python313/python.exe",
  "script": "C:/path/to/deepseek-key.py",
  "fallback": true
}
```

`script` points at a helper of your own that prints the API key on stdout when
run as `<python> <script> get`, and exits non-zero when there is no key. With
`script` empty the feature does not exist: no menu entry, no fallback. Keep the
key in the Windows credential manager or another store — never in a file the
tray or the repository can read.

- **The menu copies the command.** *DeepSeek → Copy command* puts `claude-ds`
  (or `claude-ds -r`) on the clipboard; paste it in luvus or in a terminal of
  the project. Nothing is spawned, so the pane you are working in is the one
  that gets the session.
- **`claude-ds` in any terminal.** The tray installs `claude-ds.cmd` next to
  `claude.exe`, so a session is `claude-ds` — same arguments as `claude`, no
  flag to remember.
- **`-r` continues a DeepSeek conversation.** `claude-ds -r DeepSeek` opens
  Claude Code's resume picker with *DeepSeek* as the search term, so the list
  holds the sessions this launcher named that way and a normal conversation is
  not resumed under the paid endpoint by accident. The history of a tool-search
  session can still trip the 422 below.
- **Why not a switch.** Claude Code resolves the credential when a session
  starts, while the base URL from settings can reach a session already running.
  Patching `~/.claude/settings.json` therefore moves a running session's URL to
  DeepSeek but leaves the subscription's OAuth token in place: that token is
  what reaches api.deepseek.com — a 401 — and the URL stays behind when the
  patch is removed. Nothing outside the process can fix that; a per-session
  file keeps both halves tied.
- **Tool search is off.** Claude Code 2.1.286+ sends `tool_definition` blocks
  that DeepSeek rejects with a 422 its fallback does not recognise
  ([deepseek-ai/DeepSeek-V3#1701](https://github.com/deepseek-ai/DeepSeek-V3/issues/1701)).
  The session pins `ENABLE_TOOL_SEARCH=false`, so every MCP tool is declared up
  front: ~50k tokens of context in a fresh session, paid per use.
- **`fallback`** copies that command when auto-switch finds every subscription
  spent. The clipboard is overwritten once per dry spell; nothing is billed
  until you paste it and send a message.
- Prompt caching, PDF reading, claude.ai connectors and `/schedule` do not work
  against DeepSeek.

## Claude Code on the NAS

The tray reads and changes the accounts of the Claude Code containers running on
the NAS, one per project. There is no agent on the other side: every container
already carries its own `cswap`, and the tray drives it over SSH with
`docker exec`. If the NAS itself has `cswap` in `~/.local/bin`, it shows up first
as **NAS (host)** with the same menu, run straight in the SSH shell (DeepSeek
stays container-only).

The NAS gets **its own tray icon**, marked with a blue pip in the bottom-left
corner: letter and bars of the NAS (host) active account, as the other icon
does for this PC. Both subscriptions stay in view when you work on both
machines at once. Left click moves the NAS to its next account. Right click:
the host's accounts and controls at the top, one submenu per container below.

```json
"nas": {
  "ssh": "nas",              // ~/.ssh/config alias; empty turns the section off
  "sudo": true,              // docker needs sudo on the NAS
  "filter": "claude-code",   // container name or image must contain this
  "refresh_seconds": 60
}
```

Containers are discovered: any whose name or image contains `filter` shows up
in the NAS icon's menu on the next read. Inside each one:

- **Accounts**: click to switch. A manual switch pauses `cswap-preferida` in
  that container; otherwise it would move back to the preferred one within a
  minute. It stays on when the account you leave is at its limit, which is what
  it would have done itself.
- **Auto**: pause or resume that daemon. Besides the threshold, it leaves the
  account as soon as Claude Code reports its 5h or 7d limit in a transcript:
  `cswap` can lag at 99% for minutes while the usage API throttles it. It checks
  every minute; *Refresh now* makes it check at once.
- **Preferred**: where its auto-switcher returns to. The first time it installs
  the version of the script that reads the preference from
  `~/.config/cswap-preferida.json` (the previous one is kept as `.bak`); after
  that, writing that file is enough.
- **DeepSeek (API)**: provisions the launcher inside the container and opens a
  paid session in a terminal. The key travels on stdin, never in an argument,
  and ends up in a mode-600 file read by `apiKeyHelper`.

A session that is already open picks the new account up on its next message:
`cswap switch` writes `.credentials.json` and Claude Code drops the cached
token.

### Keeping cswap up to date

`scripts/cswap-actualizar`, run daily by cron on the NAS host, installs the newest
claude-swap that has been out for a week and checks it: the accounts, the JSON the
tray and the daemon read, and a switch to the account already active. If that fails
it goes back version by version (up to five) until one works, and never retries the
bad one. It notifies through `claude-aviso` when it had to go back, or when nothing
works. `cswap-actualizar --selftest` runs its tests.

On Windows the same script runs as a daily scheduled task, `cswap-actualizar`, which
`deploy-windows.sh` installs. It closes the tray while it changes version, because the
tray holds the files, and opens it again. Its notices go through `ssh nas`, and its log
is `%LOCALAPPDATA%\cswap-actualizar\registro.log`.

## Prewarming the reserve

An account's 5h window **is opened by its first message** — not by the login or
the account switch. If you always work on the same account, the other one has
its clock stopped, and the day you need it its window starts right then.

Prewarming does not reserve quota: it **moves the clock forward**.

```
without prewarming   09:00 ─────────── 13:00 first use ──────────── 18:00 renews
with prewarming      09:00 message ──────────────────── 14:00 renews
```

When the app notices you are working while the reserve sits cold, it warns once
with a Windows notification. The *Prewarm* submenu offers two ways to start it:

- **Send my next message through X** — switches to that account and brings you
  back on its own as soon as it detects the message landed. It piggybacks on a
  message you were going to send anyway, so it adds no extra usage. If nothing
  arrives within `arm_timeout_minutes`, the switch is undone and you are told.
- **Run my prewarm task on X** — runs a prompt of your own on that account via
  `cswap run`, which applies the credential **to that process only**: the
  account you are using is untouched. The answer is written to
  `last-prewarm-output.md` and opens from the menu.

There is deliberately no built-in prompt. `prewarm.task` starts empty and the
menu entry stays disabled until you set it, because the point is to send that
account **work you actually want done and whose answer you read**. A canned
prompt nobody reads would be a request whose only purpose is the clock, and that
is a different thing — see [Fair use](#fair-use).

| Setting | Default | What it does |
|---|---|---|
| `notify` | `true` | Warn when the reserve is cold |
| `arm_timeout_minutes` | `15` | Wait before undoing an armed prewarm |
| `task` | empty | Your own prompt to run on the reserve |

Detection is indirect: a message is recognised because that account gains a 5h
window or its usage goes up. Since polling runs every 30 s, the switch back
takes up to a minute — and in that gap any other message also goes through the
reserve. Worth keeping in mind with several Claude sessions open at once.

To check Windows notifications get through:

```powershell
.\target\release\cswap-tray.exe --test-toast
```

To rehearse the whole re-login path — the notification, its button and the
console the click opens — without waiting for a token to die:

```powershell
.\target\release\cswap-tray.exe --test-relogin
```

It aims at the account you are already on, so every command the guide runs is a
harmless refresh of a live account. The click is served in-process, so that
rehearsal stays alive for 90 s; the tray itself is always running and needs no
such thing.

## Appearance and language

Generated in `%APPDATA%\cswap-tray\config.json` on first run, guessing which
account is personal from the mail domain:

```json
{
  "language": "auto",
  "refresh_seconds": 30,
  "accounts": {
    "you@hotmail.com":  { "name": "Personal", "letter": "P", "color": "#3B82F6" },
    "you@company.com":  { "name": "Company",  "letter": "W", "color": "#F59E0B" }
  }
}
```

`letter` accepts A-Z and 0-9. `language` is `"auto"` (follows the Windows UI
language), `"en"` or `"es"` — the whole interface is translated. Changes apply
on restart. Accounts are still added and removed with `cswap`, not here; new
ones show up in the file on their own.

`refresh_seconds` is only the read cadence: cswap caches usage on disk, so
polling does not trigger API calls.

## How it is put together

| File | Responsibility |
|---|---|
| `src/cswap.rs` | Invoke the CLI and deserialize `list --json` (schemaVersion 1) |
| `src/auto.rs` | Auto-switch policy: a pure function over the snapshot |
| `src/limits.rs` | Limits Claude Code reported in its transcripts, ahead of `cswap` |
| `src/prewarm.rs` | Cold-reserve detection and message-landed evidence |
| `src/deepseek.rs` | Per-session DeepSeek settings and the `claude-ds` launcher |
| `src/nas.rs` | NAS containers over SSH: accounts, preferred and DeepSeek |
| `src/clipboard.rs` | Write the copied command to the Windows clipboard |
| `src/icon.rs` | Draw the RGBA icon: own 5×7 font plus bars |
| `src/i18n.rs` | UI strings in English and Spanish |
| `src/config.rs` | Per-account appearance and the personal/work heuristic |
| `src/main.rs` | Tray icon, menu, Win32 message loop and worker |

Polling and switching run on a separate thread so the CLI — which is Python and
takes about a second to start — never blocks the interface.

```powershell
cargo test                                        # 51 tests
cargo test preview -- --ignored --nocapture       # preview the icon as ASCII
```

## Known limitations

- Windows only: it drives the Win32 message loop directly.
- The icon size is decided at startup (`SM_CXSMICON`); restart the app if you
  change the display scaling.
- Windows truncates tooltips at 127 characters, so with many accounts the hover
  summary is cut. The menu does show them all.

## Fair use

This tool assumes you hold more than one Claude subscription of your own — a
personal one and a work one, say — and it only ever moves between accounts that
are already yours. It shares nothing with anyone else, and it sends nothing you
did not ask for.

Two design decisions follow from Anthropic's Consumer Terms, whose section 3
restricts accessing the service "through automated or non-human means":

- **Nothing is sent without you asking.** Switching accounts, arming your next
  message and running your task are all things you click. The app never sends a
  message on its own.
- **No synthetic prompt ships with it.** `prewarm.task` is yours to write, and
  the answer is saved for you to read. A built-in ping whose only purpose was to
  start a rate-limit clock would be automation aimed at the limits themselves,
  which is exactly what that clause is about.

If you are unsure whether your use fits your plan, read the terms yourself —
this is not legal advice.

## License

MIT — see [LICENSE](LICENSE).
