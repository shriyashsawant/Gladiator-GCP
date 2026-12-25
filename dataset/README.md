# Test data

All of it is made up. It is for testing the application, not for training a model.

| File | What it holds |
|---|---|
| `pipeline_inputs.jsonl` | 600 incoming emails: the input |
| `expected_outcomes.jsonl` | The expected result for each. Never send it to the model |
| `acceptance_scenarios.jsonl` | 14 end-to-end scenarios to demonstrate |
| `synthetic_world_fixtures.jsonl` | Orders, payments and deliveries to check facts against |
| `unstructured_fixture_outputs.jsonl` | Sample attachment text |
| `role_access_policy.json` | What each of the three roles may do |
| `sops/` | 39 internal SOPs: how staff handle a case, with rules and reply templates |
| `policies/` | 8 customer policies: what the company promises |
| `history.jsonl` | 40 past resolved cases, to show the reviewer similar outcomes |
