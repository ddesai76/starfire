# Starfire

Starfire comes in two editions, kept in this repository:

| Edition | Version | License | Where |
|---|---|---|---|
| **Garnet** | 5.3.4 | Apache 2.0 | `garnet/`. Runs in a browser; this README covers it. |
| **Deneb** | 6.0.0, coming | FSL-1.1-ALv2 (source-available) | `deneb/`. Nothing to build yet; see Deneb, below. |

**Starfire 5.3.4 (Garnet)** is a design suite for engineering test plans (campaigns) and procedures (cards), that runs in a browser. Test cards comprise a series of test points, and each point can run a ***module*** (a program in any language) and record its result.

Signet, a coordination language for wiring modules written in different languages, comes built into Starfire, and also runs on its own as the `signet` command (`pipx install signet-lang`). Each point's Signals box holds the Signet that connects its module to Signals from earlier points, and a whole card can be imported from or exported as a Signet wiring script (`.sg`). A test card's modules and the Signals connecting them make up a ***System***, which Starfire draws as a block diagram.

Together, Starfire and Signet enable a test evolution to be organized, visualized, and evaluated as a ***System of Signals***.

For further detail, see *The Signet Programming Language* (Daniel Desai, 2026), Chapters 11–15.

## What's new in 5.3.4

- Signet 27 (27.1.0.1) built in: a matrix, tensor or tessar Signal holds up to 16,000,000 cells (4,000,000 before).

## What's new in 5.3.3

- **The repository is laid out for two editions:** Garnet moved into `garnet/` (with its history), and `deneb/` holds Deneb's version and license. `signet.py`, `SIGNET.md` and the example `modules/` are shared, at the root.
- `starfi.sh` is now `garnet/garnet.sh`, `starfire.ps1` is `garnet/garnet.ps1` and `release.sh` is `garnet/release.sh`. Their flags are the same.
- Run from source, `garnet/starfire.py` finds `signet.py` at the repo root.
- `--install-desktop` adds **STARFIRE GARNET** to the application menu (`starfire-garnet.desktop`), and removes the STARFIRE entry earlier builds added.
- A `.gitignore` for build output.
- `starfire.css` is now `starfire_garnet.css` (Deneb will have its own).
- The Garnet theme's background is a little darker, `#0A0B0F`, halfway to Retro's and NVIS's.

## What's new in 5.3.0

- **One camera button:** it opens the point's camera panel, and CAPTURE in the panel saves the image. Closing the panel releases the camera.
- **EXPORT .SFX on an `SB-` tab** writes just the subsystem's System file, with the Signals it takes from other points listed as open inputs.
- **The TR tab follows the theme**, ink included: Retro, NVIS and Garnet no longer show a B/W report, and plots in a report are drawn in the tab's theme (B/W on paper).
- Point chips show Signals only; a point's other files stay attached, for Branch, Extend and reports.
- Removed: Flag, the Calculator, Jira tickets and the + (add file) button. Campaigns and cards from 5.2 open as before.
- A second launch in the same folder says which version is already running.

## What's new in 5.2.0

- **Subsystems:** light the subsystem icon on some of a card's points, then BUILD SUBSYSTEM draws just those points of its System in an `SB-` tab (see Signals and Systems, below).
- **Tetra**, a fifth theme: amber, teal, cyan and magenta on deep-space blue. Amber leads, cyan carries headings and point numbers, teal marks focus, and magenta is kept for selection and AUTORUN. Plots drawn in Tetra are in Tetra too.
- **IMPORT .SG** sets AUTORUN on every point it writes, so an imported card runs end to end from its first RUN.
- Signet 27 (27.1.0.0) built in: series and streams of every kind (vectors, matrices, tensors, tessars), matrices and tessars up to 4,000,000 cells, and C++ modules that read every stream kind.

## What's new in 5.0.0 (Garnet)

- **Plots:** a `plot()` line in a Signals box draws Signals on a page of their own, a plot point with its own `PL-` tab (see Plots, below). Plotly and the fonts ship with Starfire, so plots work with no network.
- **AUTORUN**, set on a point: RUN on it runs every later AUTORUN point in turn.
- **System files with sources:** EXPORT .SFX can carry each module's source, and **VERIFY REPORT** checks a saved report against its run records.
- **EXCLUDE / INCLUDE** keeps files that aren't modules out of the module lists.
- Signals are named as code writes them, with `!`, on point chips and in the System view.
- A campaign's tab is `SF-001` and its VCRM tab `VM-001`.
- Signet 26.b.0.1.9.9 built in.

## Contents

| File | What it is |
|---|---|
| `signet.py` | Signet 27 (27.1.0.1), built in (see `SIGNET.md`); shared |
| `modules/` | Example modules (see `modules/MODULES.md`); shared |
| `garnet/starfire.py` | Server and application |
| `garnet/garnet.sh` | Builds/runs the Linux binary `starfire` (PyInstaller) |
| `garnet/garnet.ps1` | Builds/runs the Windows binary `starfire.exe` (PyInstaller) |
| `garnet/static/starfire_garnet.css` | Styles |
| `garnet/static/campaign.html` | Campaign page |
| `garnet/static/test.html` | Test card page |
| `garnet/static/system.html` | System visualizer |
| `garnet/static/plot.html` | Plot pages (`PL-` tabs) |
| `garnet/static/plotly.min.js` | plotly.js, for plot pages (MIT) |
| `garnet/static/fonts/` | B612, B612 Mono and Intel One Mono (OFL), DejaVu Sans Mono, with their licenses |
| `garnet/tests/regress.py` | Regression suite over the HTTP API, from source or a built binary |
| `.github/workflows/regress.yml` | Runs on Linux, Windows and macOS |
| `garnet/release.sh` | Releases Garnet in one step: `garnet/release.sh 5.N.N "message"` |
| `.github/workflows/release.yml` | Makes a GitHub release, with both binaries, from a `v*` tag once the regression passes, then rebuilds signet-lang.org |
| `deneb/` | Starfire Deneb: `VERSION` and `LICENSE` for now |

## Requirements

Starfire runs on Linux and Windows. It needs:

- Python 3 (on Windows, from python.org or winget, not the Microsoft Store stub)
- `python-docx` (`.docx` export)
- NumPy 2 or later (Python modules that pass arrays)
- `signet.py`, which comes with Starfire at the repo root (or from the [Signet repo](https://github.com/ddesai76/signet)); `starfire.py` also finds it beside itself. Without it, Starfire builds and runs as usual, but the Signals box, live list, System diagrams, plots and stamping are off.
- To build the binary, PyInstaller.

```sh
python3 -m pip install python-docx numpy pyinstaller      # Windows: python -m pip install ...
```

## Quick start

From source:

```sh
python3 garnet/starfire.py [--port <n>] [--no-browser]     # → http://localhost:5791
python garnet\starfire.py [--port <n>] [--no-browser]      # Windows
```

Starfire prints its working folder (where cards, campaigns and run outputs go: the folder it was started in) and its modules folder. If Starfire is already running in the same folder, a second copy opens that one instead; if it is running in another folder, the second copy starts on the next free port.

Or build and run the standalone binary with `garnet/garnet.sh`:

```sh
bash garnet/garnet.sh                     # run garnet/dist/starfire (no build)
bash garnet/garnet.sh --build             # build only
bash garnet/garnet.sh --all               # build, then run
bash garnet/garnet.sh --clean --all       # delete garnet/dist/, then build and run
bash garnet/garnet.sh --clean             # just delete garnet/dist/
bash garnet/garnet.sh --all --new dist2   # build and run in garnet/dist2/
bash garnet/garnet.sh --build --install-desktop   # also add STARFIRE GARNET to the menu
```

The build puts `starfire` into `garnet/dist/`. If `signet.py` is at the repo root, Signet is built in, so the binary needs nothing else.

- `--new` needs `--build` or `--all`, and `--clean` has no effect with it.
- `--clean` also deletes any modules already in `garnet/dist/`.
- `--install-desktop` uses `garnet/static/assets/icon.png` for the menu entry, if present.

On Windows, `garnet\garnet.ps1` does the same in PowerShell and builds `garnet\dist\starfire.exe`:

```powershell
.\garnet\garnet.ps1                      # run garnet\dist\starfire.exe (no build)
.\garnet\garnet.ps1 -Build               # build only
.\garnet\garnet.ps1 -All                 # build, then run
.\garnet\garnet.ps1 -Clean -All          # delete garnet\dist\, then build and run
.\garnet\garnet.ps1 -Clean               # just delete garnet\dist\
.\garnet\garnet.ps1 -All -New dist2      # build and run in garnet\dist2\
```

If scripts are blocked, run it as `powershell -ExecutionPolicy Bypass -File garnet\garnet.ps1 -All`. There is no `--install-desktop`: pin `starfire.exe` to Start instead.

Folder layout before a build:

```
├── signet.py              (optional)
└── garnet
    ├── garnet.sh          (Linux)
    ├── garnet.ps1         (Windows)
    ├── starfire.py
    └── static
        ├── assets/icon.png    (optional)
        ├── campaign.html
        ├── fonts/
        ├── plot.html
        ├── plotly.min.js
        ├── starfire_garnet.css
        ├── system.html
        └── test.html
```

Modules go in `dist/` beside `starfire.py`, or beside the `starfire` binary. For your own work, keep a project folder holding the binary and its modules; a `dist/` folder beside the binary is used instead, if there is one. A file that isn't a module (a wiring script, a helper tool) can be kept out of the module lists with **EXCLUDE**, under **Files in the modules folder** below the campaign's Modules table; **INCLUDE** takes it back. The buttons keep `.starfireignore` in the modules folder, which can also hold file-name patterns written by hand, one a line, such as `*.sg`.

Each push runs `garnet/tests/regress.py` (GitHub Actions) from source on Linux, Windows and macOS, and against the built binary on Linux and Windows, and must stay at 0 failed. It brings its own small modules, so it doesn't depend on the examples in `modules/`. A release is one command, `garnet/release.sh 5.N.N "message"`: it stamps `garnet/starfire.py`, runs the regression, commits, pushes and tags. The tag starts `release.yml`, which runs the regression on every platform, publishes the release with the Linux and Windows binaries it tested, and rebuilds signet-lang.org so its Starfire page shows the new version. To run it yourself, from `garnet/`: `python3 tests/regress.py starfire.py` or `python3 tests/regress.py dist/starfire` (add `-k gain` for just the cases named gain).

## Campaigns

A **campaign** (`SC-001`) is a test plan: what requirements are verified, by which test cards, and with which modules. Its tab reads `SF-001`, and its VCRM tab `VM-001`.

| Component | Contents |
|---|---|
| Header | ID, title, revision, author, date, project, test lead and quality assurance. Copied to its cards and reports. |
| Requirements | A code, description and source for each, and its method: T (test), A (analysis), D (demonstration) or I (inspection). |
| Modules | The programs in `dist/` its points may run, each with a scope. |
| Test Series | The test cards (`TC-001` …) that verify requirements. The open button creates or opens a card in its own tab. |
| Ancillary Tests | Cards run alongside the series. These aren't included in the VCRM. |
| Sections | Headed free text. |

A card's **status** comes from its sign-offs. A point is signed off when it has initials and a quality.

- **TO DO:** no point is signed off yet.
- **IN PROGRESS:** at least one point is signed off.
- **COMPLETE:** every point is signed off, the last one with RFI.

The worst quality is shown alongside, for example `IN PROGRESS (CAUTION)`.

**GENERATE VCRM** builds a Verification Cross-Reference Matrix. It checks each requirement against every card whose Requirement(s) field lists it, with that card's status and report.

## Test cards

A test card has fields for metadata, nomenclature, references, notes and warnings. Its points are numbered 10, 20, 30 …. Each point holds:

- action, expected result, observed result and reference;
- responsible party, date and time;
- initials and a sign-off quality (RFI, PASS, CAUTION or FAIL).

Each point has three tools:

| Tool | Does |
|---|---|
| Camera | Opens a live preview from a webcam or connected device; CAPTURE in it saves an image to the point. |
| Measure | A live, view-only look at the point's Signals. |
| Activate | Opens the module column: a module, with parameters, arguments and Signals code. RUN starts it and BREAK stops it. Shows the status (RUNNING, COMPLETE, FAILED or BROKEN), exit code, run time and output. |

### Running a module

1. Put the module's source file or binary in `dist/`.
2. Add it to the campaign's **Modules** table, with its scope:
   - blank: any point;
   - `TC-001`: any point on card `TC-001`;
   - `TC-001-20`: only point 20 of `TC-001`.

   Pinned modules show as icons on the points in their scope. Module names are colored by type: amber `.sg`, orange `.py`, blue `.jl`, white `.sh`, pale green `.a68` (ALGOL 68, run by `a68g`), steel grey `.s` (assembly), green a binary (`.exe` on Windows), and magenta a source Signet builds (`.c`, `.cpp`, `.rs`, `.adb`, `.f90`, `.hs`).
3. Draft the points on a card opened from the Test Series table.
4. Press Activate, enter the Signals code, and press RUN.

**AUTORUN**, beside RUN and BREAK, is set on a point: RUN on an AUTORUN point runs it, then every later AUTORUN point in turn, as long as each run completes. A point leaves the chain when its AUTORUN is turned off, except while a later AUTORUN point takes its Signals or status. In a sequence, `run(n)` starts an AUTORUN point without waiting for RUN, and `autorun` is the AUTORUN of the sequence's own point.

A run is stopped after an hour; set `STARFIRE_MODULE_TIMEOUT` (seconds) to change that. BREAK asks the module and its child processes to stop (SIGTERM; Ctrl+Break on Windows) and forces them after 3 s. On Windows a `.py` module runs with the Python that runs Starfire (or, for `starfire.exe`, `python` on the `PATH`), and a `.sh` module needs `bash` (Git Bash) on the `PATH`.

A module declares its ports in a comment, as in Signet:

```julia
# signet: in float::voltage_in, out float::voltage_meas
using Signet: signals
v = signals.voltage_in
write(signals, "voltage_meas", v > 0 ? 0.63 : v, "float")
```

## Signals and Systems

The **Signals box** sits below Arguments in a point's module column. Its Signet code runs before each module run on the point. It is saved in the `.test` file and frozen when the card is locked. A point runs one module at a time, so lines for other modules are skipped. The box is disabled on a card outside a campaign, because there is no live list.

```
connect($voltage_in, diode.voltage_in)      # A parameter from the point's Parameters
connect(10:source.k1!, display.input)       # A Signal from point 10 on this card
connect(TC-002-10:watts!, report.watts)     # …or from point 10 on card TC-002
```

A Signal a run writes shows on its point as a chip named as code writes it, `SC-001-TC-001-10-source.k1!`; file lists and System files keep the file's own name, ending `.sig`. Parameters are `$name` on the current point and `<point>:$name` on another one. A module also sees them as `STARFIRE_PARAM_<NAME>` environment variables. A run writes and stamps Signals named after the campaign, card, point, module and port, for example `SC-001-TC-001-10-source.k1.sig`.

Signals can be numbers, text, vectors, series, complex numbers and quaternions (`hypercomplex` as a declared port type takes a real, complex or quaternion number). The System view plots a vector or series, with one line for each part of a complex (re, im) or quaternion (w, x, y, z) series.

**IMPORT WIRING (.SG)** in the campaign sidebar turns a Signet wiring script (`connect()`, `run()` and comments) into a new card. Each module gets a point: modules in series are numbered 10, 20, 30, and modules that don't feed each other share a step, 10, 11, 12. Each point's Signals box holds the `connect()`s into its module, and its action is the comment above them. The campaign gets each module pinned and scoped to its point, the card as a Test Series row, and every output a later point connects ticked live. **EXPORT WIRING (.SG)** in a card's sidebar does the reverse, one `run()` per point with a module. A wiring script names a module by its file, so a module that runs on more than one point runs on each as `<module>__<point>`, `stft__90` and `stft__91`, from a copy of its file that the export writes beside it, byte for byte (and brings up to date). Files named `<module>__<number>` are Starfire's. From a terminal, `python3 starfire.py --import-sg SCRIPT.sg [--id TC-001] [--camp SC-001.camp]` writes the card (and updates the campaign) without opening the browser.

**BUILD SYSTEM** in a card's sidebar opens an `SY-xxx` tab (`TC-001` opens `SY-001`). It shows the card's modules, sources and live files, with one line per source of every `connect()`. A box is outlined by its module's last run, and a line turns amber when its source has data. Stepped feedback loops are drawn dashed. A point with no module is drawn as an operator box (amber) when its value or its status feeds another point.

**Subsystems.** Light the dashed subsystem icon on two or more points (beside BRANCH and EXTEND; it stays lit until clicked again), then **BUILD SUBSYSTEM** in the sidebar opens those points of the System in an `SB-` tab, headed `SB-001 | TC-001 [10, 20, 30]`. It needs the card's System built first, and every lit point must link to another lit point through a Signal between them: point 30 fed only through point 20 can't join point 10 without 20. A subsystem is part of its card, not a card of its own, and it has no RUN: it shows the parent System's last runs. EXPORT .SFX on an `SB-` tab writes just those points' System file; a Signal from another point stays connected to its Signal file and is listed under `starfire.subsystem.open_inputs`.

**Plots.** A `plot()` line in a Signals box draws Signals in the browser, as in Signet:

```
plot(30:trajectory.qs!, [title='ENTRY', label='Design, W/m²'])
plot(30:trajectory.qs_base!, [title='ENTRY', label='Baseline, W/m²'])
plot(40:aerothermal.grid!, 40:aerothermal.qw!, [title='AEROTHERMAL', style='mesh', theme='Retro'])
```

Lines with the same `title` make one page; a line without a title is a page of its own. Each page is a **plot point**, numbered after the card's last point (40 after 30, then 50…) and named `plot`, or `plot-1`, `plot-2`… when there are several. It isn't saved in the card: it follows the Signals boxes, shows below the last point, and is drawn in the System view with one line per plotted Signal. Its `PL-` tab opens by itself once the page has data, and redraws whenever a Signal it reads changes; a plot finds this card's Signals without their being ticked live. **EXPORT .HTML** writes the page with plotly.js inside it, so it opens with no network. The page follows Starfire's theme unless a line sets one. **BUILD TEST REPORT** adds each page under its title; printed, a 3-D panel is blank until static images arrive in a later release, and says so. A `plot()` in a sequence is an error.

`connect(10:status!, 20:verdict)` passes point 10's Quality (`PASS`, `FAIL` and so on) to another point as a text Signal, stamped as `SC-001-TC-001-10-status.sig`. A point with no Quality yet stops the run. The status comes from a point on the same card.

**EXPORT .SFX** on an SY tab writes the card's System file: its wiring, each module's file, SHA-256 and ports, the connections and the timing, in the same format as Signet's `.sgx` and Skeira's `.skx`. Tick **with sources** to put each module's source in it too. **IMPORT SYSTEM FILE** opens any of the three, or an old `.sys`, as an SY tab, and names any module that has changed since the file was written.

## Run records and badges

Every module run writes `SC-001-TC-001-20-gain.run.json` beside its Signals: the module file and its SHA-256, the arguments and parameters, each input's value hash and sources, each output Signal's hash, the run's status and its start and end times. A ledger such as Steorra Black records these; the operator's initials and Quality come from the card when it is signed off.

Any module can put a badge on a point by writing `SC-001-TC-001-10-badge.json` (or `…-10-<name>.badge.json`, for more than one):

```json
{"text": "VERIFIED", "color": "green"}
```

A report export (BUILD TEST REPORT or BUILD CAMPAIGN REPORT, saved as HTML) carries a machine-readable appendix: every run manifest of its cards and the report's own SHA-256. **VERIFY REPORT** in the campaign sidebar checks a saved report against it and, when Steorra Black's `validate` is on the `PATH`, runs `validate verify <report>` and shows its answer; without it, the report reads "not checked".

The badge is drawn left of the point number. Text is cut to 12 characters; the colors are `blue`, `amber`, `red`, `green`, `magenta`, `purple`, `indigo` and `garnet`.

## Extensions

An extension is a program with its own window that Starfire finds, lists and launches. Anyone can write one. It ships a manifest, `<name>.starfire.json`, beside its program:

```json
{"extension": 1, "name": "Skeira", "run": "skeira", "opens": "sfx"}
```

| Key | Meaning |
|---|---|
| `extension` | The interface version, 1. Starfire skips a manifest of a version it doesn't know |
| `name` | Shown in the EX tab and on the SY tab's button |
| `run` | The program, relative to the manifest |
| `opens` | What Starfire passes it: `sfx` (a card's System file, written to the working folder), `campaign` (the working folder) or `none` |

Starfire reads manifests beside itself, then in the modules folder, then on the `PATH`; it never runs a program to find out what it is. A program named by a manifest isn't listed as a module. **EXTENSIONS** in the campaign sidebar opens the campaign's `EX` tab: every extension found, with a tick for the ones this campaign uses (saved in the `.camp` file) and LAUNCH for those that open the campaign or nothing. Each ticked extension that opens a System file gets an **OPEN IN** button on every SY tab. An extension can read the `.sfx`, the run records and the badges.

## Reports and export

- **BUILD TEST REPORT** exports a card as last saved; REFRESH reads it again. Checked files are embedded in the report:
  - `.csv` as text, with PLOT;
  - images inline;
  - `.txt` as output, up to 4,096 lines;
  - anything else by name.
- **BUILD CAMPAIGN REPORT** opens an `SR` tab, and **+ APPEND** in a Test Report or VCRM tab adds to it.

| Format | Description |
|---|---|
| `.camp` | JSON campaign save file |
| `.test` | JSON test card (locked or unlocked) |
| `.vcrm` | JSON VCRM |
| `.csv` | Card metadata and test points, flat |
| `.sfx` | A card's System file (opens `.sgx`, `.skx` and an old `.sys` too) |
| `.run.json` | A module run's record |
| `.html` | A plot page, self-contained |
| `.png` | A card's System diagram |
| `.docx` | Word document |
| `.pdf` | Browser-rendered |

## Look and feel

Starfire runs in dark mode by default. Its palette follows military night-vision (NVIS) lighting, to suit darkened test areas and cockpits, and its font is Airbus B612, designed for cockpit displays. The fonts ship with Starfire, so every page, plots included, works with no network. **THEME** in the campaign sidebar cycles every page through five themes, and the choice is remembered:

| Theme | Look |
|---|---|
| Dark | The default, in the colors below |
| B/W | Black on white, for screenshots and black-and-white reports |
| Retro | Amber `#FFB300` on `#0B0A0C` |
| NVIS | NVIS green `#39FF14` on `#0B0A0C` |
| Tetra | Dark's layout in four colors on `#060B16`: amber `#FFB000`, teal `#02B7AA`, cyan `#20A1D8` and magenta `#FF00FF` |

B/W, Retro and NVIS each draw everything in one color (their `--ink`) on one background (`--paper`), set in `garnet/static/starfire_garnet.css`. Report previews follow the theme; printed reports are black on white.

| Color | Hex | Used for |
|---|---|---|
| Text | `#CDEFD3` | Body text |
| Blue | `#5AAEFF` | Point numbers, focus, Julia modules |
| Green | `#4BE86A` | Complete runs, plots, binaries |
| Yellow | `#F2D44B` | Data |
| Amber | `#FFB000` | Signet modules |
| Orange | `#FF7F2A` | Python modules |
| Red | `#FF5C3D` | Failed runs and errors |
| Magenta | `#E65CF2` | Modules built from source, Signals and commands in code |
| Pale green | `#9FC9AB` | ALGOL 68 modules |
| Steel grey | `#8C96A6` | Assembly modules |

## Security

The server listens on `localhost` only. POST requests must carry a JSON content type and Starfire's own `Host` header, which blocks cross-site requests and DNS rebinding. Modules are ordinary programs run with your permissions, so only put trusted code in `dist/`.

## Deneb

Starfire Deneb (6.0.0) will be developed in `deneb/`. It has nothing to build yet: `deneb/VERSION` holds its version and `deneb/LICENSE` its license. Garnet's CI skips changes under `deneb/`.

## License

- **Garnet**, and everything outside `deneb/`: Apache 2.0. See `LICENSE`.
- **Deneb** (`deneb/`): the Functional Source License, Version 1.1, with Apache 2.0 as its future license (FSL-1.1-ALv2). See `deneb/LICENSE`.
- **`signet.py`** is Signet, MIT-licensed in the [Signet repo](https://github.com/ddesai76/signet).

Software is provided "as is", without warranty of any kind.
