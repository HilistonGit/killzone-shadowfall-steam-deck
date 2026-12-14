# Experimental Killzone Shadow Fall Linux package

This packaging path builds the KZSF Tk launcher, shared native loader and Vulkan renderer.
It is intended for campaign testing; the Windows multiplayer integration is not exposed.
It is not a verified Steam Deck release and makes no frame-rate guarantee.

## Build

Use a Linux build environment with the dependencies in `ci-deps.sh`. That script installs
system packages: do not run it on a Steam Deck or an existing workstation merely to try
this package. Prefer a disposable build environment. Initialize the git submodules first.

```sh
git submodule update --init --recursive
bash build.sh
bash packaging/linux/build.sh
```

The result is `dist/KillzoneShadowFall-x86_64.AppImage`. The manual Linux workflow builds
this name too. No game dump or artwork from the game is bundled. The existing workflow
can publish releases when explicitly dispatched with a tag; leave the tag empty for tests.

## Run

```sh
chmod +x KillzoneShadowFall-x86_64.AppImage
./KillzoneShadowFall-x86_64.AppImage
```

Choose your own KZSF 01.81 dump. After configuring it, `--play` skips the launcher window.
For Steam, add the AppImage as a non-Steam game and run it natively (no forced Proton).

Data lives in `${XDG_DATA_HOME:-$HOME/.local/share}/kzsf`. To keep saves, logs, shader
cache and downloaded FSR 4 assets together in a chosen directory, set an absolute path:

```sh
KZSF_USER_DIR="/path/to/Killzone/user" ./KillzoneShadowFall-x86_64.AppImage
```

The mounted AppImage remains read-only. Linux does not check or install Windows update
archives. Update the AppImage manually while preserving the data directory. FSR 4 is
optional and is not part of the initial validation target.

## Validation without a dump

```sh
python3 -B -m unittest discover -s tests -p test_kzsf_linux.py -v
bash -n packaging/linux/build.sh
bash -n packaging/linux/AppRun
```

The entry-point test uses a temporary fake launcher to verify arguments and writable
paths; it does not claim that a frozen AppImage or the game works. GUI testing also
requires Tk and a display. Full packaging requires native dependencies, PyInstaller,
Pillow and iced-x86. Gameplay, controller input, suspend/resume and FPS must be checked
on a Steam Deck with a dump after the package builds successfully.
