# FIRST-PASS run 001 failure

```text
status = FAILED
stage = runner import
error = ModuleNotFoundError: No module named 'src'
result_artifact_written = NO
source_data_modified = NO
failure_class = IMPLEMENTATION
```

The direct benchmark script used the test-suite import path
`src.cumcm_lab.reasoning`.  A standalone entry point must use the installed
public package path `cumcm_lab.reasoning`.  The failed run is retained; the
corrected run writes a new `03_FIRST_PASS_RESULT.json` rather than replacing a
successful artifact.
