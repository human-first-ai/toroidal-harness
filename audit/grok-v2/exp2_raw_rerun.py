# [GROK AUDIT V2] Gemini's run_exp2_kuramoto, called exactly as written, 50 seeds per regime, 120 s.
import json, statistics as st
import gemini_exp1_exp2_harness as G
out = {}
for kc, ko in ((0.0, 0.0), (0.2, 0.0), (0.6, 0.0), (0.35, 0.15), (0.35, 0.25)):
    rs = [G.run_exp2_kuramoto(k_cross=kc, k_origin=ko, seconds=120.0, seed=s) for s in range(50)]
    out[f"K_cross={kc} k_origin={ko}"] = {"final_r_mean": round(st.mean(r["final_r"] for r in rs), 3), "final_r_sd": round(st.pstdev(r["final_r"] for r in rs), 3),
                                          "peak_r_mean": round(st.mean(r["peak_r"] for r in rs), 3)}
    print(f"K_cross={kc} k_origin={ko}", out[f"K_cross={kc} k_origin={ko}"], flush=True)
# the file's own __main__ call (seed 42, 40 s), for the record
out["harness_main_default(seed42,40s)"] = G.run_exp2_kuramoto(k_cross=0.35, k_origin=0.15, seconds=40.0)
json.dump(out, open("exp2_raw_out.json", "w"), indent=1)
