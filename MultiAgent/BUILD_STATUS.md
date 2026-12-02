# Build Status

## Verified
- Python 3.11.9 virtual environment verified.
- Uploaded `data/olist_orders.csv` ingested: 500 order rows.
- Range mapping: c10001-c10020 Alice, c10021-c10040 Bruno, c10041-c10060 Camila, c10061-c10080 Diego, c10081-c10100 Elena.
- Actual repeated-ID distribution: Alice 92, Bruno 111, Camila 94, Diego 91, Elena 112.
- Pytest: 8 tests passed.
- Ruff: all checks passed.
- Offline deterministic evaluation: baseline 94.44% task success, improved 94.44%, security pass 100%.
- Evaluation explicitly labeled as mock/offline and not real Groq evidence.

## Known remaining
- Real Groq keys and real-model evaluation remain pending credentials.
- Public Hugging Face deployment, production authentication, and hosted persistence are not completed.
- Olist/Bitext/LoCoMo external datasets beyond the uploaded Olist orders CSV were not claimed or incorporated.
