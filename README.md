# Regulatory Letter Drafting Tool

An app that drafts customer-facing regulatory compliance letters (REACH, PFAS,
latex/allergen/GMO content statements, shelf-life, site-of-manufacture, etc.)
from a plain-language prompt. It uses a library of your real example letters
as style/structure reference, pulls in authoritative device facts from
AccessGUDID/Eudamed, auto-fills your identity from your Gmail signature, and can
export a signed PDF. Runs locally by default; see [Deploying externally](#deploying-externally)
to host it somewhere reachable from other networks.

## Setup

1. **Python environment** (a `.venv` is already set up in this folder; to recreate it elsewhere):
   ```bash
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```

2. **Anthropic API key** (required for drafting):
   ```bash
   copy .env.example .env
   ```
   Then edit `.env` and set `ANTHROPIC_API_KEY=sk-ant-...`.

3. **Run the app**:
   ```bash
   .venv\Scripts\streamlit run app.py
   ```
   This opens the "Draft Letter" page. Use the sidebar to navigate to **Settings**
   and **Export & Sign**.

## Example letter library

Drop real example letters (`.docx`, `.pdf`, or `.txt`) directly into
`data/example_letters/` -- no subfolders or organization by type needed. The
app scans and parses this folder once (can take up to a minute with many
PDFs) and reuses that result for every draft after that, so normal use has
no per-draft scanning cost. After adding, removing, or editing files there,
click **🔄 Refresh example letters** in the sidebar to pick up the change --
it won't happen automatically.

Scanned/image-only PDFs (no text layer) can't be read and are skipped -- the
sidebar on the Draft Letter page will warn you if any are found so you know
they're not being used.

## Optional: Gmail signature auto-fill

On the **Settings** page, under "Sign in with Google", the app reads your
Gmail signature (via the Gmail API's `sendAs` settings, read-only scope) and
asks Claude to parse your name/title/department from it -- fields fill in
automatically as soon as you sign in.

Google requires every app to have its own registered OAuth client before it
can request Gmail data, so there's a one-time setup step before your first
sign-in (I can't do this on your behalf -- it needs your own Google account).
The Settings page walks you through it inline (create an OAuth client at
console.cloud.google.com, enable the Gmail API, add yourself as a test user,
then upload the downloaded JSON right there in the app) -- no manual file
placement needed. After that first setup, it's just "Sign in with Google" ->
consent in the browser -> fields filled in.

A `data/config/token.json` is cached after your first sign-in so you don't
need to re-authenticate every time; use "Disconnect / use a different account"
on the Settings page to sign out or switch accounts.

## Optional: signed PDF export

On the **Settings** page, choose a signature method:
- **Image**: upload a scanned signature image (png/jpg). Embedded directly
  into the docx right after "Sincerely," before conversion -- lands correctly
  regardless of letter length, rather than a fixed PDF coordinate.
- **Certificate**: upload a PKCS#12 certificate (`.pfx`/`.p12`) for a real
  cryptographic signature (via `pyhanko`). The certificate password is never
  saved to disk -- you enter it each time you sign, on the Export & Sign page.

Docx-to-PDF conversion is platform-dependent: on Windows it drives the locally
installed Microsoft Word via COM automation; everywhere else (the Docker/cloud
deployment target) it shells out to LibreOffice headless instead. Either way
the drafted `.docx` itself is a completely standard file, unaffected by which
converter produced the PDF -- open and edit it in whatever you have installed.

## Review/edit workflow

The app never edits a file in place on the server. After drafting, **download**
the `.docx` and review/edit it locally in Word (or anything else) -- anything
highlighted yellow is a placeholder the model wasn't confident about. When
you're ready, go to **Export & Sign** and **upload** that edited file to
convert it to a PDF (and sign it, if configured). This round-trip is what
makes the app work correctly from any computer, not just whichever machine
happens to be running the server.

## Known limitations

- **Eudamed integration is unofficial.** There is no public EUDAMED API; this
  app calls the same undocumented endpoint the EUDAMED website itself uses
  (reverse-engineered, documented by the `openregulatory/eudamed-api` project).
  It's wrapped defensively so a failure there never blocks drafting, but expect
  it to be the least reliable piece and to possibly need adjustment if the EU
  changes that endpoint. AccessGUDID (FDA/NLM) is the reliable primary source.
- **Gmail OAuth and certificate signing need your own credentials** -- these
  were structurally verified during development but can only be fully
  exercised with real credentials only you can provide.
- **Re-connecting Gmail from a remote deployment doesn't work yet.** The
  sign-in flow (`InstalledAppFlow.run_local_server`) opens a browser tab and
  listens on a localhost port on whichever machine runs the flow -- fine when
  that's your own laptop, but it can't complete an OAuth redirect against a
  cloud server from a different device's browser. An already-cached
  `data/config/token.json` (from signing in locally first, then deploying)
  keeps working via its refresh token; a *fresh* interactive sign-in from a
  remote browser would need a "Web application" OAuth flow instead, which
  isn't implemented.
- **The LibreOffice conversion path is untested against a real deployment.**
  It follows the standard, widely-used headless-conversion pattern, but
  couldn't be verified locally (no Docker/LibreOffice available in
  development) -- the first real test happens on the actual host.

## Deploying externally

The app can run somewhere reachable from other networks instead of only on
your own machine. Three pieces make that work:

- **`Dockerfile`** -- installs LibreOffice + Python deps for a Linux host,
  since Word/COM automation only exists on Windows. Reads `$PORT` from the
  environment (most hosts set this) and listens on `0.0.0.0`.
- **A password gate** (`core/auth.py`) -- set the `APP_PASSWORD` environment
  variable on the host to require a shared password before any page loads
  (every page checks independently, since a direct URL can otherwise skip
  past the main page). Leave it unset for local use -- no gate, no change in
  behavior.
- **A persistent volume mounted at `/app/data`** -- settings, the example
  letter library, uploaded templates/signatures/certs, and the Gmail token
  all live under `data/`. Without a persistent volume, all of that resets on
  every restart/redeploy. Most hosts charge a small amount for this (see
  below) -- there isn't a way around it for a container-based deployment.

**Suggested host: [Render](https://render.com)**, using its "Web Service from
Dockerfile" flow:
1. Push this project to a GitHub repo (Render deploys from a repo, not a
   local folder).
2. On Render: New -> Web Service -> connect the repo -> it detects the
   `Dockerfile` automatically.
3. Add a **Persistent Disk** (Render's paid Starter plan or above; a 1GB disk
   is inexpensive) mounted at `/app/data`.
4. Set environment variables: `ANTHROPIC_API_KEY`, and `APP_PASSWORD` if you
   want the login gate.
5. Deploy. Render gives you an `https://<name>.onrender.com` URL reachable
   from anywhere.
6. Once it's up, visit the deployed Settings page and redo the one-time setup
   (upload letterhead template, signature image/cert, sign in to Gmail) --
   those live on the persistent disk, so this is a one-time step, not
   per-restart.

Render isn't the only option -- Fly.io and Railway both support the same
Dockerfile + volume pattern if you'd rather compare pricing.

## Project structure

```
app.py                    # Draft Letter page (Streamlit entrypoint)
Dockerfile                 # LibreOffice + Python, for cloud deployment
.dockerignore               # keeps secrets/instance data out of the image
pages/
  1_Settings.py            # letterhead, identity, Gmail connect, signature config
  2_Export_Sign.py         # upload edited docx -> convert to PDF + sign
core/
  auth.py                    # optional shared-password gate (APP_PASSWORD)
  letter_types.py          # fixed catalog of letter types
  example_library.py       # scans data/example_letters/, picks few-shot examples
  drafter.py                # Claude calls: classify request -> structured draft
  docx_builder.py           # renders draft into .docx, yellow-highlights placeholders
  device_lookup.py          # AccessGUDID + Eudamed device fact lookup
  gmail_signature.py        # Gmail OAuth + signature parsing
  pdf_export.py              # docx->pdf conversion (Word or LibreOffice) + signing
  settings_store.py          # data/settings.json load/save
data/                        # <- mount a persistent volume here when deployed
  example_letters/          # drop your example letters here
  templates/                 # uploaded letterhead docx
  generated/                 # drafted docx + generated/signed/ PDFs
  settings.json               # persisted settings (created on first save)
  config/
    credentials.json            # your Google OAuth client (you provide this)
    token.json                   # cached Gmail auth token (created after first connect)
```
