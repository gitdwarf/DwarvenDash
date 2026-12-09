# DwarvenDash development log

The detailed build log, one numbered entry per piece of work, with the reasoning and the bugs found along the way. For what changed per release, see [../CHANGELOG.md](../CHANGELOG.md).


## 6. New: real app-level unregistration (`--unregister`), and install.sh now points to the registration tool

David's actual question this round: "how do I register/deregister an
app, install.sh is the only executable and it's not obvious." Fair, and
exposed two real gaps, both fixed:

**Deregistration didn't exist at all.** Only per-user removal existed
(the dashboard's own remove button, added earlier this session).
There was no way to pull an app from the group's catalog entirely.
Added `appprovision.unregister_app()`: reuses the same real
`deprovision_app_for_user()` for every user who currently has an
instance (same teardown as the dashboard button, not a lesser version
of it), then removes the shared nginx map block, the shared nginx
location file, the port map file, and the policy record. Also strips
the now-dead launcher entry from every affected user's `config.json` at
the CLI layer (`dwarven-provision.py`, not `appprovision.py` itself,
keeping the same system/user-config separation already established) -
without this, unregistering would have reintroduced the exact
phantom-button problem this whole feature exists to close, just from
the admin side instead of the per-user one.

New CLI: `tools/dwarven-provision.py --app <name> --unregister`. Asks
for confirmation (typing the app name back) unless `--yes` is given,
refuses to guess if there's no interactive terminal available rather
than silently proceeding or silently doing nothing.

Verified for real: registered and provisioned a test app for a real
user, confirmed it running, ran unregister, confirmed by direct
inspection that every layer was actually gone (policy file, nginx map
block, nginx location file, port map file, rc script, rc.local entry),
confirmed nginx stayed valid throughout and OTHER registered apps'
routing was untouched, confirmed the user's launcher entry was cleaned
up, confirmed hitting the old URL now correctly falls through to a
clean 404 (nothing left claiming to serve it).

**install.sh gave zero indication `tools/dwarven-provision.py` existed
or was the actual answer to "how do I add an app."** Added an explicit
section to the end of `print_summary()`, printed on every run, with the
exact register/unregister commands and a pointer to the README section
with the full walkthrough.

## 7. install.sh is now the single entry point for everything (correction to #6)

David's follow-up, correctly: "don't just add it to the README, make it
obvious in a launcher script, most people don't read READMEs." Fair.
Fixed properly this time: `install.sh` itself now dispatches
subcommands, it's the one script anyone already knows to run, not a
pointer toward a second, easy-to-miss one.

```
sudo ./install.sh                                    # same as before
sudo ./install.sh --help                              # lists everything
sudo ./install.sh register --app <name> [...]
sudo ./install.sh unregister --app <name> [--yes]
sudo ./install.sh provision --app <name> --user <u> --uid <uid>
```

`register`/`unregister`/`provision` are thin dispatchers straight into
`tools/dwarven-provision.py`, the actual logic isn't duplicated, this is
routing only. Old-style invocations (`./install.sh`, `./install.sh
--domain example.com`) still work unchanged.

Verified for real, every path: `--help`, an unknown command (clean error
+ usage, exit 1), a real `register` through the launcher (identical
output to calling the tool directly), `unregister` both without `--yes`
(correctly refuses without a TTY) and with it (real teardown, confirmed
by inspection), the bare default install with no subcommand, the
explicit `install` subcommand, and the old-style `--domain` form. All
eight confirmed working, stack stayed healthy throughout.

`README.md`'s "Adding apps" section updated to match, though the
launcher script itself is the actual fix here, not the docs.

## 8. New: --port-flag, reuses the real service file instead of demanding it be retyped

David's real box: `qbittorrent-nox.service` is his own correctly-written
unit (matches the well-known qBittorrent wiki template exactly), real,
active, `ExecStart=/usr/bin/qbittorrent-nox` with no port on the command
line (confirmed by his real `systemctl status` output: WebUI ends up on
8080, the port comes from qBittorrent's own persisted config, not the
command line). The tool's original fallback was correct that the port
couldn't be derived, but then demanded the ENTIRE `--exec-template` be
retyped by hand, including the binary path, which was already sitting
right there, verified, in the real service file `find_existing_service_file()`
had just found. Pure redundant typing, and a real opportunity for a
typo to silently register a different binary than the one actually
installed.

New: `--port-flag`. Reuses the real, already-found `ExecStart=` as the
base and only asks for the piece that genuinely can't be derived - how
this particular binary takes a port:

```
sudo ./install.sh register --app qbittorrent-nox \
  --default-port 8080 --port-flag='--webui-port={port}'
```

`--exec-template` still exists for the genuine edge cases (port needs to
go somewhere other than the end, or no usable service file was found at
all).

One sharp edge worth knowing, documented everywhere it's mentioned now:
`--port-flag`'s value itself starts with `--`, so it MUST use the `=`
form (`--port-flag='--webui-port={port}'`), not a space
(`--port-flag '--webui-port={port}'`) - argparse treats a
space-separated value starting with `-` as ambiguous with a second
flag and fails with a confusing "expected one argument" error. Found
this the hard way testing my own new flag, fixed every example
(error messages, `--help` text, README) to use the working form
consistently.

Verified for real, full loop: recreated David's exact real-world unit
file content in the sandbox, confirmed the old fallback message still
triggers correctly, registered using `--port-flag`, confirmed the built
`exec_template` matches exactly what manually typing `--exec-template`
would have produced, then actually provisioned and started a real
instance from it and confirmed the genuine qBittorrent WebUI came up
and answered correctly end to end.

## 9. Fixed: --port really was silently getting eaten by --port-flag

David tried the actual command with `--port=8080` (a natural guess at
the flag name, not what was actually documented), three separate times,
and got the identical unhelpful fallback message every time with no
indication anything was wrong with what he typed. Root cause: argparse
allows abbreviated long options by default, and `--port` is an
unambiguous PREFIX of `--port-flag` (the only defined flag starting
with `--port`), so `--port=8080` was silently, "successfully" parsed as
`--port-flag=8080`, leaving `--default-port` unset and `port_flag` set
to a plain number with no `{port}` placeholder in it, no error, no
warning, just a wrong result. Confirmed for real by testing the exact
scenario directly against argparse before touching anything.

Fix: `ArgumentParser(..., allow_abbrev=False)`. Closes the entire class
of it, not just this one pair of flag names, any future flag added to
this tool is now safe from the same silent-prefix-match trap. Verified:
the same `--port=8080` now correctly fails with a clean "unrecognized
arguments" error instead of silently doing the wrong thing, and the
actual documented command still works exactly as before.

## 10. New: real --help scraping for port-flag suggestions, not a bigger ask

David's follow-up, philosophically sharp and correct: he was
deliberately typing what "feels right" rather than what's documented,
because that's what real people actually do, and pointed out the
binary-finding logic is already doing real work, so why should the
admin have to know or supply the port flag by hand at all?

The honest answer: fully automatic port-flag DERIVATION isn't safely
generalizable the way finding a binary is. `verify_binary_exists()`
answers a yes/no question (does this path exist and is it executable),
but "what CLI flag does an arbitrary binary use to set its port" has no
universal convention across the whole software ecosystem, and silently
guessing wrong here (e.g. picking `--torrenting-port` when the WebUI
port was `--webui-port`) would be worse than asking once, registering
an app that then fails confusingly for the first person who tries it.

But there's real, safe middle ground: `--help` is a near-universal
convention, and reading it is fundamentally different from guessing
from it. New `appprovision.suggest_port_flags()`: runs the binary's own
`--help` (5 second timeout, hard-killed on expiry, since this executes
a real foreign binary and `--help` returning instantly is a convention,
not a guarantee for something this tool didn't write), scrapes lines
that look like a flag and mention "port", returns them as candidates.
Wired into the fallback message: zero candidates falls through to the
same manual-entry message as before (just without the qBittorrent-
specific hardcoded example that was previously misleading for any other
app); exactly one candidate gets a ready-to-copy suggested command; more
than one shows all of them and explicitly declines to pick, since
telling a WebUI port from an unrelated one is a judgment call about
what "the port DwarvenDash should route browsers to" means for that
specific app, not something safe to guess at silently.

Verified for real against the actual qbittorrent-nox binary (correctly
found and disambiguated `--webui-port` from `--torrenting-port`, real
descriptions scraped correctly after fixing a `.strip()` bug that only
removes characters from true string ends, not a `=<placeholder>` unit),
a synthetic single-candidate binary (clean, directly copy-pasteable
suggestion), a synthetic no-candidate binary (clean fallback, no
crash), and a synthetic binary whose `--help` hangs forever (confirmed
the timeout actually fires at 5 seconds, not 30, and confirmed no
orphaned process survives it).

## 11. Two real bugs found and fixed in the --help scraper, then it got more automatic per David's follow-up

Before making anything more automatic, tested the scraper itself harder
and found two genuine false-positive holes:

- Bare `"port" in line.lower()` matches "port" as a raw substring, which
  is also present in "re**port**", "sup**port**", "im**port**ant",
  "trans**port**" - all common in real `--help` output, none of them
  port-related. Fixed with a proper word-boundary regex (`\bport\b`),
  confirmed by testing: correctly matches "webui-port" and "--Port"
  while correctly rejecting all four of those.
- Matching against the WHOLE help line (flag + description together)
  meant a flag like `--log-level` whose description happened to mention
  "port" in unrelated prose ("useful when debugging port conflicts")
  got wrongly pulled in as if it were itself a port flag. Fixed by
  checking only the flag name, not the description text, confirmed with
  a synthetic binary combining both false-positive shapes at once.

With the heuristic actually trustworthy, David's follow-up ("why ask for
the whole command back, just autofill what it already knows and only
ask for what's missing") became safe to build: when `--help` scraping
finds EXACTLY one port-shaped candidate and nothing else was overridden,
registration now just completes on its own, no further input needed at
all. `default_port` gets derived too (new `default_port_seed()`, plain
deterministic hash of the app name - it was always just a hash seed
with no correctness requirement on its literal value, so there was
never a real reason to force typing a number here either). Clearly
prints what it auto-derived and how to undo it (`unregister` + explicit
`--port-flag`) if the one candidate found turns out wrong for that
particular app. The genuinely ambiguous case (qBittorrent itself,
`--webui-port` vs `--torrenting-port`, two real candidates) still
correctly refuses to guess and asks for a decision, exactly as before,
that line didn't move.

Verified for real: a synthetic binary with exactly one real candidate
now registers completely from a bare `register --app` with zero extra
flags, correctly derives and prints both the exec_template and the seed
port, and the resulting policy is byte-for-byte what manually supplying
`--port-flag` would have produced. Re-confirmed qBittorrent's genuine
two-candidate case still correctly refuses to auto-pick.

## 12. Fixed: multi-candidate message was still asking for mental substitution, David hit it immediately

David read the suggestion output (`--webui-port  (Change the WebUI
port)`) and reasonably tried `--webui-port 8080` directly, since that's
literally the flag name shown to him. The actual required syntax
(`--port-flag='--webui-port={port}'`) needed him to notice the OTHER
line further down (`--port-flag='<flag>={port}'`) and manually
substitute `<flag>` himself, a mental templating step the tool was
asking a human to do that it could trivially do itself.

Fixed: for the multi-candidate case, the tool now prints the FULL,
literal, ready-to-copy command for EVERY candidate found, each with the
real flag already substituted in and the real description as an inline
comment, not a single templated placeholder line. For the zero-candidate
case (no real flag to substitute at all), added an explicit "for
example if it were '--port'" framing before the worked example, so it
reads as illustrative rather than something to copy verbatim.

Verified for real: re-ran qBittorrent's genuine two-candidate scenario,
confirmed both full commands print correctly, then ran the printed
`--webui-port` command completely unmodified, copy-paste, and confirmed
it registers correctly with zero substitution needed.

## 13. Web-facing disambiguation: qBittorrent's real two-candidate case now auto-resolves

David's response to the multi-candidate fix, exactly right: "its
literally in the name: which one actually reaches the WebUI, 'webui-
port'." The tool had scraped `--webui-port (Change the WebUI port)` and
`--torrenting-port (Change the torrenting port)` and was calling that a
coin flip when the disambiguating signal was sitting right there in
what it had already read.

Checked the underlying assumption before building on it (same
discipline as the "port" substring bug earlier): does "web" as a
substring have the same false-positive problem "port" did? Tested
directly, no meaningful false positives found (unlike "port" being
inside "report"/"support"/"transport", "web" isn't hiding inside common
unrelated CLI vocabulary).

New `appprovision.prefer_web_facing()`: a second pass over an already
port-shaped candidate list, specifically for when more than one exists.
If exactly one of them also mentions "web", "http", or "www" in its own
flag name or description, that's not a coin flip, it's the actual
convention self-hosted daemons use to mark "the port a browser reaches"
apart from unrelated ports (a torrenting port, a debug port, a metrics
port), and gets used automatically. If two candidates BOTH look web-
facing, that's still a genuine decision, same as always, full commands
for each printed, nothing auto-picked.

Verified for real: qBittorrent's actual `--webui-port` /
`--torrenting-port` pair now correctly auto-resolves to `--webui-port`
from a completely bare `register --app qbittorrent-nox`, provisioned a
real instance from the resulting policy, confirmed the genuine
qBittorrent WebUI answers end to end. Separately confirmed a
synthetic two-web-candidate case (`--web-port` / `--admin-web-port`)
still correctly refuses to auto-pick between them.

## 14. Three real bugs found from David's exact real command, all in the "already registered" re-run path

David ran `register --app qbittorrent-nox --port-flag=8080` after
qbittorrent-nox was already registered from an earlier attempt. Got
back the OLD policy from before, completely unchanged, no error, no
indication his new flag did anything at all. Traced and fixed three
separate real bugs, not one:

**Bug 1 - the "already registered" reuse path silently ignored
`--port-flag` entirely.** It only ever checked `args.exec_template` for
an override, `--port-flag` (and `--url-prefix`) weren't even looked at.
Fixed: any of `--default-port`, `--exec-template`, `--port-flag`, or
`--url-prefix` being given now correctly triggers a fresh re-derivation
instead of silently reusing the stale policy, and the tool says
explicitly which of the two happened ("reusing its existing policy
unchanged" vs "new values were given, re-deriving").

**Bug 2 - nothing validated that `--port-flag`/`--exec-template`
actually contained a `{port}` placeholder at all.** David's literal
`--port-flag=8080` has none. Confirmed by testing directly: Python's
`str.format()` silently ignores unused keyword arguments rather than
erroring, so a value like this would have registered successfully and
then given every single user who added the app the exact same literal
port, not their own - the second person to add it either fails to bind
or, worse, nginx's per-user routing proxies them straight into someone
else's already-running instance. Fixed with an explicit, immediate
check on both flags before any registration work happens at all,
clear error naming exactly what's missing and why it matters.

**Bug 3 - found while testing the fix for bug 1**: supplying a
perfectly valid `--port-flag` without also supplying `--default-port`
fell through into the ambiguous-multiple-candidates error message with
a stale, never-actually-checked empty suggestions list, a confusing
result with nothing to do with what was actually wrong. Root cause:
`default_port` and `exec_template` were both required to be non-empty
before the fallback logic backed off, but only `exec_template` was
being resolved by the port-flag path, `default_port` was never
separately derived. Fixed: whenever `exec_template` resolves through
ANY path and `default_port` is still unset, it's derived from the same
seed function used everywhere else (it was always just a seed, no
correctness requirement on its value), clearly announced either way.

Verified all three for real, in sequence, reproducing David's exact
scenario: fresh register, then the exact malformed command (now cleanly
rejected instead of silently ignored), then a corrected version with
only `--port-flag` and no `--default-port` (now cleanly auto-derives
and actually takes effect, confirmed the resulting policy really
changed to the new flag).

## 15. Renamed default_port to base_port_seed everywhere, David's call, good one

`default_port` read like it meant something functional ("the port this
uses by default"), and it never did, it's purely an internal hash seed
with zero relationship to anything the actual app does. Confirmed this
exhaustively before renaming anything: grepped every single occurrence
across the whole codebase, every one of them traces to exactly one
place, `compute_port()`'s hash key, never anywhere near the real
process's command line or config. That confusion had already come up
more than once in this thread (most recently: mistaken for qBittorrent's
actual torrenting-port setting). David's rename: `base_port_seed`.

Renamed everywhere: the CLI flag (`--default-port` -> `--base-port-seed`),
every Python parameter and local variable across `appprovision.py`,
`authcheck.py`, and `dwarven-provision.py`, the seed-generation function
itself (`default_port_seed()` -> `compute_base_port_seed()`, a clearer
verb-based name to match what it actually does), and the on-disk policy
JSON field name.

**Backward compatibility for anything already registered** (this
matters, David has apps registered on his real box right now):
`get_app_policy()` transparently migrates an old-format policy file
(one with `default_port`, no `base_port_seed`) on read, no re-
registration needed, nothing breaks. Verified for real: hand-built a
genuine old-format policy file, confirmed it loads correctly with the
value available under the new name.

Verified the full rename end to end, not just the field name: a fresh
bare `register --app qbittorrent-nox` still correctly auto-disambiguates
`--webui-port` from `--torrenting-port` and prints cleanly with the new
terminology, an explicit `--base-port-seed` flag correctly overrides,
and provisioned a real instance from the result, confirmed the genuine
qBittorrent WebUI still answers correctly end to end.

## 16. Jackett: generic wrapper-script + generic redirect-prefix fixes, both found via real testing

David's actual Jackett issue, investigated with the real released
binary rather than guessed at, uncovered two separate, both-generic
gaps (neither is a Jackett-only hack, both apply to any app that shares
the same underlying shape):

**Gap 1 - wrapper-script exec_start wasn't handled at all.** Jackett's
own OFFICIAL, install-script-generated systemd unit uses
`ExecStart=/bin/sh /opt/Jackett/jackett_launcher.sh` (confirmed by
downloading the real GitHub release and reading its real
`install_service_systemd.sh`), not the real binary directly. Both
`verify_binary_exists()` and `suggest_port_flags()` only ever looked at
`exec_start.split()[0]`, which for this shape is just `/bin/sh` - always
exists (useless existence check) and its own `--help` is generic shell
usage (useless suggestion scraping). Confirmed both failure modes
directly against the real binary before fixing. Fixed:
`verify_binary_exists()` now recognizes a leading shell interpreter and
checks the SCRIPT argument instead; `suggest_port_flags()` now runs the
FULL `exec_start` (shlex-split) with `--help` appended, which correctly
forwards through Jackett's launcher (it passes `"$@"` straight through)
to the real binary's genuine `--help`, confirmed working end to end
after the fix (`-p, --Port  Web server port` correctly found and used).

While testing that fix, found a THIRD, separate false-negative in the
`suggest_port_flags` parser: Jackett's `--help` (via the CommandLine.dll
library, a common .NET CLI parsing library, not unique to Jackett) lists
short and long forms together on one line (`-p, --Port    Web server
port`), a format the existing parser had never been tested against, it
only ever captured the first token (`-p`, which doesn't contain "port"
at all, silently dropping the real `--Port` long form that landed in
the "description" half instead). Fixed with a proper multi-flag parser
that splits the whole leading flag-list by comma, checks ALL of them for
"port", and prefers the longest (most descriptive) match. Verified
against both this new format and every previously-passing format
(qBittorrent's `--webui-port=<port>`, and both earlier false-positive
traps) in one pass, nothing regressed.

**Gap 2 - real apps generate absolute-URL redirects using the Host
header they were given, breaking under a stripped subpath.** Traced
this with nginx's own debug logging, not assumed: `proxy_set_header
Host $host;` sends `Host: 127.0.0.1` (no port) to the backend, and
Jackett correctly, not buggily, echoes that exact host back when
constructing its own login/dashboard redirects
(`Location: http://127.0.0.1/UI/Login?...`), with no way to know it's
being served under `/jackett/` since nginx already stripped that prefix
before forwarding. A browser following that redirect falls straight out
of the app's own routing. This isn't Jackett-specific behavior, it's
the standard, common pattern for reverse-proxy-aware self-hosted apps
that don't have their own explicit subpath-override setting that
actually works (Jackett has `BasePathOverride` in its own config, tested
directly with it correctly set to match, confirmed it has zero effect
on this specific behavior in the current release).

Fixed generically in `ensure_location_block()`, applied to EVERY app's
generated location, not a special case: two `proxy_redirect` lines, one
regex form that strips whatever `scheme://host[:port]` prefix the
backend used and replaces it with the app's own real prefix (handles
both with-port and without-port forms, confirmed both occur depending
on what Host the backend was given), one plain form for backends that
emit a bare root-relative path instead. Getting the regex replacement
right took real iteration, confirmed by testing, not assumed correct on
the first attempt: nginx's regex `proxy_redirect`, unlike its plain-string
form, replaces the ENTIRE matched value unless the remainder is
explicitly captured and referenced in the replacement, an easy, silent
way to accidentally truncate the whole redirect path down to nothing
but the app prefix, caught and fixed by testing the actual header nginx
sent, not by reading the directive's behavior off documentation alone.

Verified the complete real flow end to end, repeatedly, through every
debugging iteration: registered Jackett for real, provisioned a real
instance, followed the full real login/cookie/dashboard redirect chain
through nginx exactly as a browser would (curl with a cookie jar and
`-L`), confirmed a genuine 200 with real Jackett dashboard HTML, confirmed
static assets and API calls both resolve correctly under the `/jackett/`
prefix afterward. Re-verified qBittorrent (which doesn't need the
redirect fix at all) still works correctly with the same generic
location-block change applied, nothing regressed for apps that don't
need this behavior.

## 17. Fixed: raw KeyError crash on any policy registered before the base_port_seed rename

Backward compatibility for the default_port -> base_port_seed rename
was deliberately dropped (David's call, alpha dogfooding, resetting is
cheap), but nothing was put in its place: a bare `register --app <name>`
on an app registered before the rename crashed outright with an
unhandled `KeyError: 'base_port_seed'` and a raw Python traceback,
exactly what David hit for real. Fixed: this specific case is now
detected and fails clean with the exact two commands needed to recover
(`unregister --yes` then `register` fresh), no traceback. Confirmed
`unregister` itself was already safe against old-format policies (never
touches that field at all), so it's the right recovery path, not a
manual file deletion. Verified for real: reproduced the exact crash with
an old-format jackett.json, confirmed the clean error, confirmed the
printed recovery commands work correctly.

## 18. New: detect and offer to retire a stale, system-wide instance during registration

David's real insight, working through the FlareSolverr/qBittorrent
account-sharing question: the ORIGINAL system-level service file
`find_existing_service_file()` discovers is only ever used as a proof-
of-existence + ExecStart parse, DwarvenDash never actually runs it.
Confirmed by grepping the whole codebase: the only `User=` reference
anywhere is in the template DwarvenDash generates itself for the real
per-user unit, nothing reads it from the original file at all. Once an
app is registered, every REAL instance is the per-user one DwarvenDash
generates separately; the original system-wide unit, if it's still
active, is now pure redundancy (or worse, actively confusing - two
processes for the same app, unclear which one anything's actually
talking to).

New: `appprovision.check_existing_service_running()` (systemd only,
`systemctl is-active`/`is-enabled`, sysvinit skipped entirely, rc
scripts vary too much to reliably introspect, same reasoning already
used for exec_start parsing) and `stop_and_disable_existing_service()`.
Wired into registration: if the original service is found active or
enabled, offers to stop and disable it, asks unless `--stop-existing`
or `--yes` is given, refuses to guess without a TTY. Only ever touches
the one original unit named, never any per-user instance, never
anything unrelated.

Verified what's testable in this sandbox (no real systemd bus here):
confirmed the check fails gracefully with zero disruption to
registration when systemctl can't actually connect, confirmed the
sysvinit branch skips the check entirely with no delay (61ms end to
end). The "does it correctly detect a genuinely running unit" half
needs verification on a real systemd box, noted plainly rather than
claimed as tested.

## 19. New: proxy_read_timeout 300s, standard for every app (David found this one)

David tracked down the real Jackett+FlareSolverr integration failure
himself: nginx's default `proxy_read_timeout` (60s) was killing the
connection with a 504 before Jackett's own slower response (waiting on
FlareSolverr to actually solve a real Cloudflare challenge) ever came
back. Not a Jackett-specific problem: any app with a slow synchronous
outbound dependency hits the same wall. Added `proxy_read_timeout 300s;`
to the generic location-block template, every app gets it, not a
special case. Costs nothing for fast apps.

## 20. Available-apps now only shows in modify mode

David's UX call: "Available to add" was always visible on the
dashboard, cluttering the normal view. Now gated behind the same
"Modify" toggle as remove/reorder, consistent single gateway into
changing the dashboard rather than a separately-always-visible section.

Caught one real interaction while making the change: the modify toggle
itself used to only render when there was at least one existing
launcher link (`hasLinks` check). Gating available-apps behind modify
mode without also fixing that would have left a brand-new user with
zero apps added yet with literally no way to ever reach "Add" at all,
since neither the toggle nor the available-apps section would ever
show. Fixed: the toggle now always renders, it's the single entry
point for both editing existing entries and discovering new ones to
add, regardless of whether anything's been added yet.

Verified for real with Playwright, including that exact edge case:
fresh user, zero launcher links, confirmed the toggle still renders,
confirmed available-apps stays hidden until modify is toggled on,
confirmed it correctly shows a real registered app once toggled,
confirmed it hides again on toggling off, and ran the complete real
add flow end to end (click Add, real provisioning, launcher updates,
available-apps correctly empties and hides again once nothing's left
to add).

## 21. New: free-form URL bookmarks, no backing app

David wanted a pseudo-bookmarks list on the dashboard, plain URLs, not
tied to any DwarvenDash-provisioned instance.

Real design question this raised: the existing remove button always
calls `/deprovision-app` (stops a real process, frees a real port).
A bookmark has none of that, calling deprovision on one would just
404 ("not a registered app"), correctly, but uselessly. Fixed by
tagging every launcher entry with an explicit `"type"`: `"app"` for
DwarvenDash-provisioned instances (now set at the moment
`/provision-app` succeeds), `"bookmark"` for free-form URLs. Entries
from before this field existed have neither, treated as `"app"` by the
removal logic since that's the only kind that used to exist. The type
travels with the link object, not the group it's sitting in, so
dragging a bookmark into "Apps" (already possible, cross-group drag
was already generic) doesn't break anything, removal still does the
right thing either way.

New: `POST /add-bookmark` in server.py - pure config edit, no
`authcheck.py` involvement at all, no privilege needed, unlike every
app-provisioning path. Validates `http://`/`https://` scheme only
(rejects `javascript:`, `data:`, etc., cheap and worth doing even
though it's the user's own bookmark on their own dashboard). Lands in
its own "Bookmarks" group, separate from "Apps", auto-created on first
bookmark. New "ADD A BOOKMARK" box in the frontend, same modify-mode
gate as available-apps, but never hides itself when empty (unlike
available-apps, there's no "ran out of bookmarks" state).
`removeLauncherLink()` now branches on `link.type`: a bookmark does a
plain splice-and-save through the existing `persistConfig()` helper,
never touches `/deprovision-app` at all.

Verified for real with Playwright: confirmed the add-bookmark box is
correctly gated behind modify mode, confirmed a bad URL scheme
(`javascript:`) is cleanly rejected server-side before it ever reaches
the launcher, confirmed a real bookmark add lands correctly on disk
with the right group and type field, and confirmed removal genuinely
never calls `/deprovision-app` (intercepted and asserted against every
network request during the removal, not just checked the visible
result).

## 22. New: dark/light/system theme switch, lives inside Modify

David's framing was useful here: Modify isn't just an edit-mode toggle,
it's meant to be the one global control surface for the whole
dashboard. Theme switching (the "easy first" pretty item) belongs
there too, not as a separate settings button elsewhere.

First pass before writing any CSS: audited every hardcoded color in
style.css. Found several bypassing the existing 10-variable custom-
property system entirely (input backgrounds, hover states, the disk
track), would have silently broken in any second theme. Folded all of
them into the variable system (--input-bg, --input-bg-hover,
--track-bg) before adding a second theme, confirmed with a grep that
zero hex codes remain anywhere outside the two `:root`/
`[data-theme="light"]` definition blocks.

Light theme deliberately not just "invert the dark one": kept the same
role relationships (background/panel/border/text/five accents) but
re-picked values so each one has real contrast on a light background,
and picked a cooler pale-limestone tone rather than the warm-cream
that's become a recognizable AI-generated-design default.

"System" resolves live against `prefers-color-scheme`, not stored as a
static computed value, confirmed with Playwright's media emulation
that flipping the OS-level preference mid-session updates the live
page with no reload needed, not just on next load. Persisted per-user
in config.json (`theme` field, missing = dark, the only theme that
existed before this).

Verified for real with Playwright: theme switcher correctly gated
behind modify mode like everything else, real computed background
color confirmed to actually change (not just a data-attribute flip
with no visual effect), persistence across a real page reload
confirmed via a fresh page load reading config.json fresh, System mode
confirmed to resolve correctly against an emulated dark OS preference
AND to live-update when that emulated preference flips to light
without any reload.

## 23. Panels: independently toggleable CPU views, then reworked into remove/re-add/reorder

David asked for the CPU panel to be split into Composite-CPU and
Individual-Cores, each independently toggleable. `stats.py` already
computed per-core data and `server.py` already pushed it over SSE, so
this needed no backend change at all, only a frontend panel.

The first version used show/hide. David then spotted the design was
wrong: if panels can be moved and removed like launcher apps, a removed
panel should not be hidden, it should be gone, and re-adding it should
put it at the bottom to be dragged into place. Playwright confirmed a
real bug in the hide/show version: a StripChart measures its canvas
only on construction and on window resize, so a chart hidden with
`display:none` at either moment stays 0x0 permanently, even after
being shown again (confirmed for both the resize-while-hidden and
construct-while-hidden cases).

Rebuilt: `PANEL_DEFS` is now `{label, build}`, where `build()` returns
a fresh DOM node. `#meters` is an empty container rendered from the
ordered `panels` array in `config.json`, using the same drag-reorder
pattern as launcher apps. MEM, NET, DISK and LOAD were folded into the
same system. A removed panel has no DOM node and no chart, so it cannot
hit the 0x0 bug, and a re-added one is always constructed while
visible. Individual-Cores is off by default. Configs with no `panels`
field get the default five.

Verified for real with Playwright, driving the actual page (a real
Linux user, `X-Authenticated-User` header, standalone `server.py`):
default order, remove then re-add for all six panels (DOM node gone,
listed under Available panels, re-added at the bottom, chart nonzero
and painting live data, LOAD value populated), charts still correct
after a window resize, drag reorder, persistence across a reload, and
the saved `panels` array matching the on-screen order. 38 of 39 checks
passed. The one failure is a browser console 404, confirmed to be the
missing `/favicon.ico` (every file referenced by `index.html` returns
200), which is the known "no favicon yet" item and not part of the
panel code.

## 24. Favicon, and a runnable browser regression suite

Favicon: the only console error on a fresh page load was a 404 for
`/favicon.ico`. Added `app/static/favicon.svg` (four bars in the
dashboard's own accent colours), a `<link rel="icon">` in `index.html`,
and `.svg` in `server.py`'s MIME table so it is served as
`image/svg+xml` rather than a generic binary type.

Regression suite: every earlier Playwright run was lost to container
resets, so none of it could be repeated. `tests/` now holds a runnable
suite (`sudo python3 tests/run.py`) covering panels, bookmarks and the
theme switch, 69 checks, plus a rule that every page ends with zero
console errors. Structure follows one-job-per-module: `dd_harness.py`
owns server, throwaway user, browser and canvas helpers, each
`test_*.py` owns checks only, `run.py` owns orchestration.

Two things the suite run surfaced, both on the test side and checked
against the code rather than assumed: `python3 -I` drops the script
directory from the import path, so `server.py` could not find its own
modules (the harness starts it in normal mode); and a launcher drop
inserts before the target, so dragging an item onto the one after it is
correctly a no-op (the test now swaps them the other way round).

Result: 69 of 69 checks pass, favicon error gone.

## 25. Stale-service detection on sysvinit

Registration used to detect and offer to retire an old system-wide
service on systemd only, so on Slackware (David's own box) it said
nothing. The earlier code had a reason for that, rc scripts vary too
much to introspect blindly, so this does not guess: it reads files and
only runs a script in the one case where that is safe.

Enabled at boot: the script is executable AND a boot runner names it
(a non-comment line in rc.local, rc.M, rc.S, /etc/rc.local) or a
runlevel `S<NN><name>` link points at it. Static file inspection, no
side effects. The name match is bounded on both sides on purpose: an
init.d name like `qbittorrent-nox` sits INSIDE DwarvenDash's own
`rc.dwarvendash-qbittorrent-nox-<user>` rc.local lines, so a plain
substring match would call the original enabled as soon as any user
had an instance. Confirmed by mutation: with the bounded match
replaced by a substring match, that test fails.

Running: only for scripts that declare a `status` handler, probed with
`<script> status` (exit 0 is running). A script with no handler is
never executed during detection, a test proves the script is not run.
Such a script reports not running, and is still offered for stopping
if it is enabled at boot.

Retiring: `<script> stop`, then remove the executable bit (reversible
with chmod +x). Non-zero exit from stop is tolerated, a timeout or an
unrunnable script is reported as a failure. rc.local lines that still
name the script are listed for the admin, not edited.

`stop_and_disable_existing_service` now takes the init system and the
CLI's hints and "left as-is" commands are per init system.

Verified three ways: 18 unit checks against fake rc scripts in a temp
directory (new `tests/test_sysvinit.py`, no browser), the mutation
above, and an end-to-end run of the real `register` CLI against a fake
`/etc/rc.d/rc.fakeapp` (detected as running and enabled, `stop` ran,
executable bit removed, rc.local line listed, registration completed;
non-interactive run left it untouched and printed the right manual
command). Full suite: 87 of 87.

## 26. Cleanup mode: `install.sh cleanup`

David's request: a cleanup mode for when users have been removed (from
the system or just from the dwarvendash group) or apps have been
removed (from the system or from DwarvenDash). Built as `sudo
./install.sh cleanup [--yes]`, routed through the same one-executable
dispatcher as register and unregister.

New module `app/cleanup.py`, one job: reconcile disk with reality. Two
steps kept apart: `scan()` is read-only and returns findings as plain
data, `apply()` acts on them using the EXISTING `deprovision_app_for_user`
and `unregister_app`, so there is still exactly one real teardown, not
a second copy. Findings: instances of deleted or out-of-group users,
apps with routing but no policy, registered apps whose binary is gone,
stale group ACLs on users who left, and launcher buttons for instances
that do not exist. Order of `apply()` matters and is documented in the
code: whole apps first, then single instances, then the launcher is
re-scanned against the state that is now true, then ACLs.

Judgement calls worth knowing:
- "App removed from the system" is detected by the app's executable
  being gone, NOT by the original service file being gone. Registration
  only needs the service file as proof, per-user instances run from
  their own generated units, so a deleted original service file does
  not mean the app is gone. Treating it that way would have torn down
  working instances.
- Launcher buttons are only removed when explicitly typed `app`.
  Untyped legacy links are never touched, a hand-made `/grafana/` link
  looks the same as a stale one.
- Without a terminal and without `--yes` it prints the plan and exits 2
  with nothing changed, so it works as a dry run.

Small refactors that came with it: the group-membership check now lives
once in `userprovision.user_in_group` (authcheck had its own copy, it
now calls that one), and `appprovision.RC_LOCAL_PATH` replaces two
hardcoded copies of the same path. `tools/dwarven-provision.py --app`
is no longer required for `--cleanup`.

Verified: 20 checks in `tests/test_cleanup.py` against a fake world
(registered app, uninstalled app, unregistered app, in-group user,
user who left the group, deleted user), covering what is removed and
what must be kept, that a second scan finds nothing, that scan changes
nothing, and the ACL revoke on a real filesystem. Mutation check: with
the typed-app guard removed the test for untyped links fails. Then a
real end-to-end run with real users, a real group, real running
processes and the real CLI: one user taken out of the group, one
force-deleted while their process was still running. Dry run changed
nothing (exit 2), `--yes` stopped both processes, removed scripts,
freed ports, revoked the ACL, removed the dead button and kept the
bookmark, and a rerun said "Nothing to clean up."



## 27. Widget types (todo2)

Each stats panel now has a view, a merge switch and a size, all edited in
Modify mode next to the `×` and invisible otherwise.

- Views: strip, bars, gauge (multi-needle) and number, for every metric.
- Merge on NET (rx+tx), Individual-Cores (average) and DISK (fullest
  mount). LOAD has none, mean of 1m/5m/15m means nothing.
- Size: full, half, third, quarter of a 12 column grid, stacking on
  narrow screens. Gauges and numbers scale, they are not stretched.
- Config: `panels` is now `{id, view, merge, size}` objects. Old string
  lists load unchanged and upgrade on the next edit.
- Code: new `static/widgets.js` (renderers) and `static/metrics.js`
  (snapshot to series, config validation). The six hand-written panel
  builders and the per-metric branches in the SSE handler are gone, one
  loop updates every panel. Panel and canvas ids are unchanged.
- LOAD now defaults to the number view (big numbers), the header copy of
  the value is hidden in number view since it would repeat it.

Verified: new `tests/test_widgets.py` (every metric in every view with
real data, needles, merge, grid packing, scaling, phone width,
persistence, legacy config), suite 227/227 expected, see below. A
screenshot review caught header controls spilling out of quarter-width
panels, which the first version of the tests missed, fixed and a
containment check added. Mutation check: quarter width forced to full
width fails three checks.


## 28. Cleanup removes stray launcher files

David confirmed the reading of "removed from the group" (leftovers of
removed users and apps, configs never deleted) and added: do remove the
DwarvenDash-generated per-user service launcher files.

Cleanup already removed them for every instance in a port map. The gap
was launcher files with no port map entry (interrupted removal, lost
map). New `appprovision.find_managed_artifacts()` finds them by the
"DwarvenDash-managed APP for USER" header, which also makes app names
with hyphens parse exactly and keeps DwarvenDash's own service files
out. New `appprovision.remove_init_artifact()` is the single removal,
now shared by `deprovision_app_for_user` and cleanup. cleanup.py gains
an `artifacts` finding. Tests: 23 checks in test_cleanup.py (stray
removed with its rc.local line, own service files untouched, systemd
stray detected). Mutation check: flagging live instances as strays
fails 10 checks.

## 29. Modify button in the top right corner

The Modify/Done toggle is now fixed to the top right corner of the page
(`.modify-toggle`, CSS only), with top padding on `.dash` so it never
overlaps a panel. The theme switcher still appears in the launcher area
in Modify mode. Test added to test_panels.py (corner position in both
states). Suite 232/232.


## 30. App icons, and two small fixes found on the way

- App icons in the launcher (see README "App icons"): `app/appicon.py`,
  `GET /app-icon/<app>`, `static/icons.js`. Letter tile until the real
  icon has loaded. Bookmarks keep the tile, by design (privacy and
  SSRF tradeoff, noted for David).
- Fix: the static file guard was `startswith(STATIC_DIR)`, so a sibling
  directory whose name starts with "static" was reachable. Now requires
  the path separator. New tests/test_static.py reproduces it (old code
  fails, new passes).
- Fix: an empty bordered "Available panels" box showed on first load
  until Modify was pressed. `init()` now renders it.
- `DWARVENDASH_PORT_MAP_DIR` env override so tests use a throwaway port
  map, never the machine's own.
- Tests: test_icons.py (34), test_static.py (4). Suite 271/271 expected.


## 31. Versioning, docs split, graduated colours, app status dots

- Versioning: `app/VERSION` (1.0.0, stays 1.0.0 until public), `version.py`,
  `/version.json`, footer, `install.sh version`, `--version`.
- Docs split into README plus docs/ (INSTALL, USING, APPS, ARCHITECTURE,
  DEVELOPMENT), CHANGELOG.md added, this log moved here.
- Graduated colours: per-panel `levels` flag (not NET). `gradeColor()` in
  widgets.js, gradient strip line, coloured bars and numbers, gauge zones.
- App status dots: `app_status` config flag, `appstatus.py` (loopback
  connect per user instance, rides the SSE snapshot only when enabled),
  `status.js`. `appprovision.list_port_mapped_apps()` is now the single
  "which apps have port maps" definition (cleanup uses it too).
- Measured, not assumed: remove then re-add of an instance gives a new
  process on the same port with the init script deleted and recreated
  (real process, PIDs 187 then 195). It works as a restart. A dedicated
  Restart button was therefore dropped from the suggestions, David's point.
- Tests: test_levels.py, test_status.py, test_version.py. Suite 311/311.
  Mutation check: a status check that treats refused connections as up
  fails the dead-instance check.


## 32. Branding: themes as options, mark and wordmark

- Themes are now a list (`static/themes.js`): Mithril (default), Forge, Moss
  (the original dark), Chalk, Lichen (the original light), System
  (Mithril or Chalk by OS). Legacy saved `dark` and `light` map to Moss and
  Lichen, unknown values to Mithril.
- Colour roles split: `--chrome` (interface accent) is separate from `--ok` and
  `--bad`, which fixes green meaning both "selected" and "healthy".
- New mark (a dial drawn as a D, needle in the accent) and DWARVENDASH
  wordmark in a header, and the same mark as the favicon.
- Theme changes now refresh the panel colours immediately instead of on the
  next data tick (found in review of the screenshots, test added, mutation
  check fails without the fix).
- test_theme.py rewritten: every theme applied, distinct, readable (WCAG
  contrast of text and secondary text), chrome distinct from ok and bad,
  persistence, System live flip, legacy values, mark and favicon.

## 33. Header theme picker, loopback default, phone-width fix

- Theme picker moved from the launcher row into the top header row, beside the
  name and clear of the fixed Done button. Test checks it is in the header,
  level with the name, not overlapping Done.
- Bug found while checking: `server.py` defaulted to binding 0.0.0.0. Installs
  were safe (unit file and install.sh set 127.0.0.1) but a bare run exposed the
  `X-Authenticated-User` trust. Default is now 127.0.0.1, measured from
  /proc/net/tcp (0100007F).
- Bug found by screenshot: the Add button of the bookmark row was cut off at
  375px in Modify mode (inputs had no min-width:0). Fixed, test added, mutation
  check fails at 401px without the fix.

## 34. Launcher order: panels, apps, bookmarks

- Reported: with no apps added, the "available to add" box appeared below the
  existing bookmarks and above "add a bookmark", splitting the bookmarks.
- Cause: the whole launcher (every group) rendered in one block, with the
  available box after it.
- Fix: `buildLauncherGroup` builds one group; `renderLauncher` sends the
  "Bookmarks" group to its own `#launcher-bookmarks` slot after the available
  box, everything else to `#launcher`. Test checks section order, which group is
  in which slot, and that the app link is above and the bookmark link below the
  available box. Mutation check (everything back in one slot) fails.

## 35. Layout options

- Asked for: apps on the left, graphs centre, bookmarks right; or graphs,
  bookmarks, apps; or today's look; or apps or bookmarks as one per line.
  All of those reduce to two independent choices, so that is what was built:
  the arrangement and order of the three sections, and flow or list for apps and
  bookmarks. `layout` in the config: `{mode, order, apps, bookmarks}`.
- New `layout.js` holds the data and validation (`normalizeLayout`,
  `moveSection`, `applyLayout`), no UI. The page is now three section wrappers
  (`#sec-panels`, `#sec-apps`, `#sec-bookmarks`) each holding its own boxes, so
  the earlier fix (available apps never splits the bookmarks) holds in every
  arrangement. CSS `order` carries the saved order, so one DOM serves both modes.
- A strip chart only measures its canvas when it is built. A layout change
  moves panel widths with no window resize, so `setLayout` rebuilds the panels.
  The test compares each chart's backing size with its size on screen, and a
  mutation (no rebuild) fails it (870 against 794 pixels).
- Panel size rules (full under 600px) are now a container query on the panels
  section, so a narrow centre column behaves like a narrow window.
- Columns collapse at 900px. The CSS media query and the JS matchMedia must
  agree; the test checks 901 and 900 pixels and a mutation of the CSS fails.
  Arrows follow what is on screen (up and down once stacked).
- The theme switcher and the new controls share `renderSegmented`.
- No server change: the config is stored as given and validated on the client,
  like panels and theme.

## 36. Removing an instance left the program running

- Found while chasing a Jackett CPU problem on the maintainer's box. The cause
  there turned out to be an old manually enabled Jackett service (since
  disabled), not DwarvenDash. But checking how DwarvenDash starts Jackett
  showed a real bug.
- The rc script's `stop` signalled the one pid in the pidfile. That pid is
  `su`. The app is its descendant, behind a wrapper (Jackett's launcher runs
  the program as a child and does not exec it), and `su` starts it in a new
  session. So the wrapper died, the program was re-parented to init and kept
  running, and a re-add on the same deterministic port failed to bind.
  Measured, not assumed: pidfile 552 was su, its child 553 led a different
  group and session, the program 556 was in 553's group.
- A first fix signalled the pidfile pid's process group. It failed the test,
  for exactly the reason above. Fixed properly: `stop` collects the whole
  tree under the pid (children re-parent the moment a parent dies, so it is
  collected first), TERMs it, waits up to 10s, KILLs what is left.
- `remove_init_artifact` does the same from Python (`process_tree`,
  `stop_process_tree`) around the script's stop, so instances generated by an
  older version are cleaned up too. Processes are identified by pid and start
  time, init and a missing pid give an empty tree, a reused pid is left alone.
- test_stoptree.py uses real processes and Jackett's real launcher shape.
  Mutations fail it: stop reverted to one pid, and removal without the tree
  stop. Also run under bash, which is Slackware's sh.
- README reworked to the DwarvenSuite template. The isolation claim now says
  what the design guarantees (layout, theme and app instances are separate per
  user) and a security note says apps that listen on every interface can be
  reached directly on their port. The nginx routing half of the isolation was
  not testable here (no nginx in the sandbox).

## 37. Real nginx test: two bugs, both fixed

nginx can be installed in the sandbox, so the cross-user claim was tested for
real: nginx, authcheck with PAM, the server, two users with their own
instances, and a third local user attacking.

- Auth wall, per-user routing, header spoofing and path tricks through nginx
  all held. alice and bob each reach their own instance.
- BUG B, measured: any local account could connect to port 8090 directly,
  write `X-Authenticated-User: alice` and read or change alice's config, and
  could post to the helper on 8091 naming alice in the body. nginx was never
  involved. Fix: the server verifies the forwarded `Authorization` header with
  the helper's `/check` (30s success-only cache, keyed by a hash of the
  header), and the helper takes the user from verified credentials, not the
  body. A shared-secret header was rejected: the installer keeps an existing
  DwarvenDash nginx file as customised, so it would not reach upgraded
  installs. Replayed on the real stack: every forged request is 401, and
  alice's theme was unchanged after two forged writes.
- BUG A, measured: nginx reads the port maps only at reload. Provisioning
  reloaded only when the routing blocks were new, so the second user of an app
  was not routed until a restart. `reload_nginx()` now runs after every
  port-map change (`nginx -s reload` first, then systemctl and service), and
  reports a real failure. Replayed: bob, added second, routed at once.
- Tests: test_identity.py (21) and test_reload.py (13), both mutation checked
  (header trusted again, routing-only reload condition restored). The harness
  now carries real Basic credentials to a stand-in helper. A bookmarks test
  that slept a fixed second now waits for the box. Suite: 441/441.
- Not fixed, noted: no rate limit or lockout on `/check`, so passwords can be
  guessed against it from the network side of nginx (use fail2ban or similar).

## 38. More apps, through the real stack

The routing test had used one tiny echo app. Three more were registered and
driven for two users through real nginx, PAM and the dashboard, each started
differently: `python3 -m http.server {port} --bind 127.0.0.1` (positional
port), the npm `http-server -p {port} -a 127.0.0.1` (Node), and a launcher
that runs the program as a child (Jackett's shape, `--Port={port}`).

- All six instances started, as the right user, on their own ports.
- Routing: each user reached their own wrapped instance. Outsiders and no
  login got 401 on every app.
- A 302 from the wrapped app (`Location: /new`) came back as
  `/wrapapp/new`, so redirects stay under the app's prefix. The other two
  apps had no redirect to exercise here (their root listings were the only
  pages), so redirect rewriting is verified for the wrapper app only.
- Removing alice's wrapapp instance stopped its whole tree (launcher and
  program), freed the port, returned 403 for her and left bob's untouched.
  Re-adding gave the same port back.
- Unregistering nodesrv stopped every instance, removed its routing and left
  the other apps working.
- Not tested: real qBittorrent or Jackett (not installable here, the sandbox
  only reaches package registries). Their launch shapes are covered by the
  stand-ins above, and David runs both for real.
- The sandbox was restarted between turns: every process was gone, files
  persisted. Services were started again by hand (no systemd here).

## 39. Apps as a springboard: what the proxying did to real apps

You suggested the apps other dashboards support (and calendars, notes) as a
way to find what else breaks. Probed with real apps behind real nginx
(Radicale from pip, a websockets echo app, an app that returns 401 and echoes
headers, wrapper, Node and Python servers). Four measured failures, three
fixed:

- WebSockets: HTTP 426, the app location sent no Upgrade headers. Fixed with
  the headers and a shared `$dd_connection_upgrade` map (named to avoid a
  clash with the common `$connection_upgrade`). Echo works.
- Uploads: a 5 MB POST was a 413. First fix (in the app location) did not
  work: the 413 came from the login-check subrequest, which inherits the 1 MB
  default. Both lifted, streamed. 5 MB and 200 MB work, no login is still 401,
  the dashboard keeps its 1 MB cap.
- Authorization: the app received `Basic YWxpY2U6cHctYWxpY2UtMQ==`, the
  user's system password. Removed before the request reaches the app.
  Verified `auth=None` at the app.
- Not fixable here: an app that sends its own `Authorization` (a bearer
  token) gets 401 from the dashboard login, since both use that header. A
  request with `Bearer abc123` was 401, with the login 200. A cookie-based
  login would remove this class, the leak above, the lack of a logout and
  give rate limiting a natural home. That is an architecture change, left
  for your decision.
- Radicale: its default data folder is `/var/lib/radicale`, not writable by a
  user, so no instance started. `{home}` in the exec template fixes it.
  Its default auth is deny-all, and `none` takes the user from the client's
  Authorization, which is now removed. Radicale's `http_x_remote_user` with
  the new `X-Remote-User` header works: two users, separate stores, each
  refused on the other's data, a forged header through nginx ignored.
- Sharper limit found: a local account not in the group, talking straight to
  alice's Radicale port with a forged `X-Remote-User`, read her calendar (200).
  Through nginx the same was 401. The README had said app ports on all
  interfaces were reachable. They are reachable from any local account even on
  loopback. Documented, with a firewall owner-match as the answer.
- fail2ban: an app's own 401 and a real failed login are identical in the
  normal log (checked), so a filter on it would ban people for an app's
  401s. A map on `$status:$auth_user:$remote_user` writes only real failures
  to their own log. Filter and jail verified with fail2ban-regex and
  fail2ban-client -t. An actual ban was not run (no firewall in the sandbox).
- Tests: test_proxy.py (18), mutation checked for each fix.

## 40. Round two: notes, notebooks, sync, more

You asked for more varied apps. GitHub downloads and the Servarr servers are
not reachable from the test machine (so no Sonarr, Radarr, Prowlarr, Jellyfin
or Navidrome), but apt, npm and PyPI are, so: Jupyter, Radicale, DokuWiki,
Transmission and Syncthing, each for two users, probed with curl and then
loaded in a real browser with every failed request recorded.

- Login prompt (real bug). In the browser all six apps showed a bare
  "401 Authorization Required". An error_page in a location replaces the
  server's, so app paths had no `error_page 401 = @auth_prompt` and sent no
  WWW-Authenticate. Every earlier test passed credentials up front, which hid
  it. Fixed in the generated location, test and mutation checked.
- Prefix handling (the generic finding). Three ways an app can relate to its
  prefix, and DwarvenDash only supported one. Jupyter (told base_url) got 404
  on its home page when the prefix was stripped. Radicale returned absolute
  hrefs without the prefix, so its UI went to /alice/ outside it and landed on
  the dashboard (Python's 501 for PROPFIND). Transmission only worked because
  its own path doubled the prefix. These are choices the app makes, so they are
  made at registration: `--prefix-mode strip|keep|script-name`. A heuristic was
  considered and rejected: Transmission's `/transmission/web/` is
  indistinguishable from an already-prefixed link. My first version was a
  boolean `--keep-prefix`, replaced.
- Jupyter (keep): UI renders, kernel started over the API with the XSRF
  cookie flow, answered kernel_info_request over a WebSocket through the proxy.
  The script error in its page ("reading 'schema'") occurs with no proxy too.
- Radicale (script-name): UI signs in with the system login typed into its
  form (it sends its own Authorization, which is the system login and passes),
  lists calendars. `.sharing` 404s are its optional feature.
- DokuWiki (script-name plus basedir in its config): page renders, every
  internal link under the prefix, edit and save through the form, stored in
  that user's folder, absent from the other user's. Getting it running was
  all Debian packaging (conf is a symlink into /etc, preload.php points at
  /var/lib), not DwarvenDash.
- Transmission (strip): 409 session-id handshake passes the proxy, UI loads.
- Syncthing (strip): UI loads with live state, REST plus CSRF works, 403 with
  `Host: dash.example.com` ("Host check error", its setting, documented).
- Tests: test_proxy.py is 24 checks, mutation checked (no 401 line, script-name
  rewriting redirects, keep stripping the prefix).

## 41. Memory with swap, and host information

David asked for swap beside physical memory (like the per-core display) and for
the underlying hardware: uptime, CPU frequency and temperature, hostname and
kernel, "and potentially other things that can be pulled from the host", with
the rule that only what can actually be gathered is offered.

- Swap was already in the snapshot (stats.py read it, nothing drew it). MEM is
  now two series, ram and swap, with a merge (combined used over combined
  total). No swap total, no swap series: the sandbox and many VPS look as before.
- New `app/hostinfo.py`, one reader per fact, each taking a root and returning
  None or empty when the machine cannot say. Facts: hostname, kernel, arch, OS
  (os-release), CPU model and threads (x86 "model name", ARM "Model" or
  "Hardware"), uptime, tasks (loadavg), battery (power_supply), fans (hwmon),
  CPU frequency (CPUFreq only), temperatures (hwmon first, thermal zones only
  when there is no hwmon, since they mostly repeat it). Sensors report 0 or
  absurd values when unplugged, so readings outside 0 to 150 are dropped. The
  `/proc/cpuinfo` "cpu MHz" fallback was considered and left out: on VMs it is a
  constant that looks like a measurement.
- The sandbox has no cpufreq, hwmon, battery or swap (measured), so nothing
  could be tested on it as is. The server takes its root from
  `DWARVENDASH_HOST_ROOT` and the test suite points it at a fake tree
  (`tests/fakehost.py`) with known numbers. The real host was also checked:
  snapshot has `host` and no `cpufreq` or `temps` keys.
- Frontend: three metrics (`cpu-freq`, `temps`, `host`). `available(snap)` hides
  a panel the host cannot feed from Available panels. `views` lets HOST be a
  list only (new `listView`, label and text rows), so it has no view chooser.
  Bars rows moved to a grid so label length no longer misaligns the bars.
- Tests: `test_hostinfo.py`, 40 checks; panels, widgets and levels adjusted for
  the new panels and MEM merge. Mutation checks: accepting any sensor reading,
  dropping the swap series and always offering every panel each fail the suite.
  Full suite 514/514.
- Not done on purpose: PSI pressure, per-disk I/O, GPU load (needs vendor
  tools). Left for if wanted.
- David confirmed qBittorrent and Jackett work (he runs both); APPS.md now says
  so instead of "untested".

## 42. Cookie login

David approved the open decision: replace the browser's HTTP Basic box with a
form login and a session cookie. The reason was a class of apps, not taste:
the dashboard login and an app's own token both want the Authorization header
(Jellyfin's web client, most notes apps), and Basic also keeps the system
password in every request and has no logout.

Design, bottom up:
- `session.py`: in-memory store, 256-bit tokens, fixed lifetime (24 h,
  `DWARVENDASH_SESSION_HOURS`) the same number as the cookie's Max-Age so the
  browser and server never disagree, per-person cap of 20 (oldest dropped),
  revoke on logout. In memory on purpose: a restart signs everyone out, and
  there is no file of live tokens to guard. Sliding expiry was considered and
  dropped (one rule, and the cookie could not slide without a Set-Cookie on
  every response). `safe_next` keeps the post-login redirect on this site (no
  `//host`, no scheme, no backslash, no control characters, never back into
  /login or /logout).
- `loginpage.py`: static HTML, no script, CSP `default-src 'none'`, no framing,
  autocomplete names for password managers, dark and light.
- `authcheck.py`: `_who()` is the one place that tells the proofs apart. A
  valid cookie wins and is also re-checked against the group on every request
  (the old 30 s lag after group removal is gone for cookies). Basic remains.
  `/check` returns `X-Auth-Method`. Routes: GET/POST /login, POST /logout
  (POST only so another page cannot log someone out with a link). Now a
  ThreadingHTTPServer: PAM delays a failed login on purpose and one slow try
  must not stall every auth_request. `ensure_user_provisioned` (setfacl
  subprocesses) ran on every Basic request, now only at login, under a lock.
- nginx: auth_request forwards the cookie, `auth_request_set $auth_method`;
  shared maps `$dd_app_authorization` (Authorization passes only after a cookie
  login) and `$dd_app_cookie` (drops dwd_session, keeps other cookies; two
  regexes because a joiner is needed in the middle case). `$dd_deny_kind`
  from `Sec-Fetch-Mode`: navigate goes to /login?next=, any other value gets a
  bare 401 (a native box over a half-working page is worse), no header at all
  (curl, DAV, old browsers) gets the Basic challenge, so those keep working.
  `next` is the raw `$request_uri`, whose own `?` and `&` are not encoded, so
  authcheck reads everything after `next=`. `absolute_redirect off`. Server
  401s without a WWW-Authenticate when a cookie came with the request.
- fail2ban: map key is now status:auth_user:remote_user:uri, a second failregex
  for `POST /login ... 401`. Checked with fail2ban-regex.
- Frontend: Log out in the footer (POST /logout, then /login).
- Tests: the harness now runs the real `authcheck.Handler` with only PAM, the
  group check and first-time setup replaced (it was a stand-in that could not
  have caught anything in the new code). `test_login.py`, 57 checks. Five
  mutations each failed it: open redirect, no HttpOnly, no group recheck,
  logout not revoking, Basic ahead of cookie. Suite 572/572.

Real stack (nginx 1.24, real PAM, Chromium), measured:
- No session, navigation: 302 /login?next=/hdrapp/x?a=1&b=2. fetch-style
  request: bare 401. curl: 401 with the challenge. Wrong password: 401 form
  with the message, logged for fail2ban; right password: 303 to the original
  URL with query intact, cookie HttpOnly SameSite=Lax.
- Provisioning an app through the dashboard works with the cookie alone.
- A header-echo app saw: cookie login plus its own Bearer token plus cookies
  `a=1; b=2` gave `Authorization: Bearer mytoken`, `Cookie: a=1; b=2`, and
  `X-Remote-User: alice` (no dwd_session). Cookie alone: no Cookie header at
  all. Basic login: Authorization removed. This is the whole point of the change.
- Browser: bookmarked app link while signed out to form to the link; Log out
  ends the session and a copied old cookie is 401; bob in the same browser
  profile gets bob's own dashboard. Jupyter, DokuWiki, Transmission,
  Syncthing load signed in by cookie, and Radicale's UI signs in and lists
  alice's collections.
- Mistakes of mine on the way, all in my test scripts: alice's saved config had
  `panels: []` from earlier work, which looked like a hang (the page was fine,
  no panels to draw); a fetch from the login page is blocked by its own CSP
  (`default-src 'none'`, correct) so the quiet-401 check uses a request context;
  an unprovisioned app answers 403 `application/octet-stream`, which a browser
  downloads.

Not tested: Jellyfin itself or any real bearer-token app (the echo app stands
in), the Secure cookie flag over real HTTPS (unit tested via
X-Forwarded-Proto only), Firefox and Safari.

## 43. Fixing the edge I had only documented

David read the "known edge" above and called it not good, rightly: an open
page of an app that sends its own Basic credentials, after its session ended
(logout, expiry, or a helper restart leaving a stale cookie), was refused and
every refused call was a failed-login line, so an app polling in a background
tab could get the person's own address banned. I had written it down instead
of fixing it.

Cause: Basic was the fallback proof of identity for every request, so an
app's own credentials were tried against PAM and logged when they failed.
Reproduced first on the real stack: two such requests, two strike lines.

Fix, from one observation: a browser request (it carries `Sec-Fetch-Mode`)
now proves itself by the session cookie alone. `authcheck._from_browser`
makes `_basic_user` return None, so its Authorization header is never tried as
a system password, and nginx's failed-login map has the header in its key and
counts only requests without it. It cannot be abused: a forged
`Sec-Fetch-Mode` only makes the helper less willing to check a password, and
a script that omits it is counted as before. Scripts, curl and DAV clients are
unchanged. Cost: a web page on another origin that calls the dashboard with
the dashboard's own Basic credentials no longer works. Nothing here does that.

Measured on the real stack (nginx 1.24, real PAM): browser-style request with
an app's Basic, with and without a stale cookie, 401 and no log line; browser
with the real system password sent as Basic, 401 (cookie only); script with a
wrong password, 401 and logged; script with the right one, 200; bad form
login, 401 and logged; valid cookie plus an app's Basic, 200. The real
fail2ban filter matched exactly the two lines that should count. In Chromium:
signed in, 8 app polls with its own Basic got 200; after logout 8 got 401;
with a stale cookie 8 got 401; 16 refused calls, none logged.

Tests: 8 new checks in `test_login` (helper refuses and never tries a
password for a browser's Basic, scripts still tried, nginx map evaluated for
seven kinds of request in both site files). Mutations that failed the suite
as they should: guard removed (4 failures), map ignoring the header (2).
Docs updated and the "known edge" removed.

## 44. More real apps: weather, flows, and a limit

David asked for web calendars, note apps, RSS readers and weather apps to test
with, and offered to download anything the sandbox cannot reach (no GitHub,
registries only). Order agreed: WeeWX, Etherpad, Node-RED, Tiny Tiny RSS,
DAViCal, Home Assistant. Every app below was driven through real nginx and PAM
by cookie login in Chromium, with failed requests and page errors recorded.

- WeeWX 5.5.2 (pip), simulator driver, static site behind a wrapper: styles,
  scripts, 13 of 13 charts, tab clicks and sub-pages all under `/weewx/`, no
  failures, separate data for alice and bob. It has no pages until the first
  archive record, so the wrapper sets a 60 s interval and regenerates.
- Node-RED 5 plus the FlowFuse dashboard (npm), `--prefix-mode keep` with
  `httpRoot`: editor and `/nodered/comms` WebSocket, dashboard socket.io
  WebSocket with a value that ticks live, an HTTP-in endpoint that receives
  `X-Remote-User`, per-user instances. No DwarvenDash change needed.
- Home Assistant 2026.2.3 (pip): runs, but requests `/frontend_latest/`,
  `/static/`, `/api/` from the site root and has no base-path setting, so it
  cannot be served under a prefix. Documented as a limit, not a bug: no prefix
  mode can help an app that writes root-absolute URLs.
- Etherpad: 1.8.14 is the only npm release and crashes on Node 22 in its own
  plugin scan (ECONNRESET), before it listens. Not a DwarvenDash question.
- Tiny Tiny RSS and DAViCal are in apt but need a database per user. Better
  candidates from David's downloads: Baikal, FreshRSS, yarr, Memos.

Mistakes of mine, all in test plumbing: `pkill -f` and `ps | grep` patterns
matched my own shell command four times and killed it (kill by port or pid
file instead); a tab selector hit a hidden table header; HA run as a user
could not read the sandbox proxy CA under /root, so the wrapper copies it to a
readable place. None touched the product.

No product code changed in this round.

## 45. Title bar rework, and themes as XML files

David's list: the hostname in the middle of the title bar as an option, themes
broken out into individual XML files (his example format, checked with the
validation code from pip-search-ex), Log out next to Modify, and the version
next to the brand so the footer can go.

Themes. `app/themes.py` is the one module: parse a file, check it, turn a good
one into CSS. It follows his theme_loader (ElementTree, required keys, a
readable-but-wrong file is reported, a bad file is ignored completely) and is
stricter in the places the CSS needs it. Every value must be a plain hex colour,
only the sixteen known names are ever written out, a DTD or entity declaration
is refused, files over 16 KB are refused, and the name is lowercase letters,
digits and hyphens. The reason is that a theme file ends up in a stylesheet:
without that, `<bg>#fff; } body { display:none</bg>` would be CSS injection.
The files live in `app/themes/` (so the installer's existing copy ships them)
and the five old CSS blocks were generated into XML from `style.css` itself, with
an assertion that every block had exactly the sixteen variables, so the looks
did not change. The blocks and `themes.js` are deleted: one source of truth.

Flow. `GET /themes` scans the folder (the page asks when Modify is opened).
`POST /theme` validates the name against the scan, writes the CSS to
`~/.config/dwarvendash/theme.css` (side file, then rename, so a page never
loads half of one) and records the choice in the user's config. `GET /theme.css`
serves that file, and writes it first from the saved choice if it is missing
(first visit after upgrading, a new user), so saved values from before themes
had names still mean what they did (`dark` is moss, `light` is lichen). System
is a media query inside the CSS, so an OS change needs no reload; the charts
hold colours they read earlier, so the page re-reads them on that change. The
user's copy survives the XML file going away, which is the point of cloning.

Title bar. One grid bar: brand with the version under it, hostname in the true
centre (a `1fr auto 1fr` grid, so it is centred on the bar and not on the free
space between unequal sides), Modify and Log out on the right. Modify stopped
being position:fixed, and is now a static button in the bar wired once, instead
of being rebuilt on every render. The modify-mode options (theme, layout,
hostname) moved to a row of their own under the bar, because the old single row
had no room for six theme buttons and the new buttons. Two near-identical
checkbox renderers became one. The hostname comes from the snapshot the page
already receives, so it costs nothing extra, and is off by default
(`show_hostname` in the config).

Tests. `test_theme` is rewritten around the new design (94 checks: the module
against every way a file can be wrong, the routes, a dropped-in file appearing,
the rendered colours) and `test_header` is new (positions measured, hostname
centred within 3 px, phone width). Mutations that failed the suite as they
should: colour check removed, DOCTYPE ban removed, any theme name choosable,
invalid files loaded, hostname option ignored, unknown tags written to the CSS.
Older tests that assumed the footer and the fixed corner button were updated.

Mistakes of mine: my first mutation loop grepped for the summary line, which
never prints when a test aborts, so a caught mutation looked missed; the checkbox
labels first sat off the baseline in the screenshot and got a style.

## 46. Missing CSS, bigger hostname, three more apps

David's screenshots showed two regressions: gauge zones as thin lines and no
app status dot. Cause: `.gauge-zone` and the base `.status-dot` rules were not
in `style.css` (the tree I was given lacked them; I found them by listing
every class the JS creates against the selectors in the CSS, which turned up
exactly those two, plus two classes that are meant to be unstyled). The tests
only counted elements, so nothing noticed. They now measure: zone stroke width
at least 10 and no fill, dot size at least 6px and green vs red differ.

Hostname: now bold and uppercase like the brand, sized by `titlebar.js` (new,
one job) to twice the smaller side gap, capped 11 to 40px, refit by a
ResizeObserver. It stays in the middle grid column, so the bar grows to its
height and it is centred on the bar. A first attempt used absolute positioning
and overlapped the options row; the screenshot showed it, so it went back to the
grid. The letter-spacing trailing space is balanced with padding.

Apps: yarr (full pass, feed added and read), Baikal (wizard, admin, user,
CalDAV with the system password through `REMOTE_USER`), Memos (cannot be served
under a prefix). The Baikal wrapper needed `keep` mode plus a symlink, and the
sandbox needed a stale pid file removed and nginx restarted after the policy
change.

Update question: `install.sh` copies `app/*` recursively, so `themes/`,
`static/` and `titlebar.js` arrive with a plain re-run.

## 47. Divas: own-port mode and the probe

David's question: other apps will be as awkward as Baikal, so find out automatically,
and make Memos work. Measured first, on Memos 0.31 behind real nginx: rewriting
links and scripts in the response (sub_filter) gets the assets loading, then the
app's own router navigates to /auth at the site root and its API calls go to
the root. A browser's location.pathname cannot be overridden, so no shim can fix
that. The only thing that reliably fools a root-lover is giving it a root: its own
port. Cookies ignore ports, so the sign-in session works there, and the gate is
the same file.

Built: `own-port` prefix mode (policy `public_port`; a server block in
/etc/nginx/dwarvendash-ports/, the main-site /<app>/ becomes a redirect to it).
The sign-in wall moved out of the two site templates into one shared
`dwarvendash-gate.conf` so the port servers include it instead of copying it
(the proxy headers are likewise one function, `_proxy_common`). TLS lines are
read from the live site config. Memos on its port: signed out is sent to the
login form on that port, a wrong password is logged for fail2ban, alice 200, bob
403, first-run setup, create and reload a memo all work.

Bugs found by measuring: the sandbox's deploy script re-ran ensure_location_block
without the port and wrote `listen None;` (nginx refused it). Every function that
writes nginx text now refuses a missing or out-of-range port. Registering an app
again with a changed mode never reached nginx until someone provisioned it: it now
rewrites and reloads at once. And the installer treated its own earlier site config
as "customized" and asked or went alongside: it now recognises its own header and
replaces it, backed up.

The probe (`appprobe.py`, stdlib, no browser): it asks the running app. First
version against nine sandbox apps was wrong three ways, each fixed by looking:
Syncthing's one clicked link and one `fetch("/foo")` in a library made it own-port
(clicked links no longer count; fewer than 3 root paths in scripts is a note),
Node-RED's 404 at / looked "relative" (a 404 with no links now says nothing can be
judged, and `--probe-path /nodered/` means a base path, so keep), and relative
assets named `./x.js` were never fetched. Final run matched the registered mode for
yarr, Memos, Radicale, Jupyter, Node-RED, Syncthing and WeeWX. Six mutations were
caught by `test_probe` (46 checks, plus stand-in servers for every behaviour).
Limits, stated in its output: it reads HTML and ten scripts, not run-time links.

## 48. Probe built into register, Home Assistant on its own port

David: the probe should be part of `register`. It is: with no `--prefix-mode`, register asks a
running copy (the port from the app's own service file, or `--probe-port`) and uses the
answer, a base path included as the url prefix; an explicit flag or an explicit `--url-prefix`
always wins; with nothing running it says so and names the later command. Measured with
stand-in apps and with real Memos and yarr copies started by hand (own-port on 9442, strip). The
decision is a pure function (`registration_from_probe`) so it is tested without the CLI, and the
CLI function is tested against stand-in servers (54 checks in `test_probe`).

Home Assistant on its own port, measured: the sign-in wall and login form on the port, onboarding,
HA's own login flow and token (created through its API), a bearer-token REST call passing through,
a WebSocket client through the port (cookie: auth_ok and 8 entities; no cookie: 401). The browser
frontend opened its WebSocket through the port in 1 of 3 runs, and direct to HA in 1 of 3: this
sandbox boots HA's frontend slowly, so the flakiness is not the proxy. Recorded as such.

Mistake: a `pkill -f` whose pattern was in my own command line killed my shell (again; the note
about it is in the memory log). Stopped by port with `fuser -k` from then on.


## 49. Absolute numbers on MEM and DISK

David: the status displays show only percentages, sometimes the absolute figures matter (memory,
swap, disks): options for "show total" and "show used/free". Two per-panel switches, `usage` and
`total`, on metrics flagged `canAbsolute` (MEM, DISK), off by default so nothing changes until asked.
One pure function, `capacityText()`, builds the wording for every series and the memory headline;
`formatBytes()` does the units. `cfg` now reaches `series()` and `headline()`. Measured: exact text
from a known snapshot (merged memory sums ram and swap, a lost mount stays "n/a"), the real DISK total
equals the filesystem's, nothing overflows, and a 420px quarter-width panel keeps a 40px+ bar because
`.disk-percent` is capped at 60cqw and wraps. `test_absolute.py`, 24 checks.

Also: README now says Firefox works for the dashboard, launcher and proxied apps (David's report;
his own daily browser). Safari still not run.

## 50. Gauge layout, % free, combined disks, installer prompt restored

David's screenshot: gauge panels overlapped and showed two sets of numbers (header and legend).
Proposed layout taken as written: gauge hides the header copy; totals above the dial; one reading
per needle below. A series may carry `gauge: {label, text, top}`, built by `capacitySeries()` next to
the plain `text`, so other views are untouched. Memory is "physical ram" and "swap"; a third switch
`free` adds "/ N% free"; usage sizes follow a "|". The header number is now derived from the series
(`headlineOf`) instead of a second copy of the wording. DISK merged now means all disks added
(overall total), deduplicated by device id (`dev` added to `disk_stats`), replacing "fullest".

Bug (David: the installer no longer asks about the existing nginx config): my "ours" state, added
earlier so updates would not prompt, replaced any config carrying our header silently, edits
included. Now it is "current" (byte-identical to what would be written: no question) or
"ours-changed" (asks, same menu as a customised one). Unattended runs install alongside, as before,
so an unattended update of a changed config no longer applies. Tested with a function harness on
five file states; a mutation (cmp always true) fails two checks. `test_absolute` 34 checks.

## 51. Capacity choices split, tables and blocks, strip shows its series

David: %used was always shown, make it a choice (used, free, both), likewise sizes (used, free,
both), and both together; the headers should be tables (name left, value right), the readings
under the dial too, and the bar and number the same (name and total, picture, reading). Strip only
showed a merged headline.

Config is now `pct` (used|free|both|off), `amount` (off|used|free|both), `total`; the older `free`
and `usage` flags map onto them in `normalizePanels`; both off falls back to % used (checked in one
place, `capacityMode`). `gauge` field renamed `detail` and carries `rich` (more than a bare
percentage was asked for). Widgets: one `detailTable` (label left, value right, rebuilt only when
labels change), `framed` (table, picture, table) shared by gauge and strip, `detailBlock` (name and
total, picture, reading) shared by bars and number. The compact row/cell is kept when not rich, so
the default look and the old tests hold. The strip view previously had no legend at all; its
lower table is the fix. `test_absolute` rewritten, 50 checks; old gauge-legend selectors in
`test_widgets` moved to the shared table classes.

Follow-up (David's four screenshots, same settings in all views): strip and bars still showed the
header copy of the numbers, and the number view's big figure overflowed at third width. Header copy now
hidden by one rule (`headerRepeatsView`: gauge always, strip when a series has detail, any view when
rich); big number sized with container units on its own block. `test_absolute` runs the same
settings through all four views (63 checks), including his exact case (no percentage, size
used+free, total, third width) with an overflow measurement; the overflow check failed first, then
passed after the fix.

## 52. Merge means overlaid, startup sweep

David: in separate mode a cores gauge should be one small gauge per core (what it does now is right
for merged); merged is everything overlaid, separate is each part shown separately; memory likewise;
numbers cannot be merged. And an optional startup sweep like a car dash (Mad Max, Knight Rider,
Airwolf, Blue Thunder): for coloured panels the stages are blank, header data, colour, footer, then
0 to full to 0 to real; also when a view type changes; sequential or simultaneous.

Merge: metrics now always return their individual series (the sums and averages are gone,
`series(snap, ctx)`); `layoutFor(cfg)` decides overlay or separate; widgets: `separately()` makes one
single-series view per series (strip and gauge), `overlayBarsView` layers fills biggest-behind,
numbers always separate. Separate gauges sit in an auto-fit grid capped at 320px a cell.
Removed with it: `dev` in `disk_stats` (only the all-disks sum used it).

Sweep (`sweep.js`, pure functions plus a frame loop): `sweepPlan` (stage times, 250ms apart for
coloured panels), `sweepStage`, `sweepValue`, `sweepSeries` (texts scale with the needle),
`sweepOffsets` (together or in-turn), `runSweep`. Stages are classes on the panel
(`sweep-noheader`, `sweep-nocolour`, `sweep-nofooter`), the stylesheet does the hiding; the live
readings skip a panel that is mid-sweep; strips are left alone (their history would carry the
ramp). Measured by recording the page from load: stage order, needles at zero through the lead-in,
a waiting panel blank until its turn (in turn), clean end state on the real readings, a view change
waking only that panel. Two mutations: footer stage removed (caught), start-before-draw order (not
observable, same frame). `test_sweep` 37 checks; suite 812/812.
Header copy: the duplicate rule in CSS (number, gauge) is gone, `headerRepeatsView` is the one place.

## 53. Strip from the left, stacked merged bars, across-flow bars, per-part sweep

Strip history grows from the left (`StripChart.push`), scrolls once full; `trail()` draws the sweep
line across, cleared on the next real push. `sweepPlan(withColour, parts, order)` adds `partGap`
(a full run per part when in turn) so a merged panel runs its parts one after another;
`sweepTrailAt` drives the strip. `SWEEP_VIEWS` now includes strip. `overlayBarsView` is a stack of
one track per series (`.stack-tracks`) inside `framed` (names above, readings below);
`.overlay-track` is removed. `barsView` flows across (`.across`, from 5 rows) with a shared
`--label-w` so columns align. Tests: sweep 43, hostinfo and widgets updated for stacked bars,
synthetic 8-row flow check (sandbox has 2 cores). Suite 822/822. A killed run leaves its server on
port 18090 and fails status and icons next time: `fuser -k 18090/tcp`.

Reading tables: `detailTable` takes `.across` from `TABLE_ACROSS_FROM` (3) readings, flex-wrap, centred; one rule for gauge, strip and bars. Measured on synthetic rows (2-core sandbox). Suite 824/824.

## 54. Across by size, Bar/Bars, status letters and taps

`--across` on `.panel` (4, 3, 2, 1 by size; 2 in a narrow section) is the one value read by
`.split-view`, `.detail-table.across`, `.bars-view.across` and `.number-view`; cells are flex
items of a fixed share, so numbers stop moving. A cell cap (340px) let two fit in a wide quarter
panel: removed, the gauge has its own cap. `viewLabel(view, parts)` and `labelViews` (on every update).
`status.js` rewritten: per-dot `_hold`, `paintDot`, letters mode (`status_letters`). `runWithSkip`
shared by `startSweep` and `resetDot`; one capturing click listener resets a lamp (and stops the
app link opening) or a panel. Tests: widgets 135, status 24, sweep 45.

## 55. Lone gauge width, aligned dials, sweep waits for data

`--cols = min(--across, --n)` (`fitAcross` sets `--n`, the number of cells) in `.split-view`,
`.number-view` and `.detail-table`: one gauge no longer takes a 1/n share. `alignTops` (widgets.js)
gives every `.detail-top` in a panel row the tallest's height, empty ones become spacers (only
those get `display:block`, a visible table must stay a grid); `.framed-view` is `flow-root` so a
margin does not collapse out of one layout and not the other. `sweepDue` (app.js) holds the sweep until
every swept panel has series (first reading after a server start has no core data, planned for 0
parts and ended before they arrived; seen on a cold server only), `SWEEP_WAIT_READINGS` 5 at most.
Mutation: sweepDue returning true is caught by the page test. Narrow cell (container query 230px):
label above value, readings wrap on words. Tests: widgets 138, sweep 49.

## 56. Dot sequence, Lamps/Text, tooltips, Modify

`SWEEP_DOT_STEPS` off, up, down, off (`sweepDots`), status holds "dark", "lit", "down". `U/D letters`
checkbox became a Lamps / Text segmented control (`status-style`), `renderToggle` and `renderSegmented`
take titles; test_status checks no button, menu, toggle or field lacks one. Modify: could not reproduce a lost press
(real mouse down and up, several timings); what did reproduce was a sweep starting after the press (the
sweep now waits for data, so it can begin seconds after load) and then running over the new panels.
`userActed` cancels a not-yet-started sweep, `stopSweeps` ends running ones before Modify re-renders,
`sweeping.clear()` in `renderMeters`. The page test delays the stream two seconds so the press
certainly comes first; mutation (userActed removed) is caught. Tests: sweep 53, status 26.

## 57. Lamp cell, tap resyncs for real

`statusCell` (status.js): a button holding the dot, a sibling of the link in the launcher item, styled
like the remove cross; the click listener matches `.status-cell`. Tap is now a resync whether or
not the sweep is on: `reconnectEvents` (the stream is kept in `eventSource`), `reinitPanel`
(`makeView`, shared with `renderMeters`, new view, state reset, `sweeping` cleared), then the sweep
when on. Reported cause: dots flashing red and a swap gauge stuck at 100% after network trouble;
the stuck state was not reproduced, the fix clears every piece of per-panel state.
Tests: status 30 (cells outside the link, aligned in a list, reconnect count, rebuilt view, stuck sweep cleared).

## 58. Strips as bars with a chart, gradient themes, watchdog

`rowsView` and `stackView` take a track strategy (`fillTrack`, `chartTrack`): bars and strips are the same
two layouts. `layoutFor` returns "stack" for a merged strip (overlay stays the one shared chart for
metrics that cannot merge: Composite-CPU, LOAD). One StripChart per series (own scale), made after its
track is on the page (`attach`). Themes: `GRADIENT_KEYS`, `<k top= bottom=/>`, `--k-fill` variables written
after the sixteen colours, `background: var(--k-fill, var(--k))` in the stylesheet except buttons that match
the page (solid) ; body `background-attachment: fixed`. Attributes are validated as hex, so a gradient
cannot carry anything else into the CSS. Dusk is shipped as the example. Watchdog: `lastReading`, 5s silent
in a visible page then `reconnectEvents`; mutation (not started) caught. Tests: widgets 149, theme 113, status 33.

59. Per-user themes and theme docs. `themes.load_themes_for(user_dir, shared_dir)` merges shared themes with the user's `~/.config/dwarvendash/themes/` (user wins by name, symlinks skipped, same validation). `userconfig.user_theme_dir`. The three theme handlers use it. `_serve_file` now sends `Cache-Control: no-cache` (static files had no validators, so an upgraded install could show stale scripts). New `docs/THEMES.md`; the theme text moved out of `docs/USING.md`. Tests: theme 117, static 5.
60. Number view with one reading used `--cols` from `--across` alone (`--n` was never set), so a lone cell was half width and `16cqw` gave about 19px. `numberView` now calls `fitAcross(box, list.length)` like the other views. New `tests/test_numsize.py` (fails without the fix).
61. `alignTops` became a slot list (`ALIGN_SLOTS`: detail-top, number head, number) applied per panel row; plain number cells carry an empty `.detail-head` as the spacer; all number cells share one padding and a transparent border. `.panel` is a flex column, `.panel-body` fills it and centres (number and gauge panels start at the top because they align by slot). Series renamed physical ram to physical. numsize tests extended.
62. `StripChart` keeps `trailValues` beside `trailPoints`; the first `push` after a sweep adopts them (`_adoptTrail`), resampled to `HISTORY_LENGTH`, so the real line continues from the right edge. Sweep test added, mutation (adopt removed) caught.
63. Ring view: `ringView` (segments, `ledReadout`, `LED_GLYPHS`) wrapped by `separately`, `ALWAYS_SEPARATE` (number, list, ring) shared by `layoutFor` and the merge button, `VIEW_LABELS` as [singular, plural] with `labelViews` updating the whole menu, ring in `SWEEP_VIEWS`. First draft crashed on series whose `detail` has no `big` (Composite-CPU); fixed and covered by the every-metric-in-every-view loop. Widgets tests now include ring.
64. `alignDialSizes` (gauge and ring svgs in a panel row take the smallest width), `panelRows` as the one row-grouping helper, `.detail-bottom` added to the aligned slots. Test: dials in one row share size and top; mutation caught.
65. `alignDialSizes` groups per kind (`DIALS` list) after the gauge shrank to the ring width. `ledColor` (three bands) feeds `--led` on the readout group when `graded`; `.sweep-nocolour` forces the text colour. Tests in numsize.
66. `alignDialSizes` groups by kind and by dials-per-panel, so a lone ring is as big as the lone gauge. widgets lone-gauge check restored, numsize check added.
67. `.framed-view` is a flex column (flex:1) with `margin-block:auto` on the visual, `.split-view`, `.split-cell`, `.number-view` and its cells fill the panel body, so header text sits at the top, under-text at the bottom and the dial in the middle. `ALIGN_SLOTS` now: top table, number head, number reading (plain labels carry the detail-reading class too), bottom table; the number slot is gone (centred instead). numsize: numbers and dials centred on one line.
68. Steps view: `stepsView` through `separately`, in `ALWAYS_SEPARATE`, `SWEEP_VIEWS`, the aligned panel bodies and the colourless sweep stage. Widgets and sweep tests extended, screenshot in numsize.
69. flip.js: `FlipCell` (four faces, one flip, remembers the latest wish while busy), `boardPath` (at most 10 steps through `BOARD_SEQUENCE`), `charRow` (clock or board mode, instant first reading for the clock), `flipView(mode)`. Loaded before widgets.js. CSS 3D flaps driven by `--flip-ms`. Steps lost its reading and 36px of height. Tests: path, clock skip-ahead, board arrival.
70. `fixedReading` (flip.js) and the `fixed_width` option (a toggle beside Startup sweep, read per update through `opts.fixedWidth()` so no rebuild is needed). `FlipCell.flip` takes a duration; the board uses `BOARD_FLIP_MS` (80ms) with no gap between flaps. `BOARD_STEP_MS` removed.
71. app/gpu.py: `nvidia()` runs `nvidia-smi --query-gpu=...` with a fixed argument list, parses with `parse()` (N/A fields to None, impossible numbers dropped, names cleaned), shares one run for FRESH_SECONDS, waits RETRY_SECONDS after a failed run, and treats a missing tool as free to re-check. `DWARVENDASH_NVIDIA_SMI` overrides the command (the tests' fake tool). Snapshot key `gpu`. Metrics `gpu`, `gpu-mem` and GPU rows in `temps` (`temperatureList`). Tests/test_gpu.py: 29 checks, two mutations caught. No GPU on this machine and AMD and Intel are unread because unmeasurable here.
72. AMD in gpu.py (`amd(root)`, amdgpu sysfs: gpu_busy_percent, mem_info_vram_*; vendor 0x1002, connectors skipped) and `readings(root)` merging NVIDIA then AMD with fresh copies numbered from 0. ARM: `cpu_model` prefers Model then model name then Hardware then the device tree model. Tests: AMD fake tree (35 gpu checks, vendor-check mutation caught), five ARM cpuinfo cases in hostinfo.
73. install.sh: `PAM_IMPORT_ERROR=$(python3 -c "import pam" 2>&1)` ended the script under `set -e` before the message could print. The assignment is now the `if` condition. tests/test_installer.py cuts `check_prerequisites` out of the real script and runs it with a stand-in python3; the original code fails it.
74. install.sh: `LAST_STEP` set by `log`, an EXIT trap (`finish`) that reports any nonzero exit not made through `stop()`, `stop()` for the deliberate ones. tests/test_installer.py extracts the real header and checks: unexplained failure reported with its step, stop() silent and exit status kept, clean finish silent, unknown command explained; disabling the report is caught.
75. Theme palette: the five `accent-*` colours are one ordered `<palette>` of 1 to 16 `<color>` entries (`PALETTE_MIN/MAX`, `--palette-N` in the CSS), read by `readPalette()` and used through `colorAt(palette, n)` so any number of panels gets a colour. Shipped themes converted, tests updated (bad palettes, wraparound, per-theme read-back). Fixed width is always on for Flip and Board (toggle and `opts.fixedWidth` removed).
76. install.sh: `choose_nginx_layout` (sites or conf.d), `ensure_conf_d_included` (via `tools/nginx-include.py check|add`, brace-matching that skips comments and strings), `note_stock_server_block`, `reload_nginx`, `validate_and_reload_nginx` (restores an edited nginx.conf when nginx rejects it), `offer_python_deps` and `pam_imports`, flags `--install-deps` and `--edit-nginx-conf`. `DWARVENDASH_NGINX_DIR` points the installer at a fake tree. tests/test_installer.py: 41 checks, with fake nginx trees, a pip stand-in and a pty for the questions; layout, restore, retry and no-terminal mutations caught.
77. `stats.link_capacity(root)` sums `/sys/class/net/*/speed` of real NICs (those with a `device`, speed above 0) in bytes per second, None when unknown; `net.link_bytes_per_sec` in the snapshot. NET `canLevel` with `ceilingKnown(snap)`; `gradedScale` swaps `max` for `ceiling`. `localeTemperatureUnit` (`FAHRENHEIT_REGIONS`) gives the Auto unit, `temperature_unit` is auto|C|F. AMD temperature is `gpu._amd_temperature`, shown as a GPU part; `hostinfo.GPU_CHIPS` keeps amdgpu out of TEMPS. LOAD removed from `DEFAULT_PANEL_IDS`.
78. `metric.items(snap)` (DISK by path, TEMPS by `uniqueIds` of the sensor name), `cfg.hidden`, `isHidden`, `itemsList` (a `<details>` Show list, open state kept in `openItemsPanel`, last tick disabled), normalised in `normalizePanels`. `stats.disk_stats(root)` takes no mountpoints; `mountpoints` removed from config.json and the server. `hostinfo.CHIP_NAMES`, `friendly_chip`, `sensor_label`; acpitz dropped when another sensor exists. Tests: hostinfo (names, acpitz), temps (Show list: count, hide, open, saved, reload), disks.
79. Series colour and hiding are one loop after `METRICS` (each `metric.series` is wrapped: colour `colorAt(palette, colorBase + index)`, then `cfg.hidden` filter by key); metrics no longer pass colours (`percentSeries`/`capacitySeries` lost their colour argument, unused `detailLabel` removed). CSS: detail grids use `minmax(0, max-content)`, across rows wrap instead of nowrap, `.detail-name` shrinks. Tests: levels (distinct colours, hiding keeps them), disks (nothing overflows the panel in gauge, bars, number).
80. `.bars-view.across` columns are `minmax(min(100%, max(240px, ...)), 1fr)` so a cell is never wider than a narrow panel; `fitSvgText` squeezes a ring's name to 190 units. tests/test_disks.py now checks seven view and merge combinations at a 700px window (panel under 240px), mutation (the min(100%) removed) caught in bars and strip.
81. `setReading(box, text)` builds a reading as lines (`<br>` for " | ") of `.reading-unit` nowrap spans split at " / "; used by `detailTable` and `detailBlock`. `fitAcross(box, count, texts)` also sets `--cell-min` (longest unbreakable piece in ch plus 16px) for the detail grid, split cells and number cells. `.detail-table.across` is a grid of auto-fill cells (min cell from `--cell-min`), each row a wrapping flex: dot and name, reading beside or under (padding past the dot). The label is a flex of dot and an ellipsising name. Tests: disks overflow (all views), absolute reading lines.
82. Theme format: `themes.parse_theme_file` reads the palette (names kept), then `background`, `labels`, `panels`, `panel-borders` (start, optional end; hex or palette name via `resolve`), and `derive()` makes the eleven stylesheet colours (`mix`, `_light`). `_fill` is always a gradient; `GRADIENT_KEYS` bg, panel-bg, border. CSS: `.panel, .launcher-group, .available-apps` paint the panel fill over the border fill (padding-box / border-box); the -fill fallbacks for inputs and tracks are gone. Shipped themes converted, palette first. test_theme rewritten around `_xml(colors overrides)`.
83. FANS panel: `hostinfo.fans` (friendly names via `sensor_label(..., noun)`, `max_rpm` from fan*_max, `fault` from fan*_fault), snapshot key `fans`, metric `fans` (series text rpm / stopped / fault, `fanList`), Show list through `items`. Fans removed from `host_facts` and the HOST list. Tests: hostinfo (reader, rows, stopped, fault, availability), panels.
84. Theme groups: `labels` renamed `texts`; optional `controls` (buttons, dropdowns, fields: `--input-bg` and its hover as fills), `up` and `down` (`--ok`, `--bad`, lamps use the fills). `derive(groups, palette)` works out missing optional groups; hover is `mix(control, text)` at both ends; the palette-name hook for ok/bad is gone. GRADIENT_KEYS now bg, panel-bg, border, input-bg, input-bg-hover, ok, bad. Shipped themes write all seven groups.
85. `PALETTE_MAX` removed from themes.py and metrics.js (`readPalette` reads `--palette-N` until one is missing); status test reads the lamp's background image now that lamps are fills; THEMES.md rewritten.
86. `app/static/scale.js` (loaded before flip.js) owns the Colours scale: `gradeColor` slides the theme's `--ok` to `--bad` in HSL, `ledColor` uses three bands, `flapFace` tints the process inks (`FLAP_TINT` 0.35) towards the band colour, `flapInk` is the darker of `--bg` and `--text`. widgets.js and flip.js call it; app.js redraws panels on theme change.
87. hostinfo: `SUMMARY_SENSOR` sorts a chip's package/Tctl/Tdie after its cores; acpitz kept as "Motherboard". LOAD is labelled "Backlog" with a tooltip. test_levels colour tolerance is 4 per channel (HSL integer rounding measured at up to 3).
88. Logo is an anvil with a gauge dial. Geometry lives in `app/logo.py` (`svg(prefix)` inline for the header and sign-in page, `favicon()` for static/favicon.svg); tests/test_logo.py checks all three carry the same four paths and no fixed colours inline.
89. `hostinfo._rank` orders temperatures (CPU cores 0, CPU summary 1, Motherboard/Board/Chipset 2, rest 3, stable); `_numbered` sorts hwmon chips and temp/fan inputs numerically (was alphabetical: temp10 before temp2). `CHIP_NAMES` prefix `it8` (was `it87`, which missed it8628). `app/spelling.py` + `static/spelling.js`: region lists American = US/PH/LR, ize adds CA; `loginpage.render(..., accept_language)` fills the note, authcheck passes the Accept-Language header; the Colours switch uses `spell`.
90. `renderMeters` pins `#meters` min-height to its current height, draws (`drawMeters`), and releases after two animation frames. Reported: ticking a Show list item jumps the page. Chromium does not show it (tests/test_temps.py `_scroll_checks`, real mouse clicks far down a page of rings or strips, passes with and without the pin), so the cause in Firefox is unconfirmed; the pin removes the one mechanism known to do it (a forced layout while the page is short clamps the scroll position).
91. `renderMeters(panels, anchorId)`: pins `#meters` min-height, draws, then for `SETTLE_MS` (1000) a ResizeObserver puts the anchor panel back at its old viewport top (`scrollBy`), ended early by wheel/touch/key (not mousedown: releasing the height mid-click moves the page under the click); `changePanel` passes the panel id. tests/test_temps.py `_scroll_checks` also checks the panel's top after changing display. tools/sensor-probe.sh and tests/test_sensorprobe.py (module `sensorprobe`): before/after temperature snapshot under load, verdict per input (the CPU, a little, steady, 127C or more).
92. `PLAUSIBLE_CELSIUS` upper limit 127 (was 150): measured with tools/sensor-probe.sh on David's it8628, temp2 (thermistor type, nothing wired) read 127.0 before and after a 20s all-core load while the CPU package rose 14C. The same probe: temp3 (type 6) tracked the package (+15 against +14), temp5 rose +9, temp1, temp4 and temp6 stayed steady (39-40C), the ACPI zone did not move. Which board part each input is cannot be read from the kernel, so they keep their numbers.
93. `hostinfo.unknown_sensor(chip, label)` (a Board chip's bare tempN/fanN) drives both the default name ("Unknown board temp 3") and `unknown: true` on the reading. metrics.js: `sensorItems` (items are [id, label, unknown]), `nameOf`/`cleanName`/`keptNames` (`names` per panel, max 200, 40 characters), the colour wrapper applies the name in the one place series are shaped. app.js `renameButton` in the Show list (panel drag is switched off while the field is open). Ids stay the original names, so hiding and renaming are independent. tests/test_temps.py `_rename_checks`.
94. `install.sh uninstall [--yes]`: `run_uninstall` runs `uninstall_confirm`, `uninstall_empty_group` (gpasswd -d each member), `uninstall_cleanup` (the existing cleanup, which then sees nobody in the group), `uninstall_services`, `uninstall_files`, `uninstall_nginx_config`, `uninstall_account`. Order matters: the group is emptied while it still exists so cleanup can revoke the group ACLs by name. The nginx step restores the stock page only for a config carrying the DwarvenDash marker and keeps it as `.dwarvendash-removed`; an edited config that still mentions dwarvendash keeps the gate, apps, ports and maps files too. Tested per function in `tests/test_uninstall.py`; a full run on a real machine was blocked in the sandbox by the permission check and is unmeasured.
95. David found, on a fresh Ubuntu install over plain HTTP, the browser's own password box instead of the form. Measured with Chromium against a probe server: to `http://192.0.2.2:18555/` the request carries no `Sec-Fetch-Mode` (navigation `Accept` starts `text/html,...`, fetch `*/*`); to `localhost` it carries `navigate` and `cors`. `$dd_deny_kind` is now keyed on `$http_sec_fetch_mode|$http_accept`: `navigate|` login, empty mode with `text/html` in Accept login, empty mode otherwise challenge, any other mode quiet. `tests/test_login.py` runs the map in a real nginx for both templates. Not fixable the same way: `_from_browser` and `$dd_login_failed` still need the header, documented in the README.
96. Uninstall fixes: the restored default site is written by `write_default_site` (the `stock-default-reference.conf` is a PHP-only site, `index index.php`, so restoring it served no page), HTTPS when the DwarvenDash config had `ssl_certificate` lines; `restore_welcome_page` only when the web root has no index; every `dwarvendash*` in sites-available, sites-enabled and conf.d removed; no `.dwarvendash-removed` copy. `/var/www/dwarvendash` is not created by DwarvenDash anywhere in the code and is not touched. Installer: `have_nginx` check added to `check_prerequisites`. A silent stop after the 'No domain given' lines could not be reproduced (the whole `install_nginx_config` ran to the summary in a fake tree with no nginx).
97. Dot matrix view, designed with David: sub-option LCD or Paper (`dots` on the panel, kept only when valid), dots always black, paper is the surface with tractor holes and only printed dots, LCD is glass with the unlit dots faint; Colours tints paper as stock (38% mix) and the LCD as a multiply filter (alpha 0.55). Text is `dotText` (the flip padding with leading zeros blanked, since a slashed 0 at dot size reads as 8) in a 5 by 7 font (`DOT_FONT`); the bar is one row of dots across the same width. One display per series (`ALWAYS_SEPARATE`), like Flip and Board. Not in `SWEEP_VIEWS`. Open for David: whether the bar is too busy, whether Colours should map to cyan, yellow and magenta rather than the level scale.
98. `uninstall` is tested whole against a fake root (`DWARVENDASH_ROOT`) with stand-in commands, on both init systems; David asked why it had not been run end to end, the real run against the sandbox's live install was blocked by the permission check.
99. Dot matrix, David's decision: Colours uses the printer's process inks (cyan, yellow, magenta), not the level scale, and the two modes are LCD and Printer (renamed from Paper; saved `dots` is `lcd` or `printer`). The tint is `flapFace(fraction)`, one source with the flip and board. Printer: paper mixed 38% towards the ink. LCD: a printed plastic overlay, multiply at alpha 0.8 over a neutral glass (`DOT_SURFACE.overlaid`); over the usual green glass it came out muddy teal (measured by looking at a render of all three bands). Rendered all bands in both styles to check.
100. Text overflow (David's screenshot of MEM and GPU): measured first, 108 combinations (6 views x merged/separate x sizes 6/4/3 x widths 720/900/1200), up to 87px past the panel. Causes: `fitAcross` sized from units without their ' / ' and without the 12px dot indent, in `ch` of the wrong font (now `characterWidth()`, canvas-measured in the page font, `CELL_PADDING` 28); `setReading` units are nowrap spans with no break opportunity between them (now a `wbr` after each ' / '); a merged display's `.framed-view` was no container so the narrow-cell rule never applied (now `container-type: inline-size`). The wrap made some tables taller, which moved dials, because the old layout centred the dial between the tables: `.framed-view` is now a grid, rows 1fr auto 1fr. Result: the scan finds none. test_overflow keeps a reduced matrix.
101. Flip and Board merged into the Flip board view (`flip`, looks `numbers`/`letters`), `VIEW_STYLES` and `styleOf` in metrics.js replace the dots-only `DOT_STYLES`; the control class is `panel-style`. No migration for a saved `board` panel (David: no earlier format to support); it falls to the default view. LCD dots are square (`dotShape`).
102. David's question 'why so much empty space', first answer: I made columns go up by one when a lone cell would sit on a last row (`columnsFor`). Wrong: the 4/3/2/1 across-by-size rule is the spec and was never to be bent. Removed again (columnsFor, settleAcross, watchAcross, the across test module); the overflow fixes (`fitAcross` sizing, `CELL_PADDING`, `DOT_INDENT`) stay.
103. I then took 'empty space above each display group' to mean the centring and top-aligned the dials. Also wrong: David wants the centred look (item 67). Reverted. Kept: overflow leaves a fake tool that reports no GPUs rather than one that fails (a failing tool is waited on for 30s, hiding the next test's fake).
104. David's screenshots: blank between a ring's header text ('mem: 2.0G') and the ring, in gauges and rings alike, and gone when the neighbour was made a strip. Measured the ink against the SVG box first (gauge 14 and 6 units blank of 200x112, ring 12 and 15 of 200x176): not the cause. Reproduced with two lines over and five under: `.framed-view`'s `1fr auto 1fr` makes both outer rows as tall as the taller text, so the dial sat 30px (his 77px) below its header text. Now `auto 1fr auto` with the dial `align-self:center` in the band; alignTops still gives each panel's top and bottom text one height per row, so the dials share a centre line. Panel 515px to 459px. numsize checks a gauge and a ring with more text under than over sit within 6px of their header text (fails with 16px on the old rows). Also removed the lone-cell rule of item 102 (the 4/3/2/1 spec stands) and its test module.
105. David: 'extra empty space after the gpu mem data'. Measured the 2+1 GPU: the third cell's top text was 30px (an empty spacer) and its under-text 58px, both copied from line one, because `alignTops` grouped every slot by the panel's top only. And inside a table made taller, the grid spread the spare height between its rows (label and reading 28px apart, not 14). `panelRows(container, selector, byLine)` now also groups by `lineOf(el)` (the line of cells it is on, from the cells' tops) for the alignment slots; `.detail-table` has `align-content: start` (end for the top table), so the spare height goes to the far side. Panel 459px to 401px. numsize check fails on the old code with 30/58 and 28/28.
106. David: tapping a dot matrix panel makes the display jump and come back; and it has no startup sequence. Reproduced with two dot matrix panels (both styles): on the click the row went 180 to 164 to 180px. Per-frame sampling showed gauge (233, 217, 233) and ring did it too, so not a dots fault: `reinitPanel` (a tap, a ceiling change) rebuilds the display and fills it from the latest reading but never realigned the row (`alignTops` ran only on a tick or resize), so the new display's text slots had no matched heights until the reconnect's first reading. `reinitPanel` ends with `alignDials()`. The tests record both panels' heights on every frame for 600ms after a tap (dots lcd and printer, gauge, ring): fails on the old code with 164/217/241, passes now. Dots joined `SWEEP_VIEWS` (its `update` already follows the swept series); the colourless stage is `filter: grayscale(1)` on the canvas (it is painted, so CSS cannot recolour it). Sweep checks: stage classes appear and go, 90 to 107 distinct pictures in the run (readings alone give about 6), grey during the colour stage, none after. Also found while measuring: the stage classes clear before the ramp starts, so a recorder must not filter on them.
107. David's startup sequences for the dot matrix (LCD: all off, all on, cycle the overlays, off, reading; printer: white paper, print every row on each colour of paper, clear, reading). Its picture is not a value, so it has a timetable of its own: `dotsSweepSteps(style, graded)` (data), `dotsSweepMs`, `dotsSweepFrame(t, style, graded)` and `dotsSweepGrid(grid, frame)`, all pure, in dots.js. Plumbing, each in one place: `sweepPlan(..., run)` takes the run length (default `SWEEP_RUN_MS`), `SWEEP_OWN_RUN`/`sweepRunMs` say which views have their own, `sweepLocal(elapsed, plan, part)` gives a part's time into its run, `separately` passes each cell its part, `updatePanel` passes `{sweep: {elapsed, plan}}` and does not scale the series for such a view. Replaces the item 106 grayscale-only sweep, whose 'many distinct pictures' check no longer fits (LCD with Colours paints 6 distinct pictures); tests now check the timetable (lengths, boundaries, rows per 100ms, sheets) and record every picture the page paints for LCD and printer, Colours on and off, against the expected sequence (including the three ink colours from `flapFace(BANDS[i])`). With Colours off the white paper and the empty plain sheet are one picture. Contact sheets of both sequences were read by eye.
108. Final documentation pass, done two ways so neither anchors the other: mechanical checks (links resolve, every test module has one row and sits in the right table by whether its file opens a page, file lists against disk, stale names, em-dashes) and a fresh agent that read every doc against the code and reported without editing. Each of its claims was checked before use; two were wrong (the 'tests are a separate download' notes are right because the delivered tree has no tests/, and entry 106 does describe the sweep). Fixed: tests/README.md had no rows for temps and disks and filed six modules under the wrong heading; USING.md named Flip and Board as two views in places, said the dot matrix is not swept, said 'three more' and 'These three' for five host panels, called Backlog BACKLOG, put four layout rules inside the capacity controls (now their own section), listed the Show list for DISK and TEMPS only (FANS has one), and said the narrow case is 'the page' (it is the panels section, 600px); the CHANGELOG still carried entries a later entry replaced (Load avg, one to sixteen colours, mountpoints auto, separate Flip and Board); README's probe example lacked its required --probe-port and its tree lacked config.json; the Colours tooltip said NET is never graded (it is, when the link speed is known). Left for David: the changelog's Unreleased section sits above 1.0.0 while the version stays 1.0.0.
109. David: this is the actual public release, so there is no earlier release for 'Unreleased' to sit after. The CHANGELOG's Unreleased block and the dated 1.0.0 block are one section now, `[1.0.0] - 2026-11-01` (the date of the merge, to be set to the tagging day), with the subheadings of both merged (Tests and Licence first, then the newer entries before the older under each heading; the 'Per-user themes and docs' grab-bag is 'Other changes'). All 145 entries kept, as counted before and after. DEVELOPMENT.md's release steps still read right: the next change starts a new Unreleased section.
110. 1.0.1 (documentation only). After the first public release David published the tests as their own repository, DwarvenDash-TestSuite, so the 'separate download, dwarvendash-tests-VERSION.zip' wording was wrong for a visitor (no such file on either Releases page, checked by fetching both). README, DEVELOPMENT.md, ARCHITECTURE.md, the 1.0.0 changelog line and tests/README.md now say to clone the repository into the source folder as `tests/`. Version bumped to 1.0.1 in `app/VERSION`, the one place it lives (nothing else in the tree names it); changelog section added above 1.0.0.
111. 1.0.2. David installed on Fedora (GNOME workstation, SELinux enforcing): a 500 on every page, plain nginx served the Fedora page fine. His `error.log`: `connect() to 127.0.0.1:8091 failed (13: Permission denied) ... subrequest: /internal-auth-check`, then `auth request unexpected status: 502`, which `auth_request` turns into the 500. Cause measured from that log, not guessed (my first guess was SELinux and the log confirmed it): the installer had no SELinux handling at all (grep), and `httpd_t` may not connect out by default. Fix in install.sh, one function per job: `selinux_enforcing`, `selinux_proxy_allowed`, `allow_selinux_proxy` (asks, or `--allow-selinux`; no terminal changes nothing and prints the command; a marker `/etc/dwarvendash/selinux-proxy-enabled` records that we set it), `uninstall_selinux` (off again only with the marker). Chosen over labelling ports 8090 and 8091 `http_port_t` because the apps feature proxies to the dynamic port range, which only the boolean allows; the narrower option is documented. Also David's idea for uninstall: `save_original_default` copies the existing default site to `/etc/dwarvendash/original-default` before replacing it (not when empty, not our own file, not when a copy is held), `uninstall_nginx_config` restores that copy exactly and falls back to `write_default_site` when there is none (his 'original deleted' catch). `uninstall_nginx_config` now runs before `uninstall_files` since the copy lives in `/etc/dwarvendash`; the plan text is in run order. On Fedora (conf.d layout) uninstall only removes our file and the system's own default in nginx.conf is untouched, so the 'different default' David saw was Fedora's own. New module `tests/test_selinux.py` (stand-in getenforce, getsebool, setsebool; not enforcing, already on, no terminal, flag, refusal, Enter, n, uninstall with and without the marker, six cases for the saved original); test_uninstall gained the exact-restore and no-copy cases and the new order. Not tested: a real SELinux system (the sandbox has none); after the setting, other denials (for example the helper reading `/etc/shadow` through PAM) are possible and unseen. Sandbox note: the installer test module needs `setfacl` (acl package), else its pip-prompt test waits at 'Continue anyway?'.
112. 1.0.3. David, on Fedora after the 1.0.2 install: 'Could not reload nginx (is it running?)' yet `service nginx restart` worked. The failure text told him to reload, which cannot start anything; reworded to say a reload needs a running nginx and how to start it. He said I had missed the point: the script should start it. Superseded by 113.
113. 1.0.4. David, on Fedora after the 1.0.2 install: 'Could not reload nginx (is it running?)' yet `service nginx restart` worked. Measured by him: `systemctl reload nginx` gives 'nginx.service is not active, cannot reload', so nginx was stopped (Fedora leaves it so). My first change only reworded the message; he said I had missed the point (the script should start it). Now `start_nginx` (restart via systemctl, service, rc.nginx) runs when the reload fails, only for install (`validate_and_reload_nginx start`); uninstall never starts a stopped nginx; on systemd a not-enabled nginx gets the `systemctl enable nginx` line. His error.log had `invalid PID number "" in /run/nginx.pid` from the installer's last fallback (`nginx -s reload`), which is what an nginx with no master process gives; Fedora does not start nginx after installing it. Tests: `_start_checks` in test_installer.py (stopped nginx started, not-enabled hint, enabled gets none, a working reload never restarts, uninstall never starts, nothing can start it, service-only systems). Its stand-in systemctl fails `reload` and `is-enabled`.
114. 1.1.0: Intel GPUs. David's new laptop (Intel N150, Fedora) showed no GPU panel. First answer was a driver finding, not a feature: his kernel command line had `nomodeset`, so `i915` never loaded and the card was `simple-framebuffer` with no counters (measured from his `cat /proc/cmdline`, `dmesg`, and the sysfs listing, which had no vendor file). After he removed it (Wayland, `i915` bound), his listing gave `gt_act_freq_mhz` (reads 0 at idle, instantaneous, useless as load), no GPU hwmon, `perf_event_paranoid` 2 (the PMU events `rcs0-busy` exist but a non-root service cannot read them), and `power/rc6_residency_ms`. I asked him to measure the awake share (100 minus the RC6 delta) idle and under load before building: 1 to 3% idle, 25 to 32% with full-screen video plus a dragged window, steady. So `gpu.intel()` reads it (`_rc6_file`, `_awake_percent` with the clock and wait injected for tests; the first sight of a card waits `SEED_SECONDS` once for a second look, a look closer than `MIN_SECONDS` repeats the last answer, a counter that goes backwards keeps the last answer). Load only: no VRAM, no sensor. David's wish was the same panel on every vendor; Intel is the same panel with one row, the memory and temperature rows simply do not exist for it. The Memory and Temp switches still show for Intel (the part switches are static for every vendor; my test that they would be hidden was a wrong assumption, measured and removed). Honest limit: awake share reads higher than engine busy for light loads. The performance-counter route (true load) needs a capability on the service and a separate i915 and xe code path; not built, nothing to test it on here. Tests: `_intel` in test_gpu.py (exact numbers with a stand-in clock; a mutation of the formula and one of the baseline were each caught) and an Intel-only machine on the page. Not tested: a real Intel GPU in the sandbox (David's numbers are the only measurement), the `xe` driver, multi-tile parts (the `gt/gt0` path is read from a fake tree only).
115. 1.1.1. David's 1.1.0 screenshot on the Intel laptop: Number view showed `0.5980267573712%`, and only load, 'no mem or temp (even though they are selected to be shown)'. Two causes, both measured in the source: `_awake_percent` stored the raw float (the house convention, `round(..., 1)` in stats.py, was not applied), and the Load/Memory/Temp switches in `app.js` are static per metric, so Memory and Temp showed green for a card with no such data (my 114 note recorded this as a limit; it is the real UX bug he reported). Fix: `round(..., 1)` in `gpu.py`; `partAvailable(snap, part)` on the gpu metric, `partIsAvailable` and `visibleParts` in metrics.js (chosen parts that exist, else every part that exists), the switch builder uses them (`unavailable` class, disabled, 'not reported by this machine' title, the last-one-on rule counts only existing parts), CSS dims `.panel-part.unavailable`. Tests: exact 99.9 from a 1 ms sleep over 1.5 s (fails without the round), the three switch states on an Intel-only page, and a saved memory-only choice still showing load. Mutation of the round was caught.
