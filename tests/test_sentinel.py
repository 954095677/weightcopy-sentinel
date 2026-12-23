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


# --- round-2 tests ---
def test_attack_matrix():
    r=sentinel.evaluate_attacks(10)
    for kind,x in r.items():
        assert x["attacker_caught"]=="10/10", (kind,x)
        assert x["honest_false_flags"]==0, (kind,x)

def test_partial_dominant_signal():
    r=sentinel.analyze(sentinel.synth_attack(3,"partial"))
    assert r["validators"]["atk"]["flagged"]
    assert r["validators"]["atk"]["dominant_signal"]=="partial_topk"

def test_weighted_mean_signal_field():
    r=sentinel.analyze(sentinel.synth_attack(3,"weighted_mean"))
    a=r["validators"]["atk"]
    assert a["flagged"] and a["mean_closeness_ratio_vs_subnet"]<0.3

def test_lag3_best_lag():
    r=sentinel.analyze(sentinel.synth_attack(3,"lag3"))
    a=r["validators"]["atk"]
    assert a["flagged"] and a["best_lag_epochs"]==3

def test_clean_epoch_inactive_and_self_weight():
    e={"epoch":0,"stake":{"a":1,"b":0,"c":1},
       "weights":{"a":{"a":0.9,"m":0.1},"b":{"m":1.0},"c":{"m":0.5,"n":0.5}}}
    c=sentinel.clean_epoch(e)
    assert set(c["weights"])=={"a","c"} and "a" not in c["weights"]["a"]

def test_u16_quantization_robust():
    data,_=sentinel.synth(42)
    for e in data["epochs"]:
        e["weights"]={v:sentinel.quantize_u16(w) for v,w in e["weights"].items()}
    r=sentinel.analyze(data)
    assert r["summary"]["flagged_validators"]==["v10","v11","v9"]

def test_convert_metagraph_matrix_u16():
    out=sentinel.convert_metagraph({"stake":[1,2],"weights":[[65535,0],[32768,32768]]})
    e=out["epochs"][0]
    assert e["weights"]["0"]=={"0":1.0} and abs(e["weights"]["1"]["0"]-0.5)<0.01
    sentinel.analyze({"epochs":[e,e]})

def test_convert_metagraph_validators():
    out=sentinel.convert_metagraph({"validators":[
        {"uid":7,"stake":3,"weights":{"1":0.6,"2":0.4}},
        {"uid":8,"stake":1,"weights":{"1":0.5,"2":0.5}}]})
    assert out["epochs"][0]["stake"]=={"7":3.0,"8":1.0}

def test_render_html_escapes_and_flags():
    data,_=sentinel.synth(42)
    h=sentinel.render_html(sentinel.analyze(data))
    assert "<table>" in h and "v10" in h and "not proof" in h

def test_edge_single_epoch_single_validator():
    r=sentinel.analyze({"epochs":[{"epoch":0,"stake":{"a":1},
                                    "weights":{"a":{"m":1.0}}}]})
    assert r["validators"]["a"]["confidence"]=="low"

def test_edge_unnormalized_weights():
    data,_=sentinel.synth(42)
    for e in data["epochs"]:
        e["weights"]={v:{m:x*100 for m,x in w.items()} for v,w in e["weights"].items()}
    assert sentinel.analyze(data)["summary"]["flagged_validators"]==["v10","v11","v9"]


def test_temporal_lag_copier_evidence():
    data,_=sentinel.synth(42)  # v9 = lag copier
    t=sentinel.analyze(data)["validators"]["v9"]["temporal_evidence"]
    assert t["informative_epochs"]>0 and t["lag_wins"]>=3 and t["q_value_fdr"]<0.05, t

def test_temporal_stress_negative_control():
    r=sentinel.evaluate_temporal_stress(10)
    assert r["temporal_false_flags_q05"]<=2, r

def test_binom_and_fdr():
    assert sentinel.binom_sf(10,10)<0.01 and sentinel.binom_sf(0,10)==1.0
    q=sentinel.bh_fdr({"a":0.001,"b":0.5})
    assert q["a"]<0.01 and q["b"]>=0.5

def test_temporal_static_consensus_no_wins():
    e={"epoch":0,"stake":{"a":1,"b":1},"weights":{"a":{"m":0.6,"n":0.4},"b":{"m":0.5,"n":0.5}}}
    epochs=[dict(e,epoch=i) for i in range(6)]
    r=sentinel.analyze({"epochs":epochs})
    assert all(x["temporal_evidence"]["lag_wins"]==0 for x in r["validators"].values())

def test_evidence_grade_ladder():
    g=sentinel.evidence_grade
    assert g(False,0.1,0,15,{})=="CLEAR"
    assert g(True,0.4,0.2,15,{"q_value_fdr":0.5})=="WATCH"
    assert g(True,0.6,0.2,15,{"q_value_fdr":0.5})=="SUSPECT"
    assert g(True,0.8,0.6,15,{"q_value_fdr":0.01})=="HIGH-CONFIDENCE"
    assert g(True,0.95,0.9,15,{"q_value_fdr":0.5})=="HIGH-CONFIDENCE"
    assert g(True,0.95,0.9,4,{"q_value_fdr":0.01})!="HIGH-CONFIDENCE"

def test_verdicts_in_report():
    data,_=sentinel.synth(42); r=sentinel.analyze(data)
    for v in ("v9","v10","v11"):
        assert r["validators"][v]["verdict"] in ("SUSPECT","HIGH-CONFIDENCE"), v
    honest=[x for k,x in r["validators"].items() if k not in ("v9","v10","v11")]
    assert all(x["verdict"]=="CLEAR" for x in honest)

if __name__=="__main__":
    fns=[v for k,v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns: fn()
    print(f"{len(fns)} passed")
