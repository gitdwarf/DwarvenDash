# Development

## Tests

The tests live in their own repository, [DwarvenDash-TestSuite](https://github.com/gitdwarf/DwarvenDash-TestSuite), cloned into the source directory as `tests/`. `tests/README.md` inside it covers running them, what each module checks and what it needs. Every browser page must finish with zero console errors, and layout work should be checked by looking at the screenshots as well as the assertions.

A new feature gets a new `test_<name>.py` (checks only, helpers live in `dd_harness.py`) and one entry in the `MODULES` list in `run.py`. The suite believes credentials, not headers, like the server, so every request it makes carries a Basic `Authorization` header (`h.auth_header`, `h.request`), answered by a stand-in for the PAM helper.

## Adding a panel type

Add an entry to `METRICS` in `app/static/metrics.js`: a label, the DOM ids it keeps, `canMerge`, its default view, a `series(snapshot, merged, ctx)` function that returns `{key, label, value, max, color, text}` items, and optionally a `headline(snapshot)` for the header value. The views and the chooser then work for it with no further code. If the data is new, extend `build_snapshot` in `server.py` too.

Two optional fields on a metric: `views` (the views it may use, `["list"]` for text facts such as HOST) and `available(snapshot)` (a metric that needs hardware, such as CPU-Freq and TEMPS, is offered under Available panels only when the snapshot shows the host can feed it). Hardware readings belong in `app/hostinfo.py`: one reader per fact, taking a root so tests can point it at a fake tree, returning None or an empty list when the machine cannot say, and plausibility checks for sensors that lie. The server reads `/proc` and `/sys` from `DWARVENDASH_HOST_ROOT` (default `/`), which only the tests set.

## Versioning and releases

Semantic versioning, `MAJOR.MINOR.PATCH`, from the single file `app/VERSION`. Everything that shows a version reads it (`/version.json`, the title bar, the `Server` header, `install.sh version`, `tools/dwarven-provision.py --version`).

To release: bump `app/VERSION`, move the Unreleased notes in `CHANGELOG.md` under the new version and date, run the full suite, tag.

## History

`docs/development-log.md` is the detailed build log from the first sessions, kept for the reasoning behind decisions.

### Who is calling, in tests

The server believes credentials, not headers, so every request in the suite carries a Basic `Authorization` header (`h.auth_header`, `h.request`) or a session cookie. The login helper that answers them on port 18091 is the real `authcheck.Handler`, run in the test process, with only the three things that need a real machine replaced (PAM, the group check, first-time folder setup, see `dd_harness._stand_in_for_the_machine`): it accepts any name with the password `test`, and `h.AUTH_CALLS` records what the server asked it. A real PAM account is not needed for each test user. `test_identity.py` covers refusal without credentials, forged headers, caching and failing closed, `test_login.py` the form, sessions, logout and the nginx pieces.
