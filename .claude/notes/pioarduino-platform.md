# Moving the build back to pioarduino 61.04.00

Moves the build from PlatformIO's official `espressif32 @ 9.0.0` (v2.3.1) to pioarduino's final release `61.04.00`: Arduino-ESP32 4.0.0 on ESP-IDF 6.1.1, the same core and libs. The knowledge side is in `.claude/knowledges/d2pio-debug-findings.md` ("Build / platform"). No version bump; the next release and the GoGo Board 7 bundle are separate decisions, after a board bench.

## Decision (2026-12-09)

| Decision | Why | Turned down |
|---|---|---|
| `platform = https://github.com/pioarduino/platform-espressif32/releases/download/61.04.00/platform-espressif32.zip` | The owner wants one platform family for every GoGo repo: the GoGo Board 8 needs pioarduino for the ESP32-S31, which the official 9.0.0 lacks. It also ends the clash in a shared `~/.platformio`: both platforms name their framework package `framework-arduinoespressif32`, so building one after the other reinstalls it (in this work an official build in the shared core replaced the pioarduino framework and gdb/openocd packages mid-run, and the pioarduino build failed on the missing framework until its next env reinstalled it) | Staying on official `espressif32 @ 9.0.0` (the coordinator's recommendation: the v2.3.1 bench ran on it) |
| Pin the exact release asset, never `.../stable/...` | `stable` moves, and each pioarduino release bundles its own BT blobs | The floating URL |
| No `platform_packages` | `61.04.00`'s `platform.json` installs `esp32-core-4.0.0.tar.xz` and `esp32-core-4.0.0-libs.tar.xz` (`6.1.1+sha.051e4c4eb20`) itself. The RC1-era override (core tar.xz + lib-builder `idf-release_v6.1-051e4c4e-v2` libs zip) is obsolete | Copying the RC1 `platform_packages` |
| Drop `lib_archive = no` | `builder/main.py` (lines 962-966) sets `lib_archive` to false when the project has none; the build dir holds `libFrameworkArduino.a` and no archive of `NimBLE-Arduino`, `GoGoVernier`, `ArduinoJson` or `Preferences`, only their objects | Keeping the line |
| Drop `-DCORE_DEBUG_LEVEL=0`, `-Wall`, `-Wextra` from `build_unflags`; keep `-std=gnu++11` | No pioarduino builder file appends `CORE_DEBUG_LEVEL`, and `-Wall` is only in `_bare.py` (`framework = none`). All 259 compile lines of each env carry exactly one `-DCORE_DEBUG_LEVEL=` with the env's own level and no `-Wall`/`-Wextra`, built without those unflags. `-std=gnu++11` was there before the official move and is not part of it | Keeping them |
| No `board_build.arduino.upstream_packages` | No file in the 61.04.00 platform reads the key (grep over `platform.py`, `builder/`, `boards/`) | Restoring the 55.03.38-1 line |
| No board override | The platform's `esp32-c3-devkitm-1` JSON is the same (4 MB, qio, 80 MHz, `ARDUINO_ESP32C3_DEV`), without the official's `arduino.ldscript` key | A project `boards/` JSON |
| Keep `h2zero/NimBLE-Arduino @ 2.6.0` | Still the first release that builds on Arduino 4.x | Back to the transitive `^2.0.0` |
| Keep `freopen("/dev/null")` and its `#error` guard in `src/main.cpp` | `61.04.00` is IDF 6.1.1 too, with the same libs. `CONFIG_VFS_INITIALIZE_DEV_NULL 1` is in its C3 `sdkconfig.h` (both `qio_qspi` and `dio_qspi`, line 1154), and both ELFs hold `esp_vfs_null_register`, `__esp_sys_init_fn_init_vfs_nullfs` and `_freopen_r` | Going back to `fclose` |
| `combine-firmware.py`: copy the platform's factory image to `dist/`, fail the build when it is missing or older than `firmware.bin`; no esptool call | 61.04.00 already merges `$BUILD_DIR/${PROGNAME}.factory.bin` in its own post-action (`builder/main.py:1745-1801`, hooked at 1831-1834, so it runs before the project's post scripts), and the script deleted that file to merge again. In the same build (release and debug) the platform's file and a merge with the old script's command (`--flash-mode dio --flash-freq 80m --flash-size 4MB`, `0x0000` bootloader, `0x8000` partitions, `0xe000` boot_app0, `0x10000` app) are byte-identical, so the second merge added nothing; the platform reads the offsets from `FLASH_EXTRA_IMAGES` and `$ESP32_APP_OFFSET` and the flash parameters from the board JSON instead of the script's hard-coded `0x10000`, missing `build.f_image` and `16MB` default. A failed platform merge only prints (`builder/main.py:1797`), so the check is what keeps a stale image out of `dist/` | Running esptool as `$PYTHONEXE -m esptool` to merge again (this branch's first version); `import esptool` after `sys.path.append` (PlatformIO's own Python has no `bitstring`, and esptool 5.6.0's `main()` returns `None` on success); the platform's `$UPLOADER` |
| `combine-firmware.py`: no `colorama` | pioarduino's `penv_setup` replaces `sys.path` with the penv's site-packages, and a fresh core's penv (`~/.platformio-pioarduino`) has no `colorama` (the old shared `~/.platformio/penv` had it), so `from colorama import Fore` failed with `ModuleNotFoundError` at the post-script stage. The script prints plain text | Installing `colorama` into the penv |
| `combine-firmware.py`: drop the guard for string entries in `CPPDEFINES` | A probe of `env['CPPDEFINES']` in both envs listed only non-empty string entries (`'ESP_PLATFORM'`, `'USE_ESP_IDF_LOG'`, ...) and no empty `''`; `''[0]` raised on the official platform's empty entries. `'ESP_PLATFORM'[0]` is a character that matches nothing | Keeping a guard for a state that does not occur |
| Build in `PLATFORMIO_CORE_DIR=$HOME/.platformio-pioarduino` | Official-platform builds still run in the shared `~/.platformio` and replace the framework, gdb and openocd packages that both platforms name alike; pioarduino-only builds in a separate core are not touched | Building both platforms in `~/.platformio` |

## Comparison: v2.3.1 on official 9.0.0 against this tree on pioarduino 61.04.00

Both built from the same sources in the same project directory with workspace directories of equal name length (`ws-official`, `ws-pa-61-04`), each in its own core directory (`PLATFORMIO_CORE_DIR`) for official and the shared core for pioarduino, clean, `-j 2`. A repeat of the official build gave the same RAM and flash and a `.bin` that differs in 68 bytes (the build-time string and date, the ELF SHA256 in the app descriptor, the image checksum and hash).

| Env | RAM (bytes) | Flash (bytes) | `.bin` | `.factory.bin` | Warnings |
|---|---|---|---|---|---|
| release | 25884 → 25884 | 628091 → 627795 (-296) | 659968 → 659664 | 725504 → 725200 | 0 → 0 |
| debug | 26108 → 26108 | 721771 → 721471 (-300) | 766976 → 766672 | 832512 → 832208 | 0 → 0 |

The pioarduino row is from `~/.platformio`. The same tree in `~/.platformio-pioarduino` gives Flash 627819 / 721495, `.bin` 659696 / 766704, `.factory.bin` 725232 / 832240, RAM unchanged: `.flash.rodata` is 24 B larger in both envs (the framework's source paths embedded in the image are 11 characters longer) and no other section differs.

- **Bootloader, partition table, `boot_app0`**: byte-identical (md5 of the first 0x10000 bytes of the factory images, both envs). `esptool image-info` of the two release images: the same header (DIO, 80 MHz, 4 MB, chip ID 5), six segments, the same DROM, DRAM and IRAM lengths and the same app descriptor fields (project `arduino-lib-builder`, version `1088015`, `ESP-IDF: v6.1.1-dirty`); only the IROM segment is 0x6f7fc → 0x6f6d4 (-296 B).
- **Libs**: `diff -r` of the C3 libs directories finds only packaging files (`.piopm`, `package.json`, `pioarduino-build.py`, `dependencies.lock`). `sdkconfig`, both `sdkconfig.h`, all archives, `ld/` and `flags/` are identical, so the BT, NimBLE (`CONFIG_BT_NIMBLE_HOST_TASK_STACK_SIZE 4096`, `MSYS_1` 30 x 512 B), VFS (`INITIALIZE_DEV_NULL`), newlib and FreeRTOS settings are the same. The Arduino core sources differ in packaging files and example data only. The toolchain (`toolchain-riscv32-esp 15.2.0+20251204`) has equal `cc1plus` and `ld`.
- **Sections** (`size -A`): every RAM section equal; `.flash.rodata` equal; `.flash.text` -296 B (release) / -300 B (debug). The debug-info sections differ (the official core directory, cloned under `.claude/tmp`, has a longer path than `~/.platformio`), and they are not flashed.
- **Symbols** (`nm -S`): the official ELF has five more: `__wrap_esp_panic_handler`, `handle_custom_backtrace`, `_panic_handler_arg` (and the 4-byte static behind `_panic_handler`), `__wrap_esp_bt_mem_release`, `_btUpdateMemReleasedFlags`. They are linked because the official `platformio-build.py` passes `-Wl,--wrap=esp_panic_handler`, `-Wl,--wrap=esp_bt_mem_release` and `-Wl,--wrap=esp_bt_controller_mem_release`; pioarduino's scripts pass none of the three (the link lines differ in exactly those, in the `-Map` spelling and in object directory hashes). Nothing else differs in size except `__digitalWrite`, `__pinMode`, `digitalWrite` and `pinMode` (2 B each, debug only: the disassembly differs in branch distances, not in instructions). What the five do and why this firmware does not use them: `d2pio-debug-findings.md`, "pioarduino 61.04.00 vs official 9.0.0".
- **Compile line of `src/main.cpp`** (release and debug): the same flags except four defines the official script adds (`ARDUINO_RUNNING_CORE=1`, `ARDUINO_EVENT_RUNNING_CORE=1`, `ARDUINO_USB_MSC_ON_BOOT=0`, `ARDUINO_USB_DFU_ON_BOOT=0`) and `-DCHIP_HAVE_CONFIG_H` from the pioarduino libs script. The first two come from the sdkconfig on pioarduino (0 on the unicore C3; `xTaskCreateUniversal` ignores the core id under `CONFIG_FREERTOS_UNICORE`); the last two are read only in `#if` tests.
- **NimBLE host task stack**: `CONFIG_BT_NIMBLE_HOST_TASK_STACK_SIZE` is 4096 in the 61.04.00 C3 sdkconfig, as in official 9.0.0; `esp_nimble_enable` disassembles to the same `xTaskCreatePinnedToCore` call with a 4096-byte stack in both ELFs. The 2026-12-04 stack probe measured about 2060 B used on the official image, so about 2 KB free; this image has the same host code and stack.
- **Python**: Homebrew PlatformIO 6.2.0 runs on Python 3.14; the platform builds in its own `~/.platformio/penv` (Python 3.14.10, esptool 5.6.0).
- `pio check -e check_medium_or_high_defects`: 5 high (four are cppcheck failing to expand `ARDUINOJSON_BEGIN_PUBLIC_NAMESPACE` in ArduinoJson's `preprocessor.hpp`, one is `src/main.cpp:12`, the `#error` guard, because cppcheck has no `sdkconfig.h`; the 2026-12-03 note below counted 5 high on both platforms). `pio check -e release --skip-packages --severity=low`: no defects.

## Board bench (2026-12-15)

Board A (GoGo 7F, HID `206EF1B46320`; its S3 on GoGo 7 `feature/pioarduino-61.04.00` debug, then release), its C3 (`48:F6:EE:27:FF:E4`) on the Mac's USB through a USB-A hub, the GDX-ACC `0H4008J2` on slot 0. The 2026-12-04 scripts, copied unchanged into `board-bench-2026-12-15/`, flashing with Homebrew esptool 5.7.0. Each run flashes the C3, connects slot 0 from the GoGo and streams; the link-loss runs cue the owner to switch the sensor off 15 s after the connect and on 25 s later.

| Run | Connect | Values reports | Gap min / median / max |
|---|---|---|---|
| v2.3.1 (official 9.0.0) release | 7.0 s | 60 in 59.0 s | 0.80 / 1.05 / 1.08 s |
| this image, release | 7.0 s | 61 in 59.8 s | 0.80 / 1.05 / 1.08 s |
| this image, debug | 6.98 s | 61 in 59.8 s | 0.80 / 1.05 / 1.08 s |
| link loss, v2.3.1 release | 6.97 s; back 22.3 s after the drop | 107 in 129.6 s | max 24.83 s (the sensor off) |
| link loss, this image, debug | 6.95 s; back 21.4 s after the drop | 107 in 128.9 s | max 24.06 s (the sensor off) |

- The debug image's first BLE init runs clean (`BLE init done, setMTU(247) -> ok`), no panic in either debug run.
- Link loss on this image logs the same sequence as the 2026-12-04 official run: `BLE link lost, slot freed, reconnecting in the background`, two `scan complete, no match` retries at 2 s and 4 s back-off while the sensor is off, then `NimBLEClient connected` and MTU 247, with no host command.
- The two link-loss runs use different envs (release for v2.3.1, debug here for the log), so they compare the reconnect, not the timing to the millisecond.

## Untested

- The NimBLE host task stack high-water mark on this image (the 2026-12-04 probe ran on the official image only). The host code and its 4096-byte stack are the same.
- `set_arduino_panic_handler` and the `btStart*` release-flag tracking need the `-Wl,--wrap=...` flags the official platform adds and pioarduino does not (read from the core's `esp32-hal-misc.c` and `esp32-hal-bt.c`, not run); nothing here calls them.

## History: official espressif32 9.0.0 (2026-12-03)

Moves the build from pioarduino `55.03.38-1` to PlatformIO's `espressif32 @ 9.0.0`, from v2.3.0 plus the reconnect fixes. The knowledge side is in `.claude/knowledges/d2pio-debug-findings.md` ("Build / platform").

This is the platform bump the old pin comment asked to be re-benched with a real sensor: Arduino-ESP32 3.3.8 → 4.0.0, ESP-IDF 5.5.4 → 6.1.1, and a new set of BT controller blobs. The bench is under "Board bench (2026-12-04)"; what it did not cover is under "Untested".

### Decisions (2026-12-03)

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

### Evidence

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

### Board bench (2026-12-04)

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

### Link loss (2026-12-04, office bench)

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

### Untested (2026-12-04)

- The debug log with a monitor attached but not reading.
- Task stacks during Forget/disconnect (NimBLE `close()` on UartTask): the stack probe's last sample came before it.
