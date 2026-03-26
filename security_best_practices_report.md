# Security / Reliability Status Report

Updated: 2026-03-25

## Executive Summary

I reviewed the repository's Python source, build/config handling, and recent macro logic changes with a focus on:

- malicious behavior
- hidden injection tricks
- security/privacy problems
- reliability bugs
- quality-of-life issues

Current assessment: this still looks like a legitimate local desktop automation tool, not malware.

I did **not** find evidence of:

- arbitrary code execution (`eval`, `exec`, dynamic code loading)
- persistence/startup installation
- registry tampering or scheduled-task abuse
- non-user-initiated remote shell behavior
- non-Discord data exfiltration
- hidden Unicode control-character injection (bidi / zero-width / BOM-style tricks)
- JavaScript/browser injection surface in the main app source

The only intentional outbound network path in the reviewed code is the optional Discord webhook integration.

## Fixed Since The Original Audit

These earlier findings are no longer current:

1. Reel failures are no longer counted as successful catches.
2. Screenshot Discord notifications no longer upload the full monitor by default.
3. Webhook HTTP failures no longer count as successful sends, and shutdown behavior is safer.
4. Webhook secrets now use OS keyring storage when available, with fallback only when necessary.
5. Color-mode tolerance is now wired into runtime detection.
6. The misleading negative release-timing behavior was removed by aligning UI/runtime semantics.
7. DXCAM now honors the selected monitor/output.
8. Duplicate hotkey rebinds are now blocked instead of only being warned about.
9. Conservative disconnect-dialog detection and reconnect support were added.
10. Config load/import and rod-profile load/save now enforce schema/type validation and numeric bounds.
11. The splash screen no longer uses a background thread; startup sequencing is now UI-loop-driven and idempotent.
12. Targeted automated tests now cover config sanitization and disconnect-dialog detection.

## Current Residual Risks

### RES-001: Disconnect detection is heuristic, not guaranteed

- Severity: Low
- Files:
  - `APEX/src/utils/roblox_state.py`
  - `APEX/src/core/fishing.py`
  - `APEX/src/app.py`

The reconnect flow only clicks when a center-screen dialog visually matches a conservative disconnect-style pattern. That is safer than blind clicking, but it can still miss real disconnects or occasionally misclassify unusual UI states until runtime-tested.

Recommended next step:

- Validate the detector against real disconnected-state screenshots and tighten thresholds if needed.

### RES-002: Preflight is still conservative, not full game-state validation

- Severity: Low
- Files:
  - `APEX/src/app.py`
  - `APEX/src/utils/roblox_window.py`

Preflight now checks capture health, Roblox presence, client size, monitor alignment, disconnect-state heuristics, foreground status, and whether Roblox is taking up enough of its monitor to be trustworthy. It still does not positively confirm exact in-game camera mode, zoom state, or other Roblox-specific state required for perfect runs.

Recommended next step:

- Add explicit game-state checks only where they can be detected reliably and safely.

### RES-003: Automated coverage is targeted, not full end-to-end gameplay replay

- Severity: Low
- Files:
  - `APEX/tests/test_config_validation.py`
  - `APEX/tests/test_roblox_state.py`

There is now automated validation for config sanitization and the disconnect-dialog detector, but there is still no full replay-based test suite for shake detection, reel tracking, and complete fishing sessions.

Recommended next step:

- Add screenshot/frame fixtures for more fishing states if you want broader non-live validation.

## Malicious Intent Assessment

I did not find code that suggests hidden malicious intent. The sensitive capabilities present are expected for this kind of macro:

- global keyboard/mouse automation
- screen capture
- optional Discord webhook notifications

Those capabilities are still worth treating carefully, but they match the declared purpose of the program.

## Verification Performed

- Repository-wide review of Python source under `APEX/src`
- Spot checks of build/config files and Git hooks/config
- Hidden-Unicode / injection-oriented source checks
- JavaScript / browser-surface checks
- Python syntax verification via:

```powershell
python -m compileall -q APEX
```

- Targeted automated tests via:

```powershell
python -m unittest discover -s APEX/tests -q
```

## Bottom Line

The previously reported high-impact issues are fixed in the current codebase. What remains is mostly reliability hardening and testability work, not evidence of malware or deliberate malicious behavior.
