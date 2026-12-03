# Quasar Keys

A Windows app for Roblox piano players. It locks your keyboard to a musical scale, so every key you press is in key. Pick a root note and a scale (Phrygian dominant, harmonic minor, pentatonics and more), and your keys play consecutive notes of it. Black keys are handled for you, so you never need Shift.

## Features
- 15 built-in scales, any root note, or build your own with the 12 note circles
- Edit any single key: click it, then press the Virtual Piano key it should play
- Save keybind setups as named loadouts
- Transposition from -24 to +24 semitones (F6 / F7 while playing)
- Remaps keys **only while Roblox is the active window**; F8 turns it on and off
- Live piano and keyboard map, with practice mode and sound inside the app

## Download
Grab `QuasarKeys.exe` from the [Releases](../../releases) page. No install needed.

Windows may show a SmartScreen or antivirus warning because the app is unsigned and watches the keyboard (it has to, to remap keys). The full source is in this repo if you want to check or build it yourself.

## Run from source
```
pip install pywebview
python app.py
```

## Build the exe yourself
Double-click `build.bat`, or push a tag like `v1.0.0` and the included GitHub Action builds `QuasarKeys.exe` and attaches it to a release.

## How it works
A Windows low-level keyboard hook swallows your physical key and sends the Virtual Piano key for the note instead. Settings and loadouts are saved in `%APPDATA%\QuasarKeys`.

## Notes
- Windows only. Built for the standard 61-key Virtual Piano layout.
- This sends synthetic key presses. Check Roblox's current rules and any game's rules before using it. Use at your own risk.
