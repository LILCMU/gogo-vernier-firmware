# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

ESP32-C3 firmware (PlatformIO + Arduino framework) that runs as a **co-processor** for GoGo Board 7. It bridges Vernier Go Direct (D2PIO) BLE sensors — through the in-tree `lib/GoGoVernier` driver over `h2zero/NimBLE-Arduino` — to the host GoGo MCU via a length-prefixed MsgPack protocol on UART0.

Target board: `esp32-c3-devkitm-1`. C++17 (`-std=gnu++17`). USB CDC-on-boot is enabled.

## Common commands

Built with PlatformIO (`pio`). `default_envs = debug`.

```bash
pio run                          # build default (debug) env
pio run -e release               # no debug logs, no FIRMWARE_DEBUG_FLAG
pio run -e pre-release           # release build tagged "preview"
pio run -e debug                 # verbose logging + esp32_exception_decoder
pio run -t upload                # flash via esptool (921600 baud)
pio device monitor               # serial monitor at 921600
pio run -t clean
pio check -e check_medium_or_high_defects   # cppcheck static analysis
```

After every successful build, `platformio-scripts/combine-firmware.py` copies `firmware.bin` and the `firmware.factory.bin` the platform merges itself into `./dist/`, and fails the build when the factory image is missing or older than `firmware.bin`. The filename is derived from `FIRMWARE_FEATURE_FLAG` + `FIRMWARE_DEBUG_FLAG` build defines, e.g. `gogo-co-firmware-vernier-debug.bin`. `compilation-db.py` runs pre-build to refresh `compile_commands.json` for clangd.

## Architecture

### Runtime layout

The translation units are split by responsibility:

- `src/main.cpp` — globals (UART, NVS, `slots[]`, cross-task atomic hand-off flags), FreeRTOS task entrypoints, `setup()`, `loop()`, and `serial_log_vprintf`.
- `src/control-loop.cpp` — host-protocol control flow: `enqueueConnect` and the `bleWorker` task (`publishConnectResult` runs each connect's outcome), `emitDevList`, `autoConnectDevice`, `releaseLostLinks` / `reconnectLostSensors` (link loss and the background reconnect), `buttonHandler`, the seven `cmd*` per-command handlers (`cmdConnect`, `cmdDisconnect`, `cmdForget`, `cmdDevList`, `cmdHello`, `cmdCancelConnect`, `cmdSetPeriod`), and the `dispatchHostCommand` entry point.
- `src/slot-helpers.cpp` — `NvsScope` RAII, `firstFreeSlot` / `isSlotOccupied` / `slotInRange` predicates, `sendDeviceFieldsFor` marshaller.
- `src/vernier-adapter.cpp` / `src/uart-adapter.cpp` — Vernier device facade and the wire-protocol codec.

Two pinned-priority FreeRTOS tasks plus `loop()`:

- **`uartHandler` task** — owns a `FramedMsgPackReceiver` over `gogoSerial` (HardwareSerial(0), 115200). Polls frames and forwards each parsed root to `dispatchHostCommand(root)` in control-loop.cpp. Wire commands: `C_CONNECT=1`, `C_DISCONNECT=2`, `C_SET_PERIOD=3`, `C_DEV_LIST=4`, `C_FORGET=5`, `C_CANCEL_CONNECT=6`, `C_HELLO=7` (single source of truth: `UartAdapter::CmdType`).
- **`vernierHandler` task** — round-robins across `slots[]`. For each ready slot it drains the push-mode sample queue via `dev.waitForSample()` (depth-2 FreeRTOS queue fed from the NimBLE notify task), emits `T_SENS_VALUES`, refreshes battery/charge/RSSI on a 10 s wall-clock and pushes a change-based `T_DEVSTATS`, and every 50 samples re-emits `T_FIELDS` so the host can recover its field cache after a reboot. Sleep cadence is adaptive — see `nextSleepMs()`.
- **`loop()`** — `autoConnectDevice()` (fires after the host sends `C_SET_PERIOD`, or 5 s after boot without one; walks `slotHasSavedDevice[]` and reconnects each marked slot; a saved sensor the first, boot pass does not find is armed for the background reconnect), `releaseLostLinks()` (a ready slot whose BLE link dropped is torn down via `VernierAdapter::releaseIfLinkLost()`, set IDLE, armed for the background reconnect if it has a saved sensor, and a `T_DEV_LIST` is pushed), `reconnectLostSensors()` (rescans for each armed slot's saved name with a `RECONNECT_*` backoff of 1 s doubling to 30 s, one attempt at a time and only while bleWorker is idle, and stops after `RECONNECT_GIVE_UP_MS` = 10 min; the host sees the slot disconnected until the sensor is READY; `C_DISCONNECT`, `C_FORGET` and the BOOT long-press stop it; see `.claude/knowledges/vernier-mcu-internals.md` "Background reconnect") and `buttonHandler()` (GPIO9 boot button: short press → connect first-free slot via proximity scan, long press ≥2 s → disconnect every active slot).

A single `nvsMutex` (`SemaphoreHandle_t`) guards all `Preferences` access. Use the `NvsScope` RAII guard in `include/slot-helpers.h` — take the mutex, open the namespace, release both on scope exit. Don't call `preferences.begin/end` directly.

### Host ↔ co-processor wire protocol

Frame: `[uint16 big-endian length][MsgPack payload]`. Payloads are serialized from `ArduinoJson` `JsonDocument`s on both ends.

- **Inbound** (`FramedMsgPackReceiver` in `include/framed-msgpack-receiver.h`): payloads must fit in the caller-provided buffer (512 B in `main.cpp`); oversize frames are skipped, not truncated. A frame still open after the line has been quiet for `kFrameGapResetMs` (100 ms, measured from the first empty-FIFO poll mid-frame) is dropped and the receiver waits for a new length: stray bytes (line noise, the GoGo detector's Arduino/Tasmota probes) would otherwise parse as a length like `0x54FE` and skip ~21 KB of real commands. Handler receives `JsonVariantConst root`; the doc is cleared after dispatch. Common fields: `c` (u8 command), `seq` (u32 request id), `dev` (u8 slot id — optional on `C_CONNECT`, required on slot-scoped commands), plus command-specific args (e.g. `period_ms`).
- **Outbound** (`UartAdapter` in `src/uart-adapter.cpp`, declared in `include/uart-adapter.h`): message types `T_STATUS=1, T_DEVINFO=2, T_DEVSTATS=3, T_FIELDS=4, T_SENS_VALUES=5, T_ACK=7, T_HELLO=8, T_DEV_LIST=9` (value 6 is retired — the old `T_DEF_VALUE` — do not reuse without a protocol bump). Every send uses the shared `_doc` guarded by `_send_mutex`; the helper writes the 2-byte BE length then the MsgPack body. Per-slot frames carry an optional `dev` field naming the slot.
- **`T_DEV_LIST.slots[].state`** (added 2.1.0, G008): optional `u8` per entry carrying `VernierAdapter::ConnState`'s numeric value — `0=IDLE, 1=REQUESTED, 2=CONNECTING, 3=READY`. Pre-2.1.0 hosts ignore the key. Hosts that read it can render a CONNECTING spinner without inferring state from the absence of T_DEVINFO. `connected:bool` (= state==READY) stays in the frame so the contract is purely additive. (A `FAILED` state was designed but elided during implementation — failure transitions straight to IDLE; reintroduce as value 4 at the end of the enum if a future host-UX needs a distinct failure signal.) From 2.3.0 a slot waiting for its lost sensor (`ReconnectState::ARMED`) is listed `state=0, connected=false` even while a background attempt has it REQUESTED / CONNECTING: there is no "reconnecting" value, the host sees the slot disconnected until it is READY.
- **Commands**: `C_CONNECT=1, C_DISCONNECT=2, C_SET_PERIOD=3, C_DEV_LIST=4, C_FORGET=5, C_CANCEL_CONNECT=6, C_HELLO=7`. `C_CANCEL_CONNECT` added 2.1.0 (G007) — aborts a still-queued connect via a `REQUESTED→IDLE` CAS on `VernierAdapter::_conn_state`; NACK if the slot has already moved past REQUESTED (bleWorker won the race) or was never pending. `C_HELLO` (additive, after 2.1.0) — answered with `T_HELLO` only, no `T_ACK`; see "Boot handshake".
- **`C_CONNECT` ACK timing** (2.1.0, G007): the terminal T_ACK for a successful enqueue arrives early with `ok=true, msg="queued"` instead of waiting for the BLE handshake. Outcome (success or failure) reaches the host via the next auto-pushed `T_DEV_LIST` (Q3 piggyback, see `.claude/plans/release-2.1.0.md` §Decisions). No second ACK on completion. From 2.3.0, a `C_CONNECT` that lands while a background reconnect attempt holds the slot answers `ok=true, msg="reconnecting"`: that attempt (for the saved sensor) now answers the host, with the same `T_DEV_LIST` outcome.
- **Boot handshake**: `T_HELLO` (identity + proto version) followed by `T_STATUS(true)` is sent **once per co-MCU session**: on the first host command (`dispatchHostCommand`), or, if a connect starts while the host is still silent, by bleWorker before its first frame (`announceIfSilent`, state `HostLink::ANNOUNCED`). A host command after an unprompted announce repeats it and re-sends every READY slot's T_DEVINFO / T_DEVSTATS / T_FIELDS + T_DEV_LIST (skipped when that first command is `C_DEV_LIST`, whose handler sends both), because the host may not have been listening. It is NOT sent per connect — the host's `T_HELLO` handler resets its whole connection state (it reads T_HELLO as "peer rebooted"), so a per-connect T_HELLO wiped already-connected slots during multi-slot auto-reconnect. The per-connect path (`publishConnectResult`) emits only per-slot frames (T_DEVINFO / T_DEVSTATS / T_FIELDS) + the trailing T_DEV_LIST. The state stays `HEARD` once a host command has been answered, so a GoGo-only reboot does NOT send `C_HELLO`: the GoGo's detector locks passively on the `T_ACK`/`T_DEV_LIST` answers to setup()'s `C_SET_PERIOD`/`C_DEV_LIST`. The detector sends `C_HELLO` only when its boot commands get no answer (co-MCU booted late, held in download mode, or receiver out of frame sync); `cmdHello` answers with `T_HELLO` (skipped when that command was itself the first contact, which already sent it). Firmware older than `C_HELLO` answers `T_ACK ok=false "unknown command"`, which the detector also accepts as "Vernier is here".
- **Protocol version**: `VERNIER_PROTOCOL_VERSION` (currently 2) is reported in `T_HELLO`. Bump on any breaking change to message layout. Non-breaking additions (new optional keys, new message types) do not require a bump — the 2.1.0 `state` key and `C_CANCEL_CONNECT` are both additive.
- **`C_DEV_LIST` slot frames**: after the ACK and the `T_DEV_LIST` push, `cmdDevList` re-sends `T_DEVINFO` + `T_DEVSTATS` + `T_FIELDS` for every READY slot (`resendReadySlotFrames()`), so a host that restarted alone gets the field list at once instead of at the next 50-sample re-emit. Event-driven `T_DEV_LIST` pushes do not carry them.

If you add a new wire command:
1. Add the enum value to `UartAdapter::CmdType` in `include/uart-adapter.h`.
2. Add a `cmd*` handler in `src/control-loop.cpp` and a case in `dispatchHostCommand`.
3. Keep numeric values stable — the host MCU's command registry mirrors them.

For a new outbound message type: add to `UartAdapter::MsgType`, add a `sendXxx()` method in `uart-adapter.h/.cpp`, document the frame layout next to the enum.

### Vernier layer

`VernierAdapter` (`include/vernier-adapter.h`, `src/vernier-adapter.cpp`) wraps `gogo_vernier::GoGoVernier` (in-tree at `lib/GoGoVernier/`). It caches device identity, battery/charge/rssi, and per-channel name/unit behind its own accessors (so `main.cpp` never calls into the driver directly for that metadata). `enabledChannelMask()` is a 32-bit mask; iterate bits 0..31 to walk active channels. The sample handoff is push-style — `_gv.onSample(cb)` fires on the NimBLE notify task and the callback enqueues into a depth-2 FreeRTOS queue that the `vernierHandler` task drains via `dev.waitForSample()`.

The driver itself lives in `lib/GoGoVernier/` (BSD-3, ported from `VernierST/godirect-py` + `Vernier-Science-Education/GDXLib`). See `lib/GoGoVernier/README.md` for the public API and `lib/GoGoVernier/src/D2PIOProtocol.h` for the wire-protocol constants. Protocol details (opcodes, frame envelope, GET_STATUS layout) are in `.claude/specs/d2pio-protocol.md` and `.claude/knowledges/vernier-mcu-internals.md`.

### Persistence

NVS namespace `"vernierSetting"`. Keys are per-slot: `"deviceName0"`, `"deviceName1"`, ... — written by `publishConnectResult` (`saveConnectedSensor`) after every successful connect that is still READY, never with an empty name; cleared by `C_FORGET`. Default value `"proximity"` means "open the first nearby device" in GoGoVernier.

The legacy v1 schema used a single un-suffixed `"deviceName"` key; a one-shot migration in `setup()` copies it into `"deviceName0"` on first v2 boot and leaves the legacy key in place so a v1 firmware rollback still works against the same paired device.

At boot, each slot whose NVS key holds a non-default name is flagged via `slotHasSavedDevice[slot] = true` (and the global `foundSavedDevice` for the fast-path early-out). Auto-connect fires from `autoConnectDevice()` in `loop()` once the host sends its first `C_SET_PERIOD`, or on its own `AUTO_CONNECT_HOSTLESS_DELAY_MS` (5 s) after boot if nothing started it (co-MCU booted late or reset alone, boot commands lost or NACKed). Sequential per slot since each handshake monopolises the BLE controller.

### Build flags that matter

- `FIRMWARE_FEATURE_FLAG` (always `"vernier"` today) and `FIRMWARE_DEBUG_FLAG` (`"debug"`, `"preview"`, or unset for release) — consumed by `combine-firmware.py:export_firmware_name()` to name dist artifacts.
- `CORE_DEBUG_LEVEL` gates `log_d/log_i/log_e`. The debug env also toggles `CHECK_LOGGING_FLAG(ENABLE_LOGGING_DEBUG)` in `include/debug-flags.h`, which enables the per-channel value dump in `loop()`.
- `ARDUINO_USB_MODE=1` + `ARDUINO_USB_CDC_ON_BOOT=1` — `Serial` is USB-CDC (debug log), `gogoSerial` (UART0 via `HardwareSerial(0)`) is the host link. Don't confuse the two.

## Dependencies

Declared in `platformio.ini` `lib_deps`:
- `bblanchon/ArduinoJson@^7` — MsgPack codec.
- `h2zero/NimBLE-Arduino@2.6.0` — BLE host; the first release that builds on Arduino 4.x. It compiles its own NimBLE sources, configured from the platform's sdkconfig.

The Vernier driver lives in-tree at `lib/GoGoVernier/`. Its own `library.json` asks for `h2zero/NimBLE-Arduino@^2.0.0`; the pin above narrows that. The previous external `MomePP/GDXLib` + `MomePP/ArduinoBLE` pair has been removed — `gogo_vernier::GoGoVernier` replaces both.

The platform is pioarduino's final Arduino-ESP32 4.0.0 release, `61.04.00` (ESP-IDF 6.1.1), pinned to the exact release asset URL (see the comment above `platform =` in `platformio.ini` and `.claude/notes/pioarduino-platform.md`); never the floating `.../stable/...` URL. Its `platform.json` installs the framework and the precompiled libs from Espressif's 4.0.0 release, so there is no `platform_packages` override. The platform neither forces `CORE_DEBUG_LEVEL=0` nor adds `-Wall -Wextra`, and it links libraries as objects unless `lib_archive` says otherwise, so none of those are set here. The platform merges `firmware.factory.bin` itself (`esp32_create_combined_bin` in its `builder/main.py`), so `combine-firmware.py` only copies it. The BT controller blobs and the sdkconfig come with the platform's `framework-arduinoespressif32-libs`; its C3 files are byte-identical to PlatformIO's official `espressif32 @ 9.0.0` C3 libs package, but a platform bump still needs a BLE re-bench with a real sensor (`d2pio-debug-findings.md`, "Build / platform").

## Code Quality Rules

These rules apply to **all** code changes in this repo, including the in-tree `lib/GoGoVernier/` driver. Follow them without exception:

- **No magic numbers.** Every literal used for sizing, offsets, thresholds, timeouts, or configuration must be a named constant (`constexpr` or `#define`) in the appropriate header. If a value appears in logic, give it a name. Local-only file-scope `constexpr` in an anonymous namespace is acceptable for values that genuinely have no consumer outside the TU — but layout/protocol/wire constants always go in a header.
- **Document packet/protocol formats.** When adding or modifying a wire frame, update the registry comment block beside the relevant enum and describe the byte layout next to the constant:
  - Host ↔ co-processor frames: `UartAdapter::MsgType` / `UartAdapter::CmdType` in `include/uart-adapter.h`.
  - D2PIO frames over BLE: `CmdId` / `MeasurementType` / `RESPONSE_*` in `lib/GoGoVernier/src/D2PIOProtocol.h`.
  - Numeric values are part of the wire contract — never renumber. Add new entries at the end of the enum, and bump `VERNIER_PROTOCOL_VERSION` (or the D2PIO equivalent) only on breaking changes.
- **Keep headers as the single source of truth.** Buffer sizes, frame offsets, sub-command selector bytes, timing values, and threshold constants live in `.h` files — never hard-coded inline in `.cpp` files. Each constant should have a one-line comment explaining the *unit* and *why* the value was chosen.
- **Cross-task shared state.** When a variable is written by one FreeRTOS task and read by another, pick the lightest primitive that documents the contract:
  - **Single scalar with no ordering dependency on other writes** → `std::atomic<T>` with `memory_order_relaxed`. Preferred for new code (e.g. `VernierAdapter::_period_ms`, `_push_dropped`). The type itself documents the cross-task contract; `relaxed` is free on RV32 because aligned word loads/stores are single-instruction atomic.
  - **Fill-then-flag publish pattern** (writer fills a buffer / array, then flips a flag the reader polls) → make the flag a `std::atomic<T>`; store it with `memory_order_release` after the data fills and load it with `memory_order_acquire` before reading the data. The release/acquire edge makes the fills visible without an explicit barrier. Used for the boot hand-off triple `startAutoConnect` / `foundSavedDevice` / `slotHasSavedDevice[]`: the data array is relaxed, the two gate flags carry release/acquire (see `main.cpp` + `cmdSetPeriod` / `autoConnectDevice` in `control-loop.cpp`). The legacy equivalent — `volatile` flag + a `__asm__ volatile("" ::: "memory")` compiler barrier — also works on single-core ESP32-C3 (the Xtensa `memw` fence is neither needed nor assemblable) but release/acquire atomics are preferred for new code: they document the ordering portably. The one remaining barrier of this kind is in `publishConnectResult`, ordering the `uart.send*` burst before the relaxed `_conn_state` READY store (a non-atomic-before-atomic publish where release on the setter would need a separate overload).
  - **Higher-level handoff** (FreeRTOS queues, semaphores, mutexes) → use the kernel primitive directly. No extra barrier required; the primitive's own ordering covers it.
- **Clean up before committing.** Remove unused constants, dead code, and stale comments (especially phase / refactor commentary that refers to code that no longer exists). Rename identifiers when their purpose changes. `pio check -e check_medium_or_high_defects` should stay clean.
- **Update knowledge before committing.** When adding or changing features, update the relevant `.claude/knowledges/` file BEFORE creating the commit. If no knowledge file exists for the topic, create one. Include: what changed, why, protocol details, opcode numbers, and any backward-compatibility notes. Also verify that existing knowledge files touched by the change are still accurate — fix stale descriptions, outdated constants, wrong file paths, or incorrect API names. Knowledge must always reflect the committed code.
