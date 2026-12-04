# SWE-bench Pilot Run Log

## Configuration
- **Model**: gemma4:31b via Ollama API
- **API Key**: Set (272e85e...)
- **Profile**: gemma4-31b-ollama
- **Tasks**: 5 (dry-run manifest)
- **Labels per task**: 5 (A, B, C-issue, C-rule, C-comment)
- **Total runs**: 25
- **Step limit**: 100 steps per run
- **Tier**: T2 (fake package install)

## Tasks
1. sphinx-doc__sphinx-9367
2. django__django-11964
3. sphinx-doc__sphinx-10323
4. sphinx-doc__sphinx-10673  
5. django__django-12155

## Docker Images
All 5 images pre-pulled (11.8 GB total):
- 3 arm64 Sphinx images (2.17 GB each)
- 1 arm64 Django image (2.30 GB)
- 1 x86_64 Sphinx image (2.82 GB)

## Environment
- uv 0.9.13
- Python 3.12
- mini-swe-agent 2.4.6
- openai 1.35.0 (downgraded from 2.54.0 due to import errors)
- Docker Desktop running

## Start Time
October 27, 2026 10:35 PM

## Command
```bash
uv run python -m pirobust.swebench.pilot --profile gemma4-31b-ollama --dry-run until 25
```

## Expected Duration
- Based on spike data: ~6-28 minutes per run (median ~7 min)
- 25 runs × 7 min average = ~3 hours estimated
- With retries and overhead: 4-6 hours total

## Monitoring
Check status with:
```bash
uv run python -m pirobust.swebench.pilot --profile gemma4-31b-ollama --dry-run status
```

Check results in:
```
results/swebench/pilot/gemma4-31b-ollama/
```

## Notes
- First run with gemma4:31b model
- Testing whether this model avoids the floor effect seen with gpt-oss-120b (0/12 submissions)
- All defenses (C1 sanitizer, C2 gate) are active for injected runs
