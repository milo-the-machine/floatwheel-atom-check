# floatwheel-atom-check

A read-only settings check for the [Floatwheel Atom](https://floatwheel.co/index.php?route=product/product&product_id=9935), for you or your AI agent. It connects over Bluetooth, saves a copy of the settings it reads, and prints a short report.

**It cannot change your board.** Every message is checked against a short list of read commands, and no write command is on it. The tests prove that.

Guide with diagrams: https://al-engr.com/floatwheel-atom-setup-guide.html

## Run it

You need a computer with Bluetooth, Python 3 and [uv](https://docs.astral.sh/uv/). Tested on one Atom (ADV200, VESC 7.00, Refloat 1.3.0) from one Mac. Linux and Windows are not tested.

```bash
git clone https://github.com/milo-the-machine/floatwheel-atom-check
cd floatwheel-atom-check
uv run --with bleak python atom_check.py
```

Before you start: board on and close by, wheel stopped, nobody standing on it, and Float Control, VESC Tool and any other board app fully closed. On a Mac, allow Bluetooth for your terminal if asked.

`LOOK` means read up on it. It does not mean change it. The saved copy in `my-board/` is for comparing readings. It is **not** a restorable backup: use VESC Tool's Backup Configs for that.

Tests: `python3 -m unittest discover -s tests`

## Rules for agents

1. Use this tool only to read. Do not add a write command, and do not send commands another way.
2. Explain each `LOOK` item in plain language, with a source. Say what you do not know.
3. Suggest one change at a time. The owner decides and makes the change in their own app.
4. Before a change: the owner backs up in VESC Tool, lifts the wheel off the ground, and stays off the footpads.
5. After it: the owner closes the app, you read again, and you report whether the value stuck and whether anything else moved. Then the owner turns the board off and on, and you read once more.
6. Never suggest a firmware install, a package update or motor detection as a quick fix. A firmware install erases the ride package and all settings.
7. Never copy values to a different board. These notes are for a 22-cell Atom.
8. A person rides this. If a reading is missing or odd, stop and say so.

## Limits

- Motor settings are read only in the VESC 7.00 format. On other versions the tool stops instead of guessing.
- It does not read past faults, and it cannot judge how the board rides.
- The controller's serial number is not saved.

## Credits and license

GPL-3.0-or-later, no warranty. `vesc_7.00_motor.xml` comes from [VESC Tool](https://github.com/vedderb/vesc_tool) by Benjamin Vedder. The ride settings are decoded with the description the board itself supplies, from [Refloat](https://github.com/lukash/refloat) by Lukas Hrazky. Atom reference values: [Float Hub documentation](https://pev.dev/t/float-hub-documentation/2406) by Nico Aleman.

Not affiliated with Floatwheel. Riding is at your own risk.
