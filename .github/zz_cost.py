import cProfile, pstats, time, io
from fastapi.testclient import TestClient
from baton import web
from baton.config import Settings

def make(path):
    return web.create_app(Settings(data_dir=path, self_update=False))

def test_cost(tmp_path):
    make(tmp_path / "warm")
    out = []
    t = time.perf_counter()
    for i in range(5): app = make(tmp_path / f"a{i}")
    out.append(f"create_app fresh {(time.perf_counter()-t)/5*1000:.0f} ms")
    t = time.perf_counter()
    for i in range(5):
        with TestClient(make(tmp_path / f"b{i}")) as c: pass
    out.append(f"create+client {(time.perf_counter()-t)/5*1000:.0f} ms")
    with TestClient(make(tmp_path / "c")) as c:
        c.get("/healthz")
        t = time.perf_counter()
        for i in range(5): c.get("/")
        out.append(f"GET / {(time.perf_counter()-t)/5*1000:.0f} ms")
    p = cProfile.Profile(); p.enable()
    for i in range(5): make(tmp_path / f"d{i}")
    p.disable()
    s = io.StringIO(); pstats.Stats(p, stream=s).sort_stats("cumulative").print_stats(40)
    p = cProfile.Profile(); p.enable()
    for i in range(5):
        with TestClient(make(tmp_path / f"e{i}")) as c: pass
    p.disable()
    s2 = io.StringIO(); pstats.Stats(p, stream=s2).sort_stats("tottime").print_stats(45)
    open("cost.txt", "w", encoding="utf-8").write("\n".join(out) + "\n" + s.getvalue() + "\n=====\n" + s2.getvalue())
