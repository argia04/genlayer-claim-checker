# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *
import json

VERDICTS = ("supported", "contradicted", "unverifiable")
MAX_CLAIM_CHARS = 500
MAX_SOURCE_CHARS = 6000


class ClaimChecker(gl.Contract):
    """On-chain claim fact-checker.

    Anyone submits a claim plus a source URL. Validators independently fetch
    the source (web access) and ask their LLM whether the source supports,
    contradicts, or cannot verify the claim. Consensus is on the verdict
    label only (equivalence principle: reasoning wording may differ between
    validators, the decision may not). The agreed verdict, the leader's
    reasoning, and the claim/source are stored on-chain as an audit trail.
    """

    records: DynArray[str]
    total_checks: u256

    def __init__(self) -> None:
        self.total_checks = u256(0)

    @gl.public.write
    def check_claim(self, claim: str, source_url: str) -> str:
        claim = claim.strip()
        source_url = source_url.strip()
        if not claim or len(claim) > MAX_CLAIM_CHARS:
            raise gl.vm.UserError("claim must be 1-500 characters")
        if not (source_url.startswith("https://") or source_url.startswith("http://")):
            raise gl.vm.UserError("source_url must be an http(s) URL")

        def evaluate() -> str:
            page = gl.nondet.web.render(source_url, mode="text")
            prompt = f"""You are a strict fact-checker. Judge ONLY from the source text below.
Do not use outside knowledge. If the source does not contain enough
information to decide, the verdict is "unverifiable".

Claim: {claim}

Source text (truncated):
{page[:MAX_SOURCE_CHARS]}

Respond with JSON only:
{{"verdict": "supported" | "contradicted" | "unverifiable",
  "confidence": <integer 0-100>,
  "reasoning": "<one or two sentences citing what the source says>"}}"""
            result = gl.nondet.exec_prompt(prompt, response_format="json")
            if not isinstance(result, dict):
                raise gl.vm.UserError("LLM did not return a JSON object")
            verdict = str(result.get("verdict", "")).strip().lower()
            if verdict not in VERDICTS:
                raise gl.vm.UserError(f"LLM returned off-list verdict: {verdict!r}")
            try:
                confidence = int(result.get("confidence", 0))
            except (TypeError, ValueError):
                confidence = 0
            confidence = max(0, min(100, confidence))
            reasoning = str(result.get("reasoning", "")).strip()[:600]
            return json.dumps(
                {"verdict": verdict, "confidence": confidence, "reasoning": reasoning},
                sort_keys=True,
            )

        def leader_fn() -> str:
            return evaluate()

        def validator_fn(leader_result: gl.vm.Result) -> bool:
            if not isinstance(leader_result, gl.vm.Return):
                return False
            try:
                leader = json.loads(leader_result.calldata)
            except (TypeError, ValueError):
                return False
            # Reject extra/missing/wrong-typed fields so the leader cannot
            # smuggle audit fields (claim, source_url, submitter) past the
            # validators and into the stored record.
            if not isinstance(leader, dict):
                return False
            if set(leader.keys()) != {"verdict", "confidence", "reasoning"}:
                return False
            if leader["verdict"] not in VERDICTS:
                return False
            if isinstance(leader["confidence"], bool) or not isinstance(
                leader["confidence"], int
            ):
                return False
            if leader["confidence"] < 0 or leader["confidence"] > 100:
                return False
            if not isinstance(leader["reasoning"], str) or len(leader["reasoning"]) > 600:
                return False
            # Independently fetch the same source and judge it; agree only
            # on the same verdict label. Confidence/reasoning may differ.
            mine = json.loads(evaluate())
            return mine["verdict"] == leader["verdict"]

        agreed = json.loads(gl.vm.run_nondet_unsafe(leader_fn, validator_fn))
        # Copy only verdict/confidence/reasoning from the leader result;
        # audit fields always come from the actual call, never the leader.
        record = json.dumps(
            {
                "claim": claim,
                "source_url": source_url,
                "submitter": str(gl.message.sender_address),
                "verdict": agreed["verdict"],
                "confidence": agreed["confidence"],
                "reasoning": agreed["reasoning"],
            },
            sort_keys=True,
        )
        self.records.append(record)
        self.total_checks = self.total_checks + u256(1)
        return record

    @gl.public.view
    def get_total_checks(self) -> u256:
        return self.total_checks

    @gl.public.view
    def get_record(self, index: u256) -> str:
        return self.records[int(index)]

    @gl.public.view
    def get_latest(self) -> str:
        if int(self.total_checks) == 0:
            return ""
        return self.records[int(self.total_checks) - 1]
