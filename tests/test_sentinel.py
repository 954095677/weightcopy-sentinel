import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sentinel

def test_copiers_detected():
    r = sentinel.evaluate(42)
    assert r["precision"] == 1.0 and r["recall"] == 1.0

def test_sybil_found():
    assert sentinel.evaluate(42)["sybil_cluster_found"]

def test_consensus_median():
    w = {"a": {"m": 1.0}, "b": {"m": 0.2}, "c": {"m": 0.2}}
    s = {"a": 1, "b": 1, "c": 1}
    assert sentinel.consensus(w, s)["m"] == 1.0  # normalized single miner

if __name__ == "__main__":
    test_copiers_detected(); test_sybil_found(); test_consensus_median()
    print("3 passed")
