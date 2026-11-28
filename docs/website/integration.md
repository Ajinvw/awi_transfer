# Adding AWI Transfer to your website

Host the files on **GitHub Releases** and link to them. Do not copy the executables onto your website: you would
then have to keep matching checksums, licences and source code available there too.

## Download buttons

The "latest release" page always points at the newest published, non-pre-release version:

```html
<a href="https://github.com/Ajinvw/awi_transfer/releases/latest">Download AWI Transfer for Windows</a>
<a href="https://github.com/Ajinvw/awi_transfer">Source code (GPL-3.0)</a>
```

A direct file link includes the version, so update it with each release:

```html
<a href="https://github.com/Ajinvw/awi_transfer/releases/download/v1.0.0/AWITransferSetup-1.0.0.exe">
  Download version 1.0.0 (installer)
</a>
```

## Put this next to the button

> Windows 10/11, 64-bit. Free and open source (GPL-3.0), provided without warranty. The installer is not
> code-signed, so Windows may warn you. Verify the download with SHA256SUMS.txt. Copy-only tool, not a full phone
> backup. [Licence] · [Privacy] · [Disclaimer] · [Source code]

## Also publish

- The download disclaimer from `DISCLAIMER.md`.
- Your reviewed website privacy policy (`privacy-policy.md` in this folder is only a draft), and the app's
  `PRIVACY.md`.
- Screenshots: `docs/images/`.

## Do not claim

"Full iPhone backup", "works with all phones", "secure", "verified on Android", or any support that
`docs/supported-devices.md` does not show. Do not use Apple, Android or Microsoft logos without permission, or
suggest their endorsement.
