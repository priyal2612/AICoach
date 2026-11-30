# Coding sandbox (design - not built)

Coding rounds are refused today (`ai_interview/domain/policies.py`). This is the design the interface in
`ai_interview/modes/coding/sandbox_client.py` is built against.

## Rules

* Candidate code never runs in the API, the background worker, or any process holding credentials or data.
* One throwaway container (or gVisor/Firecracker microVM) per submission, from a pinned image per language.
* No network (no egress at all), read-only root filesystem, a small tmpfs for the program, non-root user,
  seccomp default profile, no capabilities, PID limit, CPU and memory limits, wall-clock timeout per test and per
  submission, output size limit.
* Hidden test cases are mounted into the sandbox only for the run, never returned to the browser or the model;
  only pass/fail, runtime and (for visible tests) an output excerpt come back.

## Shape

```
ai_interview (coding mode graph)
  -> submission_service: store the submission, enqueue
  -> sandbox_client.run(submission_id, submission, tests, time_limit_ms, memory_limit_mb)   # HTTP, service auth
       execution/coding_sandbox (separate service: Cloud Run jobs / a GKE node pool with gVisor)
         -> one container per submission -> results
  -> grading (deterministic: tests passed, weighted) + model review of code quality (optional, after)
```

Defaults: 2 s CPU per test, 10 s per submission, 256 MB, 64 KB output. Languages: Python, JavaScript, Java, C++.
Lifecycle reuses the interview states (`awaiting_answer` = editing, `evaluating` = running tests).
Alternative to building it: a hosted/self-hosted Judge0 behind the same `SandboxClient` interface (a new vendor:
CCR in knxt).
