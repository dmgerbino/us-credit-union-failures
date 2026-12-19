# U.S. Credit Union Failures

Source for https://dmgerbino.github.io/us-credit-union-failures/ : every U.S. credit union the NCUA liquidated or merged away with Share Insurance Fund help, with a report on each built from 5300 call report data.

## Publishing

`scripts/publish.py` builds every page. See the notes at the top of that file for each command.

- `python3 scripts/publish.py add --slug <slug> --dir <year>/<slug>` publishes a checked report folder.
- `python3 scripts/publish.py og --change "..."` re-renders the share images.
- `python3 scripts/publish.py build` rebuilds the home page, year pages, report pages and the Changes page.

## Log every change

The site has a public Changes page (`/changes/`), linked from the footer of every page. Every change that reaches the site gets a dated line there, however small: typography, wording, a corrected number, a new source, a share image.

- The lines live in `data/changes.json`, and `publish.py build` turns them into `changes/index.html`.
- `add` logs a new or updated report by itself. Pass `--change "..."` to say more about an update.
- `og` requires `--change "..."`.
- For anything else, run this before you commit:

  ```
  python3 scripts/publish.py log --type Typography --text "Made report headings slightly smaller." --page 2026/<slug>
  ```

  Types: Launch, First draft, New report, New reports, Report update, Data, Method, Wording, Design, Typography, Fix, Share images, Process.
- `--date YYYY-MM-DD --time "9:15 PM"` sets a past time (Eastern). Add `--approx` when the time isn't known exactly.
- `build` prints a reminder when files changed but `data/changes.json` didn't.

Write each line for a reader, not a developer: plain American English, what changed and why, with the old and new wording or figure where it helps.
