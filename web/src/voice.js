// Speech in and out with the browser's own Web Speech API: no extra service and no key.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

export const canListen = Boolean(Recognition);

const PROBLEMS = {
  "not-allowed": "The microphone is blocked. Allow it for this site, or type instead.",
  "service-not-allowed": "This browser has voice input turned off. Type instead.",
  "audio-capture": "No microphone was found.",
  "no-speech": "I didn't hear anything. Try again.",
  network: "Voice input needs an internet connection.",
};

/** Listen for one sentence. onText gets the words heard so far. Returns a function that stops listening. */
export function listen({ onText, onError, onEnd }) {
  const mic = new Recognition();
  mic.lang = "en-IN"; // Indian English, which also copes with most Hinglish
  mic.interimResults = true;
  mic.onresult = (e) => onText(Array.from(e.results, (r) => r[0].transcript).join(""));
  mic.onerror = (e) => e.error !== "aborted" && onError(PROBLEMS[e.error] ?? "Voice input stopped. Try again.");
  mic.onend = onEnd;
  mic.start();
  return () => mic.abort();
}

/** The reply as it should sound: no markup, no order id, money and time in words. */
export function forSpeech(text) {
  return text
    .replace(/\*\*/g, "")
    .replace(/\s*Order id \S+?\.(?=\s|$)/i, "")
    .replace(/₹\s?(\d+(?:,\d+)*)/g, "$1 rupees")
    .replace(/(\d+) x /g, "$1 ")
    .replace(/\bmin\b/g, "minutes")
    .trim();
}

export function quiet() {
  window.speechSynthesis?.cancel();
}

export function speak(text) {
  if (!window.speechSynthesis) return;
  quiet();
  // One sentence at a time: some browsers cut off a long utterance partway.
  for (const sentence of forSpeech(text).split(/(?<=[.?!])\s+/).filter(Boolean)) {
    const say = new SpeechSynthesisUtterance(sentence);
    say.lang = "en-IN";
    window.speechSynthesis.speak(say);
  }
}
