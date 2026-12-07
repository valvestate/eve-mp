#!/usr/bin/env bash
# Step 8: the paper's real pipeline (as in scripts/reproduce_results.py), on this rerun's records.
# Originals are never edited. A second analysis runs on COPIES of the session files with
# git_commit_full = 59758ab added out-of-band (the image has no .git; see Dec 2 report).
set -u
W=/home/banaspati/eve-mp-rerun-opt; C=$W/checkout; E=$W/outputs/main/experiments; A=$W/outputs/analysis
M=$C/eve-py/src/sweep/manifests; SHA=$(git -C $C rev-parse 59758ab)
[ -e $A ] && { echo "refusing: $A exists"; exit 2; }
mkdir -p $A; cd $C
MAIN="final_cycle_core_v1 final_cycle_boundary_v1 final_robot_corridor_v1 final_punishment_v1 final_temporal_v1 final_charge_share_v1"
in=(); man=(); for b in $MAIN; do in+=($E/$b/results.jsonl); man+=($M/$b.json); done
python3 analysis/analyze_sweeps.py --input "${in[@]}" --manifest "${man[@]}" --output-dir $A/main > $A/main.log 2>&1; echo "main exit $?" | tee -a $A/main.log
python3 analysis/analyze_sweeps.py --input $E/charge_share_enash_both_work_v1/results.jsonl --manifest $M/charge_share_enash_both_work_v1.json \
  --output-dir $A/charging > $A/charging.log 2>&1; echo "charging exit $?" | tee -a $A/charging.log
# provenance-patched copies
P=$A/inputs_with_commit; in2=()
for b in $MAIN charge_share_enash_both_work_v1; do
  mkdir -p $P/$b; cp $E/$b/results.jsonl $P/$b/; s=$(ls $E/$b/session_*.json)
  python3 -c "import json,sys;d=json.load(open(sys.argv[1]));assert not d.get('git_commit_full');d['git_commit_full']=sys.argv[3];d['git_commit_full_note']='added out-of-band by run_analysis.sh: image eve-mp:v4 built from clean 59758ab, no .git in image';json.dump(d,open(sys.argv[2],'w'),indent=2)" $s $P/$b/$(basename $s) $SHA
done
for b in $MAIN; do in2+=($P/$b/results.jsonl); done
python3 analysis/analyze_sweeps.py --input "${in2[@]}" --manifest "${man[@]}" --output-dir $A/main_with_commit > $A/main_with_commit.log 2>&1; echo "main_with_commit exit $?" | tee -a $A/main_with_commit.log
python3 analysis/analyze_sweeps.py --input $P/charge_share_enash_both_work_v1/results.jsonl --manifest $M/charge_share_enash_both_work_v1.json \
  --output-dir $A/charging_with_commit > $A/charging_with_commit.log 2>&1; echo "charging_with_commit exit $?" | tee -a $A/charging_with_commit.log
# tables and figure data, on a copy of paper-assets
cp -r $C/paper-assets $A/paper-assets
python3 $A/paper-assets/tables/generate_tables.py --analysis-dir $A/main > $A/tables.log 2>&1; echo "tables exit $?" | tee -a $A/tables.log
python3 $A/paper-assets/figures/generate_data.py --summary $A/main/summaries/solved_vs_timed_out_by_size.csv > $A/figdata.log 2>&1; echo "figdata exit $?" | tee -a $A/figdata.log
mkdir -p $A/plots
docker run --rm --network none --user "$(id -u):$(id -g)" -e MPLCONFIGDIR=/tmp/mpl -v $A:/a eve-mp:v4 \
  python /a/paper-assets/figures/plot_figures.py --data-dir /a/paper-assets/figures --output-dir /a/plots > $A/plots.log 2>&1; echo "plots exit $?" | tee -a $A/plots.log
diff -r $C/paper-assets $A/paper-assets > $A/paper-assets.diff; echo "paper-assets diff exit $? (1 = differences)"
