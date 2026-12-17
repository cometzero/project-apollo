# QBox Focused Workflows

## Component Intake

Identify the component owner before editing:

- reusable component or QEMU wrapper: `hsoc-stack/tools/qbox`
- Apollo-specific component or glue: `hsoc-stack/tools/qbox-platform`
- QEMU device/model implementation: `hsoc-stack/tools/qemu`

Trace construction from Lua `moduletype` through the C++ registration target,
CCI parameters, sockets, bindings, memory map, IRQs, and runtime log name.

## SystemC And TLM

Check:

- process kind, sensitivity, reset, event ordering, and delta-cycle behavior
- `sc_time` annotation and synchronization with QEMU
- initiator/target socket direction and binding cardinality
- address range, alignment, overlap, decode translation, and response status
- payload and extension lifetime, byte enables, streaming width, DMI, and
  `transport_dbg`

Use focused component tests and the smallest build target. A test must observe
behavior, not only object construction.

## Lua Platform

For every object verify:

- exact `moduletype` and loaded library
- stable object name and CCI path
- address, size, bind target, socket name, and IRQ line
- referenced QEMU instance and CPU ownership
- UART backend direction and interactive/noninteractive behavior
- artifact paths passed by the runner

Run `python3 scripts/test/validate_qbox_apollo_fvp_full_map.py` after map or
binding changes.

## QEMU Integration

Prefer existing `QemuInstanceManager`, `QemuInstance`, and qemu-component
patterns. Verify target architecture, machine/device type, CPU model, reset
vector, GIC/IRQ wiring, RAM ownership, clock/timer ownership, and character
backend setup. Keep new QEMU-side implementation minimal when a QBox/SystemC
model can own the integration behavior cleanly.

Build and test libqemu artifacts through the project QBox build contract. Do
not replace or delete generated sysroots to force discovery.

## Build Ladder

```bash
./yocto_build.sh qbox-apollo-qvp-native -c compile
./yocto_build.sh --bsp
```

Use the concrete configured machine in a shell command if `${MACHINE}` is not
exported.

## Runtime Ladder

1. Run static map and boundary checks.
2. Run the narrow component test.
3. Use a root interactive launcher only for login/BSP/manual debugging.
4. Run the fixed Apollo full system for AP and cross-domain changes.
5. Run the headless regression wrapper for timing/error comparisons.
6. Audit full-system coverage from the generated `result.json`.

```bash
./run_qbox_yocto.sh --headless --exit-after-pass
python3 scripts/test/audit_qbox_apollo_fvp_full_coverage.py \
  --result-json <runtime-result.json> \
  --output build/qbox-apollo-qvp/full-coverage-audit.json
```

For v2.3 Baremetal OTP changes, use a new `--rse-state-dir` and repeat
with that directory. Check `qbox-rse-provisioning.log` for DM, SE, BL2
validation and decryption in order. Inspect SAM trigger 4, DMA ACK, LCM
reset and integrity checker zero counts if progress stalls. Verify the
deployed OTP stays empty and the private seed is 64 KiB. Check
`rse_otp_auto_provision.action` in `result.json` for `created` then `reused`.
Report its `elapsed_s` separately from the main boot markers. Do not
publish OTP contents or key material.

Use the lower-level RSE runner only for focused RSE compatibility evidence.

`run_qbox_yocto.sh` replaces only managed sessions and processes owned by the
current UID. Use `--multi-session` to preserve existing QBox sessions. The
launcher passes `--no-post-login-probe` even in headless mode. Use the
canonical Python runner with post-login probes for full qualification.

For source-level debug, select one of `qbox`, `rse`, `si_cl0`, `si_cl1`,
`tf-a`, `u-boot`, or `linux` with the root launcher. Interactive mode requires tmux. Probe and server modes run headless.

## Evidence

Record the exact binary, Lua config, images, command, timeout, result JSON,
per-domain logs, and the earliest failure. A running process, open tmux pane,
or CMake success is not boot proof.
