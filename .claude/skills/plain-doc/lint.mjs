#!/usr/bin/env node
// plain-doc lint — 외부 전달 문서 발행 전 검사기 (사람이 읽는 산출물 전용)
//   1) 내부 식별자/경로 유출 (ERROR — 외부 반출 금지)
//   2) em dash / AI 버즈워드 (WARN — im-not-ai 톤)
// 사용: node lint.mjs <file> [--strict] [--profile=external|github]
// profile: external(기본, 남에게 전달) · github(저장소 PR·이슈 코멘트 — 소스 트리 경로는 정상 표기라 제외)
// 종료코드: ERROR>0 → 1 · --strict 면 WARN>0 도 1 · 그 외 0
// 주의: 사람-검토 보조 도구다. 통과 ≠ 반출 승인. 특히 한국어 AI 티는 여기서 못 잡으니 육안 확인.

import { readFileSync } from 'node:fs';

const args = process.argv.slice(2);
const USAGE = `usage: node lint.mjs <file> [--strict] [--profile=external|github]

  ERROR: 내부 경로·식별자 유출 (로컬 절대 경로, .claude/ 경로, 메모리 슬러그, IP, 내부 호스트)
  WARN : em dash, 소스 트리 경로, 귀속·단정 표현, AI 버즈워드
  exit : ERROR>0 → 1 · --strict 면 WARN>0 도 1 · 그 외 0

Examples:
  node .claude/skills/plain-doc/lint.mjs .claude/out/plain-doc/guide-intro/2026-11-27-guide-intro.md
  node .claude/skills/plain-doc/lint.mjs reply.md --profile=github`;
if (args.includes('--help') || args.includes('-h')) {
  console.log(USAGE);
  process.exit(0);
}
const file = args.find((a) => !a.startsWith('--'));
const strict = args.includes('--strict');
const profile = (args.find((a) => a.startsWith('--profile=')) || '').split('=')[1] || 'external';
if (!file) {
  console.error(USAGE);
  process.exit(2);
}
const text = readFileSync(file, 'utf8');
const lines = text.split(/\r?\n/);

// ERROR: 두말할 것 없이 내부 전용 — 외부 문서에 있으면 반출 금지
const ERR = [
  { re: /\/Users\/\S*/g,                            what: '로컬 절대 경로' },
  { re: /(?:~\/)?\.claude\/\S*/g,                   what: '.claude 내부 경로' },
  { re: /\b(?:feedback|project|reference)_[a-z0-9_]{4,}/g, what: '메모리 슬러그' },
  { re: /\b(?:\d{1,3}\.){3}\d{1,3}\b/g,             what: '내부 IP' },
  { re: /[a-z0-9-]+\.(?:internal|local)\b/gi,       what: '내부 호스트명' },
];

// WARN: 맥락에 따라 허용될 수 있으나 사람이 한 번 봐야 함
const WARN = [
  { re: /—/g,                                       what: 'em dash (하이픈/괄호로)' },
  { re: /(?:backend\/app\/|frontend\/(?:app|src|components|lib)\/)\S*/g, what: '소스 트리 경로(검토)', github: false },
  // 모드 C: 상대 문서 인용·귀속 — 기계로는 진위를 못 보므로 육안 대조를 강제한다
  { re: /(?:적어|알려|말씀해|보내)\s*주(?:셨|신)/g,     what: '외부 귀속 표현(그 문장을 정말 상대가 썼는지 원문 대조)' },
  { re: /전량|정확히 일치|소수점까지|전수 (?:일치|동일)/g, what: '단정 수치(모수·범위 확인 후에만)' },
];

// WARN(buzz): AI 티 단어/구 — im-not-ai. 영어 문서에서만 유효(한국어는 육안).
const BUZZ = [
  'delve', 'delved', 'delving', 'leverage', 'leveraging', 'tapestry', 'seamless',
  'seamlessly', 'robust', 'comprehensive', 'elevate', 'unlock', 'realm', 'testament',
  'moreover', 'furthermore', 'notably', 'crucially', 'cutting-edge', 'game-changer',
  'boasts', 'streamline', 'empower', 'holistic', 'synergy', 'paradigm', 'utilize',
  'it is worth noting', 'a testament to', 'in the realm of', 'navigate the complexities',
].map((w) => ({ re: new RegExp('\\b' + w.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&') + '\\b', 'gi'), what: `AI 버즈워드 "${w}"` }));

const findings = { ERROR: [], WARN: [] };
const scan = (rules, sev) => {
  lines.forEach((line, i) => {
    for (const { re, what } of rules) {
      re.lastIndex = 0;
      let m;
      while ((m = re.exec(line)) !== null) {
        findings[sev].push({ line: i + 1, what, hit: m[0] });
        if (m.index === re.lastIndex) re.lastIndex++; // zero-width 방지
      }
    }
  });
};
const forProfile = (rules) => (profile === 'github' ? rules.filter((r) => r.github !== false) : rules);
scan(forProfile(ERR), 'ERROR');
scan(forProfile(WARN), 'WARN');
scan(BUZZ, 'WARN');

// 같은 줄·같은 토큰이 이미 ERROR 로 잡혔으면 WARN 중복 표시 제거
const errKeys = new Set(findings.ERROR.map((f) => `${f.line}:${f.hit}`));
findings.WARN = findings.WARN.filter((f) => !errKeys.has(`${f.line}:${f.hit}`));

const print = (sev) => {
  for (const f of findings[sev]) {
    console.log(`  L${f.line}\t[${sev}]\t${f.what}: "${f.hit}"`);
  }
};
console.log(`\nplain-doc lint: ${file}`);
if (findings.ERROR.length) { console.log('\n[ERROR] 내부 경로·식별자 유출 — 전달 전 반드시 제거:'); print('ERROR'); }
if (findings.WARN.length)  { console.log('\n[WARN]  검토 대상 (em dash · 소스 경로 · AI 버즈워드):'); print('WARN'); }

const e = findings.ERROR.length, w = findings.WARN.length;
console.log(`\n요약: ERROR ${e} · WARN ${w}`);
if (e === 0 && w === 0) console.log('통과. (단, 한국어 AI 티·본문 altitude 는 육안 확인)');

process.exit(e > 0 || (strict && w > 0) ? 1 : 0);
