# Demo video script (~6 min). Record the deployed URL, not localhost.

1. **Intro (20s)** - Landing page: three flaws, 12 agents.
2. **Upload (45s)** - Documents: upload all `sample_data/Veridian*` (press release as *Secondary*). Show OCR badge on the scanned PDF; metrics counts.
3. **Questionnaire auto-fill (75s)** - Questionnaires: upload `Questionnaire_A_supplier.xlsx`; Workflows: select it, Run. Narrate the Planner's dynamic plan and live timeline. Open the answers: status badges, confidence, then one lineage drawer (agent task -> evidence snippet -> source doc -> verification checks).
4. **Calculations (45s)** - Reports & compliance: Scope 1/2 location/market, intensity; expand steps to show activity x emission factor with factor id/version. Say factors are reference values.
5. **Conflict detection (60s)** - Conflicts: water withdrawal Pune (hidden-sheet estimate vs actual) and women % (press release vs report). Show the evidence request, the answer withheld, then resolve one with a justification and re-run to show it is used.
6. **Compliance (30s)** - Missing disclosure (Scope 3) vs not applicable (ESRS/IFRS) vs compliant (board).
7. **Monitoring & failure recovery (90s)** - New workflow with Fault injection (calculation x3): show 3 failed attempts in traces, workflow failed, completed steps checkpointed. Click Resume; extraction is not re-run; workflow completes. Show Agents & monitoring (registry, latency, errors, LLM cost).
8. **Approvals, audit, report (30s)** - Approve/reject an answer, Audit trail, download PDF report and filled Excel.
9. **Accuracy (30s)** - Accuracy page: state that the corpus is synthetic and quote the hold-out score, not just the dev score.
