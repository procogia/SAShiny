# SAShiny examples on Posit Connect (git-backed)

The Python examples showcase runs on Posit Connect as git-backed content: Connect pulls
the committed folder `deploy/connect/python/` from this repository and redeploys it when it
changes on the tracked branch.

`examples/` stays the single source of truth. `deploy/connect/python/` is generated from it
and is never edited by hand.

| File | What it is | Edit? |
|---|---|---|
| `connect_app.py` | The Connect app: one tab per example contract, the survival chart callbacks, one shared pool of live SAS sessions | Yes, then rebuild |
| `build.py` | Builds `python/` from `examples/` and `connect_app.py`, and writes `requirements.txt`, `.python-version` and `manifest.json` | Yes |
| `python/` | The generated folder Connect deploys | **No**, rebuild instead |

## Rebuild

From the repository root (needs [uv](https://docs.astral.sh/uv/) and network access; the
manifest is written with a pinned `rsconnect-python`):

```sh
python deploy/connect/build.py
python deploy/connect/build.py --check   # no network; exit status 1 if out of date
```

Commit the result in `deploy/connect/python/` through a PR. Rebuild when:

- **you want Connect to show changed or new examples.** Every folder under `examples/`
  with a `*.sashiny.yml` becomes a tab. Data generators, command-line runners and R files
  are not copied; `*_charts.py` callbacks are.
- **a new sashiny release should be used.** The app runs the *released* package pinned in
  `requirements.txt`, not the code on `main`:
  `python deploy/connect/build.py --sashiny 0.5.0`.
- **Connect's Python version changes:** `--python 3.13`. The manifest records it and sets
  the constraint `~=<version>.0`.

`--check` rebuilds into a temporary folder and compares every file, then checks that
`manifest.json` lists exactly the committed files with matching checksums. Run it before
committing.

## Connect content (one-time setup)

1. **Publish → Import from Git.** Repository `https://github.com/procogia/SAShiny`, the
   branch to track, and the folder `deploy/connect/python`.
2. **Vars** (never in git; Connect stores them encrypted):

   | Variable | Value |
   |---|---|
   | `SASHINY_LICENSE_ACK` | `true` (you are licensed to use the SAS system) |
   | `SASHINY_PROFILE` | `oda`, `viya` or `sas94` |
   | `SASHINY_ODA_REGION` | e.g. `us2` (ODA) |
   | `SASHINY_VIYA_URL` / `SASHINY_SAS94_HOST` | for Viya / SAS 9.4 |
   | `SASHINY_SAS_USER`, `SASHINY_SAS_PASSWORD` | the SAS account (secret) |

3. **Runtime:** *Min processes* 1 keeps the app warm; keep *Max processes* low (1–2). Each
   process opens up to 2 SAS sessions, and ODA limits concurrent sessions.
4. **Access:** viewers as required. Keep collaborators (who can change the content) to the
   owners: anyone who can change the code can read the SAS credentials.

## Server requirements

- Python 3.12 (the manifest's constraint), and outbound access to `github.com`.
- **Java 17** (or 8+) for the app's user: ODA and SAS 9.4 connect over IOM.
- **Outbound TCP to the SAS hosts.** For ODA: port 8591 (login) **and** 8800–8999 (the
  workspace session, #177). Without the range, runs stay at "running...".
- No administrator-managed `~/.authinfo` for the content's run-as user: saspy would use it
  in place of `SASHINY_SAS_USER` / `SASHINY_SAS_PASSWORD`.

## Verify

The checklist in `docs/deploy-verification.md`: the inputs show on each tab, Run gives
`status: success`, the SAS log is from this run, a reload and second run work, and no
secret value appears in the Connect logs.
