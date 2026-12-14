# Killzone Shadow Fall · Steam Deck

**English** · [Русский](README.ru.md)

![Killzone Shadow Fall on Steam Deck OLED](docs/images/deck-cover.png)

**SteamOS · Vulkan · HDR10 · FSR 3.1 · Preview 1**

Play the single-player campaign from Gaming Mode. Keep your thumbs on the sticks while you command the OWL, tune the picture from the in-game menu, and install everything right on your Deck.

**[Download the installer](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/download/deck-preview-1/Install-Killzone.sh)**  ·  [Standalone AppImage](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/tag/deck-preview-1)  ·  [Setup guide](#install-on-steam-deck)

> Bring your own extracted game files. We tested **CUSA00190, version 01.81** on Steam Deck OLED. The download contains the port only.

## Built for the handheld

- **Steady 30 FPS on our Chapter 6 route.** The port prepares more graphics pipelines before play and keeps the render queue short for responsive aiming. Busy scenes can still dip below 30.
- **HDR10 in Gaming Mode.** Steam Deck OLED recognizes the HDR signal. The port converts the original SDR image to PQ for HDR output.
- **Tune the picture while you play.** Switch between 960×540, 1280×720 and 1280×800, cycle through Off / FSR 1 / FSR 3.1, and adjust detail distance (LOD) in the display menu.
- **Native Linux AppImage.** The game’s x86-64 code runs on the Deck CPU. The compatibility layer handles system calls and translates graphics commands to Vulkan. No Proton required.

**Start with 1280×720, 50% LOD and the in-game 30 FPS cap.** At 30 FPS each frame has 33.3 ms. On a 70-second flight through Chapter 6, checkpoint 3, we measured **30.00 FPS in both cold runs** with the expanded catalog. Frames longer than 50 ms fell from 25 and 24 to **one per run**. The first comparison took 2.3 seconds longer to warm up. [See all six runs](docs/deck/escape-catalog-results.json)

## Command the OWL without leaving the sticks

![Steam Deck rear buttons and OWL mode wheel](docs/images/deck-owl.png)

In Steam Input, enable the rear buttons. Assign **View** to each one and add the corresponding D-pad direction as a **sub command** so both fire together. The installer leaves your layout alone.

**L4** ↑ Up · **L5** ↓ Down · **R4** ← Left · **R5** → Right

## Install on Steam Deck

1. Hold Power and select **Switch to Desktop**. Open this page on the Deck. **Steam + X** opens the keyboard.
2. Download [Install-Killzone.sh](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/download/deck-preview-1/Install-Killzone.sh). If the browser displays text, use **Save Link As**. In Dolphin, right-click the file in Downloads → **Properties → Permissions → Is executable**. Open it and choose **Run in Konsole**.
3. The script downloads about 177 MiB, checks SHA-256 and opens the launcher. No administrator password is needed. Select **Browse** and choose the folder containing both `eboot.bin` and `sce_sys/param.sfo`. A microSD card works too. If prompted, select the separate 01.81 update folder for the same region.
4. Click **Play** once, then exit. In Dolphin open `~/Applications/Killzone`, right-click **Killzone.AppImage** and choose **Add to Steam**.
5. In Steam, open the shortcut’s **Properties**. Enter `--play` in **Launch Options** to skip the launcher. Leave forced compatibility tools off. Return to Gaming Mode and look under **Non-Steam**.

### Starting with a .pkg file?

For a compatible package you own, download the Linux x86_64 AppImage from [PKGUnbox](https://github.com/dievo/PKGUnbox/releases). Allow execution as in step 2 and double-click it. Extract the base package to an empty folder such as `~/Games/Killzone`. Extract the matching 01.81 update separately if needed. Keep enough space for both the packages and extracted files. Return to step 3. An update alone is insufficient. If the tool cannot extract an encrypted package, you’ll need your own unpacked copy with a usable executable.

### Saves and updates

Open the AppImage from Dolphin to change game folders. The default data folder is `~/.local/share/kzsf` (**Ctrl + H** reveals hidden files). Keep the same Steam shortcut to retain your controller layout. The installer backs up a replaced build as `Killzone.AppImage.previous`. For manual installation, [download the AppImage](https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/tag/deck-preview-1), mark it executable and follow steps 3–5 using its actual location.

## Credits

Unofficial Steam Deck fork of [lesca-191204’s PC port](https://github.com/lesca-191204/killzone-shadowfall-pc), using graphics components from [shadPS4](https://github.com/shadps4-emu/shadPS4). Unaffiliated with Sony Interactive Entertainment or Guerrilla Games.

[License](LICENSE) · [Linux build guide](packaging/linux/README.md) · [Engineering notes in Russian](docs/deck/ENGINE.md)
