# Interface translations

English text comes from `ensbase_ui.py`. The app uses it when a language is missing a translation. Each other language has an editable `.ts` file and a compiled `.qm` file. Include the `.qm` files and the `fonts` folder in the portable package.

Run these commands from the app folder with Qt Linguist tools on your path. In the bundled Windows development runtime, `lupdate.exe` and `lrelease.exe` are under `runtime/windows/Lib/site-packages/PySide6`. In PowerShell, collect the paths with `$catalogs = (Get-ChildItem languages/ensbase_*.ts).FullName` and pass `$catalogs` in place of the wildcard.

```sh
pyside6-lupdate -no-obsolete -locations none -source-language en -tr-function-alias tr+=msg ensbase_ui.py -ts languages/ensbase_*.ts
pyside6-lrelease -nounfinished languages/ensbase_*.ts
```

Keep placeholders like `{file}` and `{count}` in the translations. For a new language, add its Qt locale code and native name to `LANGUAGES` in `ui_language.py`, then pass the new `languages/ensbase_<locale>.ts` path to `lupdate` to create it. The app remembers the selected language in `settings.ini` beside the launcher.

The Portuguese option uses a single translation for readers in Portugal and Brazil. Its catalog keeps the `pt_PT` code so saved preferences continue to work.

The app includes Noto Sans CJK Regular as a fallback for Chinese and Korean text. Copyright © 2014–2021 Adobe. [Upstream font collection, release 2.004](https://github.com/notofonts/noto-cjk/tree/Sans2.004/Sans/OTC) · [SIL Open Font License](fonts/OFL.txt)
