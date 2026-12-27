# bparquet

A complete [Apache Parquet](https://parquet.apache.org) reader and writer in pure
[Blood](https://github.com/anomalyco/blood), and a command-line tool built on it.

Blood's own `parquet` package reads flat files with a few types and encodings. This repository extends that
package to the whole format, and works today with the released `v0.0.24` compiler. It's meant to be merged
into Blood: see [For Blood's maintainers](#for-bloods-maintainers).

**Status:** early · zero `unsafe` · zero FFI · `parquet` itself needs no capabilities

## What it adds

The first two columns come from the "Supported vs Missing" table in the
[README of Blood's `parquet`](https://github.com/anomalyco/blood/blob/v0.0.24/pkg/parquet/README.md). The package's code is
the same in `v0.0.23` and `v0.0.24`.

| Area | Blood `v0.0.24` | Missing there | Here |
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

You need [Blood](https://github.com/anomalyco/blood#get-started) 0.0.24 and Clang 16 or newer.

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
blood pkg add github:RyanCallahan312/bparquet@v0.4.0 --path pkg/parquet
blood pkg add github:RyanCallahan312/bparquet@v0.4.0 --path pkg/parquet/io --name parquet.io --caps Fs
blood pkg add github:RyanCallahan312/bparquet@v0.4.0 --path pkg/parquet/arrow --name parquet.arrow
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

### What's new in v0.4.0

- Read and write on every core. `read_batches`, `write_batches`, `read_tables`, `read_columns` and `write_row_groups` give the
  same results as the calls they stand in for. See [Using every core](pkg/parquet/README.md#using-every-core).
- Convert columns to Arrow 3 times faster and from Arrow 14 times faster. Prepare nested lists for writing 5 times faster.
- Write strings and columns with nulls 17–24% faster on one thread, and batches of 65,536 rows 9 times faster.
- Read nearly unique strings as codes 21% faster.

Code written for `v0.3.0` needs no changes.

Changes on `main` since `v0.4.0`:

- On every core, write from Arrow 47% faster without compression, 37% with Snappy and 26% with Zstandard. Threads now share the
  work inside a column too. Read into Arrow 25% faster without compression and 14% with it.
- On one thread, write from Arrow 37% faster and read into it 28% faster without compression.

And without Arrow, on one thread:

- Read plain numbers 32–44% faster without compression, numbers with nulls 47%, and columns with a dictionary 7–21%.
- Read lists 30% faster and nullable strings 35% faster as nested arrays. Through Arrow, both are 25–30% faster.
- Write lists 18% faster.
- Write booleans 8 times faster without compression, `float` 39%, strings and small integers 35–41%, numbers with nulls 31%,
  and other numbers 18–26%.
  Every file has the same bytes as before. Part of this needs several row groups, because each one now starts with what the last one learned.

## Evidence

- **Tests:** `blood test` runs all 290. They have passed on macOS arm64, Linux x86-64 and Linux arm64. They decode `parquet-testing` files and compare them with recorded values.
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
| None | **17** | 62 | 42 | 125 | **39** | 370 | 191 | 334 |
| Snappy | **78** | 116 | 110 | 177 | **164** | 500 | 369 | 476 |
| Zstandard | **93** | 148 | 139 | 222 | **315** | 568 | 436 | 656 |

**On all 18 cores**, with the whole table read into Arrow and written from it:

| Codec | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| None | **6.9** | 13.8 | 13.2 | 39.9 | **12** | 379 | 56 | 167 |
| Snappy | **11.1** | 24.9 | 21.9 | 52.1 | **19** | 506 | 61 | 199 |
| Zstandard | **11.9** | 26.6 | 22.3 | 62.0 | **34** | 578 | 65 | 245 |

- **Totals:** bparquet takes at least 25% less time than the fastest of the other three in every cell, and its files are within 2% of the smallest.
  PyArrow writes on one thread whatever you ask for.
- **Where it's slower:** Zstandard writes of long unique strings (`user`) take 1.3 times as long as in Polars, and
  1.1 times as long as in PyArrow. A few columns read up to 0.3 ms slower than in the fastest library.
- **A trade:** Polars writes `price` nearly 4 times faster without compression, because it skips the dictionary. Its column is 2.7 times
  larger.
- **Lists:** a column of a million integer lists takes 6.5 ms to read as nested arrays and 7.6 as Arrow, against 11.5 in PyArrow.
  `v0.4.0` takes 9.5 and 10.6.
- **Snappy text:** most of the time goes to Blood's own Snappy decoder. [A change to it](https://github.com/RyanCallahan312/blood/pull/20)
  reads text up to 31% faster, and reaches this package once Blood takes it. The tables don't include it.

<details>
<summary>Every column on one thread, and file sizes</summary>

**Uncompressed**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| `id` | 0.7 | 0.8 | 1.7 | 5.8 | 2.3 | 23.1 | 5.5 | 17.1 |
| `code` | 1.2 | 1.5 | 1.7 | 4.9 | 2.6 | 35.7 | 6.8 | 11.7 |
| `wide` | 0.7 | 0.8 | 1.7 | 5.7 | 2.4 | 29.3 | 5.3 | 17.2 |
| `price` | 2.9 | 3.2 | 3.1 | 7.9 | 12.2 | 54.7 | 3.1 | 46.1 |
| `temp` | 0.7 | 0.7 | 0.9 | 4.1 | 1.3 | 35.5 | 1.8 | 18.0 |
| `opt` | 1.5 | 8.8 | 4.6 | 18.1 | 3.7 | 48.0 | 96.7 | 46.4 |
| `flag` | 0.4 | 7.7 | 0.9 | 10.7 | 0.2 | 24.7 | 1.1 | 6.8 |
| `region` | 3.3 | 21.7 | 5.4 | 18.8 | 6.4 | 59.7 | 31.1 | 54.6 |
| `user` | 6.1 | 17.0 | 22.3 | 48.8 | 8.1 | 59.5 | 39.1 | 115.7 |
| **total** | **17** | **62** | **42** | **125** | **39** | **370** | **191** | **334** |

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
| `id` | 9.7 | 15.6 | 18.1 | 19.4 | 22.2 | 40.6 | 29.7 | 36.7 |
| `code` | 1.2 | 1.5 | 2.1 | 4.8 | 2.8 | 35.7 | 6.8 | 11.7 |
| `wide` | 0.8 | 0.9 | 3.1 | 5.9 | 3.7 | 30.2 | 6.2 | 18.3 |
| `price` | 4.7 | 4.7 | 5.8 | 9.4 | 16.6 | 58.3 | 37.9 | 49.2 |
| `temp` | 0.8 | 0.8 | 1.6 | 4.1 | 2.0 | 36.5 | 2.7 | 18.8 |
| `opt` | 16.5 | 22.6 | 19.5 | 31.6 | 37.2 | 74.8 | 118.3 | 76.9 |
| `flag` | 0.4 | 7.7 | 0.9 | 10.9 | 0.2 | 24.7 | 1.1 | 6.8 |
| `region` | 3.2 | 21.4 | 5.2 | 19.0 | 6.6 | 60.5 | 29.2 | 54.6 |
| `user` | 40.9 | 41.3 | 53.6 | 71.9 | 72.8 | 139.0 | 137.3 | 203.5 |
| **total** | **78** | **116** | **110** | **177** | **164** | **500** | **369** | **476** |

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
| `id` | 17.0 | 17.3 | 23.2 | 25.5 | 40.2 | 54.1 | 42.5 | 50.7 |
| `code` | 1.2 | 1.5 | 1.7 | 4.7 | 3.0 | 37.1 | 7.3 | 12.5 |
| `wide` | 1.4 | 1.5 | 4.1 | 6.2 | 5.0 | 33.6 | 9.0 | 21.5 |
| `price` | 5.1 | 5.6 | 7.0 | 10.6 | 20.7 | 63.4 | 63.1 | 57.8 |
| `temp` | 10.9 | 10.6 | 11.5 | 13.8 | 2.5 | 49.6 | 14.9 | 31.8 |
| `opt` | 21.5 | 34.5 | 35.6 | 48.8 | 74.7 | 99.7 | 139.8 | 117.6 |
| `flag` | 0.9 | 8.4 | 1.4 | 11.4 | 0.3 | 25.7 | 1.3 | 6.9 |
| `region` | 3.3 | 21.3 | 5.4 | 18.9 | 6.9 | 61.5 | 31.1 | 55.9 |
| `user` | 31.5 | 47.2 | 48.8 | 82.0 | 161.6 | 142.9 | 126.8 | 301.2 |
| **total** | **93** | **148** | **139** | **222** | **315** | **568** | **436** | **656** |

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

Each figure is the fastest of 16 runs, with the libraries taking turns. Other programs were using the machine. Versions: bparquet `main` after `v0.4.0`, Blood
0.0.24, PyArrow 27.0.0, Polars 2.2.0 and DuckDB 2.0.1, on 2026-12-26.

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
they are in `v0.0.23`, so [everything after it](https://github.com/RyanCallahan312/bparquet/compare/67a73787adf64047ed261168f0971b79dfb80299...main) is
what's new:

| Package | Change |
|---|---|
| `pkg/parquet` | The rest of the format. Existing query function signatures are preserved. |
| `pkg/parquet/io`, `pkg/parquet/arrow` | New: files on disk, and Arrow record batches |
| `pkg/arrow` | Half floats, intervals, maps, and 32-, 64- and 256-bit decimals |
| `pkg/brotli` | An encoder |
| `pkg/lzo` | New: LZO1X blocks |
| `pkg/aes` | Only needed outside Blood, and not meant to be merged |
| `apps/bparquet` | The command-line tool |

For review, start with the [index of all 15 stacked PRs](https://github.com/RyanCallahan312/blood/pull/2) on the fork. The
[full diff](https://github.com/RyanCallahan312/blood/compare/c540c80f35e255206258114eeb63878662317dfc...cbb30fd4e619d179c930a79b0c874063b6a3dbf8) is based on Blood's
`dev` at `c540c80f3` and uses AES-192 and AES-CTR in `std.crypto` in place of the standalone `pkg/aes`.

AI assistance: Claude Code and GPT-6.3 Astra.

## License

MIT, like Blood: see [LICENSE](LICENSE). The files in `pkg/parquet/testdata` come from apache/parquet-testing under the
[Apache License 2.0](pkg/parquet/testdata/LICENSE.txt).
