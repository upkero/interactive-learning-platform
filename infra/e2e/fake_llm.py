"""Deterministic OpenAI-compatible provider for the e2e multiplication fixture."""

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SOURCE = "Multiplication combines equal groups. Two groups of five contain ten objects altogether."
PAGE_DRAFT = {
    "markdown": (
        "## Multiplication\n\n"
        "Multiplication combines equal groups. Take one set of five counters and add a second set of five. "
        "These two groups make ten objects altogether. You can model the calculation as repeated addition.\n\n"
        '::widget{ref="w1"}\n\n'
        "The same calculation can be written as $2 \\times 5 = 5 + 5 = 10$. The factor 2 counts the groups; "
        "the factor 5 is the number of counters in each group. The result is the product.\n\n"
        '::quiz{ref="q1"}\n\n'
        "Try describing the groups before writing the multiplication equation."
    ),
    "directives": [
        {
            "ref": "w1",
            "kind": "widget",
            "intent": "Multiplication as addition",
            "primitive_hint": "three-frame",
            "mode_hint": "steps",
            "params_hint": "Start with five counters and add five more.",
            "source_span": SOURCE,
        },
        {
            "ref": "q1",
            "kind": "quiz",
            "intent": "Check the total in two groups of five.",
            "params_hint": "single_choice",
            "source_span": SOURCE,
        },
    ],
    "key_terms": ["Multiplication", "equal groups", "counters", "repeated addition", "factor", "product"],
}

RESPONSES = {
    "Sections": {"sections": [{"title": "Multiplication", "first_paragraph": 1}]},
    "PageDraft": PAGE_DRAFT,
    "ConfigDraft": {
        "primitive_id": "three-frame",
        "mode": "steps",
        "params_json": '{"left":5,"right":5}',
        "reason": "Two groups of five counters model repeated addition.",
    },
    "IntentCheck": {"matches": True, "issues": []},
    "RerankVerdict": {"choice": "c1", "fits_as_is": True, "reason": "The two groups are unchanged."},
    "WidgetDescriptionDraft": {
        "description": "Multiplication as addition\nTwo groups of five counters make ten counters in total.",
        "paraphrases": ["Show two times five", "Add five to five", "Count two groups of five"],
    },
    "SingleChoiceQuiz": {
        "type": "single_choice",
        "prompt": "What is 2 × 5?",
        "options": [
            {"id": "a", "text": "7", "why_wrong": "Seven comes from adding two and five."},
            {"id": "b", "text": "10", "why_wrong": None},
            {"id": "c", "text": "12", "why_wrong": "Twelve would require two groups of six."},
        ],
        "correct_id": "b",
        "explanation": "Five counters in each of two groups make ten counters in total.",
    },
    "SolverAnswer": {
        "choice_ids": ["b"],
        "order": [],
        "value": None,
        "ambiguous": False,
        "reasoning": "The option with ten counters matches five plus five.",
    },
}


class FixtureModelHandler(BaseHTTPRequestHandler):
    def respond(self, status: HTTPStatus, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/v1/models":
            self.respond(
                HTTPStatus.OK,
                {
                    "object": "list",
                    "data": [{"id": "e2e-fixture", "object": "model", "created": 0, "owned_by": "grasp-e2e"}],
                },
            )
        else:
            self.respond(HTTPStatus.NOT_FOUND, {"error": {"message": "Unknown fixture route"}})

    def do_POST(self) -> None:
        if self.path != "/v1/chat/completions":
            self.respond(HTTPStatus.NOT_FOUND, {"error": {"message": "Unknown fixture route"}})
            return
        try:
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            schema = request["response_format"]["json_schema"]["name"]
            response = RESPONSES[schema]
        except (ValueError, KeyError, TypeError) as error:
            self.respond(HTTPStatus.BAD_REQUEST, {"error": {"message": f"Unsupported fixture request: {error}"}})
            return
        self.log_message("Returning fixture for %s", schema)
        self.respond(
            HTTPStatus.OK,
            {
                "id": f"e2e-{schema}",
                "object": "chat.completion",
                "model": request["model"],
                "created": 0,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(response, ensure_ascii=False)},
                    }
                ],
                "usage": {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50},
            },
        )


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), FixtureModelHandler).serve_forever()
