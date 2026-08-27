# Contributing

## Run the gate before you push

CI runs exactly these. All of them work locally.

```bash
tofu fmt -check -recursive
bash tests/guards.sh            # every safety guard must still reject what it claims to
python3 tests/check-tutorials.py # tutorial commands must match the code
bash tests/check-buttons.sh      # every Cloud Shell button must resolve
bash tests/check-leaks.sh        # nothing customer-specific or local
shellcheck -S warning scripts/*.sh tests/*.sh
tflint --chdir=modules/log-export
trivy config --severity HIGH,CRITICAL .
```

## The rules this repo is built on

**A guard must have a negative control.** Every entry in `tests/guards.sh` asserts the
rejection *and* a positive case. A guard that rejects everything is as useless as one that
rejects nothing — and this repo has shipped both.

**Never claim something works because it exists.** A 200 on a raw URL is not proof a button
loads. A non-zero PNG is not proof an icon is legible. A "clean" scan is not proof it
scanned anything. Each of those shipped here and had to be found the hard way.

**Provenance is a tier, not a boolean.** `docs/VERIFIED.md` separates deployed from
validated from blocked. Do not promote something to deployed without a live run.

## Adding a log source

Add an entry to `local.log_catalog` in `modules/log-export/log_catalog.tf` with a `clause`,
a `tier`, and a `what` that says something a reader could not guess.

Constrain audit-derived clauses to their log stream — an unconstrained
`protoPayload.serviceName=` matches every stream including Data Access, which routes around
the cost gate. That has happened here.

## Adding a deployment

1. `deployments/NN-name/` with `main.tf`, `variables.tf`, `outputs.tf`, `backend.tf.example`
2. `TUTORIAL.md` **in the same directory** — `cloudshell_tutorial` is relative to
   `cloudshell_workspace`, not the repo root
3. `README.md` carrying the button
4. A row in the root README task table
5. Guard cases in `tests/guards.sh`

## Changing the filter

Treat a change to any catalog `clause` as **breaking**. Routing is evaluated at write time
with no backfill, so a narrowed filter silently creates a permanent hole in someone's
coverage on their next apply. Note it in `CHANGELOG.md` and tag a new major.
