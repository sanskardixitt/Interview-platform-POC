// Same metrics as app/voice/compare.py, client-side so typing a reference updates instantly.

export const words = (text: string) => (text || "").toLowerCase().match(/[a-z0-9]+(?:'[a-z]+)?/g) ?? [];

/** Word error rate of `hyp` against `ref` (0 = perfect). null when the reference is empty. */
export function wer(ref: string, hyp: string): number | null {
  const r = words(ref);
  const h = words(hyp);
  if (!r.length) return null;
  let prev = Array.from({ length: h.length + 1 }, (_, j) => j);
  for (let i = 1; i <= r.length; i++) {
    const cur = [i, ...new Array(h.length).fill(0)];
    for (let j = 1; j <= h.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r[i - 1] === h[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[h.length] / r.length;
}

/** 1 - mean symmetric WER against every other transcript. */
export function agreement(texts: string[]): (number | null)[] {
  return texts.map((a, i) => {
    const scores: number[] = [];
    texts.forEach((b, j) => {
      if (i === j || !words(a).length || !words(b).length) return;
      const pair = [wer(a, b), wer(b, a)].filter((x): x is number => x !== null);
      if (pair.length) scores.push(pair.reduce((s, x) => s + x, 0) / pair.length);
    });
    return scores.length ? Math.max(0, 1 - scores.reduce((s, x) => s + x, 0) / scores.length) : null;
  });
}

/** Mark each word of `text` that is not part of the longest common word sequence with `base`. */
export function diffAgainst(base: string, text: string): { word: string; changed: boolean }[] {
  const tokens = (text || "").split(/(\s+)/).filter(Boolean);
  const plain = tokens.map((t) => (t.trim() ? (t.toLowerCase().match(/[a-z0-9']+/g) ?? [""]).join("") : null));
  const b = words(base);
  const t = plain.filter((x): x is string => x !== null);
  const dp = Array.from({ length: t.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = t.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--) dp[i][j] = t[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const keep = new Set<number>();
  let i = 0;
  let j = 0;
  while (i < t.length && j < b.length) {
    if (t[i] === b[j]) {
      keep.add(i);
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) i++;
    else j++;
  }
  let w = -1;
  return tokens.map((tok, k) => {
    if (plain[k] === null) return { word: tok, changed: false };
    w++;
    return { word: tok, changed: !keep.has(w) };
  });
}
