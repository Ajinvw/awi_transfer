# Contributing

Thank you. Bug reports, phone test results, documentation and code are welcome.

## Licensing of contributions

AWI Transfer is GPL-3.0-only. **By contributing, you agree that your contribution is licensed under GPL-3.0-only**
(the same terms as the project) and that you have the right to submit it. You keep your copyright.

Every commit must carry a **Developer Certificate of Origin** sign-off (https://developercertificate.org/):

```powershell
git commit -s -m "Describe the change"
```

Do not copy code with an incompatible licence. List any new dependency and its licence in
`docs/DEPENDENCY_AUDIT.md` and `THIRD_PARTY_NOTICES.md`.

> **Note for the maintainer about a CLA.** DCO sign-off is enough for a GPL project. It does **not** let you offer
> contributors' code under other terms. If you want to keep the option of a separate commercial licence, you need a
> **Contributor Licence Agreement** (one that grants you the right to sublicense, or assigns copyright), signed
> **before** you merge any outside contribution. Have a lawyer prepare it. Without it, a different licence could
> cover only code you wrote yourself.

## Setup and checks

Create the environment as in the README, then:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

```powershell
pip install ruff
```

```powershell
ruff check .
```

```powershell
ruff format --check .
```

```powershell
.\.venv\Scripts\python.exe tools\check_release.py .
```

## Rules

- The source device is read-only. No delete, move, rename or write operations.
- No bypass of lock, trust, sandbox or permissions.
- `awi_transfer.core`, `models`, `storage` and `events` must not import Qt or Windows-only APIs.
- Engine changes need tests; data-integrity bugs need a fault-injection test.
- GUI text belongs in `resources/strings_en.json`.
- No telemetry or network calls. A change that adds one must also update `PRIVACY.md` and be discussed first.
- Database changes are new entries in `MIGRATIONS`; never edit a released one.
- Never commit real photos, serial numbers, personal paths, keys or certificates.

## Pull requests

One topic each, with a clear description of what changed and how you tested it. For device work, give the phone
model, OS version and Windows build. Follow the [Code of Conduct](CODE_OF_CONDUCT.md).

Report vulnerabilities privately: [SECURITY.md](SECURITY.md).
