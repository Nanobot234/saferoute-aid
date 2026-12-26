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
4. If you have checked the hazard with another source, tick the verification box.
5. Only then confirm the point and calculate the safety-weighted route.

The confirmation step is intentional: a location inferred from natural language must never close a road automatically.

## Optional AI parser

Copy `.env.example` to `.env`, set `OPENAI_API_KEY`, and enable **Use LLM extraction** in the sidebar. The app asks the model for strict JSON and falls back to local rules if the request fails. A location the model returns is used only if those words appear in the report, invalid values are replaced with the local result, and local uncertainty and all-clear checks always apply.

## Hazard extraction

The offline parser is in `hazard_extraction.py`.

### Hazard types and examples

| Type | English | Roman Urdu |
| --- | --- | --- |
| flooding | "The river has burst its banks", "Water is overflowing onto the road" | "Sarak par pani bhar gaya hai", "Darya mein pani charh gaya hai" |
| fallen tree | "Trees down", "Several trees have fallen across the road" | "Raste mein darakht gir gaya hai" |
| bridge damage (includes collapse) | "The bridge has collapsed" | "Pul toot gaya hai" |
| road obstruction | "The road is covered in debris", "Boulders on the highway" | "Sarak par malba" |
| blockade | "Road blocked" | "Rasta band hai" |
| landslide, fighting, washout, road damage, checkpoint | "Mudslide", "Shots fired", "Culvert washed out", "Deep mud", "Checkpoint" | "Golian chal rahi hain" |
| unknown | anything not recognised | |

**Languages:** English and a limited Roman Urdu vocabulary with some spelling variants (`raasta bnd he`, `paani`, `shaed`). Urdu script and other languages are not supported; non-Latin reports are flagged for review.

**Locations:** phrases such as "near Kibuye", "Kibuye side", "On the Kibuye road", "Old Market Bridge" and "Korangi ke paas" are kept as written. If none is found, the record says so, the app does not geocode, and the map centres on the loaded road network for the dispatcher to set the point.

### Status, confidence and review

- `unverified`: stated as fact by the reporter. `suspected`: hedged, second-hand, doubtful or contradictory. `reported_clear`: the hazard is denied or has cleared ("No flooding reported", "Yahan koi khatra nahi hai", "I don't think the road is blocked").
- The parser never marks anything verified. Only the dispatcher's verification box does.
- Confidence is a label, not a probability. `medium` means a known hazard type and a location phrase were found with no warning signs. It does not mean the location or the hazard is correct. `low` means at least one review reason applies: uncertain, vague or all-clear wording, unknown type, no location, alternative locations or an unsupported script. Rules never give `high`.

### How a report affects routing

| Case, after the dispatcher confirms the point | Penalty |
| --- | --- |
| Verification ticked | Full reported severity (`high` if the report was all-clear) |
| Not ticked | At most `medium`, never a closure; the route may still use the road |
| Not ticked, report says clear | None |

The SMS says "confirmed" only when the box is ticked. Extracting a new report discards the previous route and verification. In the offline demo, the example report reroutes only after the box is ticked.

### Known limitations

- Keyword rules miss unlisted wording ("water has gone down" and "flooding has stopped" are not read as all-clear) and can misread complex negation, questions or sarcasm. A wrong all-clear reading removes the penalty, so the dispatcher should always read the original text.
- A lowercase place name is found only before "side" or with a landmark word. Ordinary capitalized words after "at", "in" or "on" can be mistaken for places.
- One primary hazard and one location drive routing; others are only listed, and one all-clear cannot be tied to a particular hazard in a mixed message.
- Directions and distances ("3 km south of") are not applied to the suggested point.
- Roman Urdu has not been reviewed by native speakers or tested on real field messages.
- Geocoding accuracy and routing on real road networks have not been validated.

## Installation and testing

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m unittest discover -s tests -t .
streamlit run app.py
```

Optional checks: `pip install ruff mypy`, then `ruff check .` and `mypy app.py hazard_extraction.py tests --ignore-missing-imports`.

The tests cover the parser, routing policy, model-output handling (with a fake client), the geocoding fallback (with a mock) and the Streamlit workflow on the offline demo graph. Live downloads, real geocoding, real OpenAI calls and map clicks are not tested.

## Interface

Styles live in `theme.py` and `.streamlit/config.toml`. Dashboard counts cover the current browser session only. Fonts load from Google Fonts, with system fallbacks offline.

## What this prototype proves

- unstructured field report → structured hazard
- road segments near the reported location receive a risk penalty or closure
- shortest path is recalculated using `length + safety_penalty`
- dispatcher gets a compact SMS-ready route summary

## Important production gaps

Do not treat inferred locations or a single message as ground truth. Before deployment add a trusted-source/reputation workflow, report expiry and audit trail, human confirmation for critical closures, road-class/truck constraints, offline graph packages, encrypted storage, incident access controls, and monitoring. A real Twilio webhook should authenticate requests, persist the raw message, queue parsing, then notify the dispatcher after review.
