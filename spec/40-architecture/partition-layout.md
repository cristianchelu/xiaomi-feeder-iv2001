# Flash partition layout

## Physical flash

**2 MB** (2,097,152 bytes) SPI NOR, Winbond W25Q16DW or GigaDevice GD25LQ16.
Mapped at `0x08000000`–`0x08200000`. See
[flash.md](../10-hardware/flash.md). `[probe]`

## SDK default layout (4 MB, does not fit)

The SDK's linker scripts and `memory_map.h` assume 4 MB:

| Region | Base | Size |
|---|---|---|
| HEAD_1 | 0x08000000 | 4 KB |
| HEAD_2 | 0x08001000 | 4 KB |
| Bootloader | 0x08002000 | 64 KB |
| CM4 (app) | 0x08012000 | 2344 KB |
| FOTA reserved | 0x0825C000 | 1612 KB |
| NVDM | 0x083EF000 | 64 KB |
| WiFi TX power | 0x083FF000 | 4 KB |

This layout must be replaced entirely. `[design]`

## IV2001 partition table (2 MB, A/B dual-bank)

```
Address        Region         Size     Notes
0x08000000     HEAD_1          4 KB    N9 header (reserved by SDK)
0x08001000     HEAD_2          4 KB    CM4 header (reserved by SDK)
0x08002000     Bootloader     64 KB    Boot selector + A/B control block
0x08012000     Bank A        952 KB    Active firmware (default)
0x08100000     Bank B        952 KB    Inactive / OTA target
0x081EE000     NVDM           64 KB    Config storage (WiFi, MQTT creds)
0x081FE000     TX Power        4 KB    WiFi TX power calibration data
0x081FF000     (reserved)      4 KB    Pad to 2 MB boundary
0x08200000     --- end of flash ---
```

952 KB per bank. The SDK's FOTA WiFi example compiles to ~700–800 KB,
leaving headroom for application features. `[design]`

## A/B control block

Located at flash offset `0xF000` (absolute `0x0800F000`), in the last
4 KB sector of the 64 KB bootloader region — above the linked bootloader
code. The slot at `0x8000` (`0x08008000`) falls inside linked bootloader
`.text` and is not used for the control block.
Format matches LinkIt SDK dual-image FOTA (see
[sdk-reference.md](sdk-reference.md)):

| Field | Offset | Size | Value |
|-------|--------|------|-------|
| Magic | 0x00 | 4 B | `0x4455414C` ("DUAL") |
| Active flag | 0x04 | 4 B | `0xABCDDCBA` (Bank A) or `0x54322345` (Bank B) |
| SHA-512 hash | 0x08 | 64 B | Image integrity hash of active bank |
| Unverified | 0x48 | 4 B | `1` while the active slot awaits crash-free confirm; `0` when confirmed |
| Boot attempts | 0x4C | 1 B | Bootloader strike counter while `unverified` is set; cleared on confirm |
| Rolled back | 0x4D | 1 B | `0xA5` written by the bootloader when the strike limit toggles banks; any other value means no pending rollback report. The application clears it once it has taken the report ([ota-flow.md](../30-processes/ota-flow.md) § Slot health) |
| (reserved) | 0x4E | — | Pad to sector boundary |

The bootloader reads the control block before jumping. Logic:

| Condition | Boot target |
|-----------|-------------|
| Magic valid, flag = A mark | Bank A (`0x08012000`) |
| Magic valid, flag = B mark | Bank B (`0x08100000`) |
| Magic invalid or flag = 0xFF (erased flash) | Bank A (safe default) |

### Slot health (`unverified` / `boot_attempts`)

Every bank swap (OTA apply, UART `bank switch`) sets `unverified = 1` and
`boot_attempts = 0`. The application clears both on
crash-free confirm (`[tune]` 60 s uptime without reset). While
`unverified` is set, the bootloader increments `boot_attempts` on each boot;
at `[tune]` `BOOT_MAX_ATTEMPTS = 3` it toggles the active bank, resets
`boot_attempts` to `0`, and keeps `unverified = 1` until the application
confirms the new slot.

Erased flash (`0xFF`) in `unverified` or `boot_attempts` is treated as
not unverified / zero attempts (backward compatible with pre-slot-health
images).

## Regions detail

### HEAD_1 / HEAD_2

SDK-reserved headers for N9 and CM4 firmware metadata. Written by the SDK
build tools during image generation. Not modified by application code.

### Bootloader

Custom bootloader based on the LinkIt SDK `bootloader` example. Reads the
A/B control block and jumps to the active bank via `fota_dual_image`.

### Bank A / Bank B

Each bank holds a complete application firmware image. During OTA, the
download writes to the inactive bank while the active bank continues
running. On successful verification, the control block's active flag is
flipped and the device reboots.

Erase units during OTA are chosen per bank edge, never crossing one: a
64 KB block only where the address is 64 KB-aligned and the block ends at
or before the bank end, else a 32 KB block under the same rule, else a
4 KB sector. Bank A (`0x08012000`, not block-aligned; the control block
sits below it at `0x0800F000`) therefore starts with six sectors and one
32 KB block before 64 KB blocks; bank B ends `0xE000` short of a 64 KB
boundary at the NVDM base (`0x081EE000`) and finishes with one 32 KB block
and six sectors. `[design]`

### NVDM

Non-Volatile Data Management region. Stores WiFi credentials, MQTT broker
config, schedule data, calibration values, and tunable parameters.

### TX Power

WiFi TX power calibration data. Written once during manufacturing or
initial setup. Referenced by the WiFi driver at boot.

## CM4 cache regions

The CM4 executes the application in place (XIP) from SPI flash through a
32 KB cache split into address-range regions (`hal_cache_region_config`;
start and size 4 KB-aligned, any length). `[design]`

| Region | Range | Size | Contents |
|--------|-------|------|----------|
| 0 | `0x08012000`–`0x081EE000` | 1904 KB | Bank A + Bank B (`XIP_CACHE_BASE`, `XIP_CACHE_LENGTH` in `memory_map.h`) |
| 1 | `0x14200000`–`0x14260000` | 384 KB | Virtual SYSRAM |

Both application banks lie inside region 0, so the running image executes
cached whichever bank is active. NVDM, TX power, and the pad sector stay
uncached. Region 0 is installed by `mqtt_sys_init_cache_dual_bank.patch`
(see [build-integration.md](build-integration.md) § Dual-bank cache region).

`hal_flash_read()` is a `memcpy` from the XIP window, so a read of a bank
after programming it goes through the cache. Code that hashes a freshly
written bank invalidates that address range first — see
[ota-flow.md](../30-processes/ota-flow.md) § Verification.

## Flash combo table

The SDK's flash combo table omits both flash parts. They are added by
`firmware/patches/flash_combo_w25q16dw.patch` and
`firmware/patches/flash_combo_gd25lq16.patch` during build setup. See
[build-integration.md](build-integration.md). `[design]`
