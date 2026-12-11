# Testing

Stdlib only; no install needed beyond Python 3.11+ (and `openpyxl` for the xlsx export).

```
python3 -m unittest discover -s tests
```

Each test module starts `app/server.py` on a free port with a throwaway `DATA_DIR`, so your real data is never touched. The run takes a few seconds and needs no network.

Leak check (personal strings and secret patterns, in the tracked tree and in all git history):

```
bash tools/leak_check.sh
```

It exits 1 and prints the matches if anything is found. CI runs both, plus gitleaks and a Docker smoke test.
