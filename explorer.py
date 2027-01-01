from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable

from providers import ChatProvider, ProviderError


@dataclass
class ExplorationConfig:
    max_depth: int = 2
    max_children: int = 4
    timeout_seconds: int = 90

    def __post_init__(self) -> None:
        for name, value in (("max_depth", self.max_depth), ("max_children", self.max_children),
                            ("timeout_seconds", self.timeout_seconds)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{name} must be an integer.")

        # Preserve the existing UI-friendly clamping for the two exploration limits.
        self.max_depth = max(1, min(self.max_depth, 3))
        self.max_children = max(2, min(self.max_children, 6))
        if self.timeout_seconds < 1:
            raise ValueError("timeout_seconds must be at least 1.")


class PossibilityExplorer:
    def __init__(self, provider: ChatProvider, config: ExplorationConfig | None = None):
        self.provider = provider
        self.config = config or ExplorationConfig()

    def run(
        self, problem: str, context: str = "",
        on_delta: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        tree = self._generate_tree(problem, context, on_delta)
        challenge = self._challenge(problem, context, tree, on_delta)
        return {
            "schema_version": "1.1", "problem": problem, "context": context,
            "tree": tree, "challenge": challenge,
            "coverage_notes": [
                "The tree is a useful sample of the possibility space, not an exhaustive search.",
                "Options are model-generated and have not been independently fact-checked.",
                "The expansion depth and branch limit intentionally constrain exploration.",
            ],
            "model": self.provider.model_name,
        }

    def _generate_tree(
        self, problem: str, context: str, on_delta: Callable[[str], None] | None = None,
    ) -> list[dict[str, Any]]:
        system = (
            "You are a careful possibility-mapping assistant. Explore broadly without choosing a winner. "
            "Do not claim completeness. Separate facts from assumptions. Avoid fabricated statistics, laws, "
            "organizations, or citations. Return valid JSON only."
        )
        user = f"""
Map a decision space for this problem.

PROBLEM:
{problem}

CONTEXT:
{context or "No extra context supplied."}

LIMITS:
- Return between 3 and {self.config.max_children} distinct top-level options.
- Expand to depth {self.config.max_depth}; depth 1 means top-level options only.
- Each node may have at most {self.config.max_children} children.
- Avoid near-duplicates. Include incremental, structural, collaborative, low-cost,
  experimental, and longer-term paths when relevant.
- Do not rank or select a winner.
- Include direct and unconventional but plausible options.
- For each node include assumptions, dependencies, risks, consequences, and open questions.
- Label consequences likely, possible, or uncertain when appropriate.
- If context is missing, state what needs validation.

Return this JSON shape:
{{
  "tree": [{{
    "id": "A", "title": "Short option name", "description": "What this path means",
    "assumptions": ["..."], "dependencies": ["..."], "risks": ["..."],
    "consequences": ["..."], "open_questions": ["..."],
    "children": [{{
      "id": "A1", "title": "...", "description": "...", "assumptions": [],
      "dependencies": [], "risks": [], "consequences": [], "open_questions": [], "children": []
    }}]
  }}]
}}
"""
        call_options = {"temperature": 0.65, "max_tokens": 7000}
        if on_delta is not None:
            call_options["on_delta"] = on_delta
        raw = self.provider.complete(system, user, **call_options)
        data = self._parse_json(raw)
        tree = data.get("tree") if isinstance(data, dict) else None
        if not isinstance(tree, list) or not tree:
            raise ProviderError("The model did not return a usable options tree. Try a simpler problem or another model.")
        return self._normalize_tree(tree[:self.config.max_children], depth=1)

    def _normalize_tree(self, nodes: list[Any], depth: int) -> list[dict[str, Any]]:
        normalized = []
        for index, raw in enumerate(nodes[:self.config.max_children], start=1):
            if not isinstance(raw, dict):
                continue
            node = {
                "id": str(raw.get("id") or f"{depth}-{index}")[:40],
                "title": self._clean(raw.get("title"), "Untitled option"),
                "description": self._clean(raw.get("description"), ""),
                "assumptions": self._string_list(raw.get("assumptions")),
                "dependencies": self._string_list(raw.get("dependencies")),
                "risks": self._string_list(raw.get("risks")),
                "consequences": self._string_list(raw.get("consequences")),
                "open_questions": self._string_list(raw.get("open_questions")),
                "status": "explored", "children": [],
            }
            children = raw.get("children", [])
            if depth < self.config.max_depth and isinstance(children, list):
                node["children"] = self._normalize_tree(children, depth + 1)
            elif depth >= self.config.max_depth and children:
                node["status"] = "depth_limit_reached"
            normalized.append(node)
        return normalized

    def _challenge(
        self, problem: str, context: str, tree: list[dict[str, Any]],
        on_delta: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        user = f"""
Review this option map for blind spots.

Problem: {problem}
Context: {context or "Not supplied."}
Map:
{json.dumps(tree, ensure_ascii=False)}

Identify overlooked options, assumptions to test, conflicts, missing information, and useful next questions.
Do not select a winner. Keep each item concise and actionable.
Return JSON:
{{
 "overlooked_options": [], "assumptions_to_test": [], "conflicts": [],
 "missing_information": [], "questions": []
}}
"""
        # For OpenRouter, continue the same conversation. This preserves the
        # previous assistant message and any opaque reasoning_details field.
        followup = getattr(self.provider, "complete_followup", None)
        if callable(followup):
            call_options = {"temperature": 0.35, "max_tokens": 2500}
            if on_delta is not None:
                call_options["on_delta"] = on_delta
            raw = followup(user, **call_options)
        else:
            system = (
                "You are a critical reviewer of a possibility map. Challenge gaps; do not endorse it. "
                "Return valid JSON only. Do not invent evidence or claim an option is impossible without support."
            )
            call_options = {"temperature": 0.35, "max_tokens": 2500}
            if on_delta is not None:
                call_options["on_delta"] = on_delta
            raw = self.provider.complete(system, user, **call_options)
        data = self._parse_json(raw)
        if not isinstance(data, dict):
            return {}
        keys = ("overlooked_options", "assumptions_to_test", "conflicts", "missing_information", "questions")
        return {key: self._string_list(data.get(key)) for key in keys}

    @staticmethod
    def _parse_json(raw: str) -> dict[str, Any]:
        raw = raw.strip()
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
        raise ProviderError("Could not read the model response as JSON. Try another model or reduce the exploration limits.")

    @staticmethod
    def _string_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip()[:500] for item in value if str(item).strip()][:12]

    @staticmethod
    def _clean(value: Any, default: str) -> str:
        text = str(value).strip() if value is not None else ""
        return text[:1200] if text else default

    @staticmethod
    def to_markdown(result: dict[str, Any]) -> str:
        lines = ["# Possibility Explorer", "", f"**Problem:** {result.get('problem', '')}", ""]

        def render(nodes: list[dict[str, Any]], depth: int = 2) -> None:
            for node in nodes:
                lines.extend([f"{'#' * min(depth, 6)} {node.get('title', 'Option')}", "", node.get("description", ""), ""])
                for key, label in [
                    ("assumptions", "Assumptions"), ("dependencies", "Dependencies"),
                    ("risks", "Risks"), ("consequences", "Possible consequences"),
                    ("open_questions", "Open questions"),
                ]:
                    values = node.get(key, [])
                    if values:
                        lines.extend([f"**{label}**", *[f"- {v}" for v in values], ""])
                render(node.get("children", []), depth + 1)

        render(result.get("tree", []))
        lines.extend(["## Independent challenge", ""])
        challenge = result.get("challenge", {})
        for key, label in [
            ("overlooked_options", "Potentially overlooked options"),
            ("assumptions_to_test", "Assumptions to test"), ("conflicts", "Conflicts and tensions"),
            ("missing_information", "Missing information"), ("questions", "Questions worth asking"),
        ]:
            lines.extend([f"### {label}", *[f"- {x}" for x in challenge.get(key, [])], ""])
        lines.extend(["## Coverage limits", *[f"- {x}" for x in result.get("coverage_notes", [])], ""])
        return "\n".join(lines)
