# Troubleshooting

| Symptom | What to do |
| --- | --- |
| iPhone shows in Explorer but not in the app | Use version 0.3.0 or later (0.2.0 could not read real phones) |
| "The iPhone shows no photos" | Unlock it, tap Allow or Trust, keep it unlocked, press F5 |
| Saved phone location "not connected" | Connect and unlock the phone. If you renamed the phone, add the location again |
| Pendrive not listed | Check that File Explorer opens it, unlock it if encrypted, press F5. The Windows drive is never listed |
| "Destination is inside the folder being copied" | Choose a destination on the PC, outside the pendrive folder |
| SmartScreen blocks the installer | The build is unsigned; see "Install on a PC" in the README |
| Phone not listed | Use a data cable, try another port, unlock the phone, press F5 |
| Android: "action needed" | Choose **File transfer** in the USB notification |
| iPhone: "action needed" | Tap **Trust**; install **Apple Devices** from the Microsoft Store; close Windows Photos import |
| "Phone support could not be loaded" | `comtypes` is missing; reinstall from `requirements-lock.txt` |
| Photos missing on iPhone | Download originals from iCloud to the phone first |
| Size mismatch on iPhone media | Settings → Photos → Transfer to Mac or PC → **Keep Originals** |
| Job "Interrupted" | Reconnect, unlock, then Resume |
| "Destination changed (needs recheck)" | A copied file was edited, moved or deleted. Use **Retry failed** to copy it again |
| "Source changed" | The file changed on the phone. **Retry failed** copies the new version |
| "Already running in another window" | Close the other AWI Transfer window |
| Many tiny files are slow | Each file is flushed to disk and journalled separately for crash safety |

Diagnostics: **Settings → Export diagnostics** shows exactly what will be saved. Redaction is pattern-based, so
review the preview before sharing.
