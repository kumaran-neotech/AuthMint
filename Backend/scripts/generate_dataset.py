import json
import random

SEED_EXAMPLES = [
    {
        "diff": """diff --git a/contracts/Escrow.sol b/contracts/Escrow.sol
+ uint256 fee = (amount * protocolFeeBps) / 10000;
+ require(!usedProofHashes[proofHash], "Replay detected");
+ usedProofHashes[proofHash] = true;
+ (bool ok, ) = recipient.call{value: amount - fee}("");""",
        "score": 92,
        "verdict": "PASS - Implements replay protection via proofHash mapping, basis-point fee math, and low-level ETH transfer check."
    },
    {
        "diff": """diff --git a/README.md b/README.md
- Welcome to our project
+ Welcome to our awesome project!!""",
        "score": 12,
        "verdict": "REJECT - Trivial whitespace/punctuation edit on documentation with zero functional engineering contribution (Sybil pattern)."
    },
    {
        "diff": """diff --git a/src/indexer/event_sync.py b/src/indexer/event_sync.py
+ async def sync_block_range(w3, from_block: int, to_block: int):
+     logs = await w3.eth.get_logs({"fromBlock": from_block, "toBlock": to_block})
+     return [decode_event(log) for log in logs]""",
        "score": 86,
        "verdict": "PASS - Asynchronous EVM log pagination and event decoding logic with explicit block range bounds."
    },
    {
        "diff": """diff --git a/utils/helper.js b/utils/helper.js
+ // added comment for clarity
+ const x = 1;""",
        "score": 18,
        "verdict": "REJECT - Dead variable assignment and filler comment designed to inflate commit count."
    },
    {
        "diff": """diff --git a/circuits/merkle_proof.circom b/circuits/merkle_proof.circom
+ component hasher = Poseidon(2);
+ hasher.inputs[0] <== left;
+ hasher.inputs[1] <== right;
+ out <== hasher.out;""",
        "score": 95,
        "verdict": "PASS - Zero-knowledge Merkle node hashing using Poseidon constraint system."
    },
    {
        "diff": """diff --git a/package.json b/package.json
- "version": "1.0.0"
+ "version": "1.0.1" """,
        "score": 15,
        "verdict": "REJECT - Automated version bump without accompanying source code changes."
    }
]

SYSTEM_INSTRUCTION = (
    "You are AuthMint's autonomous code auditor. Analyze the git diff for genuine "
    "architectural depth, security logic, and anti-Sybil originality. Return an integer "
    "score (0-100) followed by a concise technical justification."
)

def build_jsonl(output_path: str = "authmint_sft_dataset.jsonl", repeats: int = 10):
    rows = []
    for i in range(repeats):
        for idx, item in enumerate(SEED_EXAMPLES):
            prompt = f"{SYSTEM_INSTRUCTION}\n\n[Sample #{i}-{idx}]\n{item['diff']}"
            completion = f"Score: {item['score']}\nAnalysis: {item['verdict']}"
            rows.append({"prompt": prompt, "completion": completion})
    random.shuffle(rows)
    with open(output_path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"Wrote {len(rows)} rows to {output_path}")

if __name__ == "__main__":
    build_jsonl()