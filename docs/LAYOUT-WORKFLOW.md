# Layout workflow (for anoop)

You do the PCB layout. aj (owner) merges your work and refreshes the review app. harsha reviews.
Everyone can accept, reject or comment on items in the app. Only aj can manage users and tokens and run a design refresh.

## Rules

- **KiCad 10 only.** Older versions can't open the files, and newer versions write a format the app can't read.
- **Edit only `design-source/hw/v2/`** (`mainboard.kicad_pcb`, `mainboard.kicad_dru`, `mainboard.kicad_pro`).
  - Don't edit the schematic (`design-source/hw/mainboard/`). If the layout needs a schematic change, comment on the finding in the app and aj will make it.
  - Don't change `design-source/docs/` or anything outside `design-source/`.
- **Work on the branch `layout`**, never on `main`.

## Each round of changes

```sh
git checkout layout
git pull origin layout          # pick up anything aj merged back
# ... edit in KiCad 10, save ...
# run DRC in KiCad (Inspect > Design Rules Checker) before you push
git add design-source/hw/v2
git commit -m "layout: <what changed>"
git push origin layout
```

Then tell aj the branch is ready. aj merges `layout` into `main` and runs the design refresh:

```sh
scripts/design-refresh.sh        # on aj's machine: pulls main, re-ingests, re-runs ERC, DRC and verify
```

After the refresh, every finding the change created or fixed carries a tag in the feed: **new in version X** or **fixed in version X**.

## Using the web app (https://review.zdime.in)

Log in with the user name and password aj gives you. Your role (`layout`) is shown next to your name on everything you review.

- **Layout filter:** tick **Layout** above the feed. The feed then shows only board-side items:
  - open links (KO-01)
  - fast-pair routing (KO-12)
  - VMOT_P via joints (KO-16)
  - track-current failures
  - DRC runs (expand **Breakdown** to see the items that need attention)
  - footprint mismatches
  
  The blocks panel (bottom right) lists the same findings by block. Click one to see it on the board.
- **Run DRC:** the button above the feed runs KiCad's DRC with every check on, and the result appears in the feed.
  - It checks the design the app has ingested, which is `main` after aj's last refresh. It does not see your `layout` branch.
  - To check your own work before pushing, use DRC in KiCad.
- **Review:** on any feed item, use **Accept**, **Reject** or **Comment**. Say what you changed, for example "widened USBA1_VBUS to 0.5 mm".

## Asking Claude about the board (connector)

You can ask your own Claude about the board, for example "which nets in the layout findings need wider tracks?" or "run DRC and summarise what needs attention".

1. Ask aj for your connector key. It's created for you and shown once; keep it private.
2. Follow [CONNECTOR-SETUP.md](CONNECTOR-SETUP.md): Settings, then Connectors, then add a custom connector with the URL `https://review.zdime.in/mcp` and the header `Authorization: Bearer <your key>`.
3. Claude labels each answer by its evidence: tool-verified (with a run ID), datasheet-cited, or its own reasoning. The app's feed is the record, not the chat.
