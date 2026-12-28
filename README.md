# ClaimChecker — on-chain claim fact-checker (GenLayer Intelligent Contract)

Anyone submits a claim plus a source URL. GenLayer validators independently
fetch the source (native web access) and ask their LLM whether the source
**supports**, **contradicts**, or **cannot verify** the claim. Consensus is
reached on the verdict label via a custom equivalence-principle validator:
each validator re-fetches and re-judges the same source and agrees only if
its own verdict matches the leader's. Validators also reject leader results
with extra, missing, or wrong-typed fields, and only
verdict/confidence/reasoning are copied from the leader result — the claim,
source, and submitter in the stored record always come from the actual call,
so the audit trail cannot be overwritten by the leader.

## Why this needs GenLayer

A normal smart contract cannot fetch a web page or judge natural language.
ClaimChecker combines three Intelligent Contract capabilities in one flow:

1. **Web access** — `gl.nondet.web.render(url, mode="text")` inside the
   non-deterministic block.
2. **LLM reasoning** — `gl.nondet.exec_prompt(..., response_format="json")`
   with a strict prompt: judge only from the source, no outside knowledge,
   `unverifiable` when the source is insufficient. Off-list verdicts are
   rejected in code, so a hallucinating leader cannot store an invalid label.
3. **Equivalence principle** — `gl.vm.run_nondet_unsafe(leader_fn, validator_fn)`.
   Validators compare the *decision-bearing field* (verdict) exactly, while
   confidence and reasoning wording are allowed to differ — the pattern the
   GenLayer docs recommend for LLM outputs.

## Interface

| Method | Type | Description |
|---|---|---|
| `check_claim(claim, source_url)` | write | Fetch source, judge claim, store record, return it as JSON |
| `get_total_checks()` | view | Number of checks stored |
| `get_record(index)` | view | Record JSON by index |
| `get_latest()` | view | Most recent record JSON ("" if none) |

Input guards: claim 1–500 chars, source must be http(s). Source text is
truncated to 6,000 chars before prompting; reasoning to 600 chars.

## Live deployment (GenLayer Studio, chain 61999)

- Contract: `0x3a1118321b4F34655A0fe34391289c397A5a944d`
  ([explorer](https://explorer-studio.genlayer.com/address/0x3a1118321b4F34655A0fe34391289c397A5a944d))
- Deploy tx: `0x8e35f86a36e5336fcc15bd9407ae918aa07e621b195876c2edf28fe655657b8f`

### Demo 1 — supported

`check_claim("Ethereum was first proposed in 2013 by Vitalik Buterin.", "https://en.wikipedia.org/wiki/Ethereum")`
tx `0x8e21b10deabfbdcd82029d9ce5b8add5824217b34ab971ca74a53cc2410d1fd2` →

```json
{"claim": "Ethereum was first proposed in 2013 by Vitalik Buterin.", "confidence": 99,
 "reasoning": "The source states that 'Ethereum was conceived in 2013 by programmer Vitalik Buterin' ... directly supporting the claim.",
 "source_url": "https://en.wikipedia.org/wiki/Ethereum", "verdict": "supported"}
```

### Demo 2 — contradicted

`check_claim("Ethereum was founded in 2020 by Satoshi Nakamoto.", "https://en.wikipedia.org/wiki/Ethereum")`
tx `0xc86df3b27f0b3445ab38f71f11a2ae88fe3958f1ad5c92d1def1edff34794568` → verdict `contradicted`, confidence 100.

Both demos finalized with validator majority agreement on Studio.

## Deploy it yourself

Prerequisites: Node ≥ 20, a funded Studio wallet (test GEN via
`sim_fundAccount` on `https://studio.genlayer.com/api` or the Portal faucet).

```bash
npm install genlayer-js@2.0.0-rc.3 viem
```

```js
import fs from 'node:fs';
import { createClient } from 'genlayer-js';
import { studionet } from 'genlayer-js/chains';
import { privateKeyToAccount } from 'viem/accounts';

const account = privateKeyToAccount(process.env.PRIVATE_KEY);
const client = createClient({ chain: studionet, account });
const quote = await client.estimateTransactionFees({
  leaderTimeunitsAllocation: 100n, validatorTimeunitsAllocation: 200n,
  appealRounds: 0n, rotations: [5n],
});
const hash = await client.deployContract({
  code: fs.readFileSync('claim_checker.py', 'utf8'), args: [],
  leaderOnly: false, consensusMaxRotations: 5,
  fees: { distribution: quote.distribution, feeValue: quote.feeValue },
});
const receipt = await client.waitForTransactionReceipt({ hash, waitUntil: 'finalized' });
console.log('contract:', receipt.to_address);
```

Then call `check_claim` with `client.writeContract({ address, functionName:
'check_claim', args: [claim, sourceUrl], ... })` using the same fee quote,
and read results with `client.readContract({ functionName: 'get_latest' })`.
Note: on Studio, pass the explicit fee quote — SDK default fees fail with
`FeeValueMustBeNonZero`.

## Limitations

- **Single source.** The verdict is only as good as the submitted URL; a
  biased or wrong source yields a faithfully-sourced wrong verdict. The
  stored record makes the basis auditable, but multi-source cross-checking
  is future work.
- **Prompt injection.** Source text is untrusted input to the LLM prompt.
  The strict output schema + off-list rejection + validator re-judging
  mitigate, but do not eliminate, manipulation by a crafted page.
- **Truncation.** Only the first 6,000 chars of rendered text are judged;
  claims whose evidence sits deeper in a long page may read `unverifiable`.
- **No appeal/bounty logic.** Anyone can submit; there is no staking,
  dispute window, or reward. It is a reusable verification primitive, not
  a full fact-checking market.
- **Studio deployment.** Deployed and demonstrated on GenLayer Studio
  (testnet); not audited, not for mainnet value.
