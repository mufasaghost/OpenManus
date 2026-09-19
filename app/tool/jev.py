from typing import Any, Optional

from app.tool.base import BaseTool, ToolResult

_INSTALL_HINT = (
    "Jev is not available. Install it with `pip install typesafe-sdk` and set the "
    "TYPESAFE_API_KEY environment variable."
)


class Jev(BaseTool):
    """Fast, typed decisions (classify / score / yes-or-no) via TypeSafe AI's Jev model.

    Use this instead of a full LLM call whenever the task is a focused judgment -
    routing, classification, scoring, or verification - rather than open-ended
    text generation. Jev returns a typed answer plus a confidence/probability,
    keeping control over thresholds and side effects in this codebase.
    """

    name: str = "jev"
    description: str = """Ask Jev (TypeSafe AI's System One model) a single typed question about a piece of text or JSON state.
Three question types are supported:
- choice: pick one label out of a named set of options.
- score: rate the state against an ordered rubric (index 0 is the lowest level).
- noul: answer a yes/no question with a probability.
Use this for classification, routing, scoring, detection, or verification instead of free-form generation.
"""
    parameters: dict = {
        "type": "object",
        "properties": {
            "state": {
                "type": "string",
                "description": "(required) The text (or JSON-serialized) state to evaluate.",
            },
            "question_type": {
                "type": "string",
                "enum": ["choice", "score", "noul"],
                "description": "(required) 'choice' selects one label, 'score' rates against an ordered rubric, 'noul' answers yes/no.",
            },
            "instructions": {
                "type": "string",
                "description": "(required) The question to ask about the state.",
            },
            "criteria": {
                "description": (
                    "Required for 'choice' and 'score'. For 'choice': an object mapping each "
                    "label to a short description (or null). For 'score': an ordered array of "
                    "rubric-level descriptions, starting at zero. Unused for 'noul'."
                ),
            },
            "true_description": {
                "type": "string",
                "description": "(optional, 'noul' only) What counts as a yes/true answer.",
            },
            "false_description": {
                "type": "string",
                "description": "(optional, 'noul' only) What counts as a no/false answer.",
            },
        },
        "required": ["state", "question_type", "instructions"],
    }

    async def execute(
        self,
        state: str,
        question_type: str,
        instructions: str,
        criteria: Optional[Any] = None,
        true_description: Optional[str] = None,
        false_description: Optional[str] = None,
    ) -> ToolResult:
        try:
            from typesafe_sdk import AsyncTypeSafeClient, Choice, Noul, Score
        except ImportError:
            return ToolResult(error=_INSTALL_HINT)

        if question_type == "choice":
            if not isinstance(criteria, dict) or not criteria:
                return ToolResult(
                    error="'criteria' must be a non-empty object of label -> description for question_type='choice'."
                )
            question = Choice(instructions=instructions, criteria=criteria)
        elif question_type == "score":
            if not isinstance(criteria, list) or not criteria:
                return ToolResult(
                    error="'criteria' must be a non-empty ordered array of rubric levels for question_type='score'."
                )
            question = Score(instructions=instructions, criteria=criteria)
        elif question_type == "noul":
            noul_criteria = {}
            if true_description is not None:
                noul_criteria["true"] = true_description
            if false_description is not None:
                noul_criteria["false"] = false_description
            question = Noul(instructions=instructions, criteria=noul_criteria or None)
        else:
            return ToolResult(
                error=f"Unknown question_type '{question_type}'; expected 'choice', 'score', or 'noul'."
            )

        try:
            async with AsyncTypeSafeClient() as client:
                response = await client.system_one(
                    state=state, questions={"result": question}
                )
        except Exception as exc:
            return ToolResult(error=f"Jev request failed: {exc}")

        answer = response.answers.get("result")
        if answer is None:
            return ToolResult(error="Jev returned no answer for the question asked.")

        if question_type == "choice":
            output = f"choice={answer.choice!r} confidence={answer.confidence:.3f} probabilities={answer.probabilities}"
        elif question_type == "score":
            output = f"score={answer.score:.3f} confidence={answer.confidence:.3f} legend={answer.legend}"
        else:
            output = f"noul={answer.noul:.3f}"

        return ToolResult(output=output)
