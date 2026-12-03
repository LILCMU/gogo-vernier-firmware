# Moving the build to PlatformIO's official espressif32 platform

Branch `feature/official-espressif32-v9`, from develop `15c2bb4` (v2.3.0 plus the reconnect fixes). The sibling GoGo Board 7
firmware made the same move on 2026-12-02; this note keeps this repo's decisions. The knowledge side is in
`.claude/knowledges/d2pio-debug-findings.md` ("Build / platform").

This move is the platform bump the old pin comment asked to be re-benched with a real sensor: Arduino-ESP32 3.3.8 → 4.0.0,
ESP-IDF 5.5.4 → 6.1.1, and a new set of BT controller blobs. The user chose it knowing a board test is needed. **No board has
run this image yet.**

## Decisions (2026-12-03)

| Decision | Why | Turned down |
|---|---|---|
| Move to PlatformIO's `espressif32 @ 9.0.0`, pinned exactly (user) | PlatformIO supports Arduino-ESP32 4.0.0 again (release v9.0.0, 2026-11-30); the old pin's comment asked for a deliberate, re-benched bump | pioarduino `61.04.00` final (same core and libs, one URL); a range such as `~9.0.0` (a BT blob change would arrive untested) |
| No board override | The platform's `esp32-c3-devkitm-1` JSON equals pioarduino `55.03.38`'s (4 MB, qio flash mode, 80 MHz, `ARDUINO_ESP32C3_DEV`) except an `arduino.ldscript` key that only names the default; `ARDUINO_USB_MODE=1` and `ARDUINO_USB_CDC_ON_BOOT=1` come from `build_flags`. Partition table and the image header (DIO, 80 MHz, 4 MB) came out byte-identical | A project `boards/` JSON |
| Pin `h2zero/NimBLE-Arduino @ 2.6.0` in `lib_deps` | 2.6.0 (2026-11-27) is the first release whose notes say "Build with Arduino 4.x". The `55.03.38-1` baseline already resolved 2.6.0 from `^2.0.0`, so the BLE host sources are the same on both sides. `lib/GoGoVernier/library.json` still says `^2.0.0`, which a cached 2.5.x would satisfy and fail on | Raising `^2.0.0` in the submodule (needs a submodule commit that is not pushed; the gitlink stays unchanged); leaving the range alone |
| `build_unflags = -DCORE_DEBUG_LEVEL=0 -Wall -Wextra` | The Arduino build script appends `CORE_DEBUG_LEVEL=0` after `build_flags` (the env's own `ARDUHAL_LOG_LEVEL_*` would be a redefinition, and the debug env would lose its level) and adds `-Wall -Wextra` as plain `CCFLAGS`. The compile line of `src/main.cpp` shows neither afterwards | Keeping them |
| `lib_archive = no` | pioarduino forced it; archives drop objects only a static constructor reaches (the `bleInUse` constructor in NimBLE-Arduino is one) and change which inline copy the linker keeps | PlatformIO's default |
| Drop `board_build.arduino.upstream_packages` | The platform reads no such key | Keeping it |
| `combine-firmware.py` runs `tool-esptool/esptool` as a program, skips string entries of `CPPDEFINES`, and stops the build when `merge-bin` fails | `tool-esptool` is a native binary, not the importable `tool-esptoolpy`; the old script ignored a failed merge | Installing esptool into PlatformIO's Python |
| No change in `lib/GoGoVernier` | It built unchanged on Arduino 4.0.0 / IDF 6.1.1 with zero warnings. Its README still says the platform is "pioarduino fork pinned by the consuming vernier-firmware" and should be updated in the submodule's own repo | A submodule branch for a README line |

## Evidence

Baseline: `55.03.38-1` built in an isolated core (`PLATFORMIO_CORE_DIR`), same commit, clean `.pio`. Official: shared core,
clean `.pio`. `pio run -v` makes pioarduino's SCons 4.11.1 fail while printing the `firmware.bin` action (`_Null + str`
TypeError, nothing to do with this tree), so the baseline images were linked by a second, non-verbose run.

| Env | RAM (bytes) before → after | Flash (bytes) before → after | Warnings |
|---|---|---|---|
| release | 24780 → 25884 (+1104) | 611247 → 627101 (+15854) | 0 → 0 |
| pre-release | 24780 → 25884 (+1104) | 611303 → 627165 (+15862) | 0 → 0 |
| debug | 24868 → 26108 (+1240) | 703587 → 720441 (+16854) | 0 → 0 |

`pio check -e check_medium_or_high_defects`: 5 high on both (cppcheck cannot expand `ARDUINOJSON_BEGIN_PUBLIC_NAMESPACE` in
ArduinoJson's `preprocessor.hpp`, in `.pio/libdeps`). `pio check -e release --skip-packages --severity=low`: no defects on both.

Images: the app descriptor reads Arduino `3.3.8` / IDF `v5.5.4` before and `4.0.0` / `v6.1.1-dirty` after. Partition table
byte-identical; the bootloader differs (IDF); image header is DIO, 80 MHz, 4 MB on both; `release` app 643504 → 658976 B,
factory 709040 → 724512 B.

Compile line of `src/main.cpp` (release and debug): the same except new defines from the platform and IDF 6 (`ARDUINO_RUNNING_CORE=1`,
`ARDUINO_EVENT_RUNNING_CORE=1`, `ARDUINO_USB_{MSC,DFU}_ON_BOOT=0`, `MBEDTLS_MAJOR_VERSION=4`, `ESP_PSA_ITS_AVAILABLE`, cJSON limits,
`IDF_VER`, `ESP_MDNS_VERSION_NUMBER`), `-std=gnu++26` replacing `-std=gnu++2b` (the `-std=gnu++2a` after it wins in both, so the
firmware has always built as C++20 whatever `-std=gnu++17` in `platformio.ini` says), `-mtune=esp-base`, and a few `-Wno-*`.
Link line: adds the three `--wrap` flags (`esp_panic_handler`, `esp_bt_mem_release`, `esp_bt_controller_mem_release`) and
`--orphan-handling=error`.

NimBLE-Arduino 2.6.0 is the same on both sides, but its host is configured from the libs' `sdkconfig.h`. Preprocessing
`ble_gap.c` on both shows these changed values: `MSYS_1_BLOCK` 12 × 256 → 30 × 512, `HOST_TASK_STACK_SIZE` 5120 → 4096,
`L2CAP_COC_MAX_NUM` 0 → 1, `VS_SUPPORT` y → n, extended-scan and periodic-sync options defined; `MYNEWT_VAL_BLE_EXT_ADV` stays 0 and
both ELFs link only `ble_gap_disc` / `ble_gap_connect`. `bleInUse()` is a strong symbol in the new ELF, so Arduino 4.0.0's
`initArduino()` does not release BLE memory.

## Untested

Everything that needs a board: BLE connect, MTU exchange, sample rate, link-loss report, the background reconnect, the HWCDC debug
log with a monitor attached and detached, and heap and host-task stack headroom. The list is in `d2pio-debug-findings.md`.
