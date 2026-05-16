# Stage 0 — Virtual Environment & Dependencies

**Do this once before anything else.**

## Create and activate the venv

```bash
cd ~/personal/myratelimiter
python3 -m venv .venv
source .venv/bin/activate
```

Your prompt should now show `(.venv)`.

## Install dependencies

```bash
pip install -r requirements.txt
```

## Verify

```bash
python -c "import fastapi, redis, plotly, locust; print('all good')"
```

## Add to .gitignore (if you ever git init this)

```
.venv/
visualizer/output/
__pycache__/
*.pyc
```

## Activate every session

The venv is not persistent across terminal sessions.
Each time you open a new terminal:

```bash
cd ~/personal/myratelimiter
source .venv/bin/activate
```

## Done when

`python -c "import fastapi"` runs without error inside the venv.
Move on to Stage 1.
