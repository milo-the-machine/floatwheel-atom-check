#!/usr/bin/env python3
"""Read-only settings check for a Floatwheel Atom (or another VESC board) over Bluetooth.

    uv run --with bleak python atom_check.py            read the board, save a copy, print the report
    python3 atom_check.py --from my-board/<folder>      print the report again from a saved copy

It cannot change a setting: every message must be on READ_ONLY below, and no write command is.
Copyright (C) 2026 J&M Labs. GPL-3.0-or-later. No warranty.
"""
import asyncio, datetime, json, pathlib, struct, sys, time, xml.etree.ElementTree as ET, zlib

SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
HERE = pathlib.Path(__file__).parent
MOTOR_SIGNATURE_700 = 1470992211

# First byte = VESC command. These only ask the board for information.
FW_VERSION, GET_VALUES, GET_MOTOR, GET_CUSTOM_XML, GET_CUSTOM, FW_INFO = 0, 4, 14, 92, 93, 157
READ_ONLY = {FW_VERSION, GET_VALUES, GET_MOTOR, GET_CUSTOM_XML, GET_CUSTOM, FW_INFO}


def crc16(data):
    c = 0
    for x in data:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def frame(payload):
    if not payload or payload[0] not in READ_ONLY:
        raise PermissionError("not a read-only command")
    head = bytes([2, len(payload)]) if len(payload) < 256 else b"\x03" + struct.pack(">H", len(payload))
    return head + payload + struct.pack(">H", crc16(payload)) + b"\x03"


class Link:
    def __init__(self, client):
        self.c, self.buf, self.q = client, bytearray(), asyncio.Queue()

    def on_data(self, _, data):
        self.buf += data
        while self.buf:
            kind = self.buf[0]
            if kind not in (2, 3, 4):
                self.buf.pop(0); continue
            n = kind - 1
            if len(self.buf) < 1 + n:
                return
            size = int.from_bytes(self.buf[1:1 + n], "big"); end = 1 + n + size + 3
            if not 0 < size <= 20000:
                self.buf.pop(0); continue
            if len(self.buf) < end:
                return
            p = bytes(self.buf[1 + n:1 + n + size]); crc = int.from_bytes(self.buf[1 + n + size:3 + n + size], "big")
            if self.buf[end - 1] == 3 and crc == crc16(p):
                self.q.put_nowait(p); del self.buf[:end]
            else:
                self.buf.pop(0)

    async def ask(self, payload, tries=3, timeout=8):
        f = frame(payload)
        for _ in range(tries):
            self.buf.clear()
            while not self.q.empty():
                self.q.get_nowait()
            for i in range(0, len(f), 20):
                await self.c.write_gatt_char(RX, f[i:i + 20], response=False)
            stop = time.time() + timeout
            while time.time() < stop:
                try:
                    r = await asyncio.wait_for(self.q.get(), stop - time.time())
                except asyncio.TimeoutError:
                    break
                if r[0] == payload[0]:
                    return r
        return None


async def read_board(root):
    from bleak import BleakClient, BleakScanner
    dev = await BleakScanner.find_device_by_filter(
        lambda d, a: SERVICE in [u.lower() for u in a.service_uuids], timeout=20)
    if not dev:
        sys.exit("No board found. Turn it on, bring it close, and close Float Control, VESC Tool and any other board app.")
    async with BleakClient(dev, timeout=25) as c:
        l = Link(c); await c.start_notify(TX, l.on_data); await asyncio.sleep(0.5)
        fw = await l.ask(bytes([FW_VERSION])); motor = await l.ask(bytes([GET_MOTOR])); vals = await l.ask(bytes([GET_VALUES]))
        if not (fw and motor and vals):
            sys.exit("The board stopped answering. Nothing was changed. Try again closer to it.")
        info = await l.ask(bytes([FW_INFO]), tries=1, timeout=4)
        ride = await l.ask(bytes([GET_CUSTOM, 0]), tries=2, timeout=5)
        xml, total = bytearray(), None
        while ride and (total is None or len(xml) < total):
            want = 400 if total is None else min(400, total - len(xml))
            r = await l.ask(bytes([GET_CUSTOM_XML, 0]) + struct.pack(">ii", want, len(xml)))
            if not r or len(r) <= 10:
                break
            total, at = struct.unpack(">ii", r[2:10])
            if at != len(xml):
                break
            xml += r[10:]
    out = pathlib.Path(root) / datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S"); out.mkdir(parents=True)
    # The full version reply holds the controller's serial number, so only these fields are kept.
    meta = {"firmware": f"{fw[1]}.{fw[2]:02d}", "controller": fw[3:fw.index(0, 3)].decode(errors="replace"),
            "commit": info[4:].split(b"\0")[0].decode(errors="replace") if info else "not reported",
            "volts": struct.unpack(">h", vals[27:29])[0] / 10, "fault": vals[53]}
    (out / "info.json").write_text(json.dumps(meta, indent=1)); (out / "motor.bin").write_bytes(motor)
    if ride and total and len(xml) == total:
        (out / "ride.bin").write_bytes(ride); (out / "ride_schema.xml").write_bytes(zlib.decompress(bytes(xml[4:])))
    return out


def f32(b):
    v = int.from_bytes(b, "big"); e, m = (v >> 23) & 255, v & 0x7FFFFF
    return 0.0 if not e and not m else (-1 if v >> 31 else 1) * (m / 16777216 + 0.5) * 2.0 ** (e - 126)


def decode(root, data):
    """Fields come in SerOrder. Every byte must be used, or the schema is the wrong one."""
    params, i, out = {p.tag: p for p in root.find("Params")}, 0, {}
    for key in (x.text for x in root.find("SerOrder")):
        p = params[key]; kind = int(p.findtext("type"))
        if kind in (4, 5, 6):
            v = data[i]; i += 1
            names = [x.text for x in p.findall("enumNames")]
            v = bool(v) if kind == 5 else names[v] if kind == 4 and v < len(names) else v
        elif kind == 3:
            end = data.index(0, i); v = data[i:end].decode(); i = end + 1
        else:
            tx = int(p.findtext("vTx")); n, signed = {1: (1, 0), 2: (1, 1), 3: (2, 0), 4: (2, 1), 5: (4, 0), 6: (4, 1), 7: (2, 1), 8: (4, 1), 9: (4, 1)}[tx]
            raw = data[i:i + n]; i += n
            v = f32(raw) if tx == 9 else int.from_bytes(raw, "big", signed=bool(signed))
            if tx in (7, 8):
                v /= float(p.findtext("vTxDoubleScale") or 1)
        out[key] = round(v, 6) if isinstance(v, float) else v
    if i != len(data):
        raise ValueError("settings do not match this schema")
    return out


def report(folder):
    folder = pathlib.Path(folder); info = json.loads((folder / "info.json").read_text()); m = (folder / "motor.bin").read_bytes()
    print(f"\n{info['controller']}, VESC {info['firmware']}, source commit {info['commit'][:12]}, {info['volts']} V, active fault {info['fault']}")
    print(f"Saved in {folder}\n")
    if int.from_bytes(m[1:5], "big") != MOTOR_SIGNATURE_700:
        sys.exit("This board's motor settings are not in the VESC 7.00 format, so this tool will not guess at them.")
    s = decode(ET.parse(HERE / "vesc_7.00_motor.xml").getroot(), m[5:]); atom = info["controller"] == "ADV200" and s["si_battery_cells"] == 22
    rows = []
    add = lambda ok, name, val, why: rows.append(("ok  " if ok else "LOOK" if ok is False else "info", name, val, why))
    pct = s["l_erpm_start"] * 100
    add(pct >= 80, "ERPM Limit Start", f"{pct:.0f}%", "Float Hub uses 90% on the Atom. Low values fade motor current as speed rises.")
    add(s["foc_short_ls_on_zero_duty"], "Short Low-Side FETs on Zero Duty", "on" if s["foc_short_ls_on_zero_duty"] else "off", "Float Hub turns this on for the Atom.")
    add(None, "Battery Current Max Regen", f"{s['l_in_current_min']:g} A", "Float Hub caps a 1P pack at -35 A; Floatwheel has shown -40 A.")
    add(None, "Battery cells", s["si_battery_cells"], "An Atom has 22.")
    full = s["si_battery_cells"] * 4.2
    add(None, "Maximum Input Voltage", f"{s['l_max_vin']:g} V", f"Full charge is {full:.1f} V, so {s['l_max_vin'] - full:.1f} V of room before the motor cuts.")
    if (folder / "ride.bin").exists():
        r = decode(ET.parse(folder / "ride_schema.xml").getroot(), (folder / "ride.bin").read_bytes()[6:])
        if "braketilt_strength" in r:
            add(None, "Brake Tilt Strength", f"{r['braketilt_strength']:g}", "Refloat's default is 0. Higher lifts the nose more under braking.")
            hv = r["tiltback_hv"] * (s["si_battery_cells"] if r["tiltback_hv"] < 10 else 1)
            add(hv + 1 < s["l_max_vin"], "High Voltage Threshold", f"{hv:.1f} V", f"Pushback starts after 0.5 s here, or at once at {hv + 1:.1f} V. The motor cuts at {s['l_max_vin']:g} V.")
            add(None, "Beeper", "on" if r["is_beeper_enabled"] else "off", "Off means no beeped warnings.")
    else:
        print("No ride-package settings could be read, so only motor settings are shown.\n")
    for flag, name, val, why in rows:
        print(f"{flag}  {name}: {val}\n      {why}")
    if not atom:
        print("\nThis does not look like an Atom (ADV200, 22 cells). Do not copy Atom values to it.")
    print("\nNothing on the board was changed. LOOK means read up on it, not change it blindly.")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--from":
        report(sys.argv[2])
    elif len(sys.argv) == 1:
        report(asyncio.run(read_board("my-board")))
    else:
        sys.exit(__doc__)
