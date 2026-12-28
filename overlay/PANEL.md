# WRAITH NR1 hardware panel

This optional Windows x64 companion shows CPU and GPU utilization, temperature, power, system memory and video memory in a compact panel. It uses an independent click-through window. The renderer supplies the FPS and frame-time display. Both layouts show the rate of successful presentations including generated frames once the first valid sampling window completes. During warm-up, a reset, or a window with no generated pictures, the display falls back to engine FPS. The adjacent frame time and slowest 1% use engine milliseconds. The counter does not measure monitor scanout or input latency.

## Build

Keep `Build.ps1`, `WraithSensors.cpp`, `WraithSensors.rc`, and `WRAITH.png` together. Install the Visual Studio C++ x64 build tools and a Windows 10 or 11 SDK, then run `.\Build.ps1` in PowerShell. The script discovers the installed compiler, embeds the PNG and writes `WraithSensors-nr1.exe` and `build-result.json`. Only the executable is needed at runtime.

## Check the layout

Run `.\WraithSensors-nr1.exe --preview` to write PNG samples for six display heights. No visible window or live sensor readings are involved. The final digit of the filename selects example values (0), long readings (1) or unavailable sensors (2). A return code of 14 means the embedded image did not load and the geometric fallback was used.

Run `.\WraithSensors-nr1.exe --test` to sample hardware for ten seconds and check the hidden window at five scales. The results go to `test.csv`. Return code 9 means at least one utilization or temperature reading was unavailable.

## Use

Place `WraithSensors-nr1.exe` inside the installation's `Telemetry` directory. The sibling `bin` directory must contain the running `larp.exe`. Start the companion with `--attach` followed by the game's process ID. It checks the executable path before attaching. The alternative `--wait` takes the launcher's process ID and waits for that launcher's game child.

Use **Ctrl+Alt+U** to toggle the panel while the game is in the foreground. It hides when the game loses focus and exits with the game. The panel can be replaced by closing just the companion process, copying the replacement and attaching it to the same game process.

CPU utilization falls back to Windows counters. CPU temperature and power require fresh MSI Afterburner shared-memory readings. GPU readings use the NVIDIA driver library in the system directory. Missing values appear as dashes. The panel requires no game memory access or additional driver installation.

The panel writes local sensor diagnostics to `last-panel-nr1.txt`. Keep local diagnostics, previews, binaries and the `obj` folder out of a source-only distribution.

