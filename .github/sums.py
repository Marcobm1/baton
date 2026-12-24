import collections
import xml.etree.ElementTree as ET

files, tests = collections.Counter(), []
count = collections.Counter()
for case in ET.parse("out.xml").iter("testcase"):
    took = float(case.get("time") or 0)
    name = case.get("classname", "").removeprefix("tests.")
    files[name] += took
    count[name] += 1
    tests.append((took, name, case.get("name", "")[:90]))
print("TOTAL", round(sum(files.values())), "s of", len(tests), "tests")
print("--- files")
for name, took in files.most_common(60):
    print(f"FILE {took:7.1f} {count[name]:4d} {name}")
print("--- tests")
for took, name, test in sorted(tests, reverse=True)[:90]:
    print(f"TEST {took:6.1f} {name}::{test}")
edges = [0.02, 0.1, 0.3, 0.6, 1, 2, 5, 10, 1e9]
hist, low = collections.OrderedDict(), 0
for edge in edges:
    some = [t for t, *_ in tests if low <= t < edge]
    print(f"HIST {low:>5}-{edge:<8} n={len(some):5d} s={sum(some):7.1f}")
    low = edge
