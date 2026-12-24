# Enshrouded Base Transfer

An offline desktop app for exporting a Flame Altar base from one Enshrouded 1.0 world and importing it into another at its original coordinates.

## Download the beta

Download **EBT-v0.3.0-beta.zip** from the [v0.3.0-beta pre-release](https://github.com/CoDrazen/Enshrouded-Base-Transfer/releases/tag/v0.3.0-beta). Extract the whole archive into a folder you can write to.

- **Windows 10 or 11, x64.** Open **Start on Windows.vbs**. If VBScript is unavailable, open `run.bat`.
- **Linux x86-64.** Open **Start on Linux.desktop** and allow launching if your file manager asks. You can also run `sh run.sh` from the extracted folder. Linux requires glibc 2.34 or newer and an X11 or Wayland desktop. The first launch unpacks the bundled runtime.

The portable ZIP includes Python and Qt. The app runs offline and uses the `Base Builds` folder for exports by default.

## Test a base transfer

1. Close Enshrouded and make a copy of the destination world save.
2. In **Export**, select your source world and base. Enable any extras you want to include, then save the `.ensbase` package.
3. In **Import**, select the package and your destination copy. Enable the extras you want to bring and review the preview.
4. Click **Import base**. The app backs up the selected world file beside it, then updates it. Load the test world in Enshrouded to check the result.

You can select chest contents, workstation contents, livestock and released fish, and planted crops independently. The preview shows placement conflicts, supported capacity limits, and expected altar knowledge entries. The importer preserves the destination world's Flame level.

## Compatibility

The beta supports verified Enshrouded 1.0 save layouts. If the app recognizes an older save, open and save a copy in Enshrouded 1.0 before exporting.

The portable ZIP was tested on Windows and Ubuntu under WSLg with X11 and Wayland. Feedback from native Linux desktops is especially welcome.

## Report a problem

Open a [GitHub issue](https://github.com/CoDrazen/Enshrouded-Base-Transfer/issues) with your OS version or Linux distro, the Enshrouded version, the steps you took, and the exact error or a screenshot. Start with that information and keep your test save and its backup available if more detail is needed.

[Third-party notices](notices/THIRD-PARTY.txt)
