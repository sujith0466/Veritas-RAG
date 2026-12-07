import fs from 'fs';
import path from 'path';
import JSZip from 'jszip';

export interface SeedInfo {
  ws_a1_id: string;
  ws_a2_id: string;
  ws_b_id: string;
  owner_a_email: string;
  member_a_email: string;
  owner_b_email: string;
  password: string;
}

export function getSeedInfo(): SeedInfo {
  const raw = process.env.E2E_SEED_JSON;
  if (!raw) {
    throw new Error('E2E_SEED_JSON env var is required for isolated E2E tests.');
  }
  return JSON.parse(raw) as SeedInfo;
}

/** Build a minimal valid PDF containing multiple lines and verifiable text. */
export function buildSyntheticPdfBuffer(lines: string[]): Buffer {
  const escaped = lines.map((ln) => ln.replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)'));
  const textOps = escaped.map((ln, idx) => `${idx === 0 ? '' : '0 -16 Td '} (${ln}) Tj`).join('\n');
  const streamContent = `BT\n/F1 12 Tf\n72 720 Td\n${textOps}\nET\n`;

  const objects: string[] = [
    '1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n',
    '2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n',
    '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n',
    `4 0 obj\n<< /Length ${Buffer.byteLength(streamContent, 'utf8')} >>\nstream\n${streamContent}endstream\nendobj\n`,
    '5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n',
  ];

  let pdf = '%PDF-1.4\n';
  const offsets: number[] = [0];
  for (const obj of objects) {
    offsets.push(Buffer.byteLength(pdf, 'utf8'));
    pdf += obj;
  }
  const xrefStart = Buffer.byteLength(pdf, 'utf8');
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i <= objects.length; i++) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`;
  return Buffer.from(pdf, 'utf8');
}

/** Build a minimal valid OpenXML .docx archive containing headings, paragraphs, and a table. */
export async function buildSyntheticDocxBuffer(): Promise<Buffer> {
  const zip = new JSZip();
  zip.file(
    '[Content_Types].xml',
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>`
  );
  zip.file(
    '_rels/.rels',
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>`
  );
  zip.file(
    'word/styles.xml',
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="Heading 1"/></w:style>
</w:styles>`
  );
  zip.file(
    'word/document.xml',
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Veritas DOCX Architecture</w:t></w:r></w:p>
    <w:p><w:r><w:t>This synthetic DOCX validates heading, paragraph, and table interleaving during E2E ingestion.</w:t></w:r></w:p>
    <w:tbl>
      <w:tr><w:tc><w:p><w:r><w:t>Component</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Role</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>Qdrant</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Vector Index</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
    <w:p><w:r><w:t>Closing DOCX verification paragraph with deterministic policy token docx_e2e_ok_77.</w:t></w:r></w:p>
  </w:body>
</w:document>`
  );
  return await zip.generateAsync({ type: 'nodebuffer' });
}

export async function createSyntheticCorpus(dir: string): Promise<Record<string, string>> {
  fs.mkdirSync(dir, { recursive: true });

  const mdRows = Array.from({ length: 24 }, (_, i) => `| SVC_${i} | ACTIVE | Quota limit ${100 + i} req/min for tier ${i % 3} |`).join('\n');
  const mdPath = path.join(dir, 'e2e_policy.md');
  fs.writeFileSync(
    mdPath,
    `# Veritas E2E Policy\n\n## Core Compliance\n\nVeritas RAG enforces strict tenant isolation and deterministic chunking.\n\n## Service Quotas\n\n| Service | Status | Policy |\n| --- | --- | --- |\n${mdRows}\n`,
    'utf8'
  );

  const csvPath = path.join(dir, 'e2e_matrix.csv');
  fs.writeFileSync(
    csvPath,
    `id,service,notes\n1,AuthService,"Line one\nLine two quoted cell"\n2,ChunkService,"Token budget 220\nverified"\n3,VectorService,"Qdrant isolation"\n`,
    'utf8'
  );

  const pyPath = path.join(dir, 'e2e_sample.py');
  fs.writeFileSync(
    pyPath,
    `def compute_tenant_score(count: int) -> int:\n    """Deterministic synthetic Python function for E2E code chunking."""\n    return count * 2\n\n\nclass TenantPolicyEngine:\n    def validate(self, role: str) -> bool:\n        return role in ("OWNER", "ADMIN", "MEMBER")\n`,
    'utf8'
  );

  const pdfPath = path.join(dir, 'e2e_brief.pdf');
  fs.writeFileSync(
    pdfPath,
    buildSyntheticPdfBuffer([
      'Veritas RAG E2E PDF Specification',
      'Policy requirement pdf_e2e_token_42 mandates strict RLS.',
      'All tenant chunks preserve page_numbers provenance across boundaries.',
      'Every uploaded document passes extension validation, magic byte inspection,',
      'text extraction, normalization, token-safe semantic chunking, vector indexing,',
      'and hybrid Qdrant retrieval with deterministic workspace filtering.',
      'Cross-tenant access is strictly denied at both PostgreSQL RLS and API layers.',
      'This synthetic PDF contains over sixty words to verify native PDF extraction',
      'without triggering scanned-document OCR fallback during automated E2E runs.',
    ])
  );

  const docxPath = path.join(dir, 'e2e_arch.docx');
  fs.writeFileSync(docxPath, await buildSyntheticDocxBuffer());

  const emptyPath = path.join(dir, 'e2e_empty.txt');
  fs.writeFileSync(emptyPath, '   \n\t  ', 'utf8');

  const invalidDocPath = path.join(dir, 'e2e_legacy.doc');
  fs.writeFileSync(invalidDocPath, 'legacy binary doc placeholder', 'utf8');

  return { mdPath, csvPath, pyPath, pdfPath, docxPath, emptyPath, invalidDocPath };
}
