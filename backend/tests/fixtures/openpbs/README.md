# Synthetic OpenPBS output fixtures

These are deterministic, synthetic examples shaped to documented PBS/OpenPBS command conventions. They were not captured from a production or test cluster and are not represented as real cluster output.

The fixture files mirror the output formats consumed by QueueLens:

- `qstat_f_json.json`: `qstat -f -F json`
- `qstat_Q.txt`: `qstat -Q`
- `qstat_Bf.txt`: `qstat -Bf`
- `pbsnodes_a.txt`: `pbsnodes -a`
- `qmgr_list_queue.txt`: `qmgr -c "list queue"`
- `pbs_rstat_f.txt`: `pbs_rstat -f`
- `server.log`, `scheduler.log`, `mom.log`, `accounting.log`: synthetic authorized-copy examples

Site-defined `ngpus` resource conventions and exact command output can vary by installation. Validate options and resource names against the target PBS version before using LIVE_OPENPBS mode.
