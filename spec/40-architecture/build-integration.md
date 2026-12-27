# Build integration and test infrastructure

## Repository rules

1. **SDK stays out of git.** `external/` is gitignored. The Airoha IoT SDK is
   cloned locally by `tools/fetch-sdk.sh`. Never commit SDK files, prebuilt
   libraries, or vendored example app sources. Only this project's firmware
   sources and SDK patches are committed.
2. **IV2001 board config is committed.** `BOARD_CONFIG=iv2001` with the boot
   pin table in `firmware/board/iv2001/pins.conf`. Do not rely on
   `mt7682_hdk` EVK pinmux — it conflicts with feeder peripherals.
3. **MT7682, no PSRAM.** `IC_CONFIG=mt7682`, `MTK_NO_PSRAM_ENABLE=y`.
   PSRAM-enabled builds are incompatible with the MHCW05P-B module.
4. **Scaffold by path.** SDK example files (`sys_init.c`, `startup_mt7682.s`,
   etc.) are referenced from the fetched tree at build time, not copied into
   `firmware/`. Files that need IV2001 values are generated from the local
   SDK copy — see [Generated board files](#generated-board-files).

## SDK layout

LinkIt SDK `build.sh` expects:

```
project/mt7682_hdk/apps/<name>/GCC/Makefile
```

Fetched to: `external/linkit-sdk-v4.7.1/` (gitignored).

Application firmware lives at `firmware/`. `build-env.sh`
creates a real directory (not a symlink — `build.sh` does not follow symlinked
apps):

```
external/.../project/mt7682_hdk/apps/petfeeder/
  src/   inc/   flash/   GCC/   → symlinks into <repo>/firmware/
  GCC/mt7682_flash_{A,B}.ld     → generated (see Generated board files)
  gen/ept_gpio_drv.h            → generated
```

## IV2001 board overlay

| Component | Committed | SDK bridge (gitignored) |
|-----------|-----------|-------------------------|
| `board.mk` | `firmware/board/iv2001/` | `config/board/iv2001/` symlink |
| Pinmux | `firmware/board/iv2001/pins.conf` | `gen/ept_gpio_drv.h`, generated |
| Pin / EINT name constants | — | `mqtt_client/src/ept_gpio_var.c`, `ept_eint_var.c`, compiled by path |
| Linker scripts | addresses in `firmware/inc/memory_map.h` | `GCC/mt7682_flash_{A,B}.ld`, generated |
| Console BSP | — | `driver/board/iv2001/util` → `mt7682_hdk/util` |
| EPT applier | — | `driver/board/iv2001/ept` → `mt7686_hdk/ept` |
| Chip HAL | — | `driver/chip/mt7686/module.mk` (always) |

`build-env.sh` creates board symlinks and applies `firmware/patches/`.

## Generated board files

`tools/gen-board-files.py` runs from `build-env.sh` after the SDK patch sync
and writes into the gitignored app bridge. SDK text stays in the local SDK
copy; the repository holds only IV2001 values. `[design]`

**Linker scripts** — `GCC/mt7682_flash_A.ld` and `GCC/mt7682_flash_B.ld` are
`mqtt_client/GCC/mt7682_flash.ld` with three `MEMORY` regions set from
`memory_map.h` (layout: [partition-layout.md](partition-layout.md)):

| Region | Origin / length |
|--------|-----------------|
| `ROM_RTOS` | `CM4_BASE` / `CM4_LENGTH` (A), `BANK_B_BASE` / `BANK_B_LENGTH` (B) |
| `ROM_NVDM_RESERVED` | `ROM_NVDM_BASE` / `ROM_NVDM_LENGTH` |
| `WIFI_TXPOWER_DATA` | `ROM_WIFI_TX_POWER_BASE` / `ROM_WIFI_TX_POWER_LENGTH` |

All other template text passes through unchanged. A region that does not
appear exactly once in the template is an error.

**Pinmux** — `gen/ept_gpio_drv.h` defines the `GPIO_PORT<n>_*` values the SDK
EPT applier reads at boot, from `pins.conf`: one row per pin, GPIO0–22, with
`gpio mode dir level pull`. `mode` is `0`–`10` or `nc` (function 0, left for a
driver to mux), `dir` is `in`/`out`, `level` is `0`/`1`, `pull` is
`none`/`up`/`down`. A missing, duplicate or out-of-range pin, or an unknown
value, is an error. GPIO11–16 use a different pull circuit (PUPD/R0/R1);
their pulls are set by the drivers, so any value but `none` is an error.

The application Makefile puts `gen/` first on the include path and stops when
`gen/ept_gpio_drv.h` is missing: the SDK example include directories contain
an EVK header of the same name, which would otherwise be used silently.

On any error the generator exits non-zero, writes nothing, and `build-env.sh`
fails.

## Onboarding

From the repository root:

```
./tools/bootstrap.sh           # host tests + SDK fetch + build-env
./tools/bootstrap.sh --host-only   # host tests only
```

Prerequisites: `git`, `make`, `gcc`, `patch` (for SDK patches),
`node` (for web UI client tests; `npx` fetches `html-minifier-next` at firmware
build when `WEB_UI_ENABLE=y`), `arm-none-eabi-gcc` (for target builds).

### Build

```
source tools/build-env.sh
cd external/linkit-sdk-v4.7.1
./build.sh mt7682_hdk petfeeder bl
```

Or: `./tools/build-firmware.sh`

Build artifacts: `external/LinkitSDK_OUT/mt7682_hdk/petfeeder/`
(copied to `firmware/flash/` by `build-firmware.sh`)

`firmware/flash/flash_download.cfg` supplies IV2001 2 MB addresses for the
MediaTek Flash Tool (overrides the SDK default 1 MB layout).

## Firmware directory structure

```
firmware/
  board/iv2001/           # board.mk, pins.conf
  GCC/                    # Makefile, feature.mk
  inc/                    # memory_map.h, module headers
  src/                    # main.c, app modules
  flash/                  # flash_download.cfg (IV2001 2 MB)
  patches/                # SDK patches (flash combos, …)
  ports/                  # Port headers
  adapters/               # SDK adapters
  test/                   # Host tests + vendored Unity
```

## SDK patches

Patches live in `firmware/patches/*.patch` and modify the **gitignored**
LinkIt SDK checkout under `external/`. That tree is a **separate git
repository** — `git stash`, `git checkout`, and branch switches in this repo
do **not** revert SDK edits on their own.

`tools/sync-sdk-patches.sh` keeps the SDK deterministic:

1. `git reset --hard HEAD` inside the SDK tree (drops orphaned edits).
2. Apply patches listed in `firmware/patches/series` (one basename per line,
   in dependency order).

A local stamp (`.sdk-patches-stamp`, gitignored) lets `build-env.sh` skip
redundant work when the patch set and SDK HEAD are unchanged and the tree is
clean. `./tools/build-firmware.sh` always re-syncs before building and drops
stale `LinkitSDK_OUT/.../obj` when the SDK was reset.

After `git checkout` or `git pull`, run `source tools/build-env.sh` or install
hooks once: `./tools/install-git-hooks.sh` (post-checkout / post-merge).

**Never** edit tracked SDK files by hand or apply patches manually; add or
remove files under `firmware/patches/` (and `series`) and re-sync.

### Flash combo (W25Q16DW)

JEDEC `0xEF, 0x60, 0x15` is missing from the default `driver/chip/mt7686/`
combo headers. Without it, `hal_flash_init()` fails on IV2001 hardware.

Maintained as `firmware/patches/flash_combo_w25q16dw.patch`.

### Flash combo (GD25LQ16)

Some IV2001 units carry a GigaDevice GD25LQ16, JEDEC `0xC8, 0x60, 0x15` (see
[flash.md](../10-hardware/flash.md)). SDK v4.7.1 needs two changes for it, and
the bootloader hangs in flash init if either is missing:

- a combo entry for the JEDEC ID, or `custom_setSFI()` finds no match;
- `SF_DAL_GIGADEVICE` in `hal_flash_opt_gen.h`, or `SF_DAL_Init_Vendor()`
  asserts on the unknown vendor.

The entry's values are those of the `GD25LQ16C` entry in MediaTek SDK v4.12.1
([`hal_flash_combo_sfi_config.h`](https://github.com/NonPIayerCharacter/OpenMT7687/blob/4768c2711e/driver/chip/mt7686/inc/hal_flash_combo_sfi_config.h#L310)):
quad SPI, because the C revision of the chip has no QPI mode
`[ds:GD25LQ16C §1]`.

Maintained as `firmware/patches/flash_combo_gd25lq16.patch`, applied after the
W25Q16DW patch.

### Dual-bank cache region (`mqtt_sys_init_cache_dual_bank.patch`)

SDK `cache_init()` in `mqtt_client/src/sys_init.c` makes only
`{CM4_BASE, CM4_LENGTH}` cacheable — bank A alone. The patch replaces that
entry with `{XIP_CACHE_BASE, XIP_CACHE_LENGTH}` from `memory_map.h`, which
spans bank A and bank B (`0x08012000`–`0x081EE000`;
[partition-layout.md](partition-layout.md) § CM4 cache regions).

Without it an image running from bank B fetches every instruction uncached
through the serial flash controller: `FreeRTOS Running` lands ~300 ticks
later than on bank A, the Wi-Fi driver's scan stalls ~34 s between channel 1
and the AP channel (`STA ready` ~36 s after `FreeRTOS Running` instead of
~5 s), and SHA-512 over a 525 KB bank takes ~12 s instead of ~0.6 s.
`[probe]` 2026-09-20

`hal_flash_read()` is a `memcpy` from the XIP window; the SDK program path
only re-checks one cache line when its post-program compare fails. The flash
bank adapter therefore invalidates the inactive bank's cache lines
(`hal_cache_invalidate_multiple_cache_lines`) before hashing it. `[design]`

### Wi-Fi NVDM namespaces

The SDK `wifi_nvdm_config` module seeds its own NVDM groups (`STA`, `AP`,
`common`, …) for radio defaults. Application Wi-Fi credentials use a
separate `wifi` group (`ssid`, `pass`) per
[config-store.md](../30-processes/config-store.md). `sta_auto_connect` is
disabled in `wifi_adapter_stack_init()` so the SDK profile is not used for
association; the connect task reads only the `wifi` group.

`wifi_adapter_wipe_sta_caches()` runs before `wifi_init()` on every boot to
blank the STA profile (`StaFastLink`, `PMK_INFO`, `STA/Ssid`, `STA/WpaPsk`).
This keeps `wifi_init()` from handing the N9 a stale SDK profile or PMKSA
before the application stages its own credentials. Credentials are staged in `wifi_port_set_credentials()`
and association is armed after `wifi_port_radio_up()` via `wifi_port_arm_connect()`
(`set_credentials` → `radio_up` → `arm_connect`); see
[wifi-lifecycle.md](../30-processes/wifi-lifecycle.md).

### lwIP receive window (`lwipopts_tcp_wnd.patch`)

The image links `mqtt_client/inc/lwipopts.h`, where pbufs are carved from
the lwIP heap (`MEMP_MEM_MALLOC=1`, `MEM_SIZE` 29 KB in TCM) and connsys
allocates one pbuf per received frame. The stock `TCP_WND` of 24 KB lets a
fast HTTP server keep almost the whole heap in flight, so the connsys RX
path logs `can't allocate buffer` in bursts, frames drop, and TCP
retransmits stretch an OTA hop. The patch sets `TCP_WND` to `[tune]` 8 KB
so in-flight data stays well inside the heap; every hop since logs zero
allocation failures. `[probe]` 2026-09-20

The window is not the throughput limit. A 16 KB window with a 44 KB heap
and `TCP_WND_UPDATE_THRESHOLD` 1024 measured the same 31 s per 526 KB as
8 KB; the limiter was the SDK HTTP client's body read (a blocking 1-byte
`recv()` followed by non-blocking ≤1 KB drains, each a round trip to the
lwIP thread). Reading the body with direct `OTA_CHUNK_SIZE` `recv()` calls
after the headers brings the same image to ~5.7 s, of which ~5.2 s is flash
programming ([ota-flow.md](../30-processes/ota-flow.md) § Streaming download
and resume). `[probe]` 2026-09-20

### FreeRTOS heap (`freertos_heap_192k.patch`)

Petfeeder links `minicli/inc/FreeRTOSConfig.h`, not the mqtt_client copy.
Patch raises `configTOTAL_HEAP_SIZE` to `[tune]` 192 KB so OTA preflight can
reclaim idle task stacks and still spawn the `[tune]` 12 KB `ota_dl` worker.
`[design]`

### STA ready wait (`lwip_net_ready_timed.patch`)

Adds `lwip_net_ready_timed(timeout_ms)` beside SDK `lwip_net_ready()`.
`wifi_port.wait_ready` blocks on the same binary semaphores (`PORT_SECURE`,
DHCP) as the SDK helper instead of polling link status, so the connect task
wakes on the event rather than on a poll tick. `[design]`

### MQTT read short-poll (`mqtt_read_peek_before_select.patch`)

The Paho MQTTClient-C `mqtt_read()` implementation uses a single blocking
`select()` call. On MT7682 with LwIP, a race exists between `rcvevent`
check and semaphore wait: data arriving in the gap is missed until select
timeout. The patch replaces the single select with a short-poll loop
(200 ms intervals until deadline). This eliminates subscribe timeouts and
ensures SUBACK is processed within 200 ms of arrival. `[design]`

### Display boot before Wi-Fi SPI (`mqtt_sys_init_display_boot.patch`)

On MT7682, WFCI (`wfcm_spi.c`) uses GPIO12–16 for SPI to the Wi-Fi N9.
AW9523B shares GPIO14 (reset), GPIO15 (I2C SCL), and GPIO16 (I2C SDA).
`connsys_init()` reclaims those pins; AW9523B I2C NACKs if touched afterward.

Patch `firmware/patches/mqtt_sys_init_display_boot.patch` calls
`display_boot_run()` in SDK `system_init()` after `move_iot_rom_data_to_ram()`
and **before** `log_init()` / `connsys_init()`. Boot self-test blanks the panel
and drops the display rail before WFCI SPI claims GPIO12–16. `main.c` does not
call `display_boot_run()` — the hook lives only in the patched SDK copy.

GPIO13–16 must stay `nc` / `in` in `pins.conf`; muxing them at EPT
apply breaks AW9523B I2C (`[probe]` 2026-06-10).

Verify after `source tools/build-env.sh`:

```
grep display_boot_run external/linkit-sdk-v4.7.1/project/mt7682_hdk/apps/mqtt_client/src/sys_init.c
```

Runtime GPIO expander, display, ADC, and UART2 access after Wi-Fi start use
`wfci_bus_port` — see [wfci-bus-arbitration.md](../30-processes/wfci-bus-arbitration.md)
and `ports.md` § `wfci_bus_port`. `wfcm_bus_loan.c` implements
`wfcm_bus_loan_begin()` / `wfcm_bus_loan_end()` (SPI deinit/reinit on
GPIO14–17). `wfci_bus_sync_init()` and `wfci_bus_wifi_spi_active(true)` run
after `connsys_init()` in `sys_init_wfci_bus.patch`.

GPIO17 is WFCI SPI CS and AUXADC input — jam detection and battery reads use
short `ADC` profile loans, not continuous GPIO17 hold.

### Application logging (`app_log`)

| Setting | Location | Default |
|---------|----------|---------|
| `APP_LOG_LEVEL` | `firmware/GCC/feature.mk` | `debug` |
| `MTK_DEBUG_LEVEL` | `firmware/GCC/feature.mk` | `info` |
| `MTK_MQTT_DEBUG_ENABLE` | `firmware/GCC/feature.mk` | `n` |

Module: `firmware/inc/app_log.h`, `firmware/src/app_log.c`. Linked in
`firmware/GCC/Makefile` and host `firmware/test/Makefile`.

### Feed config (`feed_config`)

Module: `firmware/inc/feed_config.h`, `firmware/src/feed_config.c`. Loads and
stores `feed/child_lock` via `config_port`. Linked in `firmware/GCC/Makefile`
and host `firmware/test/Makefile` (`HOST_SRCS`).

Child-lock blocked feedback (`display_child_lock_indicator.c`) blanks digits and
blinks `DISPLAY_ICON_CHILD_LOCK` for `[tune]` 1 s; `cancel()` stops feedback
when the combo toggles lock. Combo partner gestures are suppressed in
`button_gesture.c` (session from both-down until both-up) and dropped in
`app.c` after `CHILD_LOCK_TOGGLE` in the same drain batch — linked alongside
other display indicator helpers.

SDK syslog stays at `info`; curated application lines use `app_log` via the same
`log_write()` console path (`io_def.c`). Console hardware is initialized by
`bsp_io_def_uart_init()` in `prvSetupHardware()` before `app_log_init()` —
`app_log` must not deinit/reinit UART0. `app_log_uart_boot.patch` calls
`app_log_init()` after display boot to reset mirror-sink state only.

Host tests compile `app_log.c` with `HOST_TEST` — default sink is `stdout`.
See [app-logging.md](../30-processes/app-logging.md).

`make test-host` runs `check-no-printf` first: bare `printf()` in
`firmware/src/*.c` fails the build (`app_log.c` is exempt). Use `snprintf` for
string assembly; route UART diagnostics through `app_log_*`.

### Admin HTTP stop latency (`httpd_select_1s.patch`)

The SDK `httpd_main()` loop wakes from `select()` every 10 s and only then
notices `HTTPD_STATUS_STOPPING`, so stopping the LAN web UI at OTA preflight
took up to 10 s. The patch shortens the `select()` timeout to `[tune]` 1 s;
the stop completes within a second and the OTA window opens sooner. `[design]`

### Remote telnet CLI (`REMOTE_CLI_ENABLE`)

| Setting | Location | Default |
|---------|----------|---------|
| `REMOTE_CLI_ENABLE` | `firmware/GCC/feature.mk` | `y` (current bring-up default); must be `n` before production release |

When `y`, `remote_cli.c` and `console_uart.c` link into the ARM image;
`console_mux.c` is always linked (UART override mux when remote CLI is enabled).
`remote_cli` starts after `EVT_WIFI_STA_READY`. Host tests compile the session
mux and log-mirror logic with `HOST_TEST` (no lwIP).

See [uart-console.md](../30-processes/uart-console.md) § Remote telnet console.

## `tools/build-env.sh`

1. Symlink `petfeeder` app bridge under `project/mt7682_hdk/apps/`.
2. Symlink IV2001 board config into SDK `config/` and `driver/board/`.
3. Sync patches via `tools/sync-sdk-patches.sh` (reset SDK + apply `series`).
4. Generate linker scripts and pinmux header (`tools/gen-board-files.py`).
5. Wire `arm-none-eabi-gcc` into PATH and SDK-expected symlink paths.

## Test-driven development

Strict red/green/refactor. `[design]`

### Host tests

```
make test-host
```

Unity (vendored in `firmware/test/unity/`). Fakes in `firmware/test/fakes/`.
No FreeRTOS dependency.

### Web UI client tests

```
make test-web
```

Node.js (`node --test`) runs `tools/web/test_logic.mjs` against
`tools/web/logic.mjs` — weekday masks, POST body shapes, and formatters aligned
with [web-ui-client.md](../30-processes/web-ui-client.md). HTTP route handlers
stay in `make test-host` (`test_web_api.c`, `test_schedule_cmd.c`). No npm or
browser automation in the default test loop. Firmware builds invoke
`html-minifier-next` via `npx` in `tools/web/build.sh` (pinned version;
first run may fetch the package). Local layout preview:
`make preview-web` (`tools/web/dev_server.mjs` + `mock_api.mjs`, unminified).

### Build tool tests

```
make test-tools
```

Python `unittest` covers `tools/gen-board-files.py` against a synthetic linker
template, plus the committed `pins.conf` and `memory_map.h`. The OTA bench
scripts run against a simulated feeder. Needs no SDK, broker or hardware.

### On-target tests

Cross-compiled; triggered via UART CLI (see
[uart-console.md](../30-processes/uart-console.md)) or MQTT. Validate
adapters against real HAL.
