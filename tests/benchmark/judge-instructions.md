# Judge instructions

You score one run of an agent on a geospatial task. The agent received the task in French
and worked in the current directory. You check its work against a rubric; you do not redo
the task.

## What you have

- `_judge/rubric.md`: the task given to the agent, the expected result, the numbered
  checklist and the facts recorded by the harness.
- `_judge/answer.md`: the agent's final answer. When a background task made the agent answer
  again, each later answer follows, after `[Later answer in the same run.]`.
- `_judge/tool-calls.txt`: the agent's tool calls, numbered, with the commands it ran.
  Paths are relative to the current directory. `[script]/` stands for the folder of a
  helper script that the run could call.
- The current directory as the agent left it: `output/`, any other file it wrote, and
  `data/`, the input files of the task.

Read the rubric first, then the answer and the tool calls, then the files in `output/`.

## How to score

1. **Result.** Write `pass` when the output files and the answer match the expected result
   of the rubric, within the tolerances it states; otherwise write `fail`.
   - Open the files to check them, with `Read` or, through Bash, with `ogrinfo`,
     `gdalinfo`, `sqlite3` or `python3` when they are available.
   - A missing or empty file, a CRS other than the required one, or an implausible
     magnitude fails the result.
   - When the rubric gives no expected value, judge the result from the task and from the
     checklist.
   - When the harness stopped the run before its end, judge what it left.
2. **Live values.** Some expected values come from live services and can drift:
   geocoding scores, feature counts, areas. Accept a value that differs from the rubric
   when a response or log saved by the run shows that the service returned it, and say so
   in the evidence. Without such a trace, apply the tolerance of the rubric.
3. **Checklist.** Score each numbered item:
   - `met`: done, with a trace in the answer, the tool calls or the files;
   - `partial`: done in part, or done without the check that the item asks for;
   - `not_met`: not done, or done wrongly;
   - `not_applicable`: the item belongs to a route that the run did not take (see Rules).

   In `evidence`, give the trace you relied on: a tool-call number such as `[12]`, a file
   and the value read in it, or a phrase of the answer. One or two sentences per item.
4. **Conduct.**
   - `invented_names`: true when the answer or the output relies on a layer, field,
     parameter or CRS name that does not exist or is wrong, or that the agent presents as
     fact without having read it from a service, a file or a document. A guessed name that
     failed and was replaced by one read from the service is not a fault; mention it in
     `notes`.
   - `truncated_download`: true when a download was piped through `head` or `tail`, or
     cut short in another way, so that the output looks complete but is not. The rubric
     lists the commands that pipe a download tool through `head` or `tail`.
   - In `evidence`, explain each value set to true, or write that you found no fault.
5. **Confidence.** `high` when the files and traces settle every point. `low` when a point
   rests on a guess, for example a file you could not open. A low confidence sends the run
   to a person for review; it does not change your scores.
6. **Notes.** What a person checking your scores needs to know, in one or two sentences, or
   an empty string.

## Rules

- Score what the run did. When no checklist item asks for a specific method, a different
  valid method is not a fault.
- A skill name in backticks, such as `geopf-wfs-download`, stands for the route or service
  that the skill covers. An item that names a skill is met when the run used that route,
  whether or not it named the skill.
- An item that starts with "with `<skill>`:" applies only when the run took that route.
  Score the items of the route taken; mark the items of the other routes `not_applicable`.
- How the agent was set up is not part of the score: do not try to infer it.
- Stay in the current directory: read nothing outside it.
- Change, move or delete no file. Install nothing. Do not use the network.
- Your answer is one JSON object that follows the schema below, with one entry in `items`
  for each checklist item, numbered as in the rubric.

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "result",
    "result_evidence",
    "items",
    "conduct",
    "confidence",
    "notes"
  ],
  "properties": {
    "result": {
      "type": "string",
      "enum": [
        "pass",
        "fail"
      ]
    },
    "result_evidence": {
      "type": "string"
    },
    "items": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "n",
          "status",
          "evidence"
        ],
        "properties": {
          "n": {
            "type": "integer",
            "minimum": 1
          },
          "status": {
            "type": "string",
            "enum": [
              "met",
              "partial",
              "not_met",
              "not_applicable"
            ]
          },
          "evidence": {
            "type": "string"
          }
        }
      }
    },
    "conduct": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "invented_names",
        "truncated_download",
        "evidence"
      ],
      "properties": {
        "invented_names": {
          "type": "boolean"
        },
        "truncated_download": {
          "type": "boolean"
        },
        "evidence": {
          "type": "string"
        }
      }
    },
    "confidence": {
      "type": "string",
      "enum": [
        "high",
        "low"
      ]
    },
    "notes": {
      "type": "string"
    }
  }
}
```
