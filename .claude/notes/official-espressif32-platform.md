# Moving the build to PlatformIO's official espressif32 platform

Moves the build from pioarduino `55.03.38-1` to PlatformIO's `espressif32 @ 9.0.0`, from v2.3.0 plus the reconnect fixes. The knowledge side is in `.claude/knowledges/d2pio-debug-findings.md` ("Build / platform").

This is the platform bump the old pin comment asked to be re-benched with a real sensor: Arduino-ESP32 3.3.8 → 4.0.0, ESP-IDF 5.5.4 → 6.1.1, and a new set of BT controller blobs. The bench is under "Board bench (2026-12-04)"; what it did not cover is under "Untested".

## Decisions (2026-12-03)

| Decision | Why | Turned down |
|---|---|---|
| Move to PlatformIO's `espressif32 @ 9.0.0`, pinned exactly | PlatformIO supports Arduino-ESP32 4.0.0 again (release v9.0.0, 2026-11-30); the old pin's comment asked for a deliberate, re-benched bump | pioarduino `61.04.00` final (same core and libs, one URL); a range such as `~9.0.0` (a BT blob change would arrive untested) |
| No board override | The platform's `esp32-c3-devkitm-1` JSON equals pioarduino `55.03.38`'s (4 MB, qio flash mode, 80 MHz, `ARDUINO_ESP32C3_DEV`) except an `arduino.ldscript` key that only names the default; `ARDUINO_USB_MODE=1` and `ARDUINO_USB_CDC_ON_BOOT=1` come from `build_flags` | A project `boards/` JSON |
| Pin `h2zero/NimBLE-Arduino @ 2.6.0` in `lib_deps` | 2.6.0 (2026-11-27) is the first release whose notes say "Build with Arduino 4.x". The `55.03.38-1` baseline already resolved 2.6.0 from `^2.0.0`, so the BLE host sources are the same on both sides. `lib/GoGoVernier/library.json` still says `^2.0.0`, which a cached 2.5.x would satisfy and fail on | Raising `^2.0.0` in the submodule (needs a submodule commit); leaving the range alone |
| `build_unflags = -DCORE_DEBUG_LEVEL=0 -Wall -Wextra` | The Arduino build script appends `CORE_DEBUG_LEVEL=0` after `build_flags` (the env's own `ARDUHAL_LOG_LEVEL_*` would be a redefinition, and the debug env would lose its level) and adds `-Wall -Wextra` as plain `CCFLAGS`. The compile line of `src/main.cpp` shows neither afterwards | Keeping them |
| `lib_archive = no` | Matches what pioarduino forced, so the libraries link as objects as before | PlatformIO's default (archives) |
| Drop `board_build.arduino.upstream_packages` | The platform reads no such key | Keeping it |
| `combine-firmware.py` runs `tool-esptool/esptool` as a program, keeps its `CPPDEFINES` loop skipping string entries, and stops the build when `merge-bin` fails | `tool-esptool` is a native binary, not the importable `tool-esptoolpy`; the platform's build script leaves two empty `''` entries in `CPPDEFINES` (checked on release and debug), and `''[0]` raises `IndexError`; the old script ignored a failed merge | Installing esptool into PlatformIO's Python; deriving the path from `$OBJCOPY` (the `join(get_package_dir("tool-esptool"), "esptool")` form is the one the GoGo Board 7 script uses) |
| No change in `lib/GoGoVernier` | It built unchanged on Arduino 4.0.0 / IDF 6.1.1 with zero warnings. Its README still says the platform is "pioarduino fork pinned by the consuming vernier-firmware" and should be updated in the submodule's own repo | A submodule branch for a README line |

## Evidence

Baseline: `55.03.38-1` built in an isolated core (`PLATFORMIO_CORE_DIR`), same commit, clean `.pio`. Official: shared core, clean `.pio`.

| Env | RAM (bytes) before → after | Flash (bytes) before → after | Warnings |
|---|---|---|---|
| release | 24780 → 25884 (+1104) | 611247 → 627101 (+15854) | 0 → 0 |
| pre-release | 24780 → 25884 (+1104) | 611303 → 627165 (+15862) | 0 → 0 |
| debug | 24868 → 26108 (+1240) | 703587 → 720441 (+16854) | 0 → 0 |

`pio check -e check_medium_or_high_defects`: 5 high on both (cppcheck cannot expand `ARDUINOJSON_BEGIN_PUBLIC_NAMESPACE` in
ArduinoJson's `preprocessor.hpp`, in `.pio/libdeps`). `pio check -e release --skip-packages --severity=low`: no defects on both.

Images: the app descriptor holds the IDF version (`v5.5.4` before, `v6.1.1-dirty` after) and the lib-builder commit as its version
field (`14a0af9` before, `1088015` after); the Arduino version string sits elsewhere in the image (`3.3.8` before, `4.0.0` after).
Partition table byte-identical; the bootloader differs (IDF); image header is DIO, 80 MHz, 4 MB on both; `release` app 643504 →
658976 B, factory 709040 → 724512 B.

Compile line of `src/main.cpp` (release and debug): the same except new defines from the platform and IDF 6 (`ARDUINO_RUNNING_CORE=1`,
`ARDUINO_EVENT_RUNNING_CORE=1`, `ARDUINO_USB_{MSC,DFU}_ON_BOOT=0`, `MBEDTLS_MAJOR_VERSION=4`, `ESP_PSA_ITS_AVAILABLE`, cJSON limits,
`IDF_VER`, `ESP_MDNS_VERSION_NUMBER`), removed defines (`MD5_ENABLED=1`, `SERIAL_FLASHER_BOOT_HOLD_TIME_MS`,
`SERIAL_FLASHER_RESET_HOLD_TIME_MS`, `TF_LITE_STATIC_MEMORY`), `-std=gnu++26` replacing `-std=gnu++2b` (the `-std=gnu++2a` after it
wins in both, so the firmware has always built as C++20 whatever `-std=gnu++17` in `platformio.ini` says), `-mtune=esp-base`, and a
few `-Wno-*`. Link line: six new `--wrap` flags (`esp_panic_handler`, `esp_bt_mem_release`, `esp_bt_controller_mem_release`, and
three `esp_matter_mem_*`), and `--orphan-handling` changed from `warn` to `error`.

NimBLE-Arduino 2.6.0 is the same on both sides, but its host is configured from the libs' `sdkconfig.h`, and preprocessing `ble_gap.c` on both shows changed values (listed under "Host" in the knowledge file's BLE bench). `MYNEWT_VAL_BLE_EXT_ADV` stays 0 and both ELFs link only `ble_gap_disc` / `ble_gap_connect`. `bleInUse()` is a strong symbol in the new ELF, so Arduino 4.0.0's `initArduino()` does not release BLE memory.

## Board bench (2026-12-04)

Board B (GoGo 7, HID `D83BDA4475E8`, GoGo firmware major 4) as the host, its C3 flashed over the C3's own USB, the sensor GDX-ACC
`0H4008J2`. One script for every image (`board-bench-2026-12-04/vernier-bench.py`): flash a factory image, wait 20 s, then the GoGo
subscribes to the Vernier HID reports, presses Connect on slot 0, streams 60 s, and Forgets the slot. Outputs are next to it.

| Image | Connect to connected | Values reports in 60 s | C3 log |
|---|---|---|---|
| develop (`55.03.38-1`), debug | 7.16 s | 60, gaps 0.80/1.05/1.09 s | MTU 247, no errors beyond the empty-NVS ones |
| PR at `5872056`, debug | never | 0 | Load access fault at the first BLE init, reboots (`c3-panic-pr6-before-fix.txt`) |
| PR with `6835ef3`, debug | 7.02 s | 61, gaps 0.79/1.05/1.08 s | same lines as develop |
| PR with `6835ef3`, debug, USB console not opened | 6.98 s | 60 | (not read) |
| PR with `6835ef3`, release | 7.12 s | 60 | (logs off) |

The panic: `setup()` closed `stdout`/`stderr` with `fclose`, and NimBLE-Arduino's `NIMBLE_LOGx` (`console_printf`, debug env) then
took the closed FILE's deleted lock (`_vfprintf_r` → `__retarget_lock_acquire_recursive` → `xQueueSemaphoreTake`). `6835ef3`
sends both to `/dev/null` with `freopen` instead. On every fixed image the GoGo received 60–61 values reports at develop's
cadence; no frame loss showed.

Stack headroom, from scratch debug images of develop and of this branch (`6168fda`) with `hwm-probe-patch.py` applied to `loop()`
(logs `uxTaskGetSystemState`'s high-water marks every 5 s; never committed), the same bench run: the lowest free stack per task
from boot to 85 s (connect and streaming; the Forget and disconnect at about 87 s come after the last sample) is in
`hwm-min-develop.txt` and `hwm-min-pr.txt`. `nimble_host` has 3064 B free of 5120 on develop and 2028 B free of 4096 here, the same
~2060 B used; every other task is within 340 B of develop.

## Link loss (2026-12-04, office bench)

Board A (GoGo 7, HID `206EF1B46320`) as the host this time, its C3 (`48:F6:EE:27:FF:E4`, which ran Tasmota before) flashed over
its own USB; the same GDX-ACC `0H4008J2`. A C3 flashed over USB does not tell the GoGo, so board A stayed locked to Tasmota and
passed no Vernier traffic until HID `CMD_COMCU_RESET` (category 0, cmd 101) re-ran the co-MCU auto-detect, which then
reported Vernier. `board-bench-2026-12-04/link-loss.py` runs `vernier-bench.py` with `STREAM_S=130` and puts up a dialog telling the
owner to switch the sensor off 15 s after the first connect and on 25 s later. The owner switched it each time.

| Image | Connect | Link lost (slot freed) | Back after the ON cue | Values reports in 130 s | C3 log |
|---|---|---|---|---|---|
| develop (`55.03.38-1`), debug | 7.0 s | 18 s after the OFF cue | 4.7 s, slot `GDX-ACC 0H4008J2` | 116, longest gap 15.6 s | 1 failed attempt (2 s backoff), then connected |
| PR with `6835ef3`, debug | 7.0 s | 9 s after the OFF cue | 7.7 s, slot `GDX-ACC 0H4008J2` | 105, longest gap 26.8 s | 2 failed attempts (2 s, then 4 s backoff), then connected |

Both images print `slot 0: BLE link lost, slot freed, reconnecting in the background`, retry with the same backoff, and reconnect
to the same sensor without a host command; streaming resumes at 1 Hz. Both free the slot when NimBLE reports the disconnect; the
failed `0x19` write in both logs is `close()` stopping a dead link. On develop a `CMD_GET_STATUS` was in flight, so the release
waited for its 3 s timeout (`req_mutex`). The cue times are when each dialog appeared, not when the owner switched: the last sample
came about 16 s after the OFF cue on develop and about 8 s after it on the PR, so the PR's earlier loss and its extra failed attempt inside
the outage come from the owner switching sooner, not from faster detection. Outputs:
`linkloss-develop.txt` and `linkloss-pr.txt`.

## Untested

- The debug log with a monitor attached but not reading.
- Task stacks during Forget/disconnect (NimBLE `close()` on UartTask): the stack probe's last sample came before it.
