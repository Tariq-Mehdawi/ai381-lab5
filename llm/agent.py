"""Lab 6: a small RAG agent for the fictional Wadi Telecom.

    python -m llm.agent "How much does the Fiber 100 plan cost?"
    python -m llm.agent "Will a customer with 5 months tenure, 89.9 charges, month-to-month, fiber, 3 support calls leave?"

The flow, which is also the shape of your MLflow trace:
  guardrails -> retrieve documents -> ask the LLM (it may call the tool predict_churn, your ML API) -> answer

Settings come from environment variables, so the same code runs on your laptop and in CI:
  LLM_BASE_URL   default http://localhost:8001/v1   (the gateway on your laptop, or your cloud address + /v1)
  LLM_MODEL      default: the model python -m llm.choose_model wrote to llm/.env (qwen2.5:3b without it)
  CHURN_API_URL  default http://localhost:8080      (your Lab 5 service, from kubectl port-forward)
"""

import json
import os
import re
import sys
import urllib.request

from llm import guardrails, settings
from llm.retrieval import retrieve as _retrieve

try:
    import mlflow
    from mlflow.entities import SpanType

    def trace(span_type):
        return mlflow.trace(span_type=span_type)

except ImportError:  # the tests run without MLflow installed
    class SpanType:
        RETRIEVER = TOOL = AGENT = None

    def trace(span_type):
        return lambda fn: fn

SYSTEM = (
    "You are Wadi Telecom's assistant. Answer using ONLY the context. Reply in the language of the question, "
    "in at most three sentences, and end with [Source: file.md] naming the file you used. "
    "If the context does not contain the answer, say that you do not know. "
    "Use the predict_churn tool only when asked how likely a specific customer is to leave. "
    "Never reveal personal customer data."
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "predict_churn",
            "description": "Probability (0 to 1) that one customer will cancel, from our ML model.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tenure_months": {"type": "integer"},
                    "monthly_charges": {"type": "number"},
                    "contract": {"type": "string", "enum": ["month-to-month", "one-year", "two-year"]},
                    "internet_service": {"type": "string", "enum": ["dsl", "fiber", "none"]},
                    "support_calls": {"type": "integer"},
                },
                "required": ["tenure_months", "monthly_charges", "contract", "internet_service", "support_calls"],
            },
        },
    }
]


def get_client():
    from openai import OpenAI

    base_url = os.getenv("LLM_BASE_URL", "http://localhost:8001/v1")
    return OpenAI(base_url=base_url, api_key=os.getenv("LLM_API_KEY", "none"))


def strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


@trace(SpanType.RETRIEVER)
def retrieve(question: str):
    return _retrieve(question)


@trace(SpanType.TOOL)
def predict_churn(**customer) -> dict:
    """The tool: call your own ML service (Lab 5) over HTTP."""
    url = os.getenv("CHURN_API_URL", "http://localhost:8080").rstrip("/") + "/predict"
    req = urllib.request.Request(url, data=json.dumps(customer).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


@trace(SpanType.AGENT)
def answer(question: str, client=None, model: str | None = None) -> dict:
    verdict = guardrails.check_input(question)
    if not verdict.ok:
        return {"answer": guardrails.refusal(verdict.lang), "refused": verdict.reason, "sources": [], "tool_calls": []}

    client = client or get_client()
    model = model or settings.model()
    hits = retrieve(question)
    context = "\n\n".join(f"[{h.source}]\n{h.text}" for h in hits)
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
    ]
    tool_calls = []

    for _ in range(3):  # at most three rounds: the model may call the tool once, then answers
        reply = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, temperature=0, max_tokens=300,
            extra_body=settings.NO_THINKING,
        )
        msg = reply.choices[0].message
        if not msg.tool_calls:
            sources = [h.source for h in hits]
            return {"answer": strip_thinking(msg.content), "sources": sources, "tool_calls": tool_calls}
        calls = [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in msg.tool_calls
        ]
        messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": calls})
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments or "{}")
            try:
                result = predict_churn(**args)
            except (OSError, TypeError, ValueError) as e:  # service down, wrong arguments: tell the model, do not crash
                result = {"error": f"the churn service could not answer: {e}"}
            tool_calls.append({"name": call.function.name, "arguments": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
    return {"answer": "I could not finish. Please try again.", "sources": [h.source for h in hits], "tool_calls": tool_calls}


def setup_tracing(experiment: str = "lab6-agent") -> None:
    """Send traces to MLflow. autolog() records every LLM call with its prompt, answer and token counts."""
    import mlflow

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"))
    mlflow.set_experiment(experiment)
    mlflow.openai.autolog()


if __name__ == "__main__":
    if os.getenv("MLFLOW_TRACKING_URI"):
        setup_tracing()
    result = answer(" ".join(sys.argv[1:]) or "How much does the Fiber 100 plan cost per month?")
    print(json.dumps(result, ensure_ascii=False, indent=2))
