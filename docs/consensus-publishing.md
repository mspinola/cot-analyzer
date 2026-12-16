# The consensus snapshot page (/consensus)

A Monitors page (Monitors → Consensus → Consensus Snapshot) that answers, once a week:
what do the average investor and the financial media think, and what is driving that
story? It reads about 40 voices in five camps: newsletters (42 Macro included),
mainstream media, popular YouTube, TV and podcasts (CNBC Fast Money first), and retail
surveys and social. Three of them are also called out as fades (Dan Nathan, Anthony
Pompliano, Gareth Soloway).

Unlike the other monitors it is not a static site on its own subdomain. It is a Flask
route of this app (`src/consensus_page.py`), because its input is one small JSON file a
week and the app's ordinary deploy already carries the repo to the VPS.

## How a week gets onto the page

```mermaid
flowchart LR
  subgraph Weekly job [Weekly snapshot job, outside this app]
    A[Newsletters, Substack RSS] --> X
    B[Fast Money transcripts, podcast feeds] --> X
    C[YouTube, X, Reddit] --> X
    D[AAII, NAAIM, BofA FMS, paid PDFs on the Mac] --> X
    X[Read and score each source<br/>stance -2..+2 per asset]
  end
  X --> J[consensus/YYYY-MM-DD.json]
  J --> PR[Pull request]
  PR -->|merge| M[main]
  M -->|git pull on the VPS| P["/consensus page<br/>(read per request, no restart)"]
```

1. The weekly job writes `consensus/<week>.json`, where `<week>` is the date the week
   ends (the snapshot's own date), and opens a pull request with that one file.
2. The PR's tests render every committed week (`test_the_committed_weeks_render`), so a
   malformed file fails CI rather than the live page.
3. After merge, `git pull` on the VPS. The page reads the directory on every request:
   the newest file is `/consensus`, older ones `/consensus/<week>`, and a dropdown at
   the top ("Week N – Dec 16, 2026", Week 1 being the first published) reaches every
   week. Nothing is ever deleted, so the history keeps itself.

**The repo is public**, so the JSON and the page are both public. Paid sources are
paraphrased in a line or two, never quoted at length or attached.

## The file

One object; `schema` is 1. Only `schema`, `week` and `bottom_line` are required; every
other section is drawn when present and skipped when not, so a thin week still renders.

| Key | Shape | Drawn as |
|---|---|---|
| `week` | `"2026-12-16"`, equal to the file name | the archive link |
| `period`, `built_from` | text | header, right side |
| `bottom_line` | text | first card |
| `drivers` | `{intro, table}` | "What's driving the story" |
| `herd_trader` | `{summary, table, bullets, note}` | "If the herd were one trader" |
| `stances` | list of `{source, group, asset, stance, fade}`, stance an integer -2..+2 | three charts, below |
| `agreement_note` | text | caveat under the agreement chart |
| `focus_asset` | text, default `"US equities"` | which asset the per-source chart shows |
| `scoreboard` | table, optional `note` | scoreboard; green/red by each cell's first word or 🟢/🔴 |
| `camps` | list of `{name, lean, bullets?, table?, link?}`, link `{label, url}` | one box per camp, link at its foot |
| `fades` | `{intro, table, bullets}` | the fades card |
| `numbers` | table | key numbers |
| `catalysts` | list of text | next week's catalysts |
| `details` | list of tables with `title` | folded supporting tables |
| `coverage` | table, optional `note` | which voices were read |
| `sources` | list of `{label, url?}` | footer |

A *table* is `{"columns": [...], "rows": [[...], ...]}` of plain strings. Text is
escaped, so no HTML in the file. A bullet that starts with a short `Label:` gets the
label in bold.

**What the page computes** from `stances`, so the three charts always agree:

- *How much the herd agrees*: per asset, bull / neutral / bear counts as a stacked bar
  and the majority side's share. Fade sources count at their own stated view.
- *Who is bullish on* `focus_asset`: one bar per source from the centre line, grouped
  by camp, fades tagged.
- *Where each camp sits*: the mean stance per asset and camp, as a tinted grid.

`group` should be one of `Mainstream media`, `Newsletters`, `YouTube`,
`TV and podcasts`, `Retail social` (that is the display order; any other camp name
is drawn last).

## The first week

`consensus/2026-12-16.json` was converted from the Dec 16 snapshot document (the
format chosen for the page), with its stance rows from the same week's scoring.
