"""SafeRoute Aid — human-reviewed routing support for field hazard reports.

The app deliberately separates *AI location suggestion* from *dispatcher
confirmation*. No report changes a route until its point has been reviewed.
"""
from __future__ import annotations

import os
from dataclasses import asdict
from typing import Any

import folium
import networkx as nx
import streamlit as st
from dotenv import load_dotenv
from streamlit_folium import st_folium

import theme
from hazard_extraction import (
    Hazard,
    dispatch_sms,
    parse_locally,
    parse_with_llm,
    place_name,
    routing_decision,
)

load_dotenv()


SEVERITY_COST = {"low": 400, "medium": 1_500, "high": 5_000, "critical": 1_000_000}
EXAMPLE = "Avoid the main dirt path south of Village X. Heavy flooding turned it into a river; big trucks will get stuck."


def demo_graph() -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    points = {"Depot": (0.00, 0.00), "West": (0.00, 0.02), "Flooded crossing": (0.01, 0.04), "North trail": (0.03, 0.03), "Village X": (0.03, 0.06), "Clinic": (0.01, 0.08)}
    for node, (lat, lon) in points.items():
        graph.add_node(node, y=lat, x=lon)
    for start, end, length in [("Depot", "West", 2200), ("West", "Flooded crossing", 2300), ("Flooded crossing", "Clinic", 3100), ("West", "North trail", 3900), ("North trail", "Village X", 2900), ("Village X", "Clinic", 2500)]:
        for u, v in [(start, end), (end, start)]:
            graph.add_edge(u, v, length=length, safety_penalty=0, weight=length, name="rural road")
    return graph


@st.cache_resource(show_spinner="Downloading and preparing OpenStreetMap roads…")
def load_osm_graph(place: str) -> nx.MultiDiGraph:
    """Cache a drivable OSM graph so repeat reports do not redownload it."""
    import osmnx as ox

    graph = ox.graph_from_place(place, network_type="drive", simplify=True)
    for _, _, _, edge in graph.edges(keys=True, data=True):
        edge["length"] = float(edge.get("length", 1))
        edge["safety_penalty"] = 0.0
        edge["weight"] = edge["length"]
    return graph


def nearest_node(graph: nx.MultiDiGraph, lat: float, lon: float) -> Any:
    try:
        import osmnx as ox

        return ox.distance.nearest_nodes(graph, X=lon, Y=lat)
    except Exception:
        return min(graph.nodes, key=lambda node: (graph.nodes[node]["y"] - lat) ** 2 + (graph.nodes[node]["x"] - lon) ** 2)


def graph_center(graph: nx.MultiDiGraph) -> tuple[float, float]:
    nodes = list(graph.nodes(data=True))
    return (sum(data["y"] for _, data in nodes) / len(nodes), sum(data["x"] for _, data in nodes) / len(nodes))


def geocode_candidate(location: str, dispatch_area: str, graph: nx.MultiDiGraph, location_found: bool = True) -> tuple[float, float, str]:
    """Return a suggested point, never a confirmed point.

    Geocoders often cannot resolve phrases such as 'south of Village X', so the
    map center is an explicit fallback rather than a misleading road match.
    """
    if not location_found:
        lat, lon = graph_center(graph)
        return lat, lon, "No location found in the report; centered on dispatch area. Set the point before confirming."
    try:
        import osmnx as ox

        cleaned = place_name(location)
        queries = [f"{cleaned}, {dispatch_area}", location, dispatch_area]
        for query in queries:
            try:
                lat, lon = ox.geocode(query)
                if query == dispatch_area:
                    return float(lat), float(lon), "Could not geocode the reported location; showing the dispatch area. Set the point before confirming."
                return float(lat), float(lon), f"Geocoded from: {query}. Any distance or direction in the report is NOT applied."
            except Exception:
                continue
    except ImportError:
        pass
    lat, lon = graph_center(graph)
    return lat, lon, "Could not geocode the report; centered on dispatch area"


def resolve_place(query: str, graph: nx.MultiDiGraph) -> tuple[float, float]:
    import osmnx as ox

    lat, lon = ox.geocode(query)
    return float(lat), float(lon)


def apply_hazard(graph: nx.MultiDiGraph, hazard_node: Any, severity: str, passable: bool) -> int:
    penalty = SEVERITY_COST.get(severity, SEVERITY_COST["high"])
    changed = 0
    for u, v, _, edge in graph.edges(keys=True, data=True):
        if u == hazard_node or v == hazard_node:
            edge["safety_penalty"] = penalty if not passable else penalty / 3
            edge["weight"] = edge.get("length", 1) + edge["safety_penalty"]
            changed += 1
    return changed


def route_length(graph: nx.MultiDiGraph, route: list[Any], attribute: str) -> float:
    return sum(min(edge.get(attribute, edge.get("length", 0)) for edge in graph[u][v].values()) for u, v in zip(route, route[1:]))


def route_points(graph: nx.MultiDiGraph, route: list[Any]) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for u, v in zip(route, route[1:]):
        edge = min(graph[u][v].values(), key=lambda item: item.get("weight", item.get("length", 0)))
        geometry = edge.get("geometry")
        segment = [(lat, lon) for lon, lat in geometry.coords] if geometry is not None else [(graph.nodes[u]["y"], graph.nodes[u]["x"]), (graph.nodes[v]["y"], graph.nodes[v]["x"])]
        points.extend(segment if not points else segment[1:])
    return points


def draw_map(graph: nx.MultiDiGraph, candidate: tuple[float, float], baseline: list[Any] | None = None, safe: list[Any] | None = None, origin: Any | None = None, destination: Any | None = None, kind: str = "unknown") -> folium.Map:
    m = folium.Map(location=candidate, zoom_start=14, tiles="OpenStreetMap")
    folium.Marker(candidate, icon=folium.Icon(color=theme.HAZARDS.get(kind, theme.OTHER)[2], icon=theme.HAZARDS.get(kind, theme.OTHER)[1], prefix="fa"), tooltip="Hazard candidate — confirm before routing").add_to(m)
    if baseline:
        folium.PolyLine(route_points(graph, baseline), color="#B94A32", weight=5, opacity=.75, tooltip="Distance-only route").add_to(m)
    if safe:
        folium.PolyLine(route_points(graph, safe), color="#17694B", weight=6, opacity=.9, tooltip="Safety-weighted route").add_to(m)
    if origin is not None:
        folium.Marker((graph.nodes[origin]["y"], graph.nodes[origin]["x"]), tooltip="Origin", icon=folium.Icon(color="black")).add_to(m)
    if destination is not None:
        folium.Marker((graph.nodes[destination]["y"], graph.nodes[destination]["x"]), tooltip="Destination", icon=folium.Icon(color="green")).add_to(m)
    return m


def get_graph(source: str, dispatch_area: str) -> nx.MultiDiGraph:
    # Cached OSM data is a pristine base graph. Each report receives its own
    # copy so safety penalties cannot leak into a later dispatch case.
    return demo_graph() if source == "Offline demo" else load_osm_graph(dispatch_area).copy()


st.set_page_config(page_title="SafeRoute Aid", page_icon="🚚", layout="wide")
st.markdown(theme.CSS, unsafe_allow_html=True)
st.markdown(theme.HERO, unsafe_allow_html=True)
overview = st.empty()
history = st.session_state.setdefault("history", [])


def show_overview() -> None:
    overview.markdown(theme.overview(history), unsafe_allow_html=True)


with st.sidebar:
    st.header("SafeRoute Aid")
    st.markdown(theme.NAV, unsafe_allow_html=True)
    st.subheader("Dispatch settings")
    source = st.radio("Road network", ["OpenStreetMap (live)", "Offline demo"], index=0)
    dispatch_area = st.text_input("Dispatch area", "Kampala, Uganda", help="Use a city, district, or small municipality to keep the download manageable.")
    origin_query = st.text_input("Origin", "Kampala, Uganda")
    destination_query = st.text_input("Destination", "Makerere, Kampala, Uganda")
    use_llm = st.toggle("Use LLM extraction", value=False, disabled=not bool(os.getenv("OPENAI_API_KEY")))
    st.caption("Live OSM needs an internet connection. Offline demo works without one.")

st.header("Report a hazard", anchor="report")
report = st.text_area("Incoming SMS / field report", EXAMPLE, height=110)
if st.button("1. Extract report & suggest location", type="primary"):
    try:
        hazard = parse_with_llm(report, dispatch_area) if use_llm else parse_locally(report, dispatch_area)
    except Exception as exc:
        st.warning(f"LLM unavailable; used local parser instead. ({type(exc).__name__})")
        hazard = parse_locally(report, dispatch_area)
    try:
        with st.spinner("Reading the report and locating it..."):
            graph = get_graph(source, dispatch_area)
            if source == "Offline demo":
                candidate_lat = graph.nodes["Flooded crossing"]["y"]
                candidate_lon = graph.nodes["Flooded crossing"]["x"]
                candidate_note = "Offline demo: placed at the known demo flooded crossing"
            else:
                candidate_lat, candidate_lon, candidate_note = geocode_candidate(hazard.location, dispatch_area, graph, hazard.location_found)
        st.session_state.case = {"hazard": asdict(hazard), "source": source, "dispatch_area": dispatch_area, "origin_query": origin_query, "destination_query": destination_query, "candidate_note": candidate_note}
        st.session_state.confirmed_lat = candidate_lat
        st.session_state.confirmed_lon = candidate_lon
        # A new report must never inherit the previous report's route or verification.
        st.session_state.pop("route_result", None)
        st.session_state.case_id = st.session_state.get("case_id", 0) + 1
        status = "Resolved" if hazard.verification_status == "reported_clear" else "Unverified"
        history.append({"id": st.session_state.case_id, "hazard": hazard.hazard, "location": hazard.location, "status": status})
        st.toast("Report added. Review it below.", icon="📝")
    except Exception as exc:
        st.error(f"Could not load the road network: {exc}")

case = st.session_state.get("case")
if not case:
    show_overview()
    st.markdown(theme.steps(0), unsafe_allow_html=True)
    st.info("Start with a field report. The app will download the chosen real road network and propose a location for review.")
    st.stop()

try:
    graph = get_graph(case["source"], case["dispatch_area"])
except Exception as exc:
    show_overview()
    st.error(f"Road graph unavailable: {exc}")
    st.stop()

hazard = Hazard(**case["hazard"])
st.header("Review and verify", anchor="review")
progress = st.empty()
if hazard.needs_review:
    st.error("NEEDS REVIEW: " + "; ".join(hazard.review_reasons or ["not yet assessed"]))
st.markdown(f"**{theme.HAZARDS.get(hazard.hazard, theme.OTHER)[0]} {hazard.hazard.capitalize()}**, severity {hazard.severity}, confidence {hazard.confidence}")
st.text(f"Location: {hazard.location}")
with st.expander("Full extracted record"):
    st.json(asdict(hazard))
st.warning(case["candidate_note"])
st.caption("Click the map to move the candidate point, or enter precise coordinates. Confirming here is required before a hazard affects routing.")

candidate = (st.session_state.confirmed_lat, st.session_state.confirmed_lon)
map_result = st_folium(draw_map(graph, candidate, kind=hazard.hazard), height=450, use_container_width=True, key="location_review", returned_objects=["last_clicked"])
if map_result and map_result.get("last_clicked"):
    st.session_state.confirmed_lat = float(map_result["last_clicked"]["lat"])
    st.session_state.confirmed_lon = float(map_result["last_clicked"]["lng"])
    st.rerun()

left, right = st.columns(2)
with left:
    confirmed_lat = st.number_input("Confirmed latitude", value=float(st.session_state.confirmed_lat), format="%.6f")
with right:
    confirmed_lon = st.number_input("Confirmed longitude", value=float(st.session_state.confirmed_lon), format="%.6f")

verified = st.checkbox(
    "I have independently verified that this hazard is present",
    key=f"verified_{st.session_state.get('case_id', 0)}",
    on_change=lambda: st.session_state.pop("route_result", None),
)
severity, passable = routing_decision(hazard, verified)
for entry in history:
    if entry["id"] == st.session_state.get("case_id"):
        entry["status"] = "Verified" if verified else "Resolved" if hazard.verification_status == "reported_clear" else "Unverified"
show_overview()
if verified:
    st.success("Marked as verified by you.", icon="✅")
if severity is None:
    st.info("The report suggests the road is clear, so no penalty will be applied unless you verify a hazard.")
elif not verified:
    st.info(f"Unverified: only a precautionary '{severity}' penalty will be applied. The road is not blocked, and the route may still use it.")
else:
    st.info(f"A '{severity}' penalty will be applied to roads at the confirmed point.")

if st.button("3. Confirm location & calculate safe route", type="primary"):
    try:
        hazard_node = nearest_node(graph, confirmed_lat, confirmed_lon)
        if case["source"] == "Offline demo":
            origin, destination = "Depot", "Clinic"
        else:
            origin_lat, origin_lon = resolve_place(case["origin_query"], graph)
            destination_lat, destination_lon = resolve_place(case["destination_query"], graph)
            origin, destination = nearest_node(graph, origin_lat, origin_lon), nearest_node(graph, destination_lat, destination_lon)
        baseline = nx.shortest_path(graph, origin, destination, weight="length")
        changed = 0 if severity is None else apply_hazard(graph, hazard_node, severity, passable)
        safe = nx.shortest_path(graph, origin, destination, weight="weight")
        st.session_state.route_result = {"hazard_node": hazard_node, "baseline": baseline, "safe": safe, "origin": origin, "destination": destination, "changed": changed, "confirmed": (confirmed_lat, confirmed_lon), "verified": verified}
    except Exception as exc:
        st.error(f"Could not calculate a route: {exc}")

result = st.session_state.get("route_result")
progress.markdown(theme.steps(4 if result else 3 if verified else 2), unsafe_allow_html=True)
if result:
    normal_km = route_length(graph, result["baseline"], "length") / 1000
    safe_km = route_length(graph, result["safe"], "length") / 1000
    st.header("Safety-weighted route", anchor="route")
    st.caption("Green: safety-weighted route. Coral: distance-only route.")
    map_left, details = st.columns([2, 1])
    with map_left:
        st_folium(draw_map(graph, result["confirmed"], result["baseline"], result["safe"], result["origin"], result["destination"], hazard.hazard), height=520, use_container_width=True, key="route_map", returned_objects=[])
    with details:
        st.success(f"Confirmed point attached to road node {result['hazard_node']}.")
        st.metric("Safe route distance", f"{safe_km:.1f} km", f"{safe_km - normal_km:+.1f} km vs. fastest")
        st.caption(f"Applied risk penalty to {result['changed']} connected road segments.")
        st.subheader("Compact dispatch SMS")
        passes_point = result["hazard_node"] in result["safe"]
        if passes_point:
            st.warning("This route still passes through the reported point.")
        st.code(dispatch_sms(hazard, result["verified"], safe_km, passes_point), language=None)
