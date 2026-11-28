@echo off
rem Commit and push the repo folder. Nothing is committed or pushed until you type YES.
rem Existing history on GitHub is kept: this script never force-pushes.
setlocal
set "REPOSITORY={REPOSITORY}"
if "%REPOSITORY%"=="USERNAME/REPOSITORY" (
  echo Set github_repository in release.config.json in your working folder, run the export again, then retry.
  pause
  exit /b 1
)
where git >nul 2>nul || (echo Git is not installed. & pause & exit /b 1)
cd /d "%~dp0repo" || exit /b 1

if not exist ".git" git init -q -b main || goto :failed
git remote get-url origin >nul 2>nul || git remote add origin "https://github.com/%REPOSITORY%.git"

echo Reading what is already on GitHub...
git fetch -q origin || goto :failed
git rev-parse -q --verify refs/remotes/origin/main >nul 2>nul
if errorlevel 1 goto :stage
git rev-parse -q --verify HEAD >nul 2>nul
if errorlevel 1 goto :adopt
git merge-base --is-ancestor refs/remotes/origin/main HEAD
if errorlevel 1 (
  echo GitHub has changes that this folder does not have, for example an edit made on the website.
  echo Nothing was committed or pushed. Copy that change into your working folder, export again,
  echo then delete the repo\.git folder and run this script again.
  pause
  exit /b 1
)
goto :stage

:adopt
rem First run: continue from the history on GitHub. Only git's pointers move; no file here is changed.
git reset -q refs/remotes/origin/main || goto :failed

:stage
git add -A || goto :failed
echo.
echo === Changes that will be committed (A added, M replaced, D deleted from GitHub) ===
git status --short
echo.
echo Repository: https://github.com/%REPOSITORY%
echo Commit author name and email. The email will be PUBLIC:
git config user.name
git config user.email
git config user.email | findstr /i /c:"@users.noreply.github.com" >nul
if errorlevel 1 (
  echo.
  echo WARNING: this is not a GitHub "noreply" address. To keep your email private, answer anything but YES,
  echo then follow step 2 in START-HERE.md.
)
echo.
echo Pushing makes these files visible to everyone who can see the repository.
set "ANSWER="
set /p ANSWER=Type YES to commit and push:
if not "%ANSWER%"=="YES" (
  echo Nothing was committed or pushed.
  pause
  exit /b 0
)
git diff --cached --quiet
if errorlevel 1 git commit -q -s -m "AWI Transfer {VERSION}" || goto :failed
git push -u origin main || goto :failed
echo Done. Check the CI result on GitHub before tagging a release.
pause
exit /b 0

:failed
echo A git step failed. Read the message above. Nothing was force-pushed.
pause
exit /b 1
