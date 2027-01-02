# Enshrouded Base Transfer

Copy a base you built in Enshrouded 1.0 into another world. The base goes in the same spot on the map. You can also decide whether to bring its stored items, animals, and crops.

[![Download beta](https://img.shields.io/badge/Download-beta-238636)](https://github.com/CoDrazen/Enshrouded-Base-Transfer/releases)
[![License: CC BY-NC-SA 4.0](https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-536B89)](https://github.com/CoDrazen/Enshrouded-Base-Transfer/blob/main/LICENSE)
[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-B93745?logo=kofi&logoColor=white)](https://ko-fi.com/codrazen)

> ☕ If EBT helped you bring a favorite base into another world, you’re welcome to [buy me a coffee on Ko-fi](https://ko-fi.com/codrazen). Giving the repo a ⭐ star on GitHub also helps other Enshrouded players find it. Thanks for trying it! 🙂

## Download and open the app

1. Download **EBT-v0.4.2-beta.zip** from [GitHub Releases](https://github.com/CoDrazen/Enshrouded-Base-Transfer/releases).
2. Extract the whole ZIP into its own folder.
3. Open the launcher for your computer.

   - **Windows 10 or 11 (64-bit).** Double-click **Start on Windows.vbs**. If it will not open, try `run.bat`.
   - **Linux (64-bit Intel or AMD).** Open **Start on Linux.desktop**. Choose **Allow Launching** if your file manager asks. The first launch may take a few seconds. If the launcher will not open, open a terminal in the extracted folder and run `sh run.sh`.

The download includes everything the app needs to start on a supported desktop. It runs offline.

## What’s new in v0.4.2-beta

- Fixed an export error caused by an empty storage record the app did not recognize. The error could block exports even with all optional contents turned off.
- Added transfer support for standard and tower teleport platforms. Their saved links are preserved. Links to destinations outside the base depend on those destinations being available in the receiving world.

## Update the app

Select **Check for updates** near the language menu. If a newer beta is available, a bar at the bottom of the app shows two options.

- **View release on GitHub** opens the release notes and manual download.
- **Update now** downloads and checks the ZIP, then restarts the app to install it. If a transfer is in progress when the download finishes, finish the transfer and choose **Update now** again.

The updater keeps your settings, **Base Builds**, world saves and backups. You can export and import while offline. The update check and download need an internet connection.

If you’re upgrading from v0.3.x, download the ZIP above and extract it into a new folder. Copy **Base Builds** and `settings.ini` from your previous folder to bring over your packages and settings.

## Choose your language

Use the dropdown in the upper-right corner of the app to choose **English**, **Français**, **Español**, **Português**, **Deutsch**, **Русский**, **简体中文** (Simplified Chinese), **한국어** (Korean), or **Polski**.

The app starts in English and remembers your choice the next time you open it. You can switch languages while reviewing an import. The single **Português** option uses wording for players in Portugal and Brazil. The app includes fallback fonts for Simplified Chinese and Korean.

## Find your world save and make a test copy

A **world save** is the file Enshrouded uses to remember a world. World files have names like `world0.ksd` and `world1.ksd`. The app shows the world name after you pick a file so you can check you chose the right one.

1. Close Enshrouded.
2. Open your save folder. On Windows, a local save is usually in `Saved Games\keen games\Enshrouded\default` inside your user folder. You can paste `%USERPROFILE%\Saved Games\keen games\Enshrouded\default` into the File Explorer address bar.
3. Copy the world file you want to **import into**. Paste it into a separate folder, such as **EBT Test Saves** on your desktop. Keep the same filename.
4. Use the file in **EBT Test Saves** as your destination in the app.

If you use Steam Cloud or cannot find your save, see [Keen Games’ guide to save locations and world slots](https://enshrouded.zendesk.com/hc/en-us/articles/17764283835677-Save-Game-Management).

<details>
<summary>Finding a local save on Linux</summary>

**Browse** in the app can find local Enshrouded saves in common Steam folders. If it opens elsewhere, find your Steam library in your file manager and look for this folder inside it.

```text
steamapps/compatdata/1203620/pfx/drive_c/users/steamuser/Saved Games/keen games/Enshrouded/default
```

Your Steam library may be on another drive or in a hidden folder.

</details>

## Export a base

1. In **Export**, click **Browse** next to **World save**. Choose the world that already contains the base you want to copy.
2. Choose the base by its saved name.
3. Turn on any extras you want to include. The switches start **Off**.
4. Click **Export base…** and save the file. The app suggests its **Base Builds** folder.

The file you just saved ends in `.ensbase`. It contains the base and the extras you chose. Use this file when you import the base.

## Import the base into your copy

1. In **Import**, click **Browse** next to **Source save or base package**. Choose the `.ensbase` file you exported.
2. Click **Browse** next to **Destination world save**. Choose the `.ksd` file in **EBT Test Saves**.
3. Turn on the extras you want to bring. A switch appears when the package contains that extra.
4. Check the preview. It shows where the base will go and whether there is room for it. If **Import base…** is greyed out, read the message under **Destination checks**.
5. Click **Import base…**, check the file path in the confirmation, and confirm.

The app makes a backup beside your selected file before updating it. For example, the backup for `world0.ksd` is named `world0.ksd.before-import`. The destination world's Flame level stays the same.

### Check the result in Enshrouded

Use an empty slot under **Local** in Enshrouded to play the test copy. Close the game, copy the edited file into the local save folder, and name it for the empty slot. For example, slot 3 uses `world2.ksd`. Check that the chosen slot and filename are free before copying. Then reopen Enshrouded and load that slot.

[Keen Games lists the filenames for world slots.](https://enshrouded.zendesk.com/hc/en-us/articles/17764283835677-Save-Game-Management)

### Restore the backup

1. Close Enshrouded.
2. In the folder where you imported the base, move the edited world file to another folder so you can keep it.
3. Make a copy of the `.before-import` backup in its original folder. Rename the new copy to the name the world file had before the import, such as `world0.ksd`.

If you imported more than once, the later backups have numbers on the end. Use the backup from just before the import you want to undo.

## Common questions

**What are the extras?** You can choose chest contents, workstation contents, livestock and released fish, and planted crops. Turn an option on during export to put it in the file, then on during import to bring it into the other world.

**Why is the import blocked?** The base might overlap an existing base, or the world may have reached a limit for altars, water dispensers, workstations, or animals. The preview calls workstations **Factories** and shows which check needs attention.

**What does “older world save format” mean?** The beta reads supported Enshrouded 1.0 saves. Open and save a copy of your older world in Enshrouded 1.0, then choose the updated save in the app.

**What are the expected altar knowledge entries?** Enshrouded may add journal or tutorial entries after it loads the imported altar. The preview shows the entries it expects. The world’s Flame level stays the same.

**What is the Quest Pieces chest?** When you bring chest contents, the app puts pieces from unfinished collections in a **Quest Pieces** chest near the imported altar. It adds a second chest beside the first only if the pieces need more room. The preview shows how many chests are needed and warns if it cannot find a spot.

**Can I keep quest items in their displays?** With **Bring chest contents** on, turn on **Keep quest items on display**. The switch starts off. The preview lists unfinished collections that the game may complete when you load the world. Already completed collections can keep their pieces on display with either setting.

**Why are some chests invisible after I load the world?** If they still open normally, **fast-travel to a different base, then return**. This made the chests visible again in testing. Repeat the trip if the chests turn invisible again after rejoining.

## Report a problem

Open a [GitHub issue](https://github.com/CoDrazen/Enshrouded-Base-Transfer/issues) with your operating system, your Enshrouded version, and the steps you took. Include the exact error or a screenshot if you have one. Keep your world saves and backups on your computer.

The portable ZIP was tested on Windows and on Ubuntu running in WSLg. Feedback from native Linux desktops is especially welcome.

<details>
<summary>Technical requirements and running from Git source</summary>

The Linux download requires glibc 2.34 or newer and an X11 or Wayland desktop.

To run from a Git clone, install Python 3.11–3.14 and open a terminal in the cloned folder. Set up the dependencies once.

**Windows (PowerShell)**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.bat
```

**Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
sh run.sh
```

On later launches, use **Start on Windows.vbs** or **Start on Linux.desktop**, or run the same launcher from the terminal. The app uses the virtual environment in the cloned folder.

From a Git checkout, use **Check for updates** and **View release on GitHub**. **Update now** is available in the standalone portable app.

The clone includes the translation files it needs. To update a translation, see the [translation guide](languages/README.md).

</details>

## License

Enshrouded Base Transfer is licensed under [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](LICENSE). Bundled dependencies have their own [third-party notices and licenses](notices/THIRD-PARTY.txt).
