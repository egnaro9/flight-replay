#!/bin/bash
cd /workspace/bh141-work || exit 1
while kill -0 1548602 2>/dev/null; do sleep 2; done
mv tests_run.log tests_run_initial.log
mv precheck.log precheck_initial.log
mv test_round5.log test_round5_initial.log
mv browser_ng1.log browser_ng1_initial.log
/workspace/flight-replay/venv/bin/python3 scripts/fix_credits_compare.py > fix_credits_compare.log 2>&1
echo fixes $? | tee -a tests_run.log
mkdir -p /tmp/bh141-ngaudit
cp stage_site/data/bo_newglenn_ng1.json /tmp/bh141-ngaudit/telemetry.json
cp stage_site/data/bo_newglenn_ng1.insights.json /tmp/bh141-ngaudit/insights.json
cp stage_site/flights/bo_newglenn_ng1/telemetry.csv /tmp/bh141-ngaudit/telemetry.csv
rm -f /tmp/bh141-ngaudit/result.json
python3 scripts/audit_newglenn.py --slug bo_newglenn_ng1 --run /tmp/bh141-ngaudit --site /workspace/bh140-work/stage_site --out /tmp/bh141-ngaudit/result.json > audit_newglenn_final.log 2>&1
echo ngaudit $? | tee -a tests_run.log
python3 scripts/check_consistency.py > consistency.log 2>&1
echo consistency $? | tee -a tests_run.log
python3 scripts/precheck.py > precheck.log 2>&1
echo precheck $? | tee -a tests_run.log
python3 scripts/check_newglenn_browser.py > browser_ng1.log 2>&1
echo ng_browser $? | tee -a tests_run.log
python3 /workspace/bh140-work/test_round5.py /workspace/bh141-work/stage_site > test_round5.log 2>&1
echo round5 $? | tee -a tests_run.log
