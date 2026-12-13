# AuthMint — Proof-of-Authorship & Trustless Bounty Escrow Protocol

**Track:** Public Goods (DeFy'27) | **Bounties:** Adaption AI + ElevenLabs

AuthMint eliminates Sybil farming and AI-generated spam pull requests in open-source grants and hackathons by pairing a fine-tuned code-auditing model with live voice authorship verification and ERC-5192 Soulbound Execution Credentials.

## Architecture
1. **GitHub Diff Ingestion & Adaption AI Auditor (`Backend/verifier_service.py`)**: Evaluates PR diffs for architectural depth, security logic, and anti-Sybil originality (`0–100` score).
2. **ElevenLabs Voice Technical Defender (`Backend/voice_defender.py`)**: Dynamically extracts modified files and functions from the diff, asks targeted architectural questions via voice, and verifies conceptual ownership.
3. **Cryptographic Attestation & Escrow Settlement (`Contracts/AuthMintEscrowSBT.sol`)**: Verifies the backend's ECDSA signature on-chain, releases escrowed bounty funds (with a 1.5% protocol fee), and mints a non-transferable ERC-5192 Soulbound Token (`AUTHMINT`).
4. **Web3 Builder Portal (`Frontend/index.html`)**: Connects MetaMask, runs the voice defense challenge, and displays the signed on-chain claim payload.

## Quickstart
```bash
python -m pip install fastapi uvicorn httpx ecdsa pycryptodome pydantic python-dotenv
python -m uvicorn Backend.verifier_service:app --reload
