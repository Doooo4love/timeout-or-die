# timeout-or-die

Every production hang I've ever debugged had the same root cause, and it was
never the fancy distributed-systems stuff. It was one HTTP call with no
timeout, waiting politely forever on a server that had died an hour ago.

`requests.get(url)` waits forever by default. So does `fetch(url)`, so does
`subprocess.run(...)`. The libraries won't save you, so this checks your code
for the calls that can hang:

```bash
git clone https://github.com/Doooo4love/timeout-or-die
cd timeout-or-die
pip install .
timeout-or-die path/to/your/repo
```

```
src/sync.py:41  requests.get - no timeout; this can hang forever
src/worker.py:87  subprocess.run - timeout=None means wait forever, on purpose or not
web/api.ts:12  fetch - no timeout in this call; pass an AbortSignal
```

Exit code 1 if it finds anything, so it works as a CI gate. `--format json`
for machines. Add a `timeout-ok` comment on the line for the rare call that
really should wait (a local socket, a deliberate long-poll) and it will leave
that one alone.

## What it checks

Python, via the AST, so it knows your aliases (`import requests as rq`,
`from httpx import get`):

- `requests` / `httpx` — get/post/put/patch/delete/head/options/request/stream
- `urllib.request.urlopen`
- `subprocess.run/call/check_call/check_output/Popen`
- `socket.create_connection`
- `timeout=None` counts as a finding. Writing it explicitly doesn't make
  waiting forever a better idea.

JavaScript/TypeScript, via pattern matching on the call:

- `fetch(...)` with no `signal` / `AbortSignal` in the call
- `axios.*(...)` with no `timeout` or `signal`
- `http.get` / `https.request` with neither

`timeout-ok` works there too.

## Honest limitations

The Python side is precise about imports but can't see through wrappers: if
your team has a `http_get()` helper that sets a timeout internally, calls to
it won't be checked (good) and a missing timeout inside the helper will be
caught once, at the definition (also good). `**kwargs` gets the benefit of
the doubt. Session objects (`session.get(...)`) aren't tracked yet — that's
the first thing I'd add if people actually use this.

The JS side is a heuristic. It looks inside the call's parentheses for
`signal`/`timeout`, so options built in a variable first
(`fetch(url, opts)`) will false-positive. Use `timeout-ok` there, or inline
the signal, which is arguably clearer anyway.

A timeout isn't a retry policy and it won't fix a slow dependency. It just
turns "hangs forever, page someone at 3am" into "fails, logs, moves on."
That trade is worth it every single time.

## License

MIT
