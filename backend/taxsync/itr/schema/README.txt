Put the official ITR-1 JSON schema for AY 2026-27 here (any file name ending in .json, e.g. ITR-1_2026_Main_V1.1.json).

Where to get it: https://www.incometax.gov.in -> Downloads -> Income Tax Returns -> AY 2026-27 -> ITR-1 -> Schema.

When a schema is here, every ITR-1 draft is validated against it and the differences are shown on the
Compare page and in GET /api/cases/<id>/itr1 ("schema_errors"). Missing personal details (address, bank
account, verification) are expected errors: they are completed in the department's utility.
