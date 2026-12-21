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


def test_evidence_fields():
    data,_=sentinel.synth(42); r=sentinel.analyze(data)
    v=r["validators"]["v10"]
    assert v["flagged"] and v["epochs_observed"]==15 and v["confidence"]=="high"
    assert r["summary"]["flagged_validators"]==["v10","v11","v9"]
    assert r["sybil_cluster_evidence"][0]["min_pair_cosine"]>0.999

def test_no_false_sybil_8seeds():
    for s in [42,1,2,3,4,5,6,7]:
        assert len(sentinel.evaluate(s)["clusters"])==1, s

def test_validate_rejects_bad_input():
    for bad in [{},{"epochs":[]},{"epochs":[{"epoch":0,"stake":{},"weights":{}}]}]:
        try:
            sentinel.analyze(bad); raise AssertionError("should reject")
        except ValueError:
            pass

def test_negative_control_same_template_honest():
    # honest validators sharing one template must not be flagged en masse
    for sigma in (0.25,0.15,0.08):
        assert sentinel.evaluate_negative_control(10,sigma)["false_flags"]==0, sigma

if __name__=="__main__":
    test_copiers_detected(); test_sybil_found(); test_consensus_median(); test_evidence_fields(); test_no_false_sybil_8seeds(); test_validate_rejects_bad_input(); test_negative_control_same_template_honest()
    print("7 passed")
