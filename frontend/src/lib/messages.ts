import type { Locale } from "../types/recipe.ts";
import type { SkillLevel } from "../types/qa.ts";

/**
 * UI message dictionary (app chrome only — game terminology lives in each recipe's glossary).
 * Add a key to `ko` first; `en` is typed against it so a missing translation fails type-check.
 * Placeholders use `{name}` and are filled by `t()`.
 */
const ko = {
  skill: {
    mastered: "마스터",
    played: "해봄",
    masteredHint: "비유 기준으로 먼저 써요",
    playedHint: "비교에 함께 써요",
    selected: "{level} 선택됨",
    registeredIn: "{level}에 등록됨",
    clickToAdd: "눌러서 추가",
  },
  onboarding: {
    title: "해본 게임",
    description:
      '새 게임을 설명할 때 "마스터"한 게임을 먼저 비교 기준으로 쓰고, "해봄" 게임도 함께 써요.',
    close: "닫기",
  },
  home: {
    brand: "룰 어시스턴트",
    heroLine1: "어떤 게임을",
    heroLine2: "배워볼까요?",
    searchPlaceholder: "게임 이름 검색",
    searchAria: "보드게임 검색",
    uploadHelperPrefix: "찾는 게임이 없나요?",
    uploadLink: "룰북 PDF 올리기",
    uploadWaitNote: "보통 5분 안팎이면 설명을 만들어 드려요.",
    back: "뒤로",
    clearSearch: "검색어 지우기",
    playerRange: "{min}–{max}인",
    weightLabel: "난이도 {weight}",
    notFoundPrompt: "찾는 게임이 아닌가요?",
    notFoundUploadDesc: "룰북을 올리면 설명을 새로 만들어요.",
    noMatchesTitle: "일치하는 게임을 아직 찾지 못했어요.",
    whereToFindRulebook: "룰북 찾는 곳",
    myPageAria: "마이페이지",
  },
  upload: {
    sheetTitle: "이 룰북으로 설명을 만들까요?",
    selectPdfFirst: "룰북 PDF 파일을 선택해 주세요.",
    changeFile: "바꾸기",
    pickFile: "PDF 선택",
    gameNameLabel: "게임 이름",
    gameNameOptional: "(선택)",
    gameNamePlaceholder: "알면 적어 주세요. 더 정확해져요",
    localPrivacyNote: "이미 있는 게임 같으면 먼저 확인을 물어봐요. 룰북 파일은 이 기기에만 저장돼요.",
    quotaLine: "오늘 업로드 {used} / {limit}회",
    loginRequiredUpload: "룰북 PDF로 새 설명을 만들려면 구글 로그인이 필요해요.",
    startBuild: "설명 만들기 · 보통 5분 안팎",
    retryOtherFile: "다른 파일 올리기",
    retrySame: "다시 시도",
    failRefundNotice: "실패한 요청은 오늘 업로드 횟수에서 빼지 않아요",
    duplicateTitle: "이미 있는 게임 같아요",
    duplicateDesc: "같은 게임이면 기다리지 않고 바로 열어요. 업로드 횟수에서도 빼지 않아요.",
    openExisting: "네, 같은 게임이에요 · 바로 열기",
    createNewVariant: "다른 판본 · 확장이에요 · 새로 만들기",
    variantHint: "새로 만들면 기존 설명과 달라진 점만 만들어요",
    processingTitle: "설명 만들기 요청됨",
    queuePosition: "대기열 {pos}번째 · 처리 순서를 기다려요",
    processingNow: "설명을 만들고 있어요",
    etaMinutes: "약 {minutes}분",
    etaDefault: "약 5분",
    whileWaitingTitle: "기다리는 동안",
    whileWaiting1: "이 화면을 닫아도 계속 만들어요. 완성되면 알림으로 알려 드려요.",
    whileWaiting2: "마이페이지 › 내 룰북에서 진행 상황을 다시 볼 수 있어요.",
    whileWaiting3: "처리 중 같은 게임을 찾으면 먼저 물어봐요. 다른 판본 · 확장이면 계속 만들 수 있어요.",
    quotaFooter: "오늘 업로드 {used} / {limit}회 사용 · 자정에 초기화 · 실패하면 빼지 않아요",
    notifyWhenDone: "완성되면 알림 받기",
    notifyHint: "켜면 브라우저가 알림 허용을 물어요",
    browseOtherGames: "다른 게임 둘러보기",
    privacyFooter: "PDF는 이 기기에 남고, 설명을 만드는 동안에만 서버로 보내요",
    stageReceipt: "접수",
    stageText: "텍스트",
    stageComponents: "구성물",
    stageChapters: "챕터",
    stageVerify: "검증",
  },
} as const;

type Widen<T> = { [K in keyof T]: T[K] extends string ? string : Widen<T[K]> };
type Messages = Widen<typeof ko>;

const en: Messages = {
  skill: {
    mastered: "Mastered",
    played: "Played",
    masteredHint: "Used first for comparisons",
    playedHint: "Also used for comparisons",
    selected: "{level} selected",
    registeredIn: "In {level}",
    clickToAdd: "Tap to add",
  },
  onboarding: {
    title: "Games you've played",
    description:
      'When explaining a new game, "Mastered" games are used first for comparisons, then "Played" games.',
    close: "Close",
  },
  home: {
    brand: "Rule Assistant",
    heroLine1: "Which game shall we",
    heroLine2: "learn today?",
    searchPlaceholder: "Search boardgame title",
    searchAria: "Search boardgames",
    uploadHelperPrefix: "Can't find your game?",
    uploadLink: "Upload Rulebook PDF",
    uploadWaitNote: "Usually ready in about 5 minutes.",
    back: "Back",
    clearSearch: "Clear search query",
    playerRange: "{min}–{max}P",
    weightLabel: "Weight {weight}",
    notFoundPrompt: "Not seeing your game?",
    notFoundUploadDesc: "Upload the rulebook PDF to generate a new guide.",
    noMatchesTitle: "No matching games in the catalog yet.",
    whereToFindRulebook: "Where to find rulebooks",
    myPageAria: "My Page",
  },
  upload: {
    sheetTitle: "Create a guide from this PDF?",
    selectPdfFirst: "Choose a rulebook PDF file.",
    changeFile: "Change",
    pickFile: "Choose PDF",
    gameNameLabel: "Game title",
    gameNameOptional: "(Optional)",
    gameNamePlaceholder: "Helps match editions more accurately",
    localPrivacyNote: "We check for existing games first. Your PDF stays on this device.",
    quotaLine: "Uploads today {used} / {limit}",
    loginRequiredUpload: "Sign in with Google to generate guides from new PDFs.",
    startBuild: "Build Guide · ~5 min",
    retryOtherFile: "Upload another file",
    retrySame: "Try again",
    failRefundNotice: "Failed uploads do not count against your daily quota.",
    duplicateTitle: "Looks like we already have this game",
    duplicateDesc: "If it's the same game, open it instantly with zero wait and 0 quota used.",
    openExisting: "Yes, open existing guide",
    createNewVariant: "Different edition / expansion · Create new",
    variantHint: "Creates only what differs from the base edition",
    processingTitle: "Guide Requested",
    queuePosition: "Queue #{pos} · Waiting in line",
    processingNow: "Generating your guide",
    etaMinutes: "~{minutes} min",
    etaDefault: "~5 min",
    whileWaitingTitle: "While you wait",
    whileWaiting1: "You can close this screen; we'll notify you when ready.",
    whileWaiting2: "Track progress anytime in My Page › My Rulebooks.",
    whileWaiting3: "If it matches an existing game, you can switch or continue as a new edition.",
    quotaFooter: "Uploads today {used} / {limit} · Resets midnight KST · Failures refunded",
    notifyWhenDone: "Notify when ready",
    notifyHint: "Browser will request notification permission",
    browseOtherGames: "Browse other games",
    privacyFooter: "PDF stays on this device; only parsed temporarily during generation",
    stageReceipt: "Queued",
    stageText: "Text",
    stageComponents: "Pieces",
    stageChapters: "Chapters",
    stageVerify: "Verify",
  },
};

const dictionaries: Record<Locale, Messages> = { ko, en };

type Join<K, P> = K extends string ? (P extends string ? `${K}.${P}` : never) : never;
type Paths<T> = {
  [K in keyof T]: T[K] extends string ? K & string : Join<K, Paths<T[K]>>;
}[keyof T];
export type MessageKey = Paths<Messages>;

export function t(
  locale: Locale,
  key: MessageKey,
  vars: Record<string, string | number> = {},
): string {
  const dict = dictionaries[locale] ?? dictionaries.ko;
  const raw = key
    .split(".")
    .reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], dict);
  const text = typeof raw === "string" ? raw : key;
  return text.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  );
}

export function skillLabel(level: SkillLevel, locale: Locale): string {
  return t(locale, level === "mastered" ? "skill.mastered" : "skill.played");
}
