# /// script
# requires-python = ">=3.12"
# dependencies = ["pyarrow==27.0.0", "duckdb==2.0.1", "polars", "numpy"]
# ///
"""Time bparquet beside PyArrow, Polars and DuckDB, one column at a time and on one thread.

    blood build bparquet.main -o ./bparquet
    uv run --python 3.13 bench/compare.py ./bparquet

Prints Markdown tables of milliseconds. Every reader takes turns in every round, and the fastest run counts.
"""
import io, os, subprocess, sys, tempfile, time

os.environ["POLARS_MAX_THREADS"] = "1"
import duckdb, numpy as np, polars as pl, pyarrow as pa, pyarrow.parquet as pq

ROUNDS, RUNS, ROWS = 4, 4, 4_000_000
CODECS = {"none": "Uncompressed", "snappy": "Snappy", "zstd": "Zstd"}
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
    con = duckdb.connect(config={"threads": 1})
    print(f"PyArrow {pa.__version__}, Polars {pl.__version__}, DuckDB {duckdb.__version__}\n")
    with tempfile.TemporaryDirectory() as folder:
        for codec, name in CODECS.items():
            path = os.path.join(folder, codec + ".parquet")
            pq.write_table(data, path, compression=codec, row_group_size=1_000_000, write_page_index=True)
            raw = open(path, "rb").read()
            source = pq.ParquetFile(pa.py_buffer(raw), pre_buffer=False)
            low = {}

            def note(col, who, ms):
                low[col, who] = min(low.get((col, who), float("inf")), ms)

            for _ in range(ROUNDS):
                out = subprocess.run([tool, "--time", f"auto,{name},1", str(RUNS), path], capture_output=True, text=True, check=True)
                for line in out.stdout.splitlines():
                    col, read, wrote, _ = line.split()
                    note(col, "read", int(read) / 1000)
                    note(col, "write", int(wrote) / 1000)
                for col in data.column_names:
                    note(col, "pyarrow", best(lambda: source.read(columns=[col], use_threads=False)))
                    note(col, "polars", best(lambda: pl.read_parquet(raw, columns=[col])))
                    note(col, "duckdb", best(lambda: con.sql(f"select {col} from read_parquet('{path}')").to_arrow_table()))
                    part = source.read(columns=[col], use_threads=False)
                    note(col, "pyarrow write", best(lambda: pq.write_table(
                        part, pa.BufferOutputStream(), compression=codec, row_group_size=1_000_000,
                        write_page_index=True, max_rows_per_page=20000, write_page_checksum=True)))
            who = ["read", "pyarrow", "polars", "duckdb", "write", "pyarrow write"]
            print(f"### {name}\n\n| Column | Read: bparquet | PyArrow | Polars | DuckDB | Write: bparquet | PyArrow |\n|---|---|---|---|---|---|---|")
            for col in data.column_names:
                print(f"| `{col}` | " + " | ".join(f"{low[col, w]:.1f}" for w in who) + " |")
            print("| **total** | " + " | ".join(f"**{sum(low[c, w] for c in data.column_names):.0f}**" for w in who) + " |\n", flush=True)


main()
