import os
import hashlib
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3

app = FastAPI(title="AuthMint AI & Voice Verifier")

# Load secrets from environment
VERIFIER_PRIVATE_KEY = os.getenv("VERIFIER_PRIVATE_KEY")  # Matches verifierSigner in Solidity
ADAPTION_API_KEY = os.getenv("ADAPTION_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
CHAIN_ID = int(os.getenv("CHAIN_ID", "84532"))  # Base Sepolia testnet default


class AuditRequest(BaseModel):
    bounty_id: int
    wallet_address: str
    github_pr_diff_url: str
    voice_transcript: str


async def fetch_pr_diff(diff_url: str) -> str:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(diff_url)
        if resp.status_code != 200:
            raise HTTPException(status_code=400, detail="Unable to fetch GitHub diff")
        return resp.text[:12000]  # Cap context window


async def evaluate_with_adaption(diff_text: str) -> int:
    """
    Calls your fine-tuned Adaption checkpoint to evaluate architectural originality
    and Sybil/spam patterns. Returns an integer score (0-100).
    """
    # Replace endpoint/model ID with your fine-tuned Adaption model after training
    if not ADAPTION_API_KEY:
        # Local heuristic fallback for testing before Adaption key is added
        lines = [l for l in diff_text.splitlines() if l.startswith("+") and not l.startswith("+++")]
        return min(95, 60 + len(lines) // 3)

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.adaptionlabs.ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {ADAPTION_API_KEY}"},
            json={
                "model": "authmint-auditor-v1",
                "messages": [
                    {
                        "role": "system",
                        "content": "Score this git diff from 0 to 100 for genuine engineering depth vs Sybil boilerplate. Reply with only the integer."
                    },
                    {"role": "user", "content": diff_text}
                ],
                "temperature": 0.1
            }
        )
        resp.raise_for_status()
        score_str = resp.json()["choices"][0]["message"]["content"].strip()
        return max(0, min(100, int("".join(filter(str.isdigit, score_str)))))


def verify_voice_ownership(diff_text: str, transcript: str) -> bool:
    """
    Verifies that the builder's spoken explanation (transcribed from ElevenLabs voice session)
    references concrete logic from their submitted diff.
    """
    if len(transcript.strip().split()) < 15:
        return False
    # Check overlap between key identifiers in diff and spoken explanation
    code_tokens = {w.strip("():{}[].,;") for w in diff_text.split() if len(w) > 5}
    spoken_tokens = {w.lower().strip(".,?!") for w in transcript.split()}
    overlap = {t.lower() for t in code_tokens}.intersection(spoken_tokens)
    return len(overlap) >= 2


@app.post("/verify-and-sign")
async def verify_and_sign(req: AuditRequest):
    if not Web3.is_address(req.wallet_address):
        raise HTTPException(status_code=400, detail="Invalid EVM wallet address")

    diff_text = await fetch_pr_diff(req.github_pr_diff_url)
    ai_score = await evaluate_with_adaption(diff_text)
    voice_ok = verify_voice_ownership(diff_text, req.voice_transcript)

    if ai_score < 75 or not voice_ok:
        return {
            "approved": False,
            "ai_score": ai_score,
            "voice_verified": voice_ok,
            "reason": "Failed execution depth or voice authorship check"
        }

    commit_hash_bytes = hashlib.sha256(diff_text.encode("utf-8")).digest()
    checksum_wallet = Web3.to_checksum_address(req.wallet_address)

    # Pack identically to Solidity:
    # keccak256(abi.encodePacked(bountyId, msg.sender, aiScore, voiceVerified, commitHash, block.chainid))
    packed = (
        req.bounty_id.to_bytes(32, "big")
        + bytes.fromhex(checksum_wallet[2:])
        + ai_score.to_bytes(1, "big")
        + (b"\x01" if voice_ok else b"\x00")
        + commit_hash_bytes
        + CHAIN_ID.to_bytes(32, "big")
    )
    proof_hash = Web3.keccak(packed)
    signable_msg = encode_defunct(primitive=proof_hash)
    signed = Account.sign_message(signable_msg, private_key=VERIFIER_PRIVATE_KEY)

    return {
        "approved": True,
        "bounty_id": req.bounty_id,
        "ai_score": ai_score,
        "voice_verified": voice_ok,
        "commit_hash": "0x" + commit_hash_bytes.hex(),
        "signature": "0x" + signed.signature.hex()
    }