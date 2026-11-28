# AWI Transfer {VERSION} — ready-to-share folder

**This folder is generated. Do not edit it.** Edit in your working folder, then run
`.venv\Scripts\python.exe tools\export_public.py` there.

| Folder | Use |
| --- | --- |
| `repo\` | Push this to GitHub. Nothing else in this folder belongs in git |
| `release\v{VERSION}\` | Files for a GitHub Release (if you publish by hand). Never commit them |
| `website\` | Website texts. The privacy policy is a **draft** |
| `AUDIT-REPORT.md` | **Read first:** what was tested, and what must be done before publishing executables |

## 1. Once: set your repository address

Repository: **https://github.com/{REPOSITORY}** (already filled into the links).

It already has commits. `push-to-github.cmd` keeps that history and adds one commit on top. Files with the same
name, including `LICENSE` and `README.md`, are **replaced**. On 2026-11-28 the repository was public and marked
**GPL-2.0**; the push replaces that licence file with **GPL-3.0**, the licence chosen for this project. Afterwards,
check that GitHub shows GPL-3.0, and edit the repository's "About" text so that it does not promise more than
README does (for example, iPhone documents are not supported).

## 2. Once: choose the email shown on commits

Git records an email address in every public commit. To avoid showing a personal one, copy your "noreply" address
from GitHub → Settings → Emails (also consider "Block command line pushes that expose my email"). Then run this,
with your address, to set it for all your repositories:

```powershell
git config --global user.email "12345+yourname@users.noreply.github.com"
```

Commits already on GitHub keep whatever address they were made with.

(The project's contact address in the documents is separate and is already filled in.)

## 3. Push

Double-click `push-to-github.cmd`. It shows what will be committed and asks you to type **YES** before it commits
and pushes. Nothing happens without that. It does not create a tag or a release.

## 4. Release

When the **CI** check on GitHub is green, in the `repo` folder:

```powershell
git tag -a v{VERSION} -m "AWI Transfer {VERSION}"
```

```powershell
git push origin v{VERSION}
```

The workflow builds everything and creates a **draft** release. Test its installer, follow
`repo\docs\RELEASING.md`, then press **Publish release** yourself.

## 5. Website

Follow `website\integration.md`.
