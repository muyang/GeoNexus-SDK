"""Case 7: publish an agent as a skill. It reads model output and writes a Markdown brief.

Input : region, season, year, the ONI and the outlook from case 6 (JSON)
Output: {"markdown": ..., "findings": [...], "confidence": ..., "agent": {...}}

The agent here is rule-based so that every run gives the same text. To use a language model instead, keep the
schemas, put the model id and prompt version in AGENT, and keep a sample whose output an inspector can check.
"""

import sys
from pathlib import Path

from geonexus.node_factory import ResourceSpec

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "c06_outlook_model")]
from common import (  # noqa: E402, I001 - imports must follow the sys.path insert
    client,
    factory_node,
    free_port,
    node_key,
    out_dir,
    serve,
)

from outlook import MODEL, OUTPUT as OUTLOOK, predict  # noqa: E402, I001


AGENT = {"name": "outlook-brief", "version": "1.0.0", "engine": "rules/1"}


def brief(params, context):
    o, y, region = params["outlook"], params["year"], params["region"]
    p = o["tercile_probability"]
    likely = max(p, key=p.get)
    skill = MODEL["skill"]["r_leave_one_out"]
    confidence = (
        "low" if skill < 0.4 or p[likely] < 0.5 else "medium" if p[likely] < 0.7 else "high"
    )
    phase = (
        "El Nino"
        if params["oni_jas"] >= 0.5
        else "La Nina"
        if params["oni_jas"] <= -0.5
        else "ENSO-neutral"
    )
    findings = [
        f"{phase} conditions in Jul-Sep {y} (ONI {params['oni_jas']:+.2f} C).",
        f"Expected Oct-Dec rainfall: {o['expected_mm']:.0f} mm ({o['percent_of_normal']}% of the 1991-2020 normal), "
        f"80% range {o['interval_80_mm'][0]:.0f}-{o['interval_80_mm'][1]:.0f} mm.",
        f"Tercile probabilities: below {p['below']:.0%}, near {p['near']:.0%}, above {p['above']:.0%} normal.",
    ]
    if params.get("population"):
        findings.append(f"{params['population']:,} people live in the area (WorldPop 2020).")
    md = "\n".join(
        [
            f"# Short-rains outlook, {region}, Oct-Dec {y}",
            "",
            *[f"- {f}" for f in findings],
            "",
            f"**Confidence: {confidence}.** The model explains part of the year-to-year variation only "
            f"(leave-one-out r = {skill}); the Indian Ocean Dipole, not in this model, also drives these rains.",
            "",
            f"*{AGENT['name']} {AGENT['version']} ({AGENT['engine']}) using {MODEL['model']} {o['model_version']}.*",
        ]
    )
    return {"markdown": md, "findings": findings, "confidence": confidence, "agent": AGENT}


INPUT = {
    "type": "object",
    "required": ["region", "year", "oni_jas", "outlook"],
    "additionalProperties": False,
    "properties": {
        "region": {"type": "string", "maxLength": 80},
        "year": {"type": "integer", "minimum": 1981, "maximum": 2100},
        "oni_jas": {"type": "number", "minimum": -3.5, "maximum": 3.5},
        "outlook": OUTLOOK,
        "population": {"type": "integer", "minimum": 0},
    },
}
OUTPUT = {
    "type": "object",
    "required": ["markdown", "findings", "confidence", "agent"],
    "additionalProperties": False,
    "properties": {
        "markdown": {"type": "string", "maxLength": 4000},
        "findings": {"type": "array", "items": {"type": "string"}},
        "confidence": {"enum": ["low", "medium", "high"]},
        "agent": {"const": AGENT},
    },
}
spec = ResourceSpec(
    resource_id="skill.outlook-brief",
    kind="skill",
    adapter="python",
    handler="brief",
    name="Short-rains outlook brief (agent)",
    description=f"Agent {AGENT['name']} {AGENT['version']} ({AGENT['engine']}): turns a seasonal outlook into a Markdown brief.",
    license="Apache-2.0",
    version=AGENT["version"],
    provider="GeoNexus case studies",
    source="https://github.com/muyang/GeoNexus-SDK",
    visibility="public",
    input_schema=INPUT,
    output_schema=OUTPUT,
    publication={
        "stage": "experimental",
        "reproducible_example": "examples/case_studies/c07_agent_brief/run.py",
    },
)

if __name__ == "__main__":
    port = free_port()
    node = factory_node("ke-briefs", "Kenya outlook briefs", [spec], {"brief": brief}, port=port)
    # population: WorldPop 2020 total for SHORT_RAINS_BBOX, read from GGPGNode with case 11's layer.get call
    request = {
        "region": "semi-arid eastern Kenya",
        "year": 2025,
        "oni_jas": -0.33,
        "outlook": predict(-0.33),
        "population": 7_870_861,
    }
    with serve(node.create_app(), port) as url, client(url, node_key()) as c:
        out = c.execute("resource.skill.outlook-brief", params=request)["outputs"]
    path = out_dir(__file__) / "brief_2025.md"
    path.write_text(out["markdown"] + "\n")
    print(out["markdown"])
    print("\nconfidence:", out["confidence"], "| wrote", path)
