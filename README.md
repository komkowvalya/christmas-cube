# Christmas Cube 🎁

A small Blender extension for Christmas 2026.
**Triple-click the default cube** and it unfolds like a cardboard box: a present pops out and one of 12 random greetings appears.

![Triple-click the default cube](docs/preview.gif)

## Install

1. Download **[christmas_cube.zip](https://github.com/komkowvalya/christmas-cube/releases/latest/download/christmas_cube.zip)** from the latest release.
2. Drag the zip into a Blender window,
   or use **Edit › Preferences › Get Extensions › Install from Disk**.

Requires Blender 4.2 or newer.

## Use

- In **Object Mode**, triple-click the default cube.
- To bring the cube back, triple-click the gift, or use **Object › Re-wrap Christmas Cube**.
- To remove the extension: **Preferences › Get Extensions › Christmas Cube › Uninstall**.

## Is it safe?

No TISAX certification. But you don't have to take our word for it, the whole extension is one readable file: [`__init__.py`](__init__.py).

- No network access, no downloads, no telemetry.
- Never writes, saves or deletes files.
- Runs no shell commands, no `exec` or `eval`.
- Asks Blender for no permissions.
- The cube is only hidden, never deleted.

Check that your download is the original:

```
SHA-256  250e21975e80f4a98b7f90898598c11c8b6349b671238db9169fd8003058df69
```

- Mac: `shasum -a 256 christmas_cube.zip`
- Windows: `certutil -hashfile christmas_cube.zip SHA256`

## Greetings

- Wish your renders to be finished before Christmas.
- Merry Christmas_final_v12_APPROVED.blend
- May your GPU be as warm as your family evenings.
- Ho Ho Ho! May your normals never flip.
- May your Christmas dinner be the only thing baked overnight.
- May your resources be packed automatically.
- Please don't delete the default cube.
- May your Christmas be merry and your topology clean.
- Eat, drink, blender!
- This year you cooked! Time for a Christmas dinner!
- No emails. No meetings.
- May your unwraps not be in Blender only!

Merry Christmas from Aufeer team!

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
