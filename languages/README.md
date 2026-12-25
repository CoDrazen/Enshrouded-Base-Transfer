# Interface translations

English text comes from `ensbase_ui.py`. The app uses it when a language is missing a translation. Each other language has an editable `.ts` file and a compiled `.qm` file. Include the `.qm` files in the portable package.

Run these commands from the app folder with Qt Linguist tools on your path. In the bundled Windows development runtime, `lupdate.exe` and `lrelease.exe` are under `runtime/windows/Lib/site-packages/PySide6`.

```sh
pyside6-lupdate -no-obsolete -locations none -source-language en -tr-function-alias tr+=msg ensbase_ui.py -ts languages/ensbase_fr.ts languages/ensbase_es.ts languages/ensbase_pt_PT.ts
pyside6-lrelease -nounfinished languages/ensbase_fr.ts languages/ensbase_es.ts languages/ensbase_pt_PT.ts
```

Keep placeholders like `{file}` and `{count}` in the translations. For a new language, add its Qt locale code and native name to `LANGUAGES` in `ui_language.py`, then add `languages/ensbase_<locale>.ts` to both commands. The app remembers the selected language in `settings.ini` beside the launcher.
