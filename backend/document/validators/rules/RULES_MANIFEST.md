# Veritas-RAG YARA-X Ruleset Manifest

- **Ruleset Path:** `backend/document/validators/rules/veritas_document_security.yar`
- **Version:** `1.0.0`
- **Engine Requirement:** `yara-x==1.25.0` (BSD-3-Clause)
- **Source & License:** In-house authored for Veritas-RAG (`BSD-3-Clause` compatible); includes standard EICAR test string (`Veritas_EICAR_Standard_Test_File`) and high-confidence document dropper/DDE/executable payload signatures.
- **Update Governance:**
  1. Rules are **never** downloaded dynamically during request or worker upload handling.
  2. Any rule update is committed through code review, compiled and validated in CI (`yara_x.compile(...)`) before deployment.
  3. Missing, unreadable, or syntactically invalid rules fail closed (`DocumentDomainException(SYS_002)`).
