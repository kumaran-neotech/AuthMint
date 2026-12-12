import os
import hashlib
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from Crypto.Hash import keccak
from ecdsa import SigningKey, SECP256k1
from ecdsa.util import sigencode_string_canonize

app = FastAPI(title="AuthMint AI & Voice Verifier")

VERIFIER_PRIVATE_KEY = os.getenv(
    "VERIFIER_PRIVATE_KEY",
    "0x4c0883a69102937d6231471b5dbb6204fe5129617082792ae468d01a3f362318"  # Test key; replace in .env
)
ADAPTION_API_KEY = os.getenv("ADAPTION_API_KEY")
CHAIN_ID = int(os.getenv("CHAIN_ID", "84532"))  # Base Sepolia


class AuditRequest(BaseModel):
    bounty_id: int
    wallet_address: str
    github_pr_diff_url: str
    voice_transcript: str


def keccak256(data: bytes) -> bytes:
    k = keccak.new(digest_bits=256)
    k.update(data)
    return k.digest()


def sign_eth_message(message_hash_32: bytes, priv_key_hex: str) -> str:
    """Produces a 65-byte Ethereum ECDSA signature (r + s + v) matching Solidity ECDSA.recover."""
    prefix = b"\x19Ethereum Signed Message:\n32"
    eth_hash = keccak256(prefix + message_hash_32)

    raw_key = bytes.fromhex(priv_key_hex.removeprefix("0x"))
    sk = SigningKey.from_string(raw_key, curve=SECP256k1)
    vk = sk.verifying_key

    sig_rs = sk.sign_digest_deterministic(
        eth_hash,
        hashfunc=hashlib.sha256,
        sigencode=sigencode_string_canonize
    )
    r = int.from_bytes(sig_rs[:32], "big")
    s = int.from_bytes(sig_rs[32:], "big")

    # Determine recovery id v (27 or 28)
    from ecdsa import VerifyingKey
    for rec_id in (0, 1):
        candidates = VerifyingKey.from_public_key_recovery_with_digest(
            sig_rs, eth_hash, curve=SECP256k1, hashfunc=hashlib.sha256
        )
        if candidates[rec_id].to_string() == vk.to_string():
            v = 27 + rec_id
            return "0x" + r.to_bytes(32, "big").hex() + s.to_bytes(32, "big").hex() + bytes([v]).hex()
    raise RuntimeError("Failed to compute recovery ID")


async def fetch_pr_diff(diff_url: str) -> str:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(diff_url)
        if resp.status_code != 200:
            raise HTTPException(status_code=400, detail="Unable to fetch GitHub diff")
        return resp.text[:12000]


async def evaluate_with_adaption(diff_text: str) -> int:
    if not ADAPTION_API_KEY:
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
    if len(transcript.strip().split()) < 15:
        return False
    code_tokens = {w.strip("():{}[].,;") for w in diff_text.split() if len(w) > 5}
    spoken_tokens = {w.lower().strip(".,?!") for w in transcript.split()}
    return len({t.lower() for t in code_tokens}.intersection(spoken_tokens)) >= 2


@app.get("/health")
def health():
    return {"status": "ok", "service": "AuthMint Verifier"}


@app.post("/verify-and-sign")
async def verify_and_sign(req: AuditRequest):
    addr = req.wallet_address.removeprefix("0x")
    if len(addr) != 40:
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

    packed = (
        req.bounty_id.to_bytes(32, "big")
        + bytes.fromhex(addr)
        + ai_score.to_bytes(1, "big")
        + (b"\x01" if voice_ok else b"\x00")
        + commit_hash_bytes
        + CHAIN_ID.to_bytes(32, "big")
    )
    proof_hash = keccak256(packed)
    signature = sign_eth_message(proof_hash, VERIFIER_PRIVATE_KEY)

    return {
        "approved": True,
        "bounty_id": req.bounty_id,
        "ai_score": ai_score,
        "voice_verified": voice_ok,
        "commit_hash": "0x" + commit_hash_bytes.hex(),
        "signature": signature
    }