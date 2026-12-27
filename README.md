# bparquet

A complete [Apache Parquet](https://parquet.apache.org) reader and writer in pure
[Blood](https://github.com/anomalyco/blood), and a command-line tool built on it.

Blood's own `parquet` package reads flat files with a few types and encodings. This repository extends that
package to the whole format, and works today with the released `v0.0.25` compiler. It's meant to be merged
into Blood: see [For Blood's maintainers](#for-bloods-maintainers).

**Status:** early · zero `unsafe` · zero FFI · `parquet` itself needs only `Scheduler`, for its multi-core functions

## What it adds

The first two columns come from the "Supported vs Missing" table in the
[README of Blood's `parquet`](https://github.com/anomalyco/blood/blob/v0.0.25/pkg/parquet/README.md). The package's code is
the same in `v0.0.23`, `v0.0.24` and `v0.0.25`.

| Area | Blood `v0.0.25` | Missing there | Here |
|---|---|---|---|
| Direction | Reads byte slices | Writer, file I/O | Both, plus reading by byte range |
| Nesting | Flat columns | Structs, lists, maps | Yes |
| Physical types | `INT32`, `INT64`, `DOUBLE`, `BYTE_ARRAY` | The other four | All eight |
| Encodings | Plain, dictionary, RLE levels, `DELTA_BINARY_PACKED` | Delta strings, byte stream split | All, including ALP |
| Codecs | Snappy, Zstandard, Gzip | LZ4, Brotli, LZO | All |
| Pruning | Row-group statistics | Page indexes, bloom filters | Yes, and dictionaries |
| Integrity | Size limits | Checksums, encryption | Yes |
| Results | Sum, statistics, filtered sum | Column values | Columns, dictionary codes, nested rows, batches, Arrow |

It also covers variants, geospatial types, file references and finite vectors.
[CONFORMANCE.md](pkg/parquet/CONFORMANCE.md) lists every feature of the format with the tests that cover it.

**On real files:** of the 224 `.parquet` files in the `data` and `shredded_variant` folders of
[apache/parquet-testing](https://github.com/apache/parquet-testing), Blood `v0.0.23` can compute
statistics for every column in 39. This package decodes every column in 221. It refuses two whose
checksums are wrong on purpose, and one with a column over the default 4 GiB limit, which you can raise.

## Try it

You need [Blood](https://github.com/anomalyco/blood#get-started) 0.0.25 and Clang 16 or newer.

```sh
git clone https://github.com/RyanCallahan312/bparquet && cd bparquet
blood pkg fetch
blood build bparquet.main -o ./bparquet
F=pkg/parquet/testdata/alltypes_plain.parquet

./bparquet $F                              # every column, with its type and values
./bparquet --rows $F                       # whole rows, with nested data put back together
./bparquet --copy auto,Zstd,2 $F out.parquet  # rewrite: encoding, codec, page version
./bparquet --to-arrow $F out.arrows        # to an Arrow IPC stream, and back with --from-arrow
./bparquet --time auto,Snappy,1 5 $F       # microseconds to read and write each column
```

Floating-point values are printed as the hex of their bits, and strings as the hex of their bytes, so that two dumps match only when
the data is identical.

## Use it in your project

```sh
blood pkg add github:RyanCallahan312/bparquet@v0.5.0 --path pkg/parquet --caps Scheduler
blood pkg add github:RyanCallahan312/bparquet@v0.5.0 --path pkg/parquet/io --name parquet.io --caps Fs --caps Scheduler
blood pkg add github:RyanCallahan312/bparquet@v0.5.0 --path pkg/parquet/arrow --name parquet.arrow --caps Scheduler
```

The core package works on bytes. Add `parquet.io` for the file example below, or `parquet.arrow` for Arrow batches.
This reads the prices of one region and skips the parts of the file that can't match:

```blood
/// Prices of one region. Statistics, page indexes and bloom filters skip what can't match.
fn prices_in(path: str, name: str) -> Vec<f64> needs { std.sys.Fs } fails { std.sys.IoError, parquet.Error } {
    let file = parquet.io.FileReader.open(path, parquet.ReadOptions {})?
    defer parquet.io.FileReader.close(move file)
    let found: Vec<f64> = []
    for rg in 0..file.metadata().row_groups.len() {
        let wanted: Vec<parquet.Condition> = [.Compare { column: 0, op: .Eq, value: std.bytes.of_str(name) }]
        let rows = file.find_rows(rg, wanted)?
        if rows.is_empty() { continue }
        found.append_copy(file.read_column(rg, 1, .Some(move rows))?.values.f64s)
    }
    found
}
```

[examples/prices](examples/prices/main.blood) is the whole program, including the writer. Run it with
`blood run prices.main`. The [package README](pkg/parquet/README.md) covers the rest of the API.

`parquet`, `arrow` and `brotli` keep the names they have in Blood, so a project can't use these versions and
Blood's own at the same time.

### What's new in v0.5.0

**To move from `v0.4.0`,** grant `Scheduler` to each of these packages, as the commands above do. If your own package lists `caps`, it needs
`.Scheduler` too. `v0.4.0` didn't declare that its multi-core functions need it, so `blood check` refused them in your project.

**The workspace now uses Blood 0.0.25.** `arrow` has the changes made to it in Blood since then: `Int64Builder` and the nine other builders for
numbers are now `PrimitiveBuilder<i64>` and so on, and a required field inside a struct or list can be null where its parent is null.

Reading into Arrow and writing from it take less time, CPU and memory. For 4 million rows of nine columns, from `v0.4.0` to `v0.5.0`:

| | Codec | Wall time, ms | CPU time, ms | Peak memory, MB |
|---|---|---|---|---|
| Read, one thread | None | 37.6 → 19.9 (-47%) | 40 → 21 (-47%) | 593 → 496 (-16%) |
| | Snappy | 94.6 → 76.8 (-19%) | 100 → 81 (-19%) | 529 → 433 (-18%) |
| | Zstandard | 109.2 → 91.7 (-16%) | 115 → 97 (-16%) | 493 → 397 (-19%) |
| Read, all 18 cores | None | 8.0 → 3.5 (-57%) | 122 → 50 (-59%) | 742 → 521 (-30%) |
| | Snappy | 10.6 → 6.9 (-34%) | 160 → 103 (-35%) | 789 → 564 (-28%) |
| | Zstandard | 11.8 → 7.7 (-35%) | 187 → 131 (-30%) | 689 → 519 (-25%) |
| Write, one thread | None | 71.1 → 47.7 (-33%) | 75 → 50 (-33%) | 1,113 → 859 (-23%) |
| | Snappy | 187.6 → 168.0 (-10%) | 198 → 175 (-12%) | 1,071 → 930 (-13%) |
| | Zstandard | 336.6 → 316.1 (-6%) | 347 → 328 (-5%) | 950 → 824 (-13%) |
| Write, all 18 cores | None | 19.2 → 11.0 (-43%) | 219 → 171 (-22%) | 1,490 → 1,218 (-18%) |
| | Snappy | 24.1 → 17.9 (-26%) | 369 → 294 (-20%) | 1,398 → 1,044 (-25%) |
| | Zstandard | 36.6 → 30.9 (-15%) | 605 → 530 (-12%) | 1,297 → 962 (-26%) |

Each task ran in a process of its own, with the versions taking turns for five rounds, on 2026-12-27. Wall time is the fastest run, and the
rest are medians. CPU time adds up all threads. Memory is that of the whole process, with the Parquet file in it and, for writes, the
table to write. The first run in a new process takes longer. [Benchmarks](#benchmarks) measures in other ways: its all-core program
runs every task in one process, and its one-thread times add up columns read or written one by one.

Most columns are now decoded in Arrow's layout, so they don't have to be converted, and threads share the work inside a column too.

And without Arrow, on one thread:

- Read plain numbers 32–44% faster without compression, numbers with nulls 47%, and columns with a dictionary 13–19%.
- Read lists 30% faster and nullable strings 35% faster as nested arrays. Read into Arrow, both are about 40% faster.
- Write lists 18% faster.
- Write booleans 8 times faster without compression, `float` 39%, strings and small integers 35–41%, numbers with nulls 31%,
  and other numbers 18–26%.
  Every file has the same bytes as before. Part of this needs several row groups, because each one now starts with what the last one learned.

Brotli pages now come from the encoder that Blood added on its `dev` branch, with changes that cut its time by 39%. Against the encoder in
`v0.4.0`, files are 0.3% smaller and take about 10% longer to write.

### What's new in v0.4.0

- Read and write on every core. `read_batches`, `write_batches`, `read_tables`, `read_columns` and `write_row_groups` give the
  same results as the calls they stand in for. See [Using every core](pkg/parquet/README.md#using-every-core).
- Convert columns to Arrow 3 times faster and from Arrow 14 times faster. Prepare nested lists for writing 5 times faster.
- Write strings and columns with nulls 17–24% faster on one thread, and batches of 65,536 rows 9 times faster.
- Read nearly unique strings as codes 21% faster.

Code written for `v0.3.0` needs no changes.

## Evidence

- **Tests:** `blood test` runs all 325. They have passed on macOS arm64, Linux x86-64 and Linux arm64. They decode `parquet-testing` files and compare them with recorded values.
- **Other readers:** files written here were read back by PyArrow 27.0.0 and DuckDB 2.0.1.
  [CONFORMANCE.md](pkg/parquet/CONFORMANCE.md#checks-against-other-readers) has the counts and every difference.
- **Damaged files:** 4,440 corrupted files caused no crash, no hang and no runaway memory use. In `v0.4.0`, 709,600 more damaged copies
  of 234 files went through the query, dictionary, Arrow and multi-core readers. None crashed, and reading on many threads
  always agreed with reading on one.
- **Speed:** see [Benchmarks](#benchmarks).

## Benchmarks

Milliseconds to read or write 4 million rows of nine columns on an Apple M5 Pro. Lower is better, and bold marks the fastest.

**On one thread**, adding up the columns:

| Codec | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| None | **17** | 62 | 43 | 124 | **38** | 368 | 189 | 335 |
| Snappy | **77** | 116 | 109 | 175 | **165** | 494 | 371 | 469 |
| Zstandard | **92** | 147 | 135 | 220 | **313** | 566 | 432 | 646 |

**On all 18 cores**, with the whole table read into Arrow and written from it:

| Codec | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| None | **4.8** | 12.8 | 11.9 | 37.7 | **12** | 376 | 57 | 163 |
| Snappy | **8.6** | 23.2 | 20.7 | 49.3 | **19** | 508 | 63 | 196 |
| Zstandard | **9.5** | 27.4 | 20.6 | 60.0 | **34** | 567 | 65 | 235 |

- **Totals:** bparquet takes at least 25% less time than the fastest of the other three in every cell, and its files are within 2% of the smallest.
  PyArrow writes on one thread whatever you ask for.
- **Where it's slower:** Zstandard writes of long unique strings (`user`) take 1.3 times as long as in Polars, and
  1.1 times as long as in PyArrow. [A change to Blood's own encoder](https://github.com/RyanCallahan312/blood/pull/21) cuts them
  from 158 ms to 110, below both, and makes that column 15% smaller. It reaches this package once Blood takes it, so the
  tables don't include it. A few columns read up to 0.3 ms slower than in the fastest library.
- **A trade:** Polars writes `price` nearly 4 times faster without compression, because it skips the dictionary. Its column is 2.7 times
  larger.
- **Lists:** a column of a million integer lists takes 6.4 ms to read as nested arrays and 6.3 as Arrow, against 11.5 in PyArrow.
  `v0.4.0` takes 9.5 and 10.6.
- **Snappy text:** most of the time goes to Blood's own Snappy decoder. [A change to it](https://github.com/RyanCallahan312/blood/pull/20)
  reads text up to 31% faster, and reaches this package once Blood takes it. The tables don't include it.

<details>
<summary>Every column on one thread, and file sizes</summary>

**Uncompressed**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| `id` | 0.7 | 0.8 | 2.0 | 5.8 | 2.2 | 22.9 | 5.6 | 17.3 |
| `code` | 1.2 | 1.5 | 1.6 | 4.8 | 2.5 | 35.6 | 6.7 | 11.7 |
| `wide` | 0.7 | 0.8 | 2.3 | 5.6 | 2.3 | 29.1 | 5.3 | 17.2 |
| `price` | 2.8 | 3.2 | 3.7 | 7.9 | 12.3 | 55.5 | 3.2 | 46.3 |
| `temp` | 0.7 | 0.7 | 1.2 | 4.1 | 1.3 | 34.7 | 2.1 | 18.0 |
| `opt` | 1.4 | 8.7 | 4.0 | 18.1 | 3.7 | 47.6 | 96.2 | 42.8 |
| `flag` | 0.4 | 7.8 | 0.9 | 10.6 | 0.2 | 24.3 | 1.1 | 6.6 |
| `region` | 2.9 | 21.5 | 5.3 | 18.5 | 6.0 | 59.0 | 30.4 | 54.7 |
| `user` | 6.0 | 17.0 | 21.7 | 48.9 | 7.8 | 59.6 | 38.3 | 120.6 |
| **total** | **17** | **62** | **43** | **124** | **38** | **368** | **189** | **335** |

| Megabytes written | bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|
| `id` | 32.0 | 33.1 | 32.0 | 32.0 |
| `code` | 5.0 | 5.0 | 5.0 | 5.0 |
| `wide` | 32.0 | 33.1 | 32.0 | 32.0 |
| `price` | 11.7 | 11.7 | 32.0 | 12.2 |
| `temp` | 16.0 | 18.3 | 16.0 | 16.0 |
| `opt` | 29.6 | 30.3 | 28.2 | 29.3 |
| `flag` | 0.5 | 0.6 | 0.5 | 0.5 |
| `region` | 3.0 | 3.0 | 3.0 | 3.0 |
| `user` | 71.6 | 72.0 | 71.6 | 71.6 |
| **total** | **201** | **207** | **220** | **202** |

**Snappy**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| `id` | 9.7 | 15.5 | 17.2 | 19.0 | 22.8 | 40.2 | 29.0 | 35.9 |
| `code` | 1.2 | 1.5 | 1.7 | 4.8 | 2.8 | 35.3 | 6.8 | 11.6 |
| `wide` | 0.8 | 0.9 | 2.3 | 5.8 | 3.6 | 29.9 | 6.6 | 17.3 |
| `price` | 4.5 | 4.7 | 5.4 | 9.1 | 16.4 | 57.7 | 37.4 | 49.0 |
| `temp` | 0.8 | 0.8 | 1.7 | 4.1 | 1.9 | 35.7 | 2.6 | 18.1 |
| `opt` | 16.3 | 22.5 | 19.6 | 31.5 | 37.5 | 74.2 | 120.9 | 73.8 |
| `flag` | 0.4 | 7.5 | 0.9 | 10.9 | 0.2 | 24.3 | 1.1 | 6.6 |
| `region` | 2.9 | 20.9 | 5.5 | 18.5 | 6.2 | 59.1 | 30.2 | 54.2 |
| `user` | 40.7 | 41.4 | 54.9 | 71.5 | 73.6 | 138.2 | 136.7 | 202.7 |
| **total** | **77** | **116** | **109** | **175** | **165** | **494** | **371** | **469** |

| Megabytes written | bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|
| `id` | 16.0 | 17.1 | 16.0 | 16.0 |
| `code` | 5.0 | 5.0 | 5.0 | 5.0 |
| `wide` | 32.0 | 33.1 | 32.0 | 32.0 |
| `price` | 10.4 | 10.4 | 19.3 | 11.0 |
| `temp` | 16.0 | 18.3 | 16.0 | 16.0 |
| `opt` | 18.6 | 19.4 | 20.9 | 18.2 |
| `flag` | 0.5 | 0.6 | 0.5 | 0.5 |
| `region` | 3.0 | 3.0 | 3.0 | 3.0 |
| `user` | 38.1 | 36.8 | 37.2 | 36.2 |
| **total** | **140** | **144** | **150** | **138** |

**Zstandard**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| `id` | 17.0 | 17.0 | 22.2 | 25.7 | 40.4 | 54.0 | 42.7 | 49.8 |
| `code` | 1.2 | 1.5 | 1.7 | 4.7 | 3.1 | 37.1 | 7.2 | 12.3 |
| `wide` | 1.4 | 1.5 | 3.4 | 6.0 | 5.0 | 33.9 | 9.3 | 21.5 |
| `price` | 5.1 | 5.5 | 6.2 | 10.8 | 20.6 | 62.3 | 62.7 | 57.7 |
| `temp` | 10.8 | 10.5 | 11.2 | 13.9 | 2.4 | 51.6 | 14.7 | 31.9 |
| `opt` | 21.4 | 34.4 | 35.4 | 48.5 | 74.4 | 98.2 | 136.8 | 113.7 |
| `flag` | 0.9 | 8.0 | 1.4 | 11.0 | 0.3 | 25.6 | 1.3 | 6.9 |
| `region` | 2.9 | 21.7 | 5.1 | 18.3 | 6.4 | 60.1 | 30.6 | 55.9 |
| `user` | 31.4 | 47.2 | 48.0 | 81.2 | 160.8 | 142.8 | 126.7 | 296.3 |
| **total** | **92** | **147** | **135** | **220** | **313** | **566** | **432** | **646** |

| Megabytes written | bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|
| `id` | 4.1 | 5.1 | 4.1 | 4.1 |
| `code` | 5.0 | 5.0 | 5.0 | 5.0 |
| `wide` | 32.0 | 33.0 | 32.0 | 32.0 |
| `price` | 9.7 | 9.9 | 14.2 | 10.4 |
| `temp` | 16.0 | 15.8 | 13.6 | 13.6 |
| `opt` | 12.7 | 14.4 | 17.4 | 12.3 |
| `flag` | 0.5 | 0.5 | 0.4 | 0.4 |
| `region` | 3.0 | 3.0 | 3.0 | 3.0 |
| `user` | 22.2 | 20.5 | 20.1 | 23.5 |
| **total** | **105** | **107** | **110** | **104** |

</details>

Each figure is the fastest of 16 runs, with the libraries taking turns. Other programs were using the machine. Versions: bparquet `v0.5.0`, Blood
0.0.24 (0.0.25 takes the same time, within 2%), PyArrow 27.0.0, Polars 2.2.0 and DuckDB 2.0.1, on 2026-12-26 and 27.

The comparison isn't exact. bparquet and PyArrow write page indexes, checksums and pages of at most 20,000 rows, while Polars and DuckDB use
their defaults apart from the codec, its level in Polars (Zstandard 1) and the row group size. DuckDB reads and writes real files, and the others use memory. On one
thread, each library returns its own column format. On all cores, Polars returns its own. To repeat it:

```sh
blood build bparquet.main -o ./bparquet
uv run --python 3.13 bench/compare.py ./bparquet
blood build threads_bench.main -o ./threads_bench
uv run --python 3.13 bench/compare.py --threads ./threads_bench
```

### Against Blood's own `parquet`

The following historical timings compare Blood `v0.0.23` with bparquet `v0.1.0`, in milliseconds for 4 million rows.
Both use the [same query benchmark](https://github.com/RyanCallahan312/bparquet/blob/v0.2.0/bench/query/main.blood):

| Function | Columns | Uncompressed: `v0.0.23` | Here | Snappy: `v0.0.23` | Here |
|---|---|---|---|---|---|
| `sum_column_slice` | 4 | 8.3 | 8.2 | 31.6 | 31.8 |
| `stats_column_slice` | 6 | 26.7 | 27.4 | 86.3 | 87.4 |
| `filter_sum_slice` | 2 | 4.2 | 4.2 | 13.1 | 13.1 |

One column stands out: statistics for `region`, a string column with a dictionary, took 3.4 ms instead of 2.6 without compression, and 3.1
instead of 2.5 with Snappy. A program that runs only that query takes the same time with both versions and executes 0.2% more
instructions here, so the likely cause is how the benchmark program is laid out in memory rather than extra work.

I repeated the comparison on Blood 0.0.24 with its own `parquet` package and bparquet `v0.3.0`.
With the same query-only program (eight repetitions, two runs per build in reverse order), mean retired
instructions were within 0.5% for both files: 10.01 vs 10.05 billion uncompressed, 19.49 vs 19.57 billion
with Snappy. Elapsed times varied under load.

### When to read codes

[bench/query](bench/query/main.blood) also times reading a text column and counting how often each code occurs.
For 4 million rows, reading and counting 50 region names by code took 2.1 ms, compared with 3.5 ms just to
read the strings. For nearly unique user names, building the dictionary cost much more: 121 ms versus 6.0 ms.
Use `read_column` for that case.

## Limits

- **The cryptography hasn't been audited.** Don't rely on encryption here to protect real data.
- AES-192 and AES-CTR run without the processor's AES instructions, which Blood reserves for its standard library.
- No other reader was available to check LZO files, and parquet-java hasn't read any of these files.

## For Blood's maintainers

The folders match those in `anomalyco/blood`, and the history is meant to be read in order. The
[first commit](https://github.com/RyanCallahan312/bparquet/commit/67a73787adf64047ed261168f0971b79dfb80299) is `parquet`, `arrow` and `brotli` exactly as
they are in `v0.0.23`. [Everything after it](https://github.com/RyanCallahan312/bparquet/compare/67a73787adf64047ed261168f0971b79dfb80299...main) also includes
what Blood itself has changed in them since. What's new here:

| Package | Change |
|---|---|
| `pkg/parquet` | The rest of the format. Existing query function signatures are preserved. |
| `pkg/parquet/io`, `pkg/parquet/arrow` | New: files on disk, and Arrow record batches |
| `pkg/arrow` | Half floats, intervals, maps, and 32-, 64- and 256-bit decimals |
| `pkg/brotli` | Blood's `dev` branch has an encoder now. This one takes 39% less time on Parquet columns. |
| `pkg/lzo` | New: LZO1X blocks |
| `pkg/aes` | Only needed outside Blood, and not meant to be merged |
| `apps/bparquet` | The command-line tool |

For review, start with the [index of all 15 stacked PRs](https://github.com/RyanCallahan312/blood/pull/2) on the fork. The
[full diff](https://github.com/RyanCallahan312/blood/compare/124aa94e62a9650360910a1ba82da0140fd42626...3e4370a4444aaa33008ba7427db384a520a08654) is based on Blood's
`dev` at `124aa94e6` and uses AES-192 and AES-CTR in `std.crypto` in place of the standalone `pkg/aes`.

AI assistance: Claude Code and GPT-6.3 Astra.

## License

MIT, like Blood: see [LICENSE](LICENSE). The files in `pkg/parquet/testdata` come from apache/parquet-testing under the
[Apache License 2.0](pkg/parquet/testdata/LICENSE.txt).
