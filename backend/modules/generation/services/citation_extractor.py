import hashlib
import re

from backend.modules.generation.schemas.generation_dto import CitationDTO
from backend.modules.retrieval.schemas.retrieval_dto import RankedEvidenceDTO

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "because",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "into",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "uses",
    "use",
    "using",
    "with",
}


class CitationExtractor:
    """Extracts and builds citation objects from inline citation markers in generated text.

    Expects generated text to contain markers like [1], [2], and a reference map
    that associates each index to a source chunk.
    """
    def __init__(self):
        self.seen_markers: set[int] = set()

    def extract_single(self, marker: int, evidence_chunks: list[RankedEvidenceDTO], seen_markers: set[int] | None = None) -> CitationDTO | None:
        """Extract a single citation from a marker (e.g. 1 for [1]).
        Returns None if the marker is invalid or already seen.
        """
        import hashlib

        if seen_markers is not None and marker in seen_markers:
            return None

        chunk_pos = marker - 1
        # EP8-030: Reject hallucinated chunk IDs
        if chunk_pos < 0 or chunk_pos >= len(evidence_chunks):
            return None

        chunk = evidence_chunks[chunk_pos]
        # Use first 200 chars of content as the supporting excerpt
        excerpt = (chunk.content if hasattr(chunk, "content") else chunk.get("content", ""))[:200].strip()

        metadata = chunk.metadata if hasattr(chunk, "metadata") else chunk.get("metadata", {})
        source_type = metadata.get("source_type", "file_upload")
        source_url = metadata.get("source_url")
        canonical_url = metadata.get("canonical_url")
        final_url = metadata.get("final_url")
        title = metadata.get("title")
        source_name = metadata.get("source_name") or metadata.get("filename") or title or (source_url if source_type == "website" else None)
        document_name = metadata.get("document_name") or title or source_name
        document_id = str(chunk.document_id if hasattr(chunk, "document_id") else chunk.get("document_id", ""))
        doc_version_id = str(chunk.document_version_id) if hasattr(chunk, "document_version_id") and chunk.document_version_id else metadata.get("document_version_id")

        cit_id = hashlib.sha256(f"{document_id}:{excerpt}".encode()).hexdigest()

        cit = CitationDTO(
            id=cit_id,
            citation_index=marker,
            chunk_id=str(chunk.chunk_id if hasattr(chunk, "chunk_id") else chunk.get("chunk_id", "")),
            document_id=document_id,
            document_version_id=str(doc_version_id) if doc_version_id else None,
            source_type=source_type,
            source_url=source_url,
            canonical_url=canonical_url,
            final_url=final_url,
            title=title,
            source_name=source_name,
            document_name=document_name,
            excerpt=excerpt,
            relevance_score=(chunk.normalized_relevance_score if hasattr(chunk, "normalized_relevance_score") and chunk.normalized_relevance_score is not None else chunk.get("normalized_relevance_score", 1.0) if not hasattr(chunk, "normalized_relevance_score") else 1.0),
            page_numbers=metadata.get("page_numbers"),
            section_path=metadata.get("section_path"),
            chunk_index=metadata.get("chunk_index"),
        )
        if seen_markers is not None:
            seen_markers.add(marker)
        return cit

    def extract(
        self, answer_text: str, evidence_chunks: list[RankedEvidenceDTO]
    ) -> list[CitationDTO]:
        """Build an ordered CitationDTO list from the answer's inline markers.

        Args:
            answer_text: The generated answer containing [N] citation markers.
            evidence_chunks: Ordered list of canonical evidence chunk objects.

        Returns:
            An ordered list of CitationDTO objects (1-indexed to match [N] markers).
        """
        # Find all unique citation indices referenced in the answer
        marker_pattern = re.compile(r"\[(\d+)\]")
        found_indices = sorted({int(m) for m in marker_pattern.findall(answer_text)})

        citations = []
        for idx in found_indices:
            # Citation markers are 1-based; evidence_chunks is 0-based
            chunk_pos = idx - 1
            if chunk_pos < 0 or chunk_pos >= len(evidence_chunks):
                continue

            chunk = evidence_chunks[chunk_pos]
            # Use first 200 chars of content as the supporting excerpt
            excerpt = (chunk.content if hasattr(chunk, "content") else chunk.get("content", ""))[:200].strip()

            metadata = chunk.metadata if hasattr(chunk, "metadata") else chunk.get("metadata", {})
            source_type = metadata.get("source_type", "file_upload")
            source_url = metadata.get("source_url")
            canonical_url = metadata.get("canonical_url")
            final_url = metadata.get("final_url")
            title = metadata.get("title")
            source_name = metadata.get("source_name") or metadata.get("filename") or title or (source_url if source_type == "website" else None)
            document_name = metadata.get("document_name") or title or source_name
            doc_version_id = str(chunk.document_version_id) if hasattr(chunk, "document_version_id") and chunk.document_version_id else metadata.get("document_version_id")

            doc_id_str = str(chunk.document_id if hasattr(chunk, "document_id") else chunk.get("document_id", ""))
            cit_id = hashlib.sha256(f"{doc_id_str}:{excerpt}".encode()).hexdigest()
            citations.append(
                CitationDTO(
                    id=cit_id,
                    citation_index=idx,
                    chunk_id=str(chunk.chunk_id if hasattr(chunk, "chunk_id") else chunk.get("chunk_id", "")),
                    document_id=doc_id_str,
                    document_version_id=str(doc_version_id) if doc_version_id else None,
                    source_type=source_type,
                    source_url=source_url,
                    canonical_url=canonical_url,
                    final_url=final_url,
                    title=title,
                    source_name=source_name,
                    document_name=document_name,
                    excerpt=excerpt,
                    relevance_score=(chunk.normalized_relevance_score if hasattr(chunk, "normalized_relevance_score") and chunk.normalized_relevance_score is not None else chunk.get("normalized_relevance_score", 1.0) if not hasattr(chunk, "normalized_relevance_score") else 1.0),
                    page_numbers=metadata.get("page_numbers"),
                    section_path=metadata.get("section_path"),
                    chunk_index=metadata.get("chunk_index"),
                )
            )

        return citations

    def check_grounding(
        self,
        answer_text: str,
        citations: list[CitationDTO],
        evidence_chunks: list[RankedEvidenceDTO] | None = None,
    ) -> bool:
        """Return True if every meaningful claim/bullet in the answer is cited and
        supported by the cited evidence without negation or numeric contradiction.
        """
        marker_pattern = re.compile(r"\[(\d+)\]")

        if not citations:
            if evidence_chunks is not None and marker_pattern.search(answer_text):
                return False
            if evidence_chunks:
                # Even short answers (<= 5 words) must cite evidence when evidence exists,
                # unless the answer contains no meaningful terms.
                return not bool(self._meaningful_terms(answer_text))
            return len(answer_text.split()) <= 5

        # Segment by lines/bullets first, then by sentence punctuation so unpunctuated
        # bullet lists and multi-sentence paragraphs are both validated claim-by-claim.
        claim_units: list[str] = []
        for raw_line in answer_text.splitlines():
            line = re.sub(r"^\s*(?:[-*•]+|\d+[.)])\s+", "", raw_line).strip()
            if not line:
                continue
            sentence_matches = re.findall(
                r"([^.!?]*[.!?]\s*(?:\[\d+\](?:\s*\[\d+\])*)?)", line, flags=re.DOTALL
            )
            if sentence_matches and "".join(sentence_matches).strip():
                remainder = line[len("".join(sentence_matches)):].strip()
                claim_units.extend(s.strip() for s in sentence_matches if s.strip())
                if remainder:
                    claim_units.append(remainder)
            else:
                claim_units.append(line)

        if not claim_units:
            return len(marker_pattern.findall(answer_text)) > 0

        for unit in claim_units:
            words = re.sub(r"\[\d+\]", "", unit).split()
            if len(words) <= 2:
                continue  # Skip very short connective clauses

            marker_indices = [int(m) for m in marker_pattern.findall(unit)]
            if marker_indices and (
                evidence_chunks is None
                or self._citations_supported_by_evidence(
                    unit, marker_indices, citations, evidence_chunks
                )
            ):
                continue

            return False  # Found an uncited or unsupported claim/bullet

        return True

    def _citations_supported_by_evidence(
        self,
        sentence: str,
        marker_indices: list[int],
        citations: list[CitationDTO],
        evidence_chunks: list[RankedEvidenceDTO],
    ) -> bool:
        citation_indices = {citation.citation_index for citation in citations}
        has_supporting_evidence = False

        for idx in marker_indices:
            if idx not in citation_indices:
                return False
            chunk_pos = idx - 1
            if chunk_pos < 0 or chunk_pos >= len(evidence_chunks):
                return False

            chunk_item = evidence_chunks[chunk_pos]
            content = chunk_item.content if hasattr(chunk_item, "content") else chunk_item.get("content", "")
            if not str(content).strip():
                return False
            if self._evidence_supports_claim(sentence, str(content)):
                has_supporting_evidence = True

        return has_supporting_evidence

    _NEGATION_TERMS = frozenset({
        "not", "no", "never", "neither", "nor", "without", "cannot",
        "can't", "won't", "don't", "didn't", "doesn't", "isn't", "aren't",
        "wasn't", "weren't", "hasn't", "haven't", "hadn't", "shouldn't",
        "wouldn't", "couldn't", "false", "denied", "prohibited", "excluded",
        "disallowed", "unavailable", "none",
    })

    def _has_negation(self, text: str) -> bool:
        tokens = set(re.findall(r"\b[a-z]+(?:'[a-z]+)?\b", text.lower()))
        return bool(tokens & self._NEGATION_TERMS)

    def _extract_numbers(self, text: str) -> set[str]:
        cleaned = re.sub(r"\[\d+\]", " ", text)
        return set(re.findall(r"\b\d+(?:\.\d+)?%?\b", cleaned))

    _ANTONYM_PAIRS: tuple[tuple[str, str], ...] = (
        ("increase", "decrease"),
        ("increased", "decreased"),
        ("allow", "prohibit"),
        ("allowed", "prohibited"),
        ("enable", "disable"),
        ("enabled", "disabled"),
        ("include", "exclude"),
        ("included", "excluded"),
        ("approve", "reject"),
        ("approved", "rejected"),
        ("require", "optional"),
        ("required", "optional"),
        ("pass", "fail"),
        ("passed", "failed"),
        ("valid", "invalid"),
        ("true", "false"),
    )

    def _has_antonym_conflict(self, sentence: str, evidence: str) -> bool:
        s_tokens = set(re.findall(r"\b[a-z]+\b", sentence.lower()))
        e_tokens = set(re.findall(r"\b[a-z]+\b", evidence.lower()))
        for a, b in self._ANTONYM_PAIRS:
            if (a in s_tokens and b in e_tokens and a not in e_tokens) or (
                b in s_tokens and a in e_tokens and b not in e_tokens
            ):
                return True
        return False

    def _evidence_supports_claim(self, sentence: str, evidence: str) -> bool:
        claim_terms = self._meaningful_terms(sentence)
        if not claim_terms:
            return False

        evidence_terms = self._meaningful_terms(evidence)
        if not evidence_terms:
            return False

        # Negation polarity check: reject direct polarity flips against cited evidence
        if self._has_negation(sentence) != self._has_negation(evidence):
            return False

        # Antonym polarity check: reject direct antonym flips (e.g. increased vs decreased)
        if self._has_antonym_conflict(sentence, evidence):
            return False

        # Numeric consistency check: specific figures asserted in the claim must appear in evidence
        claim_numbers = self._extract_numbers(sentence)
        if claim_numbers and not claim_numbers.issubset(self._extract_numbers(evidence)):
            return False

        overlap = claim_terms & evidence_terms
        coverage = len(overlap) / len(claim_terms)
        return coverage >= 0.55 or claim_terms.issubset(evidence_terms)

    def _meaningful_terms(self, text: str) -> set[str]:
        text = re.sub(r"\[\d+\]", " ", text.lower())
        raw_terms = re.findall(r"\b[a-z0-9][a-z0-9-]*\b", text)
        terms: set[str] = set()
        for term in raw_terms:
            normalized = self._normalize_term(term)
            if normalized and normalized not in _STOPWORDS:
                terms.add(normalized)
        return terms

    def _normalize_term(self, term: str) -> str:
        if len(term) > 4 and term.endswith("ies"):
            return f"{term[:-3]}y"
        if len(term) > 3 and term.endswith("s"):
            return term[:-1]
        return term
