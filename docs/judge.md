# Review Second Query in 15 minutes

**The supplied folder yielded 66 distinct patients.** To check the result or try another synthetic folder, run the local release. The browser practice exercise has its own constructed population and cannot verify an import.

For a quick review before installation, run `python -m tools.verify_evidence` in the project root. It reads the recorded evidence and compares file hashes using only the Python standard library. To see the workflow while the data imports, open the [81-second video](https://second-query-dumroo.vercel.app/Second-Query.mp4) or [transcript](transcript.md).

## Minutes 0–3 · Reproduce the result

After the [one-time setup](../README.md), run this command from the project root with the folder containing the four CSVs.

```sh
python -m secondquery --data "path/to/coherent-clinical-data-csv"
```

Open the loopback address printed by the launcher. Check **Study protocol** and the three **Study preset checks**. To run without a browser, append `--no-serve --demo` to the command instead. The terminal then returns one JSON receipt covering the study and both demonstrations.

For a replacement folder, stop the server first and change the input path. The importer reads every file again. Changed bytes sharing patient keys with an earlier snapshot require operator review. Keep the original workspace and history intact.

## Minutes 3–6 · Trace the calculation

Find the earliest metformin prescription **before** checking age. A start at 17 followed by a refill at 20 fails. Diagnosis 44054006 may occur on any date. One HbA1c measurement with code 4548-4 in percent must exceed 5.7 on a later printed calendar day. Exactly 5.7 and a later hour of the same day both fail.

Follow [the query](../secondquery/query.py) and [the separate CSV implementation](../secondquery/reference.py). The former looks for any qualifying later measurement. The latter checks the latest qualifying measurement against the first start. Both must agree on membership and first dates before publication.

The operator can open `.secondquery/audit.html` privately. Verify the four row balances and expand the rule lists. Use the [aggregate results](results.md) for a shared walkthrough. Keep the workspace off screen.

## Minutes 6–9 · Challenge the privacy rule

1. In **Privacy lab**, select **Begin test**, **Check follow-up** and **Check wider split**. The isolated example releases 20, withholds the close follow-up and releases 10. Check the four input failures for wrong units, 31 April, an unknown patient and a request containing an identifier.
2. In **History test**, select **Begin test**, **Add medication** and **Check lab result**. Both earlier answers are 40. The third question passes after either earlier answer alone. With both on record it creates a nonempty group below 10. The service withholds it.

Both demonstrations use separate histories. The [release policy](release-policy.md) explains how subtraction can reveal information and why even a refusal can give clues.

## Minutes 9–12 · Ask a fresh question

**How many people have a recorded diabetes diagnosis, regardless of medication or lab evidence?** Keep **Diabetes**, select **No drug filter** and **No lab filter**, then **Run query**. Check that the preview and response describe diagnosis alone. The benchmark independently checked the exact members and recorded a release after the study preset.

For a different follow-up, choose **Restore study**. Select **Custom first day…** under **Lab timing**, enter **30** for the first day and **90** under **Within**. Both bounds are inclusive. The preset checks still refer to the original question. If a result is withheld, report that decision and preserve the history.

## Minutes 12–15 · Make a small edit

Try adding a 14-day shortcut alongside the existing 30-day option in [the timing selector](../secondquery/static/index.html).

```html
<option value="14">At least 14 days after start</option>
```

Reload the local workbench. Select the shortcut and check the preview against **Custom first day…** set to **14**. [The browser](../secondquery/static/app.js) already sends numeric shortcuts as `min_days`. [The model and SQL](../secondquery/query.py) validate and apply the inclusive lower bound. A shortcut should reuse that path.

With the development dependencies installed and `SQ_DATA` set as in the [test instructions](../README.md), run `python -m pytest -q tests/test_interval.py`. It exercises both ends of the existing 30–90 day interval through HTTP. To test a 14-day boundary directly, adapt the fixture days to 13, 14, 90 and 91 and change its lower-bound assertions accordingly. The browser shortcut itself needs the manual check above.

This is a suggested drill. The [engineering notes](engineering.md) distinguish the earlier implementation rehearsal from the current release.
