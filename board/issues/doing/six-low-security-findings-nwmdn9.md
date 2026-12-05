---
type: "issue"
title: "Six low findings from the 7 Nov security review"
created: "2026-11-07T00:00:00Z"
resource: "oif:ckm/nwmdn9"
kind: "bug"
priority: "low"
requested_by: "agent:claude"
tags: ["security"]
---

The LOW section of the 7 Nov review (the HIGH and MEDIUM items shipped
in v2.14.0 as 3s6pwx, j30wca, h03k8p and v0yzaw). Filed only now that
the fixes exist, because the review stays out of the public repo until
its findings are fixed.

1. create_event / update_event / respond_event skipped the exclusion list.
2. update_draft skipped `unfenced()`.
3. export_message logged a file name holding a subject slug.
4. write_atomic clobbered an existing `.part` file.
5. check_recipients(exclusions_file=) let an agent probe paths.
6. tenant_id was not validated beyond the `common` ban.

Fixed on branch fix/nwmdn9-low-findings; spec in
`tests/test_low_findings.py` (14 of its 21 tests fail on the old code).
