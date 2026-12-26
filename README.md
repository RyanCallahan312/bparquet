# bparquet

A complete [Apache Parquet](https://parquet.apache.org) reader and writer in pure
[Blood](https://github.com/anomalyco/blood), and a command-line tool built on it.

Blood's own `parquet` package reads flat files with a few types and encodings. This repository extends that
package to the whole format, and works today with the released `v0.0.23` compiler. It's meant to be merged
into Blood: see [For Blood's maintainers](#for-bloods-maintainers).

**Status:** early · zero `unsafe` · zero FFI · `parquet` itself needs no capabilities

## What it adds

The first two columns come from the "Supported vs Missing" table in the
[README of Blood's `parquet`](https://github.com/anomalyco/blood/blob/v0.0.23/pkg/parquet/README.md).

| Area | Blood `v0.0.23` | Missing there | Here |
|---|---|---|---|
| Direction | Reads byte slices | Writer, file I/O | Both, plus reading by byte range |
| Nesting | Flat columns | Structs, lists, maps | Yes |
| Physical types | `INT32`, `INT64`, `DOUBLE`, `BYTE_ARRAY` | The other four | All eight |
| Encodings | Plain, dictionary, RLE levels, `DELTA_BINARY_PACKED` | Delta strings, byte stream split | All, including ALP |
| Codecs | Snappy, Zstandard, Gzip | LZ4, Brotli, LZO | All |
| Pruning | Row-group statistics | Page indexes, bloom filters | Yes, and dictionaries |
| Integrity | Size limits | Checksums, encryption | Yes |
| Results | Sum, statistics, filtered sum | Column values | Columns, nested rows, batches, Arrow |

It also covers variants, geospatial types, file references and finite vectors.
[CONFORMANCE.md](pkg/parquet/CONFORMANCE.md) lists every feature of the format with the tests that cover it.

**On real files:** of the 224 `.parquet` files in the `data` and `shredded_variant` folders of
[apache/parquet-testing](https://github.com/apache/parquet-testing), Blood `v0.0.23` can compute
statistics for every column in 39. This package decodes every column in 221. It refuses two whose
checksums are wrong on purpose, and one with a column over the default 4 GiB limit, which you can raise.

## Try it

You need [Blood](https://github.com/anomalyco/blood#get-started) 0.0.23 and Clang 16 or newer.

```sh
git clone https://github.com/RyanCallahan312/bparquet && cd bparquet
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
blood pkg add github:RyanCallahan312/bparquet@v0.1.0 --path pkg/parquet
blood pkg add github:RyanCallahan312/bparquet@v0.1.0 --path pkg/parquet/io --name parquet.io --caps Fs
blood pkg add github:RyanCallahan312/bparquet@v0.1.0 --path pkg/parquet/arrow --name parquet.arrow
```

Only the first is required. This reads the prices of one region and skips the parts of the file that can't match:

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

## Evidence

- **Tests:** `blood test` runs all 239. They have passed on macOS arm64, Linux x86-64 and Linux arm64. They decode `parquet-testing` files and compare them with recorded values.
- **Other readers:** files written here were read back by PyArrow 27.0.0 and DuckDB 2.0.1.
  [CONFORMANCE.md](pkg/parquet/CONFORMANCE.md#checks-against-other-readers) has the counts and every difference.
- **Damaged files:** 6,240 corrupted files caused no crash, no hang and no runaway memory use.
- **Speed:** see [Benchmarks](#benchmarks).

## Benchmarks

Milliseconds to read or write 4 million rows of nine columns, on one thread of an Apple M5 Pro. Lower is better, and
bold marks the fastest.

| Codec | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow |
|---|---|---|---|---|---|---|
| None | 53 | 62 | **40** | 126 | **223** | 375 |
| Snappy | 115 | 118 | **107** | 179 | **343** | 505 |
| Zstandard | **129** | 149 | 137 | 223 | **501** | 570 |

- **Where it's faster:** long strings without compression, which take about half as long as in PyArrow, and most writes.
- **Where it's slower:** plain numbers without compression take 1.5 to 3 times as long as in PyArrow, booleans
  take 6 to 9 times as long as in Polars, and Zstandard writes of long strings take 1.5 times as long as in PyArrow.
- **Not in the table:** a column of integer lists took about twice as long to read as in PyArrow.

<details>
<summary>Every column</summary>

**Uncompressed**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow |
|---|---|---|---|---|---|---|
| `id` | 2.3 | 0.8 | 1.0 | 5.9 | 8.7 | 22.8 |
| `code` | 2.5 | 1.5 | 1.7 | 5.1 | 6.8 | 35.5 |
| `wide` | 2.4 | 0.8 | 1.0 | 5.8 | 9.2 | 29.5 |
| `price` | 8.6 | 3.2 | 2.6 | 8.0 | 30.3 | 56.2 |
| `temp` | 1.7 | 0.7 | 0.9 | 4.1 | 10.4 | 36.1 |
| `opt` | 6.6 | 8.9 | 4.1 | 18.4 | 28.0 | 49.9 |
| `flag` | 7.8 | 7.7 | 0.9 | 10.8 | 9.4 | 24.9 |
| `region` | 12.0 | 21.3 | 5.4 | 18.8 | 63.0 | 59.9 |
| `user` | 9.4 | 16.8 | 22.2 | 49.4 | 57.5 | 59.8 |
| **total** | **53** | **62** | **40** | **126** | **223** | **375** |

**Snappy**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow |
|---|---|---|---|---|---|---|
| `id` | 11.9 | 15.7 | 17.5 | 19.5 | 26.0 | 41.0 |
| `code` | 2.5 | 1.5 | 1.8 | 5.1 | 7.1 | 36.4 |
| `wide` | 2.4 | 0.9 | 2.2 | 6.0 | 10.1 | 30.4 |
| `price` | 10.2 | 4.7 | 4.8 | 9.6 | 34.7 | 60.3 |
| `temp` | 1.8 | 0.8 | 1.3 | 4.0 | 11.4 | 36.5 |
| `opt` | 21.6 | 22.9 | 19.5 | 32.0 | 61.3 | 75.4 |
| `flag` | 7.8 | 7.7 | 0.9 | 10.8 | 9.4 | 24.8 |
| `region` | 11.8 | 21.8 | 5.6 | 19.2 | 62.5 | 60.0 |
| `user` | 44.9 | 41.6 | 53.4 | 72.4 | 120.2 | 139.6 |
| **total** | **115** | **118** | **107** | **179** | **343** | **505** |

**Zstd**

| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow |
|---|---|---|---|---|---|---|
| `id` | 19.0 | 17.5 | 23.8 | 26.0 | 46.4 | 54.9 |
| `code` | 2.6 | 1.5 | 1.8 | 4.9 | 7.5 | 37.8 |
| `wide` | 3.2 | 1.5 | 3.1 | 6.4 | 12.1 | 33.6 |
| `price` | 10.8 | 5.6 | 6.4 | 10.7 | 38.8 | 63.6 |
| `temp` | 12.0 | 10.5 | 11.0 | 14.0 | 12.1 | 48.8 |
| `opt` | 26.9 | 34.7 | 36.2 | 49.1 | 101.0 | 100.4 |
| `flag` | 8.3 | 8.3 | 1.4 | 11.2 | 9.4 | 26.0 |
| `region` | 11.4 | 21.4 | 5.3 | 18.7 | 63.5 | 60.9 |
| `user` | 35.0 | 47.5 | 48.5 | 82.3 | 210.2 | 143.6 |
| **total** | **129** | **149** | **137** | **223** | **501** | **570** |

</details>

Each figure is the fastest of 16 or more runs, one column at a time, with the readers taking turns. Versions: Blood 0.0.23,
PyArrow 27.0.0, Polars 2.2.0 and DuckDB 2.0.1, on 2026-12-25. bparquet, PyArrow and Polars read from memory, and DuckDB from
a cached file. Each one returns its own column format, so small differences mean little. To repeat it:

```sh
blood build bparquet.main -o ./bparquet
uv run --python 3.13 bench/compare.py ./bparquet
```

### Against Blood's own `parquet`

The query functions that Blood `v0.0.23` already has run at the same speed here. These are totals in milliseconds for files of
4 million rows, from [bench/query](bench/query/main.blood) built against each version:

| Function | Columns | Uncompressed: `v0.0.23` | Here | Snappy: `v0.0.23` | Here |
|---|---|---|---|---|---|
| `sum_column_slice` | 4 | 8.3 | 8.2 | 31.6 | 31.8 |
| `stats_column_slice` | 6 | 26.7 | 27.4 | 86.3 | 87.4 |
| `filter_sum_slice` | 2 | 4.2 | 4.2 | 13.1 | 13.1 |

One column stands out: statistics for `region`, a string column with a dictionary, took 3.4 ms instead of 2.6 without compression, and 3.1
instead of 2.5 with Snappy. A program that runs only that query takes the same time with both versions and executes 0.2% more
instructions here, so the likely cause is how the benchmark program is laid out in memory rather than extra work.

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
| `pkg/parquet` | The rest of the format. The existing query functions keep their API. |
| `pkg/parquet/io`, `pkg/parquet/arrow` | New: files on disk, and Arrow record batches |
| `pkg/arrow` | Half floats, intervals, maps, and 32-, 64- and 256-bit decimals |
| `pkg/brotli` | An encoder |
| `pkg/lzo` | New: LZO1X blocks |
| `pkg/aes` | Only needed outside Blood, and not meant to be merged |
| `apps/bparquet` | The command-line tool |

To merge it, use the
[`parquet-complete` branch](https://github.com/anomalyco/blood/compare/dev...RyanCallahan312:blood:parquet-complete)
instead of this repository. It has the same work rebased onto `dev`, with AES-192 and AES-CTR added to `std.crypto` in
place of `pkg/aes`.

This was written with AI assistance (Claude Code).

## License

MIT, like Blood: see [LICENSE](LICENSE). The files in `pkg/parquet/testdata` come from apache/parquet-testing under the
[Apache License 2.0](pkg/parquet/testdata/LICENSE.txt).
