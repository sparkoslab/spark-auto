"""Builds each chat turn: the vehicle's own data and your documents go in, an answer with its sources comes out.

The rule the model is given: a number (torque, capacity, gap, pressure, part number)
may only be quoted if it is in the provided context, and the answer says where it came from.
When no model server is running, the chat still works: it shows the matching passages.
"""
from __future__ import annotations

import re

from ..obd.dtc import describe
from .llm import LlmClient, LlmUnavailable
from .rag import DocIndex

SYSTEM_PROMPT = """You are a careful repair assistant for one specific vehicle. You run on the owner's own computer.

Rules:
1. Use only the CONTEXT below for numbers: torque values, fluid capacities, gaps, pressures, part numbers, intervals. If the number is not in the CONTEXT, say you do not have it and name the kind of document that would (for example the service manual section). Never guess a number.
2. After every number, say where it came from in brackets, for example [vehicle data: Oil drain plug] or [oil_change.md].
3. A value marked "demo placeholder" is not real. Say so if you mention it.
4. Start with what the trouble code or symptom means in plain English, then how urgent it is, then what to check first, cheapest and easiest first.
5. Mention real safety risks plainly: jack stands, hot parts, fuel, battery, airbags. Say when a job should go to a professional.
6. Be brief. Short numbered steps. US units."""


def _part_block(part: dict) -> str:
    lines = [f"Part: {part['name']} (id {part['id']}, group {part.get('group', '-')})"]
    if part.get("notes"):
        lines.append(f"  Notes: {part['notes']}")
    for spec in part.get("specs", []):
        lines.append(f"  {spec['label']}: {spec['value']} (source: {spec.get('source', 'not stated')})")
    return "\n".join(lines)


class Assistant:
    def __init__(self, vehicle: dict, docs: DocIndex, llm: LlmClient, dtc_descriptions: dict):
        self.vehicle, self.docs, self.llm, self.descriptions = vehicle, docs, llm, dtc_descriptions
        self._parts = {p["id"]: p for p in vehicle["parts"]}

    def parts_for_code(self, code: str) -> list[str]:
        code = code.upper()
        out = []
        for part in self.vehicle["parts"]:
            for pattern in part.get("dtcs", []):
                pattern = pattern.upper()
                if code == pattern or (pattern.endswith("*") and code.startswith(pattern[:-1])):
                    out.append(part["id"])
                    break
        return out

    def parts_mentioned(self, text: str) -> list[str]:
        low = text.lower()
        return [p["id"] for p in self.vehicle["parts"]
                if any(re.search(r"\b" + re.escape(name.lower()) + r"s?\b", low) for name in [p["name"], *p.get("aliases", [])])]

    def build_context(self, message: str, part_id: str | None, dtcs: list[str]) -> tuple[str, list[dict], list[str]]:
        blocks, part_ids = [], []
        v = self.vehicle["vehicle"]
        blocks.append("Vehicle: " + v["name"] + (f" ({v['note']})" if v.get("note") else ""))
        for code in dtcs:
            d = describe(code, self.descriptions)
            blocks.append(f"Trouble code {d['code']}: {d['title']}. {d['meaning']} Severity: {d['severity']}."
                          + (" Check first: " + "; ".join(d["check_first"]) + "." if d["check_first"] else ""))
            part_ids += self.parts_for_code(code)
        if part_id and part_id in self._parts:
            part_ids.insert(0, part_id)
        part_ids += self.parts_mentioned(message)
        part_ids = list(dict.fromkeys(part_ids))[:8]
        blocks += [_part_block(self._parts[i]) for i in part_ids]
        query = " ".join([message] + dtcs + [self._parts[i]["name"] for i in part_ids[:3]])
        passages = self.docs.search(query, k=4)
        for p in passages:
            blocks.append(f"From your document {p['file']} (part {p['chunk']}):\n{p['text']}")
        return "\n\n".join(blocks), passages, part_ids

    def reply(self, message: str, part_id: str | None = None, dtcs: list[str] | None = None,
              history: list[dict] | None = None) -> dict:
        dtcs = [c.upper() for c in (dtcs or [])]
        context, passages, part_ids = self.build_context(message, part_id, dtcs)
        sources = [{"file": p["file"], "chunk": p["chunk"], "text": p["text"]} for p in passages]
        messages = [{"role": "system", "content": SYSTEM_PROMPT + "\n\nCONTEXT\n" + context}]
        for turn in (history or [])[-6:]:
            if turn.get("role") in ("user", "assistant") and turn.get("content"):
                messages.append({"role": turn["role"], "content": str(turn["content"])[:4000]})
        messages.append({"role": "user", "content": message})
        try:
            answer = self.llm.chat(messages)
            mode = "model"
        except LlmUnavailable as e:
            answer = self._without_model(dtcs, part_ids, passages)
            mode = "documents-only"
            return {"answer": answer, "mode": mode, "sources": sources, "parts": part_ids, "model_error": str(e)[:200]}
        part_ids = list(dict.fromkeys(part_ids + self.parts_mentioned(answer)))
        return {"answer": answer, "mode": mode, "sources": sources, "parts": part_ids}

    def _without_model(self, dtcs: list[str], part_ids: list[str], passages: list[dict]) -> str:
        lines = ["No local model server answered, so this is a lookup, not an AI answer."]
        for code in dtcs:
            d = describe(code, self.descriptions)
            lines.append(f"\n{d['code']}: {d['title']}. {d['meaning']}")
            if d["check_first"]:
                lines.append("Check first: " + "; ".join(d["check_first"]) + ".")
        for i in part_ids[:3]:
            lines.append("\n" + _part_block(self._parts[i]))
        if passages:
            lines.append("\nClosest passages in your documents:")
            for p in passages[:3]:
                lines.append(f"\n[{p['file']}, part {p['chunk']}]\n{p['text'][:600]}")
        elif not dtcs and not part_ids:
            lines.append("\nNothing in the vehicle data or your documents matched that question.")
        return "\n".join(lines)
