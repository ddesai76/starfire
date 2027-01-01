# Signet

**Signet 27** (27.1.0.1) is a lightweight coordination language for building systems of programs written in any language. The programs, called ***modules***, pass results to one another as ***Signals***. Signet is the wiring between them, a typed directed multigraph where modules are nodes and Signals are arrows.

Signet was initially developed for [Starfire](https://github.com/ddesai76/starfire), an engineering environment for test and model-based design, where each test point can run a module. It also runs on its own, as wiring code in any folder of modules, or a line at a time in a REPL.

Documentation: [signet-lang.org/documentation](https://signet-lang.org/documentation/). For further details, see [*The Signet Programming Language*](https://signet-lang.org/book) (Daniel Desai, 2026).

## Contents

| File | What it is |
|---|---|
| `signet.py` | The reference implementation: the evaluator, CLI and embedded module helpers |
| `build.sh` | Builds the standalone `signet` binary from `signet.py` on Linux (`--onefile` for a single file) |
| `build.ps1` | The same on Windows: `signet.exe` (`-OneFile` for a single file; `-Installer` for the installer) |
| `signet.iss` | The Windows installer (Inno Setup), built by `build.ps1 -Installer` |
| `pyproject.toml` | The PyPI package, `signet-lang` |
| `.github/workflows/regress.yml` | Runs `signet-tests/regress.py` on Linux, Windows and macOS, from source and the pipx install, and on the Linux and Windows binaries |
| `.github/workflows/release.yml` | Publishes a tagged release to PyPI once the regression passes |
| `visualizer.py` | Draws a system as SVG, in the style of Starfire's System view |
| `signet-tests/` | The regression suite: every example in the book, and every case added since |
| `tools/` | The VS Code extension (`vscode.py` builds it into `vscode-signet/`) and `signet.gbnf`, Signet's grammar for constrained generation |
| `documentation/` | The signet-lang.org site: the landing page and this documentation |

## Install

From PyPI, as `signet-lang` (the command is `signet`).

```sh
pipx install signet-lang
pipx upgrade signet-lang       # a newer release
```

On Linux, `#!/usr/bin/env signet` as a program's first line lets `chmod +x hello.sg && ./hello.sg` run it.

`signet.py` needs only Python 3.8 or later and its standard library, so it also runs without installing: put `signet.py`, or the standalone `signet` binary, in the working folder. To build the binary, run `./build.sh` on Linux, or `powershell -ExecutionPolicy Bypass -File build.ps1` on Windows (needs `python -m pip install nuitka`).

Signet runs on Linux, macOS and Windows. On Windows, `pipx install signet-lang` works as on Linux, or `build.ps1 -Installer` makes `signet-<version>-windows-x86_64-setup.exe`, which installs `signet.exe` for one user or for all and puts it on `PATH`. A Python module runs with the Python on `PATH` (`python`, else `py`), so it sees the packages installed there.

## Hello, Signal

`hello.sg`
```
echo('Hello, world!')
```

```
$ signet hello.sg
→ line 1: 'Hello, world!' = "Hello, world!"
```

Without installing, run `python3 signet.py hello.sg` from source, or `./signet hello.sg` with the standalone binary. The rest of this README uses `signet`.

That's just saying hello, but to say it with a Signal, edit `hello.sg` so it's a module with an output port, write a second module `world.cpp` to receive the message, and wire the two together with `messenger.sg`:

`hello.sg`
```
# signet: out text::message
let hello = 'Hello, world!'
output(text::message, hello)
```

`world.cpp`
```cpp
// signet: in text::input
#include <signet.hpp>
#include <iostream>
int main() {
    auto m = signet::in<std::string>("input");
    std::cout << m << '\n';
    return 0;
}
```

`messenger.sg`
```
run(hello)
connect(hello.message!, world.input)
run(world)
```

```
$ signet messenger.sg
→ Hello, world!
```

`connect` transmits a Signal from one module's output port to another module's input port. Within a single pass the graph is acyclic, because a module can only read a Signal that already exists. Feedback loops are written as passes, each reading what the one before it wrote.

## Signals

A Signal is one named result of one module run, kept as JSON in the working folder. In code, a module's output is written `module.port!`. After `messenger.sg` runs in a folder called `messenger`, `hello.message!` holds:

```json
{"value": "Hello, world!", "type": "text", "origin": "messenger:hello.message",
 "generated": "2026-11-19T17:08:22Z", "signet": "26.b.0.1.7.5", "inputs": {},
 "module": {"file": "hello.sg", "sha256": "1f3412ff…"}, "hash": "a7dd3f81…"}
```

`origin` is the folder, module and port; `signet` is the version that stamped it; `inputs` holds each input's hash and source (`hello.sg` has none); `module` is the module file and its SHA-256; `hash` is the value's.

When a module's run ends cleanly, Signet ***stamps*** each Signal it wrote. A stamp records the hash of every input value and where it came from: a Signal by its stamp, a file by its SHA-256, a parameter by its value. It also records the module file. If anyone edits the Signal afterwards, it no longer matches its stamp.

## The language at a glance

Signet borrows from Python, Julia, MATLAB, BASIC, Fortran 90, Rust, Haskell, C++ and the Unix shell. Typing is strong and dynamic, with optional `type::` annotations. Indexing is zero-based by default; `index(1)` changes that. Slices include both ends, and `last` names the last element.

Signet is deliberately not Turing-complete. Each loop is capped at 100,000 iterations, there is no unbounded `while`, and functions are non-recursive, so every script terminates. Anything that needs more complexity can be implemented in a module written in a different language.

```
# Comments start with #
let mass = $mass                      # A parameter, from --param mass=…
where gravity = 9.81                  # A constant
let weight = mass * gravity           # A variable
echo(weight)

for k = 0:2                           # Loops are bounded
  if k == 1 then
    echo(k)
  end if
next k

f(x) = x**2 + 1                       # Short form of function … end function
let v = map(f, [1, 2, 3])

connect(v, chart.y)                   # Give a module's input a value
run(chart)
lineage(chart.figure!)                # Print the chain that made a Signal
plot(chart.figure!, [title='Chart'])  # Draw a Signal in the browser
```

Types: `int`, `float`, `num`, `bool`, `hex`, `bits::<n>`, `text`, `complex`, `quaternion`, `hypercomplex`, `vector::<type>`, `tuple`, `range`, `series::<domain>::<kind>` and `stream::<domain>::<kind>` (a kind is any of `float`, `complex`, `quaternion`, `vector::`, `matrix::`, `tensor::` or `tessar::`), `matrix::<float|complex>`, `tensor::<float|complex>`, `tessar::<float|complex>`, `bus`, or a file extension such as `csv`.

Routing: `route(v, exit, [a, b])` fans a value out to several inputs, and `route(s, merge, [t, u])` appends Signals. Optional case markers, based on the directional cases of natural languages, specify a value as elative `ex`, ablative `ab` or allative `ad`. The Finnish-style endings `.sta`, `.lta` and `.lle` are gone (26.b.0.1.9.9): Signet stops and names the prefix to write instead.

Waiting: `when c within s by s … end when` waits for a condition, with deadlines. Streams (timestamped samples that arrive while their source is running) are read with `sample(s)`, `$sample(s)`, `@sample(s)` and `freeze(s)`; `melt(series)` writes a series as an ended stream.

Appendix A of the book has the full quick reference: 120 reserved words, the operators in order of precedence, and the built-in functions. Additions since publication follow.

### What's new

Everything since the book's first edition (26.b.0.1.7), from 26.b.0.1.9 up to Signet 27 (27.1.0.0), the first stable release. 26.b.0.1.9.12 was the last release to change the language; the releases since add to the helpers, add the Tetra plot theme (26.b.0.1.9.17), and fix errors (26.b.0.1.9.18). 27.1.0.0 adds nothing new: it is 26.b.0.1.9.18 under the stable name. 27.1.0.1 raises a matrix, tensor or tessar's limit to 16,000,000 cells.

**Plots**

| Feature | What it does |
|---|---|
| `plot(s!)` | Draws one or two values, Signals or not, on a page: `plot(20:x!, 20:v!, [title='Shot', style='scatter', panel='R', label='Radar'])`. What it draws follows the type: a series against its domain, a complex vector as a path, a matrix as a heat map, a tensor or tessar as a cuboid of cells (a tessar's 4th axis as color), a quaternion series as its attitude, a 3-D path, a mesh (`style='mesh'`: rows of complex nodes shaded by a vector), text in the page's header. Options: `title`, `style` (`auto`, `3D`, `line`, `scatter`, `xy`, `heat`, `mesh`), `panel` (`L`, `R`), `theme` (`Dark`, `B/W`, `Retro`, `NVIS`, `Tetra`), `label`, `units` |
| Pages | `plot()` lines with the same `title` make one page, of up to two panels; a line without a title is a page of its own |
| From the command line | Each page is written as `<title>.plot.json`, and, when Python's `plotly` is installed, as `<title>.html`, which works offline. In Starfire, each page is a test point of its own, drawn in a PL- tab |
| `logo()` | Writes the aeroshock grid, the heated shock layer on the book's cover, as `logo.svg`; `logo('mark.png', 1024)` writes a PNG that many pixels square |

**Named arrays**

| Feature | What it does |
|---|---|
| `tessar::float`, `tessar::complex` | A dense 4-D array with named axes. See Tessar |
| Up to 16,000,000 cells | A matrix, tensor or tessar holds up to 16,000,000 cells (27.1.0.1; 4,000,000 from 26.b.0.1.9.11, 1,000,000 before) |
| `matrix::`, `tensor::` | The same with two or three axes |
| `series2tess`, `tess2series`, `series2mat`, `mat2series`, `series2tens`, `tens2series` | Make a tessar, matrix or tensor from series, and read a series back out of one |
| `peak`, `support`, `signature` | The strongest cell, the reach of the occupied cells, and those cells' values cropped to their bounding box, at every rank. `peak(s)` and `support(s)` work on a series (along its domain) and a vector (along its index) too |
| `regions(t)`, `region(t, id)` | A named array may name groups of its occupied cells, each with an ID, such as the targets one sensor sees; `region(t, id)` is one of them on its own |
| `m[i, j]`, `size(m)`, `transpose(m)`, `m * n` | Read a cell, give the axis lengths, swap a matrix's axes, multiply two matrices |
| `sync`, `window` | Act on a named array's domain axis, as on a series' |
| Lattice marker | A tessar can say its data lies on the D4 lattice, a checkerboard of cells: `"lattice": {"type": "D4", "parity": 0}`. Written with `signals.tessar(…, lattice={"type": "D4", "parity": 0})` in Python and `tessar(…; lattice=Dict("type" => "D4", "parity" => 0))` in Julia |
| Printing a named array | `echo` and the REPL show its shape, not every cell: `tessar::float 40x64x8x32 (distance, azimuth, altitude, doppler), 1 region` |

**Series and streams of every kind** (26.b.0.1.9.12)

| Feature | What it does |
|---|---|
| A sample of any kind | A series or stream sample can be a number (`float`, `complex`, `quaternion`), a vector of them (`vector::float`, `vector::complex`, `vector::quaternion`), or a matrix, tensor or tessar: `series::time::tessar::float`, `stream::time::vector::complex`. Every sample has the first one's shape: one vector length, or one set of axes |
| `freeze`, `melt` | Work on every kind, so each stream kind has its series and each series kind its stream |
| `s[i]`, `s[last]` | One sample, of its own type: `radar.frames![last]` is a tessar. `$sample(s)` reads a stream's newest the same way |
| Window | A stream keeps 1,024 samples, or as many as fit in 4,000,000 numbers when each sample is big: 6 of a 40x64x8x32 tessar. `window` in a module's stream call can only lower it |
| Shown by shape | `echo` shows a series of named arrays by its shape, not its cells: `series::time::tessar::float, 2 samples of 40x64x8x32 (distance, azimuth, altitude, doppler)` |
| Ports | `in series::time::tessar::float::frames` checks the samples' kind; `series::time::tessar` takes either element type |
| Helpers | Python: `signals.series([t1, t2], "time", x=[0.0, 0.5])` of `Tessar`s or of lists, and `stream.write(t, sample)` of any kind. Julia: the same, with `series` and `write(s, t, sample)`. C++: `signet::VectorSeries`, `ComplexVectorSeries`, `QuaternionVectorSeries`, `MatrixSeries`, `TensorSeries` and `TessarSeries` in and out, and `signet::QuaternionStream`, `VectorStream`, `TessarStream` and the rest. C, Rust, Fortran and Ada write quaternion streams: `signet_qstream_open`, `Stream::<Quaternion>`, `signet_stream_write` with a `signet_quaternion`, `Signet.Open_Quaternion` |
| Limits | `plot` draws a series of numbers: for others, plot one sample, `plot(s[last])`. `warp`, `peak` and `support` take a series of numbers. C, Rust, Fortran and Ada read series of numbers and of vectors, and streams of numbers (from 26.b.0.1.9.13) |

**Compiled modules read more** (26.b.0.1.9.13)

| Feature | What it does |
|---|---|
| C++ stream inputs | `signet::ComplexStreamIn`, `QuaternionStreamIn`, `VectorStreamIn`, `ComplexVectorStreamIn`, `QuaternionVectorStreamIn`, `MatrixStreamIn`, `TensorStreamIn` and `TessarStreamIn` work as `StreamIn` does: `next(t, v)`, `latest(t, v)`, `window(x, v)`, `ended()`. `signet.hpp` reads them with a small JSON reader of its own, so C++ reads and writes every series and stream kind. A stream of another kind stops the module, naming both |
| C | `signet_cstream_next` and `signet_cstream_latest` read a complex stream, `signet_qstream_next` and `signet_qstream_latest` a quaternion one. `signet_get_vseries`, `signet_get_cvseries` and `signet_get_qvseries` read a series of vectors: sample i's element k is `values[i * m + k]` |
| Rust | `get_complex_stream` and `get_quaternion_stream`; `get_vec_series`, `get_vec_complex_series` and `get_vec_quaternion_series` give a `Series<Vec<…>>` |
| Fortran | `signet_stream_next` and `signet_stream_latest` take a `complex(8)` or `type(signet_quaternion)` too. `signet_get` reads a `signet_vseries`, `signet_cvseries` or `signet_qvseries`: `values(:, i)` is sample i |
| Ada | `Next` and `Latest` take a `Complex` or `Quaternion` too. `Get_Vector_Series`, `Get_Complex_Vector_Series` and `Get_Quaternion_Vector_Series`: `Values (I, K)` is sample I's element K |
| Simpler streams | A real stream reads as complex or quaternion samples, and a complex one as quaternions |

**Math**

| Feature | What it does |
|---|---|
| `exp`, `ln`, `log(x, b)` | e to a power; the natural logarithm; the logarithm to any base: `log(8, 2)` is `3.0`. `ln(-1)` gives `0.0 + 3.141592653589793i`, as `root` gives complex roots |
| `sinh`, `cosh`, `tanh`, `asinh`, `acosh`, `atanh` | The hyperbolic functions and their inverses, complex where the real result doesn't exist |
| `atan2(y, x)` | The angle of the point (x, y), in radians, in the right quadrant |
| `floor`, `ceil`, `round` | The whole number below, above or nearest, as an `int`; `round` takes halves away from zero, so `round(-2.5)` is `-3` |
| `mod(x, d)` | The remainder of x / d, with the sign of d: `mod(-7, 3)` is `2` |
| Every one, value by value | All of them work on vectors and in `map`, as `sin` does |

**Celerity** (see Celerity and window)

| Feature | What it does |
|---|---|
| `celerity(1000)`, `celerity(gain, 50)` | Sets the system's celerity, in Hz, or one module's. A module set to its own writes series with their domain axis warped by the ratio of the two celerities |
| `celerity 100`, `window 4096` | In a module's `signet:` line: its own celerity, and the most samples a vector or series input may hold |
| `sync(s!)` | On the line before a `connect` or `route` of `s!`: warps its domain axis to its destination's celerity. Without it, a series between modules of different celerities goes as written, with a warning naming the line |
| `proper(s!)` | A Signal back on the System's own domain axis: undoes what `sync` and `celerity(module, n)` did to it on the way, hop by hop through its lineage. `--lineage` shows each hop's warp: `v: synced, x100` |
| `melt(series)` | Writes a series at once as an ended stream Signal, for a `stream::` input, `sample` or `freeze` |
| `SIGNET_CELERITY` | Each module run gets its celerity (its own, set in the wiring, or the system's); unset when there is none. Read it with `signet.celerity()` (Python), `Signet.celerity()` (Julia), `signet::celerity()` (C++) or `signet_celerity()` (C) |

**Wiring and modules**

| Feature | What it does |
|---|---|
| Run-time type checks | Each connected value is checked against its port's type before the module runs (see Modules) |
| `let` takes what a port takes | `let vector::v = [1 + 2i, 3i]` works, as it does at a `vector::` port; so does a quaternion vector |
| `10:status!` | A test point's status, such as `'PASS'`, passed on as a Signal: `connect(10:status!, 20:verdict)` hands an operator's verdict to the next point. Starfire runs it; `connections()` lists those points under `"status"` |
| Named arrays in the helpers | `signals.tessar(values, axes, regions)`, `signals.matrix(…)` and `signals.tensor(…)` in Python, regions as `{id: [(i, j, k, l), …]}` (a NumPy array keeps its axis order); `tessar(values, axes; regions)`, `matrix(…)` and `tensor(…)` in Julia, cells counted from 1 (a `Grid{N}`, with `Tessar` as `Grid{4}`); `signet::Tessar`, `signet::Matrix` and `signet::Tensor` in C++ (`signet::Grid<N>`, with `signet::Tessar` as `Grid<4>`) |
| `signet::Tessar` in C++ | `signet::in<signet::Tessar>("t")` reads one; `t.support("distance")`, `t.peak("doppler")`, `t.region(id)` and `t.regions()` work as they do in Signet, and `t.at(i, j, k, l)` reads one cell (NaN if empty). Read without copying: `t.data()` (the cells, axis 0 outermost), `t.extents()`, `t.units`, `t.lattice.type` and `.parity`. Complex tessars too: `t.is_complex()`, `t.cat(i, j, k, l)` (`{NaN, NaN}` if empty). `signet::out("t", t)` writes one, empty cells as `null` |
| C++23 | Signet compiles C++ modules as C++23 (`-std=c++2b` on a compiler too old to call it that). Where the standard library has `std::mdspan`, `t.view()[i, j, k, l]` is a tessar's cells as a 4-D view. A C++ module can `#include` a header kept beside it |
| Assembly modules | A module in GNU assembly, `multiply.s`, built by Signet with the C compiler and linked with the C helper: it calls `signet_get_double`, `signet_put_double` and the rest by name. See Modules |
| Bridges | A module that is still running can hand a changing tessar to another: `signals.bridge("r1.live", t)` in Python rewrites the file whole, and `signet::bridge("r1.live", t)` in C++ reads the latest (false until it exists). A bridge isn't a Signal: Signet doesn't see or stamp it |
| Python modules write a bus | `signals.write(port, value, "bus")` accepts a bus, as `{name: {"value", "type"}}` |
| C++ modules read a bus | `in bus::b` and `signet::in<signet::Bus>("b")`; `b.in<double>("fea.peak")` reads a field as any input, `b.fields()` lists them, `b.has(f)` (26.b.0.1.9.16). The compiled languages' input file gives each field its own line, `b.fea.peak` |
| A Python series of tuples | A quaternion series written as `(w, x, y, z)` tuples, at a port declared `series::<domain>::quaternion`, is stored as one |
| Julia helper on JSON.jl | `using Signet` reads and writes Signals with JSON.jl, or with JSON3 where only it is installed |

**Command line**

| Feature | What it does |
|---|---|
| `signet` with no file | The REPL: Signet a line at a time; a bare expression prints its value. `-q` leaves out the banner |
| `--graph` | Prints the system as a Graphviz graph, without running it |
| `--toolchains` | Lists the module languages this machine can run or build, with versions, and Assembly with the processor it builds for: `Assembly (x86-64)` |
| `--version` | Prints the release date too |
| `--check` warnings | `--check` also prints the celerity warnings, on stderr; the file is still ok |
| System files | `signet wiring.sg --sgx` writes `wiring.sgx` without running anything: the wiring, each module's file, SHA-256 and ports, the connections and the timing. `signet wiring.sgx` runs it, and stops if a module has changed since. `--sources` puts each module's source in it too; a module that isn't in the folder is then read from it. Starfire's `.sfx` and Skeira's `.skx` are the same format, and read the same way |
| Windows and macOS | Supported, with a Windows installer (`build.ps1 -Installer`); a Python module runs with the Python on `PATH` |
| For tools such as Skeira | `signet.AST`, the version of the shape of `parse_signals()`'s nodes, beside `signet.API`; `timing()` gives each overridden module's warp factor; `connections()` marks a synced connect with `"sync": true`; `celerity_warnings()` lists the warnings without running |

**Changes from the first edition** (an old form stops with an error naming the new one):

- `!` only in code: `messenger.output.sig` stops with `write messenger.output! (.sig is the file name)`. Text, comments and the command line keep file names.
- A bus field is the Signal's name without `!`: `multiplex(sensor.watts!)` makes the field `sensor.watts`, read with `demultiplex(dash.sensor.watts)`. A bus written before 26.b.0.1.9.9 still reads. In a module other than Python, `bus["watts.sig"]` becomes `bus["watts"]`.
- The case endings `.sta`, `.lta` and `.lle` are gone: write `ex`, `ab` or `ad` before the name. `sta`, `lta`, `lle` and `lla` can be port names again.
- Keywords are lower case: `TRUE` stops with `keywords are lower case: true`.
- `real::` is gone: write `float::`.
- A bare `end` names its block: write `end if`, `end when`, `end function` or `end subprocess` (`line 9: end needs its block word: end if`).
- `!=` says `not equal is /=`, and `else if` says `write elseif`.
- New reserved words: `celerity`, `sync`, `status`, `plot` and `logo`; new type words: `tessar`, `matrix` and `tensor`. A module named `plot` stops with `plot is reserved: rename the module, such as chart`.
- New built-ins, so none can be a variable name: `peak`, `support`, `signature`, `regions`, `region`, `series2tess`, `tess2series`, `series2mat`, `mat2series`, `series2tens`, `tens2series`, `exp`, `ln`, `log`, `sinh`, `cosh`, `tanh`, `asinh`, `acosh`, `atanh`, `atan2`, `floor`, `ceil`, `round`, `mod` and `proper`.
- `status` can't be a port name, nor (from 26.b.0.1.9.18) the helpers' own names: `write`, `series`, `stream`, `tessar`, `matrix`, `tensor` and `bridge`.

### Tessar

A tessar is a dense 4-D array with a name and coordinates on each axis: in effect a 4-D vector with labelled axes. Its four axes are its components, and the first is its domain. A radar perception stack might pass its targets as one, with the axes distance (m), azimuth (deg), altitude (deg) and doppler (m/s). Empty cells are `null`.

```
{"axes": [{"name": "distance", "units": "m", "coords": [0.5, 1.5, …]}, …three more…],
 "values": [[[[null, 1.0, …]]]],
 "regions": [{"id": "T12345", "cells": [[16, 9, 3, 9], [16, 10, 3, 9], …]}]}
```

Its type is `tessar::float` or `tessar::complex` (complex values are kept as `{"re", "im"}`, as elsewhere). Axis names follow the rules for a series domain, so they can't be type words, and `units` is optional. A tessar holds at most 16,000,000 cells, and a larger one is refused with a message saying so. Its .sig is plain JSON; a NumPy sidecar for larger arrays is planned.

`regions` is optional. Each region has an ID (a name, such as `T12345`) and the indices of its cells, counted from 0. Every listed cell must be occupied, and no cell can be in two regions. A perception stack might give each target it sees a region, so one tessar carries every target from one sensor.

| Syntax | Definition |
|---|---|
| `series2tess(a, b, c, d)` | The outer product of four real or complex series: each cell is the product of their values, and their domains name the axes. `a`'s domain comes first and becomes the tessar's domain |
| `tess2series(t, axis)` | A series along one axis, each point the strongest cell (largest magnitude) across the other three |
| `tess2series(t, axis, at)` | The line along one axis through the cells nearest `at`, the other three axes' coordinates in order |
| `peak(t, axis)` | The strongest cell's coordinate on an axis; `null` if every cell is empty |
| `support(t, axis)` | `[lo, hi]`: how far the occupied cells reach on an axis, to their edges (`[null, null]` if none). `{support(t, "distance")}` makes it a range. Strictly, the support is the set of occupied cells, and this is the interval its projection onto the axis covers |
| `support(t)` | The same for every axis: a 4 × 2 matrix, row *k* axis *k*'s `[lo, hi]`, so `support(t)[0, 0]` is the domain's low edge. This is the bounding hypercuboid, as coordinates |
| `signature(t)` | The signal itself: the occupied cells' values cropped to their bounding hypercuboid, as a tessar with each axis' name, units and kept coordinates, and its regions. `null` if every cell is empty |
| `regions(t)` | The IDs of the tessar's regions, in order; `[]` if it has none |
| `region(t, id)` | A tessar holding only that region's cells, over the whole of `t`'s axes |

An axis is named in text (`"doppler"`) or by index, from 0. `support` and `signature` cover every occupied cell; for one region at a time, apply them to `region(t, id)`. Any 4-D vector can be used where a tessar is expected, with axes named `axis0` to `axis3` and coordinates counting from 0: `let tessar::float:: t = v`. A tessar converts back to its cells: `let vector::vector::vector::vector::float:: v = t`. Either way, cell *(i, j, k, l)* is `v[i, j, k, l]`, and `size(v)` lists the axes in order (a tessar's .sig nests its values axis 0 outermost, while a vector is kept column by column). `sync` scales the domain axis' coordinates, and a module's `window` counts its length.

A matrix (`matrix::float`, `matrix::complex`) is the same thing with two axes, and a tensor (`tensor::`) with three (26.b.0.1.9.7). None of the three is a type of its own: each is a vector of that many dimensions with named axes, so `let matrix::float:: m = [0.1, 0.9; 0.4, 0.2]` names a 2-D vector's axes `axis0` and `axis1`, and `let vector::vector::float:: v = m` gives the cells back. Their constructors and splitters follow the tessar's: `series2mat(a, b)` and `mat2series(m, axis[, at])`, `series2tens(a, b, c)` and `tens2series(t, axis[, at])`, where `at` holds the other axes' coordinates. `peak`, `support`, `signature`, `regions` and `region` work at every rank, and `m[i, j]` reads cell *(i, j)* directly. `transpose(m)` swaps a matrix's axes, names and all, and `m * n` of two matrices is named by `m`'s first axis and `n`'s second. Only a tessar takes a lattice marker.

A loop visits every region, whatever its ID, and runs no times when there are none:

```
let t = perception.rear_right!
let r = 0
for i = 0:length(regions(t)) - 1
    r = region(t, regions(t)[i])
    echo(regions(t)[i], support(r, "distance")[0], peak(r, "doppler"))
next i
```

A tessar can carry an optional lattice marker, `"lattice": {"type": "D4", "parity": 0}`. A D4 tessar is a checkerboard: only cells whose indices, counted from 0, add up to a number of that parity (0 even, 1 odd) may be occupied, the rest staying `null`. This is how hyperdiamond, an independent C++ library for 4-D data on the D4 lattice, exchanges its data as an ordinary tessar. Signet refuses a D4 tessar with an occupied cell of the wrong parity, naming it (`line 7: perception.front! is D4 (parity 0) but cell [3, 0, 0, 0] is occupied`), and keeps the marker through stamps, `connect`, `route`, `region`, `sync` and `window`. `signature` flips the parity when its crop starts at an odd index sum, so every cell keeps its meaning. A D4 tessar's 16,000,000-cell limit counts only its lattice cells. With no marker, or `{"type": "Z4"}`, every cell may be occupied.

### Celerity and window

A module's ***celerity*** is what the speed of light is to the real universe. The speed of light is the exchange rate between time and space: it fixes how much distance a second of time corresponds to, and how fast a cause can reach its effect, but says nothing about how finely space or time is measured. Celerity is the same kind of constant for a module: the exchange rate between its steps and its domain, in steps per unit of domain. That is the reciprocal of its sample time, in Hz, or per unit of a series' domain when that isn't time. Like the speed of light, it never changes how densely anything is sampled: a series keeps its own `x` values.

```
celerity(1000)                        # System clock: 1000 steps a second
celerity(logger, 10)                  # logger's clock: 10 steps a second
run(sensor)
sync(sensor.volts!)                   # to logger's celerity
connect(sensor.volts!, logger.v)
run(logger)
```

| Syntax | Definition |
|---|---|
| `celerity(n)` | The system's celerity. A module without one of its own runs at it |
| `celerity(module, n)` | One module's celerity, in place of the one it declares |
| `sync(module.port!)` | On its own line just before the `connect` or `route` of that Signal: warps the Signal's domain axis to its destination's celerity |
| `proper(module.port!)` | The Signal on the System's own domain axis, with every `sync` and celerity override on the way undone |
| `celerity n` in a `signet:` line | The celerity a module declares for itself: `# signet: celerity 100, in float::x, out float::y` |
| `window n` in a `signet:` line | The most samples a vector or series input may hold. A longer one stops the run: `logger.v holds at most 1024 samples, got 2000` |

Every module runs at the system's celerity unless it sets its own. Changing a module's celerity with `celerity(module, n)` is like applying `warp` to every domain axis in it: each series it writes has its axis multiplied by the ratio of the celerity it would have had to the new one, and the values stay as they are. A module that declares `celerity 100` and is set to 50 writes a series twice as long in its domain. Unlike a real Lorentz transform, nothing else is transformed. That's allowed, but poor style unless there is a single data flow to speed up or slow down.

`sync` sets a Signal to the speed of its destination: its domain axis is multiplied by the source module's celerity over the destination's, and its values stay as they are. Both modules need a celerity, and the Signal must be a series. A series connected between modules of different celerities without `sync` still goes as written, with a warning: `signet: line 4: warning: sensor.volts! goes from sensor (1000) to logger (10) without sync`.

`proper(s!)` undoes it. It follows the Signal's lineage back to the module that first wrote it, multiplying the factor each `sync` and each `celerity(module, n)` applied on the way, and divides the domain axis by the total: `proper(logger.trace!)` is `logger.trace!` on the System's own axis. It works on any domain a System steps through, such as time, distance, depth or a swept angle, so it gives proper time, proper length and so on. It refuses a Signal whose lineage went through `warp` with an axis function of its own, or whose inputs reached a module stretched by different amounts, since neither has one factor to undo. A domain that is the reciprocal of what the System steps through, such as frequency on a time-stepped System, isn't handled: `sync` and `proper` scale its axis the same way as any other.

Each `celerity(...)` is set once, at the top level of the wiring, with a number above 0. Streams aren't warped. Without a `window`, an input may be any length.

`melt(series)` is the reverse of `freeze`: it writes a series of any kind at once as an ended, stamped stream Signal (its last 1,024 samples, or as many as fit in 4,000,000 numbers) and gives the stream, for a `stream::` input, `sample` or `freeze`.

Each module run gets its celerity in `SIGNET_CELERITY`: the one `celerity(module, n)` gives it, else its own, else the system's. Most modules declare none and get the system's; with no celerity anywhere, the variable isn't set. A module that makes samples can space them `1 / celerity` apart. The helpers read it: `signet.celerity()` in Python and `Signet.celerity()` in Julia (`None` or `nothing` when unset), `signet::celerity()` in C++ and `signet_celerity()` in C (0 when unset); other languages read the variable.

### Quaternions, `elseif` and `base` (26.b.0.1.7)

| Syntax | Definition |
|---|---|
| `if c then … elseif d then … else … end if` | Further conditions, tested in turn; one `end if` closes the chain. `then` is optional |
| `base(value, from, to)` | An integer's digits read in base `from` and written in base `to` (2 to 36): `base(255, 10, 16)` is `"FF"`, `base('FF', 16, 10)` is `255`. Base 10 gives an `int`, any other base `text`. A hex or bits value gives its own digits |
| `(w, x, y, z)` | A quaternion, w + xi + yj + zk: `let quaternion::q = (1, 0, 0, 0)` |
| `quaternion` | A quaternion; also `vector::quaternion` and `series::<domain>::quaternion` |
| `hypercomplex` | A real, complex or quaternion number |
| `+ - * /` on quaternions | Hamilton product (`i * j` is `k`); a real or complex number promotes. `p / q` is `p` times the inverse of `q`. Only `==` and `/=` compare |
| `abs(q)`, `\|q\|`, `conj(q)`, `q‾`, `arg(q)` | Norm, conjugate, and the angle from the real axis (0 to π) |
| `q ** n`, `power(q, n)`, `root(q, n)` | A real power or root (principal value) |
| `Re(q)`, `Im(q)` | The real part `w`, and the vector part `[x, y, z]` |
| `versor(q)` | `q` over its norm |
| `ang2quat(Z, Y, X)` | The unit quaternion of a rotation by Z, then Y, then X (yaw, pitch, roll), in radians |
| `quat2ang(q)` | `[Z, Y, X]` back, in radians; at a pitch of ±π/2 the roll is 0 and Z takes the rest |
| `sum`, `product`, `mean`, `norm`, `length` | Also work on a `vector::quaternion` (`product` multiplies in order) |

`num` is still a real or complex number, so existing `num` ports are unchanged. `quaternion::` doesn't turn a real into a quaternion (as `complex::` doesn't).

Added: the built-in functions `versor`, `quat2ang`, `ang2quat` and `base`, the keyword `elseif`, and the type `hypercomplex` (a supertype of real, complex and quaternion).

## Modules

A module is any program that reads its inputs and writes its outputs as Signals. A module declares its ports in a comment, using its own language's comment marker (`#`, `//`, `--` or `!`). For example, `multiply.py`:

```python
# signet: in float::volts, in float::amps, out float::watts
from signet import signals
signals.watts = signals.volts * signals.amps   # Writes multiply.watts!
```

A module in assembly, `multiply.s` (26.b.0.1.9.7), is written in GNU `as` syntax and runs through the C preprocessor, so one file can hold code for more than one processor in `#if defined(__x86_64__)` and `#if defined(__aarch64__)` blocks. Its port line starts with `//`, and it calls the C helper's functions by name (`signet_get_double`, `signet_put_double`, …; a vector comes back through `signet_get_doubles_ptr(name, &n)`). `SIGNET_SYM(main)` from `signet_asm.h` adds the underscore macOS expects. Signet builds it with the C compiler and links the C helper in.

`run(multiply)` finds `multiply.<ext>` in the working folder. There can be only one module per name: if `multiply.py` and `multiply.sg` are both present, Signet reports `multiply matches multiply.py, multiply.sg`.

Before a module runs, Signet checks each connected value against its port's type and stops the run if one doesn't fit: `line 9: multiply.volts takes float, got text (from $volts)`. Numbers nest as `hex` ⊂ `int` ⊂ `float` ⊂ `num`, and the value counts, so a `num` that is real fits a `float::` port and a complex one doesn't. `hypercomplex` takes reals, complexes and quaternions. Vectors, series and streams are checked by element type and domain. A port with no type takes anything.

The same line can also declare the module's celerity and window:

```python
# signet: celerity 100, window 1024, in vector::float::v, out float::total
from signet import signals
signals.total = sum(signals.v)
```

| Language | Extension | How it runs |
|---|---|---|
| Signet | `.sg` | Natively |
| Python | `.py` | Interpreted (`from signet import signals`) |
| Julia | `.jl` | Interpreted (`using Signet: signals`; needs JSON.jl, or JSON3) |
| ALGOL 68 | `.a68` | Interpreted |
| C, C++ | `.c`, `.cpp` | Compiled by Signet (C11, C++23) |
| Rust | `.rs` | Compiled by Signet with `rustc` (no Cargo) |
| Ada | `.adb` | Compiled by Signet with `gnatmake` |
| Fortran | `.f90` | Compiled by Signet with `gfortran` |
| Haskell | `.hs` | Compiled by Signet with `ghc` (`import Signet`) |

Signet compiles a module the first time it runs, and again only when its source or Signet changes. On Debian or Ubuntu, install the compilers with:

```sh
sudo apt install gcc g++ gnat gfortran rustc ghc
```

`signet --toolchains` lists the module languages this machine can run or build, with each tool's version and path.

A Haskell module, `multiply.hs`:

```haskell
-- signet: in float::volts, in float::amps, out float::watts
import Signet

main :: IO ()
main = do
  v <- getFloat "volts"
  i <- getFloat "amps"
  put "watts" (v * i) ""
```

Quaternion ports work in every helper: `Quaternion` in Python, Quaternions.jl's `Quaternion` in Julia (loaded only when a quaternion is used, so other Julia modules still need only JSON.jl, or JSON3), `signet::Quaternion` in C++, `signet_quaternion` in C, `signet::Quaternion` in Rust, `Signet.Quaternion` in Ada, `type(signet_quaternion)` in Fortran, `SIGNETQUAT` in ALGOL 68 and `Quaternion` in Haskell. A quaternion input reads a real or complex number as a quaternion too, which is how a `hypercomplex` port is read in a compiled language.

### Helpers

Language helper files are embedded in Signet. To write them out, run:

```sh
signet --export-helpers include
```

| Language | File | Use |
|---|---|---|
| Ada | `signet.ads`, `signet.adb` | `with Signet;` |
| Assembly | `signet_asm.h`, `signet_asm.c` | `#include "signet_asm.h"`; link `signet_asm.c` built as an object |
| C | `signet.h` | `#include <signet.h>` |
| C++ | `signet.hpp` | `#include <signet.hpp>` |
| Fortran | `signet.f90` | `use signet` |
| Haskell | `Signet.hs` | `import Signet` |
| Rust | `signet.rs` | `use signet::get_f64;` |

The helpers only change when Signet does, so export them again after updating. To compile a module yourself and check it for errors before wiring it in:

```sh
gcc -O2 -std=c11 -I include module.c -o module -lm
g++ -O2 -std=c++23 -I include module.cpp -o module

# Rust: build the library once, then each module
rustc --edition 2021 -O --crate-type rlib --crate-name signet include/signet.rs -o include/libsignet.rlib
rustc --edition 2021 -O --extern signet=include/libsignet.rlib module.rs -o module

# Fortran: compile the helper once, then link each module
gfortran -O2 -c -J include include/signet.f90 -o include/signet.o
gfortran -O2 -I include module.f90 include/signet.o -o module

# Ada
mkdir -p obj && gnatmake -q -O2 -gnat2012 -Iinclude -D obj module.adb -o module

# Haskell
ghc -O1 -iinclude -outputdir obj module.hs -o module

# Assembly: the C helper as an object once, then each module
gcc -O2 -std=c11 -c -I include include/signet_asm.c -o include/signet_asm.o
gcc -x assembler-with-cpp -I include module.s -x none include/signet_asm.o -o module -lm
```

Streams default to a window of 1024 samples, or as many as fit in 4,000,000 numbers when each sample is a big vector or a matrix, tensor or tessar. For example, in Python:

```python
v = signals.stream("volts", domain="time", window=1024)
v.write(t, x)
```

## Command line

```
signet [file] [--param NAME=VALUE] [--check] [--lineage SIG]
       [--export-helpers DIR] [--connections] [--graph] [--sgx [--sources]] [--toolchains] [-q] [--version]
```

| Flag | Does |
|---|---|
| `--param NAME=VALUE` | Sets `$NAME` (repeatable) |
| `--check` | Reads the file and reports every suspect line, without running it |
| `--lineage SIG` | Prints the chain that made a Signal in this folder (`name!`) |
| `--export-helpers DIR` | Writes the module helpers into `DIR` |
| `--connections` | Prints the file's `connect()`s as JSON, without running it |
| `--graph` | Prints the system as a Graphviz graph, without running it |
| `--sgx` | Writes the file's System file, `<file>.sgx`, without running it |
| `--sources` | With `--sgx`, puts each module's source in the System file too |
| `--toolchains` | Lists the module languages this machine can run or build, with versions |
| `-q`, `--quiet` | Starts the REPL without its banner |
| `--version` | Prints the version and its date: `signet 27.1.0.1 (2027-01-01)` |

With no file, `signet` starts the REPL.

Exit codes: `0` means the file ran to the end, `1` means an error (the message names the line), and `2` means the code reached `break`.

Both `.sg` and the older `.signet` extension are accepted. A System file (`.sgx`, `.sfx` or `.skx`) runs the wiring it holds, and `--check`, `--connections` and `--graph` read it too.

### Editor support

Signet's VS Code extension highlights, indents and folds `.sg` and `.signet` files. Every release attaches it to its [GitHub release](https://github.com/ddesai76/signet/releases) as `signet-<version>.vsix`: install that from VS Code's Extensions view, **…** menu, **Install from VSIX**. Once it's on the Visual Studio Marketplace and Open VSX, search for Signet in the Extensions view instead.

Colours come from your theme. The extension also brings three of Starfire's: **Starfire Dark**, **Starfire Retro** and **Starfire NVIS**, under **Preferences: Color Theme**.

`tools/vscode.py` builds it from Signet's own word lists, so its words always match the release; `tools/vscode-signet/` holds the files. Beside it, `tools/signet.gbnf` is a grammar of Signet for models that write code under a grammar (llama.cpp's GBNF).

### Lineage

```
$ signet --lineage performance_test.report!
performance_test.report! = true  bool  made by chamber:performance_test.report at …, stamp ok
  module performance_test.rs (unchanged)
  temperature <-
    tvac.temperature! = {…}  stream::time::float  made by chamber:tvac.temperature at …, stamp ok
      module tvac.rs (unchanged)
      setpoint <- written in the code
```

Problems are reported in the chain as `edited after it was stamped`, `replaced by a later run`, `missing`, `module … (changed since)` or `file … (changed since)`.

### The REPL

`signet` with no file reads Signet a line at a time, in the current folder, so it can `connect()` and `run()` the modules there. A bare expression prints its value; `echo()` prints as it does in a file:

```
$ signet

   _____ _                  __      signet-lang.org/documentation
  / ___/(_)___ _____  ___  / /_     Type :help for help, Ctrl-D to leave.
  \__ \/ / __ `/ __ \/ _ \/ __/
 ___/ / / /_/ / / / /  __/ /_       Version 27.1.0.1 (2027-01-01)
/____/_/\__, /_/ /_/\___/\__/       Linux x86_64, Python 3.12.3
       /____/

signet> let v = [1, 2, 3]
signet> sum(v) * 2
12
signet> echo(v)
line 3: v = [1, 2, 3]
```

In a terminal narrower than 74 columns, it prints one line instead: `Signet 27.1.0.1 (2027-01-01) on Linux x86_64, Python 3.12.3`.

Names, functions and connections carry from one entry to the next. A block runs once it is closed; a blank line inside one shows what it still lacks. Ctrl-C stops a run. `:vars` lists the variables and functions, `:clear` forgets them, `:help` lists the commands, and `:quit` or Ctrl-D leaves. Piped in (`signet < steps.sg`), it prints no prompts and exits `1` if any entry failed.

## Commands

### Statements

| Command | Does |
|---|---|
| `break` | Stops the code here, with exit code 2 |
| `celerity(hz), celerity(module, hz)` | Sets the System's celerity, or one module's |
| `comment … end comment` | A block the code skips: notes, or a module's port lines |
| `connect(source, input)` | Gives a module's input a value or a Signal |
| `delay(s)` | Waits s seconds |
| `echo(a, …)` | Prints each value beside what produced it |
| `escape(point), escape(point, s)` | Ends the sequence when a point's run completes; stops if it fails, or after s seconds |
| `finish` | Ends the sequence here, finished |
| `for k = a:b … next k` | A loop; a:step:b also works. At most 100,000 passes |
| `function f(x) … end function, f(x) = …` | A function of its arguments, with no side effects |
| `if c then … elseif c then … else … end if` | Runs one branch |
| `index(1)` | Counts indices from 1 instead of 0 |
| `let name = value, let type:: name = value` | Declares a variable, with an optional type |
| `lineage(s!)` | Prints the chain of modules and inputs that made a Signal |
| `logo(), logo('mark.png', 1024)` | Writes the aeroshock grid as an SVG or PNG image |
| `output(name, value)` | Writes an output of a module written in Signet |
| `plot(a, b, [title='…', style='…', panel='L', theme='…', label='…', units='…'])` | Draws one or two values on a page, in the browser |
| `proper(s!)` | A Signal on the System's own axis, undoing sync and celerity overrides |
| `return v` | Leaves a function or subprocess, giving v |
| `route(v, exit, [a, b]), route(s!, merge, [t!, u!])` | Sends one value to several inputs; appends Signals |
| `run(module), run(point)` | Runs a module, or a Starfire test point |
| `subprocess p(x) … end subprocess` | A named block that can connect and run modules |
| `sync(s!)` | Warps a Signal's axis to the celerity of the module it goes to next |
| `when c within s by s … end when` | Waits until c holds, with optional deadlines |
| `where NAME = value` | Declares a constant |

### Values and markers

| Command | Does |
|---|---|
| `module.port!` | A Signal: a module's stamped output |
| `$name` | A parameter, given with --param name=value |
| `ab value` | Marks a source as a parameter, file or written value (ablative, from) |
| `ad module.input` | Marks a module input (allative, toward) |
| `autorun` | Whether the Starfire point's AUTORUN is on |
| `column(file, name)` | A CSV file's column, as a series |
| `complete(p), failed(p), broken(p), running(p)` | Whether a point's run is in that state |
| `ex s!` | Marks a source as a Signal (elative, out of) |
| `v[last], v[last - 1]` | The last index |
| `point:$name` | Another test point's parameter |
| `point:status!` | A test point's status, such as 'PASS', as a Signal |
| `true, false` | The Boolean values |

### Literals

| Command | Does |
|---|---|
| `'text'` | Text |
| `(w, x, y, z)` | A quaternion |
| `[a, b], [a, b; c, d]` | A vector; a 2-D array, row by row |
| `{lo, hi}` | A range |
| `1 + 2i` | A complex number (im also works) |

### Operators

| Command | Does |
|---|---|
| `& \| ~ << >>` | And, or, not and shifts, on bits |
| `x ** p, x \\ n` | Power; nth root |
| `+ - * /` | Arithmetic; * of two matrices is their product |
| `.+ .- .* ./` | Value by value, on vectors |
| `== /= < <= > >=` | Comparisons |
| `\|z\|, >z<, z‾` | Absolute value, argument, conjugate |
| `a and b, a or b, not a` | Boolean logic |
| `a befits b` | Whether a fits b's type |
| `x belongs r` | Whether x lies in a range, or is in a vector |
| `demultiplex(bus.field)` | One field of a bus |
| `multiplex(a!, b!)` | Bundles Signals into a bus |
| `a xor b` | Exclusive or, of Booleans or bits |

### Math

| Command | Does |
|---|---|
| `abs(x)` | Absolute value |
| `arg(z)` | A complex number's argument |
| `atan2(y, x)` | The angle of the point (x, y), in radians |
| `conj(z)` | Complex conjugate |
| `sin, cos, tan, asin, acos, atan` | Trigonometry, in radians |
| `sinh, cosh, tanh, asinh, acosh, atanh` | Hyperbolic functions |
| `exp(x)` | e to the power x |
| `floor(x), ceil(x), round(x)` | Whole number below, above, nearest (halves away from zero) |
| `Re(z), Im(z)` | Real and imaginary parts |
| `ln(x), log(x, b)` | Natural logarithm; logarithm to base b |
| `mod(x, d)` | Remainder of x / d, with the sign of d |
| `power(x, p)` | x to the power p |
| `root(x, n)` | nth root |

### Vectors

| Command | Does |
|---|---|
| `argmax(v), argmin(v)` | Index of the largest, smallest value |
| `cross(a, b)` | Cross product of two 3-vectors |
| `dot(a, b)` | Dot product |
| `length(v)` | How many values |
| `max(v), min(v)` | Largest, smallest value |
| `mean(v), std(v), rms(v)` | Mean, standard deviation, root mean square |
| `norm(v)` | Euclidean length |
| `size(v)` | Each dimension's length |
| `sort(v)` | Values in ascending order |
| `sum(v), product(v)` | Sum, product of the values |
| `transpose(m)` | Rows as columns |

### Signal shaping

| Command | Does |
|---|---|
| `excess(x, {lo, hi})` | How far x lies outside a range; 0 inside |
| `hamming(b)` | How many bits are 1 |
| `map(f, v)` | f applied to every value |
| `quantize(x, step)` | x rounded to a multiple of step |
| `saturate(x, {lo, hi})` | x held inside a range |
| `unity` | The function that changes nothing, for map and warp |
| `warp(fx, fy, s)` | A series with fx applied to its axis and fy to its values |

### Streams

| Command | Does |
|---|---|
| `freeze(s)` | A stream's window now, as a series |
| `melt(series)` | Writes a series as an ended stream |
| `sample(s), $sample(s), @sample(s)` | A stream's latest [t, value]; its value; its t |

### Quaternions

| Command | Does |
|---|---|
| `ang2quat(Z, Y, X)` | The rotation by Z, Y and X in turn, in radians, as a unit quaternion |
| `quat2ang(q)` | [Z, Y, X] back from a quaternion |
| `versor(q)` | q scaled to length 1 |

### Matrices, tensors and tessars

| Command | Does |
|---|---|
| `mat2series(m, axis), mat2series(m, axis, at)` | A series out of a matrix: the strongest cells, or the line through at |
| `peak(s), peak(t, axis)` | The strongest value's coordinate: a series' or vector's, or a named array's on an axis |
| `region(t, id)` | Only one region's cells |
| `regions(t)` | The regions' IDs |
| `series2mat(a, b)` | A matrix from two series |
| `series2tens(a, b, c)` | A tensor from three series |
| `series2tess(a, b, c, d)` | A tessar from four series |
| `signature(t)` | The occupied cells, cropped to their bounding box |
| `support(s), support(t), support(t, axis)` | How far the values reach: a series' or vector's, or a named array's on every axis or one |
| `tens2series(t, axis), tens2series(t, axis, at)` | A series out of a tensor |
| `tess2series(t, axis), tess2series(t, axis, at)` | A series out of a tessar |

### Text, numbers and input

| Command | Does |
|---|---|
| `base(x, from, to)` | An integer's digits, from one base to another (2 to 36) |
| `listen(type::, 'prompt')` | Asks for a value on the terminal |
| `num2text(x)` | A number as text |
| `text2num(t)` | Text read as a number |

### Types

| Command | Does |
|---|---|
| `bits::n` | A field of n bits, 1 to 64 |
| `bool` | true or false |
| `bus` | A bundle of Signals |
| `complex` | A complex number |
| `float` | A floating-point number, or an int |
| `hex` | An unsigned 32-bit integer, shown in base 16 |
| `hypercomplex` | A real, complex or quaternion number |
| `int` | An integer |
| `matrix::float, matrix::complex` | A 2-D array with named axes |
| `num` | A real or complex number |
| `quaternion` | w + xi + yj + zk |
| `range` | {lo, hi} |
| `series::domain::float` | Values against an axis; also complex, quaternion, vectors and named arrays: `series::time::tessar::float` |
| `stream::domain::float` | Samples that arrive while their source runs, of any kind a series takes |
| `tensor::float, tensor::complex` | A 3-D array with named axes |
| `tessar::float, tessar::complex` | A 4-D array with named axes |
| `text` | Text |
| `tuple` | Values of mixed types |
| `vector::type` | A list of values of one type |

### Port lines

| Command | Does |
|---|---|
| `celerity hz` | The module's own celerity |
| `in type::name, in type::name = value` | An input; with a value, optional |
| `out type::name` | An output |
| `window n` | The most samples in a vector, series or stream input |

## Visualizing a system

In the system's working folder:

```sh
signet wiring.sg --graph | dot -Tsvg -o system.svg
python3 visualizer.py wiring.sg -o diagram.svg --theme light --large --label car=10:speed
```

`--graph` prints the system as a Graphviz graph without running it, and Graphviz's `dot` draws it (`sudo apt install graphviz`). `visualizer.py` draws it in the style of Starfire's System view, using only the standard library: it uses `signet.py` from its own folder if present, or else the `signet` command. A line is solid where its source Signal exists and faint where there is no data yet. In both, stepped feedback lines are dashed.

## Starfire

In Starfire, Signet code goes in each test point's **Signals** box, and a point's Signal is written `10:module.port!`. If `signet.py` is next to `starfire.py`, Starfire imports it. See the [Starfire README](https://github.com/ddesai76/starfire).

## License

MIT. The software is provided "as is", without warranty of any kind. See `LICENSE`.
