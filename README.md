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
blood pkg add github:RyanCallahan312/bparquet@v0.3.0 --path pkg/parquet
blood pkg add github:RyanCallahan312/bparquet@v0.3.0 --path pkg/parquet/io --name parquet.io --caps Fs
blood pkg add github:RyanCallahan312/bparquet@v0.3.0 --path pkg/parquet/arrow --name parquet.arrow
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

### What's new in v0.3.0

- Read a column as a dictionary and codes with `read_column_codes`. Use `validity()` and `padded_values()` to line up nulls with values.
- Read DuckDB's wide `INT32` deltas. Query booleans and scalar fields in nested files across all codecs and encodings. The [query guide](pkg/parquet/README.md#query-functions) lists supported types and nesting limits.
- Retry a failed row group without keeping partial output. The writer rejects incompatible column encodings when you create it.

**Updating from v0.2.0:** use Blood 0.0.24. Exhaustive matches on `PredValue` need `.Bool`, and
`ColStatsResult` literals need `has_bool`, `min_bool` and `max_bool`. Direct callers of the Brotli
encoder now use `compress_into(src, mut out)` without `CompressScratch`.

## Evidence

- **Tests:** `blood test` runs all 257. They have passed on macOS arm64, Linux x86-64 and Linux arm64. They decode `parquet-testing` files and compare them with recorded values.
- **Other readers:** files written here were read back by PyArrow 27.0.0 and DuckDB 2.0.1.
  [CONFORMANCE.md](pkg/parquet/CONFORMANCE.md#checks-against-other-readers) has the counts and every difference.
- **Damaged files:** 4,440 corrupted files caused no crash, no hang and no runaway memory use.
  A separate run exercised the query and dictionary readers on 215 files and 85,785 mutated copies without a crash.
- **Speed:** see [Benchmarks](#benchmarks).

## Benchmarks

Milliseconds to read or write 4 million rows of nine columns, on one thread of an Apple M5 Pro. Lower is better, and
bold marks the fastest.

| Codec | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| None | **22** | 63 | 44 | 127 | **68** | 384 | 196 | 339 |
| Snappy | **83** | 118 | 113 | 179 | **186** | 509 | 377 | 487 |
| Zstandard | **98** | 149 | 139 | 224 | **346** | 578 | 447 | 672 |

- **Totals:** each one takes at least 22% less time than the fastest of the other three, and the files are within 2% of the smallest.
- **Where it's slower:** Zstandard writes of long unique strings (`user`) take 1.3 times as long as in Polars. Plain numbers
  without compression (`id`, `wide`, `temp`) read up to 1.6 times slower than in PyArrow, which only has to copy them.
- **A trade:** Polars writes `price` 4 times faster without compression, because it skips the dictionary. Its column is 2.7 times
  larger.
- **Lists:** a column of a million integer lists takes 9.5 ms to read as nested arrays, against 13.7 in PyArrow.

<details>
<summary>Every column, and file sizes</summary>

**Uncompressed**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |
|---|---|---|---|---|---|---|---|---|
| `id` | 1.3 | 0.8 | 2.3 | 6.0 | 3.5 | 24.0 | 5.4 | 16.4 |
| `code` | 1.6 | 1.5 | 1.6 | 5.0 | 4.5 | 35.8 | 6.8 | 11.9 |
| `wide` | 1.2 | 0.8 | 2.1 | 6.0 | 3.6 | 30.8 | 5.4 | 17.0 |
| `price` | 3.4 | 3.2 | 3.5 | 7.9 | 16.1 | 58.0 | 4.1 | 49.3 |
| `temp` | 1.0 | 0.7 | 1.2 | 4.3 | 2.4 | 39.3 | 2.1 | 18.3 |
| `opt` | 2.7 | 8.9 | 5.2 | 18.3 | 7.1 | 50.4 | 100.4 | 44.8 |
| `flag` | 0.8 | 7.9 | 0.9 | 11.2 | 1.3 | 24.8 | 1.1 | 6.9 |
| `region` | 4.1 | 22.1 | 5.3 | 19.4 | 13.7 | 60.5 | 30.5 | 54.5 |
| `user` | 6.1 | 17.1 | 22.0 | 49.2 | 15.3 | 60.3 | 39.9 | 120.0 |
| **total** | **22** | **63** | **44** | **127** | **68** | **384** | **196** | **339** |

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
| `id` | 10.1 | 15.7 | 17.5 | 19.5 | 20.0 | 41.1 | 29.4 | 38.1 |
| `code` | 1.5 | 1.5 | 1.8 | 4.9 | 4.5 | 36.4 | 7.7 | 12.1 |
| `wide` | 1.3 | 0.9 | 3.6 | 6.0 | 4.5 | 31.0 | 7.0 | 19.8 |
| `price` | 5.1 | 4.7 | 6.0 | 9.6 | 20.2 | 60.2 | 38.0 | 52.1 |
| `temp` | 1.1 | 0.8 | 1.7 | 4.1 | 2.9 | 38.3 | 2.8 | 18.9 |
| `opt` | 17.8 | 22.9 | 20.8 | 31.8 | 40.4 | 75.3 | 121.9 | 74.6 |
| `flag` | 0.8 | 7.7 | 0.9 | 11.0 | 1.3 | 25.0 | 1.1 | 6.8 |
| `region` | 4.0 | 22.0 | 5.7 | 19.4 | 14.0 | 60.2 | 30.2 | 54.6 |
| `user` | 41.4 | 41.6 | 54.7 | 72.3 | 78.2 | 141.5 | 139.0 | 209.8 |
| **total** | **83** | **118** | **113** | **179** | **186** | **509** | **377** | **487** |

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
| `id` | 17.8 | 17.4 | 22.7 | 25.8 | 42.1 | 55.9 | 44.0 | 52.1 |
| `code` | 1.6 | 1.5 | 1.8 | 5.1 | 5.1 | 37.9 | 7.3 | 12.9 |
| `wide` | 1.9 | 1.5 | 4.2 | 6.8 | 6.7 | 34.4 | 9.5 | 22.1 |
| `price` | 5.6 | 5.7 | 6.1 | 10.7 | 26.0 | 65.4 | 63.7 | 62.3 |
| `temp` | 11.5 | 10.7 | 11.1 | 14.1 | 3.9 | 51.9 | 14.9 | 32.5 |
| `opt` | 22.8 | 34.7 | 36.7 | 48.4 | 79.4 | 100.7 | 145.0 | 119.0 |
| `flag` | 1.3 | 8.5 | 1.5 | 11.4 | 1.4 | 25.8 | 1.4 | 7.2 |
| `region` | 4.0 | 21.8 | 5.9 | 19.3 | 14.0 | 61.5 | 31.3 | 56.8 |
| `user` | 31.8 | 47.6 | 48.6 | 82.4 | 167.2 | 144.3 | 129.6 | 307.2 |
| **total** | **98** | **149** | **139** | **224** | **346** | **578** | **447** | **672** |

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

Each figure is the fastest of 16 runs, one column at a time, with the libraries taking turns. Other programs were using
the machine. In the runs just before and after, bparquet's totals stayed within 3% and the others' within 7%. Versions: Blood 0.0.23,
PyArrow 27.0.0, Polars 2.2.0 and DuckDB 2.0.1, on 2026-12-25. The table is from `v0.2.0`. In a separate single-pass
`--time` comparison, `v0.3.0` built with Blood 0.0.24 retired 1–6% fewer instructions across the three codecs.
That comparison measures work, not elapsed time.

The comparison isn't exact. bparquet and PyArrow write page indexes, checksums and pages of at most 20,000 rows, while Polars and DuckDB use
their defaults apart from the codec, its level in Polars (Zstandard 1) and the row group size. DuckDB reads and writes real files, and the others use memory. Each
library returns its own column format. To repeat it:

```sh
blood build bparquet.main -o ./bparquet
uv run --python 3.13 bench/compare.py ./bparquet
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
For 4 million rows, reading and counting 50 region names by code took 2.9 ms, compared with 5.5 ms just to
read the strings. For nearly unique user names, building the dictionary cost much more: 288 ms versus 7.1 ms.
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

For review, start with the [two-file DuckDB fix](https://github.com/RyanCallahan312/blood/pull/3) or the
[index of all 15 stacked PRs](https://github.com/RyanCallahan312/blood/pull/2) on the fork. The
[full diff](https://github.com/RyanCallahan312/blood/compare/3933fa0983e784924c031f257abf0c252341f927...8eb2b6587258702ca24d6566105bd6e112889fac) is based on Blood's
`dev` at `3933fa098` and uses AES-192 and AES-CTR in `std.crypto` in place of the standalone `pkg/aes`.

AI assistance: Claude Code and GPT-6.3 Astra.

## License

MIT, like Blood: see [LICENSE](LICENSE). The files in `pkg/parquet/testdata` come from apache/parquet-testing under the
[Apache License 2.0](pkg/parquet/testdata/LICENSE.txt).
