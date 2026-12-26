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

- **Tests:** `blood test` runs them all. They decode `parquet-testing` files and compare them with recorded values.
- **Other readers:** files written here were read back by PyArrow 27.0.0 and DuckDB 2.0.1.
  [CONFORMANCE.md](pkg/parquet/CONFORMANCE.md#checks-against-other-readers) has the counts and every difference.
- **Damaged files:** 6,240 corrupted files caused no crash, no hang and no runaway memory use.
- **Speed:** close to PyArrow for reads, and faster for writes, on one thread. The
  [figures](pkg/parquet/README.md#speed) come from Blood `v0.0.22` on one Mac, and vary a lot by column.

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
