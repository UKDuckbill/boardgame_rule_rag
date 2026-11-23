export interface PdfWorkerCheckResult {
  ok: boolean;
  workerPath: string;
  size?: number;
  reason?: string;
}

export function verifyPdfWorkerFile(frontendRoot?: string): PdfWorkerCheckResult;
