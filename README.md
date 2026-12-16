# SafeRoute Aid — prototype

SafeRoute Aid turns a field report into a structured hazard, applies a safety penalty to a road graph, and draws a truck-safe alternative route. It is intentionally a decision-support prototype: it never claims a route is verified safe.

## Why this project

When a disaster or conflict hits, the map changes faster than navigation apps do. Roads flood, bridges fail and checkpoints appear, and the first people to know are usually locals and drivers who report it in a text message. For a humanitarian team, missing one of those messages can mean a truck of food or medicine gets stuck, or a driver is sent into danger.

SafeRoute Aid exists to close that gap. It uses those field reports to flag hazards and suggest a safer route within the dispatcher's workflow, while keeping a human in charge of confirming what is true before any route changes.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The default **OpenStreetMap (live)** mode downloads a drivable graph for the dispatch area and caches it for the active app session. Choose **Offline demo** when the internet is unavailable. Keep live map areas small (city/district scale), as OSM downloads can be large.

## Live map workflow

1. Enter a real dispatch area, origin, and destination.
2. Submit a field report. The app downloads the local OSM driving network and geocodes the reported location when possible.
3. Review the suggested point. Click the map or enter exact coordinates to correct it.
4. Only then confirm the point and calculate the safety-weighted route.

The confirmation step is intentional: a location inferred from natural language must never close a road automatically.

## Optional AI parser

Copy `.env.example` to `.env`, set `OPENAI_API_KEY`, and enable **Use LLM extraction** in the sidebar. The app asks the model for strict JSON and falls back to local rules if the request fails.

## What this prototype proves

- unstructured field report → structured hazard
- road segments near the reported location receive a risk penalty or closure
- shortest path is recalculated using `length + safety_penalty`
- dispatcher gets a compact SMS-ready route summary

## Important production gaps

Do not treat inferred locations or a single message as ground truth. Before deployment add a trusted-source/reputation workflow, report expiry and audit trail, human confirmation for critical closures, road-class/truck constraints, offline graph packages, encrypted storage, incident access controls, and monitoring. A real Twilio webhook should authenticate requests, persist the raw message, queue parsing, then notify the dispatcher after review.
