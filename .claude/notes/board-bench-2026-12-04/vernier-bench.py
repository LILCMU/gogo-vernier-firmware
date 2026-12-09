"""Vernier co-MCU bench: flash the C3, connect slot 0 from the GoGo, stream STREAM_S seconds (default 60).

usage: [C3_PORT=…] [GOGO_SN=…] [STREAM_S=…] [ESPTOOL=…] python3 vernier-bench.py <label> <factory.bin> [--no-log]
Defaults: board B (HID D83BDA4475E8) with its C3 on /dev/cu.usbmodem1401. Slot state changes print live.
"""
import os, struct, subprocess, sys, threading, time

import hid
import serial

ESPTOOL = os.path.expanduser(os.environ.get("ESPTOOL", "~/.platformio-pioarduino/penv/bin/esptool"))
C3_PORT = os.environ.get("C3_PORT", "/dev/cu.usbmodem1401")
GOGO_SN = os.environ.get("GOGO_SN", "D83BDA4475E8")
VID, PID, RAWHID = 0x0461, 0x0020, 0xFF00
SLOT_REPORT, VALUES_REPORT = 23, 25
SUBSCRIBE, CONNECT, FORGET = 5, 6, 7
STREAM_S = int(os.environ.get("STREAM_S", "60"))

label, image = sys.argv[1], sys.argv[2]
log, stop = [], threading.Event()


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip().splitlines()[-2:]


print(f"[{label}] flash", run([ESPTOOL, "--port", C3_PORT, "--before", "usb-reset", "--after", "hard-reset", "write-flash", "0x0", image]))
time.sleep(2)


def capture():
    s = serial.Serial()
    s.port, s.baudrate, s.timeout, s.dtr, s.rts = C3_PORT, 115200, 0.2, False, False
    for _ in range(20):
        try:
            s.open()
            break
        except serial.SerialException:
            time.sleep(0.5)
    t0 = time.time()
    buf = b""
    while not stop.is_set():
        try:
            buf += s.read(1024)
        except serial.SerialException:
            time.sleep(0.2)
            continue
        *lines, buf = buf.split(b"\n")
        log.extend((time.time() - t0, l.decode("utf-8", "replace").rstrip()) for l in lines)
    s.close()


if "--no-log" not in sys.argv:
    threading.Thread(target=capture, daemon=True).start()
time.sleep(20)  # the GoGo re-handshakes a vernier that rebooted

info = next(d for d in hid.enumerate(VID, PID) if d["serial_number"] == GOGO_SN and d["usage_page"] == RAWHID)
dev = hid.device()
dev.open_path(info["path"])
dev.set_nonblocking(1)


def send(*b):
    dev.write([0, 20, *b] + [0] * (61 - len(b)))


send(SUBSCRIBE, 0, 1)
t_connect = time.time()
send(CONNECT, 0)
connected_at, last_sub, slot, values, prev = None, time.time(), {}, [], {}
while time.time() - (connected_at or t_connect) < (STREAM_S if connected_at else 30):
    if time.time() - last_sub > 3:
        send(SUBSCRIBE, 0, 0)
        last_sub = time.time()
    r = dev.read(64)
    if not r:
        time.sleep(0.005)
        continue
    if r[0] == SLOT_REPORT and r[1] == 0:
        slot = dict(connected=r[2] & 1, state=r[5], battery=r[6], rssi=struct.unpack("b", bytes([r[7]]))[0],
                    period=r[8], fields=r[9], name=bytes(r[11:43]).split(b"\0")[0].decode(errors="replace"))
        if (slot["connected"], slot["state"]) != (prev.get("connected"), prev.get("state")):
            print(f"[{label}] t={time.time() - t_connect:6.1f} s slot connected={slot['connected']} state={slot['state']} {slot['name']}", flush=True)
        prev = slot
        if slot["connected"] and not connected_at:
            connected_at = time.time()
    elif r[0] == VALUES_REPORT and r[1] == 0 and r[3] == 0 and r[4]:
        values.append((time.time(), struct.unpack("<f", bytes(r[5:9]))[0]))

print(f"[{label}] slot 0: {slot}")
print(f"[{label}] connect -> connected: {round(connected_at - t_connect, 2) if connected_at else 'never'} s")
if len(values) > 1:
    gaps = [b[0] - a[0] for a, b in zip(values, values[1:])]
    print(f"[{label}] values reports: {len(values)} in {values[-1][0] - values[0][0]:.1f} s; gap min/median/max "
          f"{min(gaps):.2f}/{sorted(gaps)[len(gaps) // 2]:.2f}/{max(gaps):.2f} s; first/last field 0: {values[0][1]:.3f} / {values[-1][1]:.3f}")
else:
    print(f"[{label}] values reports: {len(values)}")
send(FORGET, 0)
time.sleep(2)
dev.close()
stop.set()
time.sleep(0.5)
keys = ("E (", "W (", "[E]", "[W]", "rror", "anic", "Guru", "MTU", "mtu", "onnect", "stack", "heap", "lost", "HELLO", "ACK")
with open(f"{os.path.dirname(os.path.abspath(__file__))}/c3-log-{label}.txt", "w") as f:
    f.writelines(f"{t:8.3f} {l}\n" for t, l in log)
print(f"[{label}] C3 log: {len(log)} lines; notable:")
for t, l in log:
    if any(k in l for k in keys):
        print(f"  {t:7.2f} {l[:180]}")
