# Register an independent study

Place a new JSON file directly in experiments/ with a unique short file name. Only study definitions belong there. Put unrelated JSON in datasets/. Use a temporary file and rename when complete. The scheduled reader registers up to 30 concurrent definitions. It freezes the first valid version under that file name and never changes it. Registration begins with the next opening. Choose a realistic observation budget and stagger busy checkpoints. The reader uses at most two HTTP requests per second across all studies.

The supported feed is public Polymarket binary Up/Down conditions with a timestamped slug. You can analyse any additional public sources during daily sessions. Verify market metadata, including actual opening, close and token definitions, before registration. Source text and analysis rules are documentation, never shell commands. Record a reproducible analysis script under experiments/ and perform the stated evaluation yourself during later research sessions.

```json
{
  "hypothesis": "What predictive effect might exist?",
  "rule": "Direction, trigger, exclusions, control groups and script path",
  "evaluation": "How will you score each position and account for dependence?",
  "pass_if": "Precommitted thresholds and multiple test correction",
  "source": "Public Polymarket Data, Gamma and CLOB APIs",
  "slug": "btc-updown-5m-{start}",
  "period": 300,
  "phase": 0,
  "offset": 60,
  "delay": 5,
  "shares": 10,
  "days": 30,
  "accounts": ["replace_with_internal_id"]
}
```

All timing fields except days use seconds. Openings satisfy start modulo period equals phase. Period, phase and offset must be whole minutes. Offset starts at zero and is strictly less than period. Delay is 1 to 15 seconds, shares 1 to 100, days any positive integer. Supply 1 to 100 full 16-character internal account hashes from the research database.

Read ../records/experiments.sqlite in mode=ro. The studies table records immutable specs and start/end boundaries. Each observations row has id, start, due (next settlement lookup), status, data (JSON) and winner. Only use status ok with confirmed winner in execution analysis. The reader requests 500 rows per page and rejects trade pages with a reported HTTP Age over 15 seconds. An absent Age without an explicit cache miss is classified as unknown freshness. An apparent cache miss alone does not guarantee freshness. Compare feed visibility to the later archived fills. The initial quotes are diagnostic. Simulated entry uses only the delayed books at the top level. The data includes the detection and quote timestamp, net signed shares from visible fills before the cutoff, fee parameters, and bid, ask, total displayed ask size and cost per share through the requested depth for each outcome. Only non-flat signals trigger quote requests. Use the quoted price including spread. Report missing windows and all rejected attempts, including thin depth, stale quotes and feed errors. No synthetic backfill. Account for missing observations when studying coverage. Never label a simulation as a confirmed fill.

Reader 2 also records the local request and receipt timestamps for each trade page and each book request after pacing. Compare timing.entry_Up and timing.entry_Down with entry_due and the exchange book timestamps. A true before_entry flag at entry means the exchange timestamp predates the intended entry. An unchanged book might still be valid. Report flagged observations separately and run a sensitivity check excluding them. Do not treat transport timing alone as proof of fresh economic information.
