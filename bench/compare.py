# /// script
# requires-python = ">=3.12"
# dependencies = ["pyarrow==27.0.0", "duckdb==2.0.1", "polars", "numpy"]
# ///
"""Time bparquet beside PyArrow, Polars and DuckDB, one column at a time and on one thread.

    blood build bparquet.main -o ./bparquet
    uv run --python 3.13 bench/compare.py ./bparquet

To time whole tables on every thread instead:

    blood build threads_bench.main -o ./threads_bench
    uv run --python 3.13 bench/compare.py --threads ./threads_bench

Prints Markdown tables of milliseconds, and the size of what each writer made. Every reader takes turns in every
round, and the fastest run counts. ROUNDS=2 makes it quicker, and a second argument such as none,zstd picks codecs.
"""
import io, os, subprocess, sys, tempfile, time

THREADS = "--threads" in sys.argv
if THREADS:
    sys.argv.remove("--threads")
else:
    os.environ["POLARS_MAX_THREADS"] = "1"
import duckdb, numpy as np, polars as pl, pyarrow as pa, pyarrow.parquet as pq

ROUNDS, RUNS, ROWS = int(os.environ.get("ROUNDS", 4)), 4, 4_000_000
CODECS = {"none": "Uncompressed", "snappy": "Snappy", "zstd": "Zstd"}
if not THREADS:
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)


def table():
    r = np.random.default_rng(7)
    n = ROWS
    regions = np.array([f"region-{i}" for i in range(50)])
    t = pa.table({
        "id": pa.array(np.arange(n, dtype=np.int64)),
        "code": pa.array(r.integers(0, 1000, n, dtype=np.int32)),
        "wide": pa.array(r.integers(-2**62, 2**62, n, dtype=np.int64)),
        "price": pa.array(np.round(r.random(n) * 1000, 2)),
        "temp": pa.array(r.normal(20, 5, n).astype(np.float32)),
        "opt": pa.array(r.integers(0, 10**6, n, dtype=np.int64), mask=r.random(n) < 0.1),
        "flag": pa.array(r.random(n) < 0.3),
        "region": pa.array(regions[r.integers(0, 50, n)]),
        "user": pa.array(np.char.add("user-", r.integers(0, 10**9, n).astype(str))),
    })
    return t.cast(pa.schema([pa.field(f.name, f.type, nullable=f.name == "opt") for f in t.schema]))


def best(f):
    low = float("inf")
    for _ in range(RUNS):
        start = time.perf_counter()
        f()
        low = min(low, time.perf_counter() - start)
    return low * 1000


def main():
    tool = os.path.abspath(sys.argv[1])
    data = table()
    codecs = sys.argv[2].split(",") if len(sys.argv) > 2 else list(CODECS)
    con = duckdb.connect(config={"threads": 1})
    print(f"PyArrow {pa.__version__}, Polars {pl.__version__}, DuckDB {duckdb.__version__}\n")
    with tempfile.TemporaryDirectory() as folder:
        for codec in codecs:
            name = CODECS[codec]
            path = os.path.join(folder, codec + ".parquet")
            pq.write_table(data, path, compression=codec, row_group_size=1_000_000, write_page_index=True)
            raw = open(path, "rb").read()
            source = pq.ParquetFile(pa.py_buffer(raw), pre_buffer=False)
            low, size = {}, {}

            def note(col, who, ms):
                low[col, who] = min(low.get((col, who), float("inf")), ms)

            for _ in range(ROUNDS):
                out = subprocess.run([tool, "--time", f"auto,{name},1", str(RUNS), path], capture_output=True, text=True, check=True)
                for line in out.stdout.splitlines():
                    col, read, wrote, size[col, "write"] = line.split()
                    note(col, "read", int(read) / 1000)
                    note(col, "write", int(wrote) / 1000)
                for col in data.column_names:
                    note(col, "pyarrow", best(lambda: source.read(columns=[col], use_threads=False)))
                    note(col, "polars", best(lambda: pl.read_parquet(raw, columns=[col])))
                    note(col, "duckdb", best(lambda: con.sql(f"select {col} from read_parquet('{path}')").to_arrow_table()))
                    part = source.read(columns=[col], use_threads=False)
                    sink = []

                    def pyarrow_write():
                        out = pa.BufferOutputStream()
                        pq.write_table(part, out, compression=codec, row_group_size=1_000_000,
                                       write_page_index=True, max_rows_per_page=20000, write_page_checksum=True)
                        sink[:] = [out]

                    note(col, "pyarrow write", best(pyarrow_write))
                    size[col, "pyarrow write"] = sink[0].getvalue().size
                    frame = pl.from_arrow(part)

                    def polars_write():
                        out = io.BytesIO()
                        frame.write_parquet(out, compression="uncompressed" if codec == "none" else codec,
                                            compression_level=1 if codec == "zstd" else None, row_group_size=1_000_000)
                        sink[:] = [out]

                    note(col, "polars write", best(polars_write))
                    size[col, "polars write"] = sink[0].getbuffer().nbytes
                    con.register("part", part)
                    note(col, "duckdb write", best(lambda: con.execute(
                        f"copy part to '{folder}/out' (format parquet, compression {'uncompressed' if codec == 'none' else codec}, row_group_size 1000000)")))
                    size[col, "duckdb write"] = os.path.getsize(folder + "/out")
            who = ["read", "pyarrow", "polars", "duckdb", "write", "pyarrow write", "polars write", "duckdb write"]
            print(f"### {name}\n\n| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |\n|---|---|---|---|---|---|---|---|---|")
            for col in data.column_names:
                print(f"| `{col}` | " + " | ".join(f"{low[col, w]:.1f}" for w in who) + " |")
            print("| **total** | " + " | ".join(f"**{sum(low[c, w] for c in data.column_names):.0f}**" for w in who) + " |\n")
            print("| Megabytes written | bparquet | PyArrow | Polars | DuckDB |\n|---|---|---|---|---|")
            for col in data.column_names:
                print(f"| `{col}` | " + " | ".join(f"{int(size[col, w]) / 1e6:.1f}" for w in who[4:]) + " |")
            print("| **total** | " + " | ".join(f"**{sum(int(size[c, w]) for c in data.column_names) / 1e6:.0f}**" for w in who[4:]) + " |\n", flush=True)


def threads():
    tool = os.path.abspath(sys.argv[1])
    data = table()
    codecs = sys.argv[2].split(",") if len(sys.argv) > 2 else list(CODECS)
    con = duckdb.connect()
    print(f"PyArrow {pa.__version__}, Polars {pl.__version__}, DuckDB {duckdb.__version__}, {os.cpu_count()} cores\n")
    print("| Codec | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow | Polars | DuckDB |\n|---|---|---|---|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as folder:
        for codec in codecs:
            path = os.path.join(folder, codec + ".parquet")
            pq.write_table(data, path, compression=codec, row_group_size=1_000_000, write_page_index=True)
            raw = open(path, "rb").read()
            frame = pl.from_arrow(data)
            con.register("whole", data)
            low = {}

            def note(who, ms):
                low[who] = min(low.get(who, float("inf")), ms)

            def pyarrow_write():
                pq.write_table(data, pa.BufferOutputStream(), compression=codec, row_group_size=1_000_000,
                               write_page_index=True, max_rows_per_page=20000, write_page_checksum=True)

            def polars_write():
                frame.write_parquet(io.BytesIO(), compression="uncompressed" if codec == "none" else codec,
                                    compression_level=1 if codec == "zstd" else None, row_group_size=1_000_000)

            for _ in range(ROUNDS):
                out = subprocess.run([tool, path, codec, str(RUNS)], capture_output=True, text=True, check=True)
                times = dict(line.split() for line in out.stdout.splitlines())
                note("read", int(times["read_all"]) / 1000)
                note("write", int(times["write_all"]) / 1000)
                note("pyarrow", best(lambda: pq.read_table(pa.py_buffer(raw), use_threads=True)))
                note("polars", best(lambda: pl.read_parquet(raw)))
                note("duckdb", best(lambda: con.sql(f"from read_parquet('{path}')").to_arrow_table()))
                note("pyarrow write", best(pyarrow_write))
                note("polars write", best(polars_write))
                note("duckdb write", best(lambda: con.execute(
                    f"copy whole to '{folder}/out' (format parquet, compression {'uncompressed' if codec == 'none' else codec}, row_group_size 1000000)")))
            who = ["read", "pyarrow", "polars", "duckdb", "write", "pyarrow write", "polars write", "duckdb write"]
            print(f"| {CODECS[codec]} | " + " | ".join(f"{low[w]:.1f}" for w in who) + " |", flush=True)


threads() if THREADS else main()
