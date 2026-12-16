# Killzone Shadow Fall · Steam Deck

**English** · [Русский](README.ru.md)

![Killzone Shadow Fall on Steam Deck OLED](docs/images/deck-cover.png)

**🎮 SteamOS  ·  ⚡ 30 FPS  ·  🌈 HDR10  ·  🚀 FSR 3.1  ·  🦉 OWL  ·  v0.2.0**

[Linux x64 v0.2.0](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/tag/v0.2.0) includes a RecompLauncher manifest. For local setup, extract the tar.gz into an empty folder and use Developer tools → Add a build. Select your extracted CUSA00190 folder. Use a matching 01.81 update if needed. RecompLauncher keeps a separate profile under recompdata. Display overrides require Gaming Mode.

**New in v0.2.0** · Automatic profiles for three scenes on Steam Deck OLED. The slowest five seconds on our Chapter 4 station route improved from 23 to 29.2 FPS. Some cinematics still dip below 30.

## Take Vekta with you

From the streets of New Helghan to rooftop firefights, play the campaign wherever you go. Direct the OWL without taking your thumbs off the sticks and tune the picture mid-mission.

### [⬇️ Install on Steam Deck](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/download/v0.2.0/Install-Killzone.desktop)

> Bring your own game files. Tested with **CUSA00190 · 01.81**. The download contains the port only.

## ✨ Made for Steam Deck

- **⚡ Stable 30 FPS** — the in-game cap and scene-specific performance profiles help keep frame times even.
- **🌈 HDR10 on OLED** — Gaming Mode recognizes the HDR signal and displays the HDR badge by the brightness slider. The port maps the original SDR image to PQ.
- **🎯 Responsive aiming** — a shorter render queue reduces the delay between moving the stick and seeing the camera turn.
- **🚀 FSR 1 and FSR 3.1** — compare both upscalers or turn scaling off from a single display setting.
- **🖥️ Three resolutions** — switch between 960×540, 1280×720 and 1280×800 without restarting. Adjust detail distance (LOD) independently.
- **🔥 Fewer first-run hitches** — the port prepares known graphics pipelines ahead of time and reuses texture upload buffers.
- **🦉 Four OWL modes at your fingertips** — the rear-button layout below lets you direct the drone while moving and aiming.
- **🐧 Native SteamOS** — x86-64 game code runs on the Deck CPU, with graphics commands translated to Vulkan. No Proton or administrator password required.

## 📲 Install without a PC

1. In **Desktop Mode**, download the [installer](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/download/v0.2.0/Install-Killzone.desktop) and open it from Downloads. Choose **Execute** if prompted. If required, enable **Properties → Permissions → Is executable** in Dolphin.
2. Save your progress in other games and allow Steam to restart. Setup downloads and verifies the AppImage, looks for your game and adds the Steam shortcut. Pick an account if you have several.
3. Open **Gaming Mode → Library → Non-Steam → Killzone Shadow Fall**. If the launcher appears, select the folder containing `eboot.bin` and `sce_sys/param.sfo`, then press **Play**.

First-time setup searches `~/Games`, `~/Downloads` and microSD. Open `~/Applications/Killzone/Killzone.AppImage` in Dolphin to change folders. Default saves and settings live in `~/.local/share/kzsf`.

<details><summary>📂 Starting with a .pkg or a separate update?</summary>

For a compatible package you own, download the Linux x86_64 AppImage from [PKGUnbox](https://github.com/dievo/PKGUnbox/releases). Allow execution as in step 1 and double-click it. Extract the base package to an empty folder such as `~/Games/Killzone`. Extract the matching 01.81 update separately if needed. Keep enough space for both the packages and extracted files. Return to step 3. An update alone is insufficient. If the tool cannot extract an encrypted package, you’ll need your own unpacked copy with a usable executable. Select the update folder if prompted.

</details>

## 📊 From 25 slow frames to one

Demanding scenes can still dip below 30 FPS. Here’s what changed after we added 452 pipeline recipes.

**Start with 1280×720, 50% LOD and the in-game 30 FPS cap.** At 30 FPS each frame has 33.3 ms. On a 70-second flight through Chapter 6, checkpoint 3, we measured **30.00 FPS in both cold runs** with the expanded catalog. Frames longer than 50 ms fell from 25 and 24 to **one per run**. The first comparison took 2.3 seconds longer to warm up. [See all six runs](docs/deck/escape-catalog-results.json)

## 🦉 Command the OWL without leaving the sticks

![Steam Deck rear buttons and OWL mode wheel](docs/images/deck-owl.png)

In Steam Input, enable the rear buttons. Assign **View** to each one and add the corresponding D-pad direction as a **sub command** so both fire together. The installer leaves your layout alone.

**L4** ↑ Up · **L5** ↓ Down · **R4** ← Left · **R5** → Right

[AppImage](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/tag/v0.2.0) · [Installer source](Install-Killzone.sh)

## Credits

**Hiliston** maintains the Steam Deck edition. **OpenAI Codex** contributed code, profiling and automated tests.

Unofficial Steam Deck fork of [lesca-191204’s PC port](https://github.com/lesca-191204/killzone-shadowfall-pc), using graphics components from [shadPS4](https://github.com/shadps4-emu/shadPS4). Unaffiliated with Sony Interactive Entertainment or Guerrilla Games.

[License](LICENSE) · [Linux build guide](packaging/linux/README.md) · [Engineering notes in Russian](docs/deck/ENGINE.md)
