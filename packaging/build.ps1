# Build the standalone app, and the installer if Inno Setup is available.
# Requires PyInstaller in the project venv.  Optional signing: set AWI_SIGN_THUMBPRINT.
param([switch]$ExcludeHeif)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$env:PYTHONPATH = Join-Path $root "src"
$env:AWI_EXCLUDE_HEIF = if ($ExcludeHeif) { "1" } else { "0" }
Set-Location $root

function Assert-Success { if ($LASTEXITCODE -ne 0) { throw "Step failed with exit code $LASTEXITCODE" } }

function Invoke-Signing($file) {
    if ($env:AWI_SIGN_THUMBPRINT) {
        & signtool sign /sha1 $env:AWI_SIGN_THUMBPRINT /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $file
        Assert-Success
    }
}

$version = (Select-String -Path src\awi_transfer\__init__.py -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
& $python -m pytest -q; Assert-Success
& $python -c "import awi_transfer.adapters.wpd.com"; Assert-Success   # generate COM wrappers
& $python packaging\make_icon.py; Assert-Success
& $python -m PyInstaller --noconfirm --clean packaging\awi_transfer.spec; Assert-Success
Invoke-Signing "dist\AWITransfer\AWITransfer.exe"
& $python packaging\make_sbom.py dist\AWITransfer\sbom.cdx.json; Assert-Success
& $python packaging\collect_licenses.py dist\AWITransfer\licenses; Assert-Success

# Prove the frozen build works before packaging it.
$report = Join-Path $root "dist\self-test.json"
$test = Start-Process "dist\AWITransfer\AWITransfer.exe" -ArgumentList "--self-test", "`"$report`"" -PassThru -Wait
Get-Content $report
if ($test.ExitCode -ne 0) { throw "The packaged app failed its self-test." }

$zip = "dist\AWITransfer-$version-portable.zip"
Compress-Archive -Path "dist\AWITransfer" -DestinationPath $zip -Force

$iscc = @(
    (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source,
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if ($iscc) {
    & $iscc "/DAppVersion=$version" packaging\installer.iss; Assert-Success
    $setup = "dist\AWITransferSetup-$version.exe"
    Move-Item -Force dist\AWITransferSetup.exe $setup
    Invoke-Signing $setup
    $sums = foreach ($file in $setup, $zip) {
        "{0}  {1}" -f (Get-FileHash $file -Algorithm SHA256).Hash.ToLower(), (Split-Path $file -Leaf)
    }
    $sums | Out-File -Encoding ascii dist\SHA256SUMS.txt
    Write-Host "Installer: $setup"; $sums
} else {
    Write-Host "Standalone app: dist\AWITransfer. Install Inno Setup (iscc.exe on PATH) to build the installer."
}
