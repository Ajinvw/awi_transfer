# Security policy

## Reporting a vulnerability

**Please do not open a public issue.**

1. Preferred: on GitHub, **Security → Report a vulnerability** (private vulnerability reporting).
2. Or email **vwajin@gmail.com** with the subject `SECURITY: AWI Transfer`.

Include the version, Windows version, steps to reproduce and the likely impact. **Do not send personal files,
serial numbers or private paths**; a made-up example is best.

## What to expect

This is a volunteer project. We aim to acknowledge reports within 7 days and to tell you our assessment within
30 days. These are goals, not guarantees. We will agree a disclosure date with you, fix confirmed problems in a
new release, and credit you if you wish. There is no bug bounty.

Good-faith research on your own devices and data, without accessing other people's data or disrupting services, is
welcome.

## Supported versions

| Version | Security fixes |
| --- | --- |
| Latest 1.x release | Yes |
| Anything older | No |

## Trust boundaries

- All names, metadata and file contents from a device or drive are untrusted.
- Destination names are sanitised; path traversal, alternate data streams, reserved names and symlink or junction
  escapes below the destination are rejected. These checks do not defend against another local program swapping a
  folder for a junction between check and write.
- Device content is never executed. SVG is sanitised. Image and video decoding is **not process-isolated**, and
  relies on third-party decoders (Pillow, libheif, libde265, FFmpeg).
- Adapter plugins are trusted Python code.
- Local data is not encrypted. Releases are not code-signed.

No independent security audit has been performed.
