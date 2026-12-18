"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type TouchEvent } from "react";
import io, { Socket } from "socket.io-client";
import { Box, Button, Chip, CircularProgress, MenuItem, Select, TextField, Typography } from "@mui/material";

type Language = "en" | "ko" | "ja" | "zh";
type Status = "idle" | "queued" | "active" | "done" | "aborted" | "error";
type Channel = {
  channel_index: number;
  has_detection: boolean;
  image_base64: string;
  detections: { label_name: string; confidence: number; roi: number[] }[];
};
type LayoutChannel = { channel_index: number; roi: [number, number, number, number] };
type LayoutMetadata = { canvas: { width: number; height: number }; channels: LayoutChannel[] };
type Result = {
  channelIndex: number;
  image: string;
  text: string;
  status: Status;
  verdict?: "yes" | "no" | null;
  startedAt?: number;
  endedAt?: number;
  error?: string | null;
};
// The gateway owns the batch; this is its state as last received (snapshot plus seq-ordered events).
type BatchState = {
  seq: number;
  generationId: string;
  question: string;
  status: "idle" | "running" | "finished" | "aborted";
  total: number;
  tps: number;
  results: Record<number, Result>;
  // Auto mode runs on the gateway; tabs only show and switch it.
  auto: boolean;
};
const EMPTY_BATCH: BatchState = { seq: 0, generationId: "", question: "", status: "idle", total: 0, tps: 0, results: {}, auto: true };
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type BatchEvent = Record<string, any>;

const COLORS = {
  bg: "#11161F",
  panel: "#1B222D",
  panel2: "#232C38",
  border: "rgba(148, 163, 184, .24)",
  text: "#F5F8FC",
  muted: "#A8B4C3",
  blue: "#2F80ED",
  cyan: "#4CC9F0",
  green: "#4ADE80",
  yellow: "#FACC15",
  red: "#FF5C5C",
};
const LIVE_QUESTION_KEY = "aries-multi-vlm-live-question";
// The touch screen picks the language; the monitoring tab follows it through storage events.
const LANGUAGE_KEY = "aries-multi-vlm-language";
const LANGUAGES: Language[] = ["en", "ko", "ja", "zh"];
const LANGUAGE_NAMES: Record<Language, string> = { en: "EN", ko: "한국어", ja: "日本語", zh: "中文" };
// Without an acknowledgement by then (or when the socket dropped first) batch:ask is sent again with the
// same generation_id; the gateway never runs an id twice.
const BATCH_ASK_ACK_TIMEOUT_MS = 30000;
const BATCH_ASK_ATTEMPTS = 3;
// Auto mode (on the gateway) asks these many presets in turn.
const AUTO_PRESET_COUNT = 6;

function isLanguage(value: unknown): value is Language {
  return typeof value === "string" && (LANGUAGES as string[]).includes(value);
}

function storedLanguage(): Language {
  try {
    const value = window.localStorage.getItem(LANGUAGE_KEY);
    return isLanguage(value) ? value : "en";
  } catch {
    return "en";
  }
}

type Texts = {
  noPeople: string; autoMode: string; stopRequest: string; servicesWaiting: string; languageLabel: string;
  sidebarTitle: string; sidebarSubtitle: string; areas: string[];
  heading: string; instruction: string; requestTab: string; placeholder: string;
  monitorPlaceholder: string; zones: string[];
};

const LABELS: Record<Language, Texts> = {
  en: {
    noPeople: "No people detected — waiting for the next question", autoMode: "Auto mode", stopRequest: "Stop request",
    servicesWaiting: "Waiting for Vision and VLM services…", languageLabel: "Language",
    sidebarTitle: "VLM Output", sidebarSubtitle: "Explore Results\nAcross 40 Channels",
    areas: ["Booth Area", "Lounge Area", "Public Area", "Office Area", "Booth Area"],
    heading: "Who are you looking for?", instruction: "Press the preset button and try asking various questions.",
    requestTab: "Start a New Request", placeholder: "Please enter your request.",
    monitorPlaceholder: "Experience Multi-VLM.", zones: ["User Zone", "Information", "Product Zone", "Demo Zone"],
  },
  ko: {
    noPeople: "감지된 사람이 없습니다 — 다음 질문을 기다리는 중", autoMode: "자동 모드", stopRequest: "요청 중지",
    servicesWaiting: "Vision 및 VLM 서비스를 기다리는 중…", languageLabel: "언어",
    sidebarTitle: "VLM 결과", sidebarSubtitle: "40개 채널의\n분석 결과를 살펴보세요",
    areas: ["부스 구역", "라운지 구역", "공용 구역", "오피스 구역", "부스 구역"],
    heading: "누구를 찾고 계신가요?", instruction: "프리셋 버튼을 누르고 다양한 질문을 해보세요.",
    requestTab: "새 요청 시작", placeholder: "요청을 입력하세요.",
    monitorPlaceholder: "Multi-VLM을 체험해 보세요.", zones: ["사용자 존", "안내", "제품 존", "데모 존"],
  },
  ja: {
    noPeople: "人物が検出されません — 次の質問を待っています", autoMode: "自動モード", stopRequest: "リクエストを停止",
    servicesWaiting: "VisionとVLMサービスを待っています…", languageLabel: "言語",
    sidebarTitle: "VLM出力", sidebarSubtitle: "40チャンネルの\n結果を確認",
    areas: ["ブースエリア", "ラウンジエリア", "パブリックエリア", "オフィスエリア", "ブースエリア"],
    heading: "誰をお探しですか？", instruction: "プリセットボタンを押して、いろいろな質問をしてみてください。",
    requestTab: "新しいリクエスト", placeholder: "リクエストを入力してください。",
    monitorPlaceholder: "Multi-VLMを体験してください。", zones: ["ユーザーゾーン", "インフォメーション", "製品ゾーン", "デモゾーン"],
  },
  zh: {
    noPeople: "未检测到人物 — 等待下一个问题", autoMode: "自动模式", stopRequest: "停止请求",
    servicesWaiting: "正在等待 Vision 和 VLM 服务…", languageLabel: "语言",
    sidebarTitle: "VLM 输出", sidebarSubtitle: "浏览 40 个通道的\n分析结果",
    areas: ["展位区", "休息区", "公共区", "办公区", "展位区"],
    heading: "您在找谁？", instruction: "点击预设按钮，试着提出各种问题。",
    requestTab: "发起新请求", placeholder: "请输入您的请求。",
    monitorPlaceholder: "体验 Multi-VLM。", zones: ["用户区", "信息区", "产品区", "演示区"],
  },
};

function gatewayBaseUrl() {
  return process.env.NEXT_PUBLIC_SERVICE_BASE_URL === "same-origin"
    ? window.location.origin
    : `${window.location.protocol}//${window.location.hostname}:5000`;
}

// The gateway takes each batch's frames from the vision service and serves them; a card shows the
// frame its channel was asked about.
function frameUrl(path?: string) {
  return path ? `${gatewayBaseUrl()}${path}` : "";
}

function visionBaseUrl() {
  return process.env.NEXT_PUBLIC_SERVICE_BASE_URL === "same-origin"
    ? window.location.origin
    : `${window.location.protocol}//${window.location.hostname}:${process.env.NEXT_PUBLIC_VISION_PORT || "18081"}`;
}

function requestId() {
  if (typeof globalThis.crypto?.randomUUID === "function") return globalThis.crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}

function snapshotBatch(snapshot: BatchEvent): BatchState {
  const results: Record<number, Result> = {};
  for (const [key, channel] of Object.entries((snapshot.channels || {}) as Record<string, BatchEvent>)) {
    const channelIndex = Number(key);
    results[channelIndex] = {
      channelIndex, image: frameUrl(channel.image_url), text: channel.text || "", status: channel.status || "queued",
      verdict: channel.verdict === "yes" || channel.verdict === "no" ? channel.verdict : null, error: channel.error,
    };
  }
  return {
    seq: Number(snapshot.seq) || 0, generationId: snapshot.generation_id || "", question: snapshot.question || "",
    status: snapshot.status || "idle", total: Number(snapshot.total) || 0, tps: Number(snapshot.tps) || 0, results,
    auto: Boolean(snapshot.auto?.enabled),
  };
}

const BATCH_EVENTS = ["batch:start", "channel:start", "channel:token", "channel:end", "batch:throughput", "batch:end", "auto:state"];

function applyBatchEvent(batch: BatchState, name: string, event: BatchEvent): BatchState {
  const seq = Number(event.seq);
  if (name === "batch:start") {
    const indexes: number[] = Array.isArray(event.channel_indexes) ? event.channel_indexes.map(Number) : [];
    return {
      seq, generationId: event.generation_id, question: event.question || "", status: "running", total: Number(event.total) || 0, tps: 0,
      results: Object.fromEntries(indexes.map((channelIndex) => [channelIndex, { channelIndex, image: "", text: "", status: "queued" as Status }])),
      auto: event.auto ? Boolean(event.auto.enabled) : batch.auto,
    };
  }
  if (name === "auto:state") return { ...batch, seq, auto: Boolean(event.enabled) };
  // The gateway drops events of a batch that already ended; never let one land on the current cards.
  if (event.generation_id !== batch.generationId) return { ...batch, seq };
  if (name === "batch:throughput") return { ...batch, seq, tps: Number(event.tps) || 0 };
  if (name === "batch:end") {
    // Channels never submitted (stopped early) end with the batch, as on the gateway.
    const results = Object.fromEntries(Object.entries(batch.results).map(([key, result]) => [key,
      result.status === "queued" || result.status === "active" ? { ...result, status: "aborted" as Status } : result]));
    return { ...batch, seq, status: event.aborted ? "aborted" : "finished", results };
  }
  const channelIndex = Number(event.channel_index);
  const old = batch.results[channelIndex] || { channelIndex, image: "", text: "", status: "queued" as Status };
  let result: Result = old;
  if (name === "channel:start") result = { ...old, image: frameUrl(event.image_url), text: "", status: "active", startedAt: Date.now() };
  if (name === "channel:token") result = { ...old, text: `${old.text}${event.token}`, status: "active" };
  if (name === "channel:end") {
    result = { ...old, status: event.error ? "error" : event.aborted ? "aborted" : "done", endedAt: Date.now(),
      verdict: event.verdict === "yes" || event.verdict === "no" ? event.verdict : null, error: event.error };
  }
  return { ...batch, seq, results: { ...batch.results, [channelIndex]: result } };
}

function ChannelCard({ result, large = false }: { result: Result; large?: boolean }) {
  // Streamed answers grow past the card, so keep the newest tokens in view
  // while the channel is still generating.
  const textRef = useRef<HTMLDivElement | null>(null);
  useLayoutEffect(() => {
    const node = textRef.current;
    if (!node) return;
    const scrollToLatest = () => { node.scrollTop = node.scrollHeight; };
    scrollToLatest();
    const observer = new ResizeObserver(scrollToLatest);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    return () => observer.disconnect();
  }, [result.text, result.status]);
  return (
      <Box className={`result-card${result.verdict === "yes" && result.status === "done" ? " yes-match" : ""}`} sx={{ minWidth: 0, height: "100%", display: "flex", flexDirection: "column", border: `${large ? 1 : 2}px solid ${result.status === "active" ? COLORS.blue : COLORS.border}`, borderRadius: large ? 8 : 1.5, overflow: "hidden", background: "#080B10" }}>
      <Box className="result-card-content" sx={{ minHeight: 0, flex: 1, display: "flex", flexDirection: "column", borderRadius: 8, overflow: "hidden" }}>
      <Box className="result-card-image" sx={{ position: "relative", height: large ? 161.5 : 44, flex: large ? "0 0 161.5px" : undefined, background: "#050608", borderBottom: `1px solid ${COLORS.border}`, borderRadius: 0 }}>
        {result.image && <img src={result.image} alt={`Cam.${Number.isFinite(result.channelIndex) ? result.channelIndex + 1 : "--"} VLM input`} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover" }} />}
        {result.channelIndex >= 0 && <Chip label={`Cam.${result.channelIndex + 1}`} size="small" sx={{ position: "absolute", left: 8, top: 11, bgcolor: result.verdict === "yes" && result.status === "done" ? COLORS.blue : "#3d3d3d", color: COLORS.text, fontWeight: 400, fontSize: 10, height: 16, minHeight: 16, borderRadius: 999, "& .MuiChip-label": { padding: "2px 10px" } }} />}
        {(result.status === "queued" || result.status === "active") && <CircularProgress className="result-status-loading" aria-label="Analyzing" size={16} thickness={5} />}
        {result.status === "done" && <span className="result-status result-status-done" aria-label="Complete">✓</span>}
      </Box>
      <div className="result-text-region">
        <Typography component="div" className="result-card-text" ref={textRef} sx={{ color: result.status === "error" ? COLORS.red : COLORS.text, fontSize: 14, lineHeight: 1.35, whiteSpace: "pre-wrap" }}>
          <div className="result-text-lines">{result.text || ""}</div>
        </Typography>
      </div>
      </Box>
    </Box>
  );
}

export default function Page({ initialMonitor = false }: { initialMonitor?: boolean }) {
  const [servicesReady, setServicesReady] = useState(false);
  const servicesReadyRef = useRef(false);
  useEffect(() => {
    let stopped = false;
    const check = async () => {
      const checks = await Promise.allSettled([`${gatewayBaseUrl()}/healthz`, `${visionBaseUrl()}/detections`].map(async url => {
        const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(2500) });
        if (!response.ok) throw new Error("Service unavailable");
        const body = await response.json();
        if (url.endsWith("/detections") && !body.channels?.length) throw new Error("Vision starting");
      }));
      if (!stopped) {
        servicesReadyRef.current = checks.every(check => check.status === "fulfilled");
        setServicesReady(servicesReadyRef.current);
      }
    };
    void check();
    const timer = setInterval(check, 3000);
    return () => { stopped = true; clearInterval(timer); };
  }, []);
  const socketRef = useRef<Socket | null>(null);
  const [batch, setBatchState] = useState<BatchState>(EMPTY_BATCH);
  const batchRef = useRef<BatchState>(EMPTY_BATCH);
  // The only batch state this tab owns: a request whose frames are loading or whose batch:ask is not
  // acknowledged yet. Everything else comes from the gateway.
  const [sending, setSendingState] = useState(false);
  const sendingRef = useRef<string | null>(null);
  const setSending = useCallback((generationId: string | null) => {
    sendingRef.current = generationId;
    setSendingState(generationId != null);
  }, []);
  const busy = () => batchRef.current.status === "running" || sendingRef.current != null;
  const pendingQuestionRef = useRef<string | null>(null);
  const [isMonitor, setIsMonitor] = useState(initialMonitor);
  const [language, setLanguageState] = useState<Language>(storedLanguage);
  const languageRef = useRef(language);
  const [channels, setChannels] = useState<Channel[]>([]);
  const [visionFps, setVisionFps] = useState(0);
  const [layout, setLayout] = useState<LayoutMetadata | null>(null);
  const [question, setQuestion] = useState("");
  const [notice, setNotice] = useState("");
  const [selectedChannel, setSelectedChannel] = useState(5);
  const [detailChannel, setDetailChannel] = useState<number | null>(null);
  const [pressedKey, setPressedKey] = useState("");
  const [metrics, setMetrics] = useState({ power: null as number | null, temperature: null as number | null });
  const [questions, setQuestions] = useState<string[]>([]);
  const questionsRef = useRef<string[]>([]);
  const texts = LABELS[language];
  const isMonitorRef = useRef(initialMonitor);

  const publishQuestion = useCallback((value: string) => {
    setQuestion(value);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(LIVE_QUESTION_KEY, value);
      window.dispatchEvent(new CustomEvent("aries-live-question", { detail: value }));
    }
  }, []);

  useEffect(() => {
    languageRef.current = language;
    document.documentElement.lang = language;
  }, [language]);

  // A question in the previous language would be answered in the new one, so drop the typed or
  // queued question and the old preset buttons until the new language's presets arrive.
  const setLanguage = useCallback((value: Language) => {
    if (value === languageRef.current) return;
    languageRef.current = value;
    pendingQuestionRef.current = null;
    setQuestions([]);
    setLanguageState(value);
    publishQuestion("");
    try { window.localStorage.setItem(LANGUAGE_KEY, value); } catch { /* storage may be blocked */ }
  }, [publishQuestion]);

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === LIVE_QUESTION_KEY) setQuestion(event.newValue ?? "");
      // Another tab switched language: drop this tab's queued question and old buttons too.
      if (event.key === LANGUAGE_KEY && isLanguage(event.newValue) && event.newValue !== languageRef.current) {
        languageRef.current = event.newValue;
        pendingQuestionRef.current = null;
        setQuestions([]);
        setLanguageState(event.newValue);
      }
    };
    const onLiveQuestion = (event: Event) => setQuestion((event as CustomEvent<string>).detail || "");
    window.addEventListener("storage", onStorage);
    window.addEventListener("aries-live-question", onLiveQuestion);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("aries-live-question", onLiveQuestion);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetch(`/questions/${language}.json`, { cache: "no-store" })
      .then((response) => response.json())
      .then((payload) => {
        if (!cancelled && Array.isArray(payload)) {
          setQuestions(payload.filter((item): item is string => typeof item === "string"));
        }
      })
      .catch(() => { if (!cancelled) setQuestions([]); });
    return () => { cancelled = true; };
  }, [language]);

  useEffect(() => {
    setIsMonitor(window.location.pathname.includes("monitoring"));
  }, []);

  useEffect(() => { isMonitorRef.current = isMonitor; }, [isMonitor]);
  useEffect(() => { questionsRef.current = questions; }, [questions]);

  const startBatch = useCallback((nextQuestion: string) => {
    if (!nextQuestion.trim()) return;
    const socket = socketRef.current;
    // Not now: the question waits for the batch, the services or the connection.
    if (!servicesReadyRef.current || busy() || !socket?.connected) {
      pendingQuestionRef.current = nextQuestion;
      if (socket && !socket.connected) setNotice("Connecting to the VLM service…");
      return;
    }
    publishQuestion(nextQuestion);
    const generationId = requestId();
    setSending(generationId);
    setNotice("");
    // The gateway takes the frames from the vision service and turns auto mode off for a visitor's question.
    const payload = { source: "touch", generation_id: generationId, request_id: generationId, question: nextQuestion, language: languageRef.current };
    const send = (attempt: number) => {
      if (sendingRef.current !== generationId) return;
      if (!socket.connected) { socket.once("connect", () => send(attempt)); return; }
      socket.timeout(BATCH_ASK_ACK_TIMEOUT_MS).emit("batch:ask", payload, (error: Error | null, ack?: BatchEvent) => {
        if (sendingRef.current !== generationId) return;
        if (error) {
          // Safe to resend: the gateway answers a known generation_id instead of running it again.
          if (attempt + 1 < BATCH_ASK_ATTEMPTS) { send(attempt + 1); return; }
          setSending(null);
          setNotice("The VLM request was not delivered. Please try again.");
          return;
        }
        setSending(null);
        if (ack?.accepted) return;
        // Another batch is running: ask once it ends.
        if (ack?.reason === "busy") pendingQuestionRef.current = nextQuestion;
        else if (ack?.message) setNotice(ack.message);
      });
    };
    send(0);
  }, [publishQuestion, setSending]);
  const startBatchRef = useRef(startBatch);
  useEffect(() => { startBatchRef.current = startBatch; }, [startBatch]);


  useEffect(() => {
    const socket = io(gatewayBaseUrl(), {
      reconnection: true,
      reconnectionAttempts: Infinity,
      reconnectionDelay: 500,
      timeout: 10000,
    });
    socketRef.current = socket;
    socket.on("connect_error", () => setNotice("Connecting to the VLM service…"));
    const setBatch = (next: BatchState) => {
      batchRef.current = next;
      setBatchState(next);
    };
    // The gateway sends a snapshot on every (re)connect, so events missed while away (batch:end
    // included) or a restarted gateway need no special handling: the snapshot replaces them.
    let resyncing = false;
    socket.on("batch:snapshot", (snapshot: BatchEvent) => {
      resyncing = false;
      const next = snapshotBatch(snapshot);
      setBatch(next);
      if (isMonitorRef.current) setQuestion(next.status === "aborted" ? "" : next.question);
    });
    for (const name of BATCH_EVENTS) {
      socket.on(name, (event: BatchEvent) => {
        const current = batchRef.current;
        const seq = Number(event.seq);
        if (resyncing || !(seq > current.seq)) return;
        // A gap cannot happen within one connection; if it does, take the whole state again.
        if (seq !== current.seq + 1) {
          resyncing = true;
          socket.emit("batch:snapshot");
          return;
        }
        setBatch(applyBatchEvent(current, name, event));
        if (name === "batch:start" && typeof event.question === "string") setQuestion(event.question);
        // A stopped batch leaves no question on the monitoring screen.
        if (name === "batch:end" && event.aborted && isMonitorRef.current) setQuestion("");
      });
    }
    socket.on("connect", () => {
      // A restarted gateway has no presets; auto mode on it waits for these.
      sendPresetsRef.current();
      const pendingQuestion = pendingQuestionRef.current;
      if (!pendingQuestion || busy()) return;
      pendingQuestionRef.current = null;
      startBatchRef.current(pendingQuestion);
    });
    return () => {
      socket.disconnect();
      if (socketRef.current === socket) socketRef.current = null;
    };
  }, []);

  useEffect(() => {
    const visionPort = process.env.NEXT_PUBLIC_VISION_PORT || "18081";
    const visionBase = process.env.NEXT_PUBLIC_SERVICE_BASE_URL === "same-origin"
      ? window.location.origin
      : `${window.location.protocol}//${window.location.hostname}:${visionPort}`;
    let cancelled = false;
    const poll = async () => {
      try {
        const response = await fetch(`${visionBase}/detections`, { cache: "no-store" });
        const payload = await response.json();
        if (!cancelled && Array.isArray(payload.channels)) {
          // The vision service publishes channels in feeder scheduling order
          // (currently 4..39, then 0..3). The touch sidebar is camera-number
          // order, so normalize once before slicing into the area groups.
          const orderedChannels = [...payload.channels].sort((a, b) => a.channel_index - b.channel_index);
          setChannels(orderedChannels);
          setVisionFps(Number(payload.fps) || 0);
        }
      } catch { /* backend may still be starting */ }
    };
    poll();
    const timer = window.setInterval(poll, 500);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    const visionPort = process.env.NEXT_PUBLIC_VISION_PORT || "18081";
    const visionBase = process.env.NEXT_PUBLIC_SERVICE_BASE_URL === "same-origin"
      ? window.location.origin
      : `${window.location.protocol}//${window.location.hostname}:${visionPort}`;
    let cancelled = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const loadLayout = () => fetch(`${visionBase}/layout`, { cache: "no-store", signal: AbortSignal.timeout(2500) })
      .then((response) => { if (!response.ok) throw new Error("Layout unavailable"); return response.json(); })
      .then((payload) => {
        if (!cancelled && payload?.canvas?.width && payload?.canvas?.height && Array.isArray(payload.channels)) {
          setLayout({ canvas: payload.canvas, channels: payload.channels });
        } else if (!cancelled) {
          retry = setTimeout(loadLayout, 2000);
        }
      })
      .catch(() => { if (!cancelled) retry = setTimeout(loadLayout, 2000); });
    void loadLayout();
    return () => { cancelled = true; clearTimeout(retry); };
  }, []);

  useEffect(() => {
    const poll = async () => {
      try {
        const response = await fetch(`${gatewayBaseUrl()}/metrics`, { cache: "no-store" });
        const payload = await response.json();
        const npu = payload.npu || {};
        setMetrics((old) => ({ ...old, power: npu.power_w ?? null, temperature: npu.temperature_c ?? null }));
      } catch {
        // The VLM gateway may still be loading after a server restart. Keep
        // polling so the metrics recover automatically once it is ready.
      }
    };
    poll();
    const timer = window.setInterval(poll, 1500);
    return () => window.clearInterval(timer);
  }, []);

  const batchRunning = batch.status === "running" || sending;
  // The touch tab gives the gateway its presets for auto mode, now and whenever they change.
  const sendPresetsRef = useRef(() => {
    const presets = questionsRef.current.slice(0, AUTO_PRESET_COUNT);
    if (isMonitorRef.current || presets.length === 0 || !socketRef.current?.connected) return;
    socketRef.current.emit("auto:presets", { language: languageRef.current, questions: presets });
  });
  useEffect(() => { sendPresetsRef.current(); }, [questions, isMonitor]);

  useEffect(() => {
    const pendingQuestion = pendingQuestionRef.current;
    if (!servicesReady || isMonitor || batchRunning || !pendingQuestion) return;
    pendingQuestionRef.current = null;
    startBatchRef.current(pendingQuestion);
  }, [servicesReady, isMonitor, batchRunning]);

  // Auto mode cycles through the preset questions and every batch:start overwrites the question field.
  // Turn it off as soon as the visitor starts typing their own question.
  const stopAuto = () => {
    if (batchRef.current.auto) socketRef.current?.emit("auto:set", { enabled: false });
  };
  // Stopping also turns auto mode off on the gateway. Still sending: drop it here too, and tell the
  // gateway in case its batch:ask is already on the way.
  const abort = () => {
    const generationId = sendingRef.current ?? (batchRef.current.status === "running" ? batchRef.current.generationId : "");
    setSending(null);
    socketRef.current?.emit("batch:abort", { generation_id: generationId });
    setNotice("");
  };
  const setAuto = (on: boolean) => {
    socketRef.current?.emit("auto:set", { enabled: on });
    setNotice("");
  };
  const submit = (nextQuestion = question) => startBatchRef.current(nextQuestion);
  // A stopped batch leaves no half-finished answers on the monitoring screen.
  const results = isMonitor && batch.status === "aborted" ? {} : batch.results;
  const displayedResults = useMemo(() => {
    const valid = Object.values(results).filter((result) => Number.isFinite(result.channelIndex));
    // Keep LIVE/QUEUED channels visible first so newly-started inference can
    // use the grid. Once there are fewer than 16 of them, fill the remaining
    // slots with completed results instead of removing readable answers.
    const inFlight = valid.filter((result) => result.status === "queued" || result.status === "active");
    const retained = valid.filter((result) => result.status === "done" || result.status === "aborted" || result.status === "error");
    return [...inFlight, ...retained].slice(0, 16);
  }, [results]);
  const visionPort = process.env.NEXT_PUBLIC_VISION_PORT || "18081";
  const streamBase = process.env.NEXT_PUBLIC_SERVICE_BASE_URL === "same-origin"
    ? "/stream.mjpg"
    : `${typeof window !== "undefined" ? window.location.protocol : "http:"}//${typeof window !== "undefined" ? window.location.hostname : "localhost"}:${visionPort}/stream.mjpg`;
  // An <img> does not reopen an MJPEG stream that ended, so after the demo restarted the video wall
  // stayed frozen until a reload. Open a new stream whenever the services come back.
  const [streamSession, setStreamSession] = useState(0);
  const servicesWereReadyRef = useRef(false);
  useEffect(() => {
    if (servicesReady && !servicesWereReadyRef.current) setStreamSession((value) => value + 1);
    servicesWereReadyRef.current = servicesReady;
  }, [servicesReady]);
  const retryStream = useCallback(() => {
    window.setTimeout(() => { if (servicesReadyRef.current) setStreamSession((value) => value + 1); }, 2000);
  }, []);
  const streamUrl = `${streamBase}?session=${streamSession}`;

  return <><div inert={!servicesReady}>{isMonitor ? <MonitoringView streamUrl={streamUrl} onStreamError={retryStream} channels={channels} layout={layout} visionFps={visionFps} metrics={{ ...metrics, tps: batch.tps }} results={displayedResults} matchedChannels={Object.values(results).filter(r => r.status === "done" && r.verdict === "yes").map(r => r.channelIndex)} question={question} texts={texts} /> : (
    <TouchView channels={channels} selectedChannel={selectedChannel} setSelectedChannel={setSelectedChannel} detailChannel={detailChannel} setDetailChannel={setDetailChannel} results={results} question={question} setQuestion={publishQuestion} questions={questions} pressedKey={pressedKey} setPressedKey={setPressedKey} submit={submit} stopAuto={stopAuto} abort={abort} autoMode={batch.auto} setAuto={setAuto} batchRunning={batchRunning} texts={texts} language={language} setLanguage={setLanguage} />
  )}</div>{!servicesReady && <div className="service-unavailable" role="status"><CircularProgress size={32} /><span>{texts.servicesWaiting}</span></div>}</>;
}

function Metric({ label, value }: { label: string; value: string }) { return <Box sx={{ minWidth: { xs: 86, md: 130 }, px: 1.4, py: .8, border: `1px solid ${COLORS.border}`, borderRadius: 1.5, bgcolor: COLORS.panel }}><Typography sx={{ color: COLORS.muted, fontSize: 10, whiteSpace: "nowrap" }}>{label}</Typography><Typography sx={{ fontWeight: 800, fontSize: { xs: 14, md: 17 }, whiteSpace: "nowrap" }}>{value}</Typography></Box>; }

function ResultsGrid({ results, large = false }: { results: Result[]; large?: boolean }) {
  // The result key is the real 0..39 vision channel index. Do not use the
  // grid slot as the channel number: CAM 01 must mean vision channel 0,
  // while CAM 21 must still be shown as CAM 21 when it is the first channel
  // with a detected person.
  const cards = Array.from({ length: 16 }, (_, slot) => results[slot] ?? { channelIndex: -1, image: "", text: "", status: "idle" as Status });
  return <Box className="results-grid" sx={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))", gridTemplateRows: "repeat(4, minmax(0, 1fr))", height: "100%", minHeight: 0, gap: large ? 1 : .8 }}>{cards.map((result, slot) => <ChannelCard key={`result-${slot}`} result={result} large={large} />)}</Box>;
}

const CATEGORY_COUNTS = [4, 11, 14, 7, 4];

function TouchView({ channels, selectedChannel, setSelectedChannel, detailChannel, setDetailChannel, results, question, setQuestion, questions, pressedKey, setPressedKey, submit, stopAuto, abort, autoMode, setAuto, batchRunning, texts, language, setLanguage }: {
  channels: Channel[]; selectedChannel: number; setSelectedChannel: (value: number) => void; detailChannel: number | null; setDetailChannel: (value: number | null) => void; results: Record<number, Result>; question: string; setQuestion: (value: string) => void; questions: string[]; pressedKey: string; setPressedKey: (value: string) => void; submit: (nextQuestion?: string) => void; stopAuto: () => void; abort: () => void; autoMode: boolean; setAuto: (on: boolean) => void; batchRunning: boolean; texts: Texts; language: Language; setLanguage: (value: Language) => void;
}) {
  const lastSuggestionTouchRef = useRef(0);
  const cameras = channels.length ? channels : Array.from({ length: 40 }, (_, index) => ({ channel_index: index, has_detection: false, image_base64: "", detections: [] }));
  const selected = detailChannel == null ? undefined : results[detailChannel];
  const hasDetail = detailChannel != null;
  // Keep the detail preview black until this channel is included in a VLM
  // batch. The live vision snapshot must not look like the VLM input image.
  const selectedImage = selected?.image || "";
  const press = (key: string) => {
    setPressedKey(key);
    window.setTimeout(() => setPressedKey(""), 260);
    stopAuto();
    if (key === "⌫") setQuestion(question.slice(0, -1));
    else if (key === "space") setQuestion(`${question} `);
    else if (key === "return") submit();
    else if (key === "⇧") return;
    else setQuestion(`${question}${key}`);
  };
  const [openCategory, setOpenCategory] = useState(0);
  const resetToInitial = () => { setDetailChannel(null); setSelectedChannel(-1); };
  const chooseSuggestion = (item: string) => {
    stopAuto();
    setQuestion(item);
    submit(item);
  };
  const chooseSuggestionByTouch = (item: string, event: TouchEvent<HTMLButtonElement>) => {
    event.preventDefault();
    if (Date.now() - lastSuggestionTouchRef.current <= 800) return;
    lastSuggestionTouchRef.current = Date.now();
    chooseSuggestion(item);
  };
  const chooseSuggestionByPointer = (item: string) => {
    if (Date.now() - lastSuggestionTouchRef.current <= 800) return;
    lastSuggestionTouchRef.current = Date.now();
    chooseSuggestion(item);
  };
  return <main className="touch-shell">
    <aside className="touch-sidebar">
      <div className="touch-sidebar-title">{texts.sidebarTitle}</div>
      <div className="touch-sidebar-subtitle">{texts.sidebarSubtitle}</div>
      <div className="language-selector" role="radiogroup" aria-label={texts.languageLabel}>{LANGUAGES.map((item) => <button type="button" role="radio" aria-checked={item === language} key={item} lang={item} className={item === language ? "language-option selected" : "language-option"} disabled={batchRunning} onClick={() => setLanguage(item)}>{LANGUAGE_NAMES[item]}</button>)}</div>
      <div className="camera-groups-scroll">
      {texts.areas.map((category, categoryIndex) => { const start = CATEGORY_COUNTS.slice(0, categoryIndex).reduce((sum, count) => sum + count, 0); const group = cameras.slice(start, start + CATEGORY_COUNTS[categoryIndex]); const isOpen = openCategory === categoryIndex; const toggleCategory = () => setOpenCategory(isOpen ? -1 : categoryIndex); return <section className="camera-group" key={`${category}-${categoryIndex}`}>
        <button type="button" className="camera-group-title" aria-expanded={isOpen} onClick={toggleCategory}><img className="camera-icon" src={categoryIndex === 0 ? "/icons/fluent_live-24-filled.svg" : "/icons/solar_videocamera-linear.svg"} alt="" />{category}<small className="camera-count">{CATEGORY_COUNTS[categoryIndex]}</small><span className="chevron" role="button" aria-label={`${isOpen ? "Collapse" : "Expand"} ${category}`} onPointerDown={(event) => event.stopPropagation()} onClick={(event) => { event.stopPropagation(); toggleCategory(); }}>{isOpen ? "⌃" : "⌄"}</span></button>
        {isOpen && <div className="camera-list">{group.map((channel, index) => <button key={`${categoryIndex}-${channel.channel_index}`} className={`camera-button${detailChannel === channel.channel_index ? " selected" : ""}${results[channel.channel_index]?.verdict === "yes" && results[channel.channel_index]?.status === "done" ? " yes-match" : ""}`} onClick={() => { if (detailChannel === channel.channel_index) resetToInitial(); else { setSelectedChannel(channel.channel_index); setDetailChannel(channel.channel_index); } }}>Cam. {start + index + 1}</button>)}</div>}
      </section>; })}
      </div>
      <img className="mobilint-wordmark" src="/icons/mobilint_logo.svg" alt="mobilint" />
    </aside>
    <section className="touch-content">
      <div className="touch-card">
        <label className="auto-mode-toggle"><span>{texts.autoMode}</span><input type="checkbox" role="switch" checked={autoMode} onChange={(event) => setAuto(event.target.checked)} /><span className="auto-mode-track" aria-hidden="true"><span className="auto-mode-thumb" /></span></label>
        <div className={`touch-mode-content${hasDetail ? " is-detail" : ""}`}>
          <div className={`touch-prompt-content${hasDetail ? " is-hidden" : ""}`} aria-hidden={hasDetail}><h1>{texts.heading}</h1><p className="touch-instruction">{texts.instruction}</p><div className="suggestions">{questions.slice(0, AUTO_PRESET_COUNT).map((item, index) => <button type="button" disabled={batchRunning} key={`suggestion-${index}-${item}`} onClick={() => { if (Date.now() - lastSuggestionTouchRef.current > 800) chooseSuggestion(item); }} onPointerUp={() => chooseSuggestionByPointer(item)} onTouchStart={(event) => chooseSuggestionByTouch(item, event)} onTouchEnd={(event) => chooseSuggestionByTouch(item, event)}>{item}</button>)}</div></div>
          <div className={`selected-answer${hasDetail ? " is-visible" : " is-hidden"}`} aria-hidden={!hasDetail}>
            <div className="selected-answer-media">{selectedImage && <img src={selectedImage} alt={`Cam. ${selectedChannel + 1} VLM input`} />}<div className="selected-camera">Cam. {selectedChannel + 1}</div>{(selected?.status === "queued" || selected?.status === "active") && <CircularProgress className="touch-detail-status-loading" aria-label="Analyzing" size={28} thickness={4} />}{selected?.status === "done" && <span className="touch-detail-status-done" aria-label="Complete">✓</span>}</div>
            <div className={`selected-answer-text${selected?.status === "error" ? " is-error" : ""}`}>{selected?.text || ""}</div>
          </div>
        </div>
        <div className={`request-panel${hasDetail ? " request-panel-hidden" : " request-panel-visible"}`}><div className="request-tab" onClick={hasDetail ? resetToInitial : undefined}>{texts.requestTab}</div><div className="request-input-row"><input disabled={batchRunning} value={question} onFocus={stopAuto} onChange={(event) => { stopAuto(); setQuestion(event.target.value); }} placeholder={texts.placeholder} /><button type="button" className="clear-button" onClick={() => setQuestion("")} aria-label="Clear request" disabled={batchRunning || !question}>×</button>{batchRunning
          ? <button type="button" className="send-button" onClick={abort} aria-label={texts.stopRequest}><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3" fill="currentColor" /></svg></button>
          : <button type="button" className="send-button" onClick={() => submit()}>↑</button>}</div>{hasDetail && <div className="detail-keyboard-hit-area" onClick={resetToInitial} aria-label="Return to camera overview" />}<div className="keyboard-panel"><Keyboard disabled={batchRunning} pressedKey={pressedKey} onPress={press} /></div></div>
      </div>
    </section>
  </main>;
}

function Keyboard({ pressedKey, onPress, disabled = false }: { pressedKey: string; onPress: (key: string) => void; disabled?: boolean }) {
  const [symbols, setSymbols] = useState(false);
  const [caps, setCaps] = useState(false);
  const rows = symbols
    ? [["1","2","3","4","5","6","7","8","9","0","⌫"],["@","#","$","%","&","*","(",")","-","return"],["ABC","[","]","{","}","/","\\","+","=","?","!"],["Caps","space","ABC"]]
    : [["q","w","e","r","t","y","u","i","o","p","⌫"],["a","s","d","f","g","h","j","k","l","return"],["⇧","z","x","c","v","b","n","m",",",".","⇧"],["Caps","space",".?123"]];
  const handleKey = (key: string) => {
    if (key === ".?123") { setSymbols(true); return; }
    if (key === "ABC") { setSymbols(false); return; }
    if (key === "Caps" || key === "⇧") { setCaps((value) => !value); return; }
    onPress(!symbols && caps && key.length === 1 && /[a-z]/i.test(key) ? key.toUpperCase() : key);
  };
  return <div className="keyboard" aria-label="On-screen keyboard">{rows.map((row, rowIndex) => <div className={`keyboard-row row-${rowIndex}`} key={rowIndex}>{row.map((key, keyIndex) => <button type="button" disabled={disabled} key={`${rowIndex}-${keyIndex}-${key}`} tabIndex={disabled ? -1 : 0} className={`${pressedKey === key ? "key pressed" : "key"}${(key === "Caps" || key === "⇧") && caps ? " function-active" : ""}`} onClick={() => handleKey(key)}>{key === "space" ? "" : key}</button>)}</div>)}</div>;
}

function ResponsiveVisionStage({ streamUrl, canvas, onStreamError, children }: { streamUrl: string; canvas: { width: number; height: number }; onStreamError: () => void; children: ReactNode }) {
  const stageRef = useRef<HTMLDivElement | null>(null);
  const [container, setContainer] = useState({ width: 0, height: 0 });
  const [source, setSource] = useState(canvas);
  useEffect(() => {
    if (!stageRef.current) return;
    const update = () => {
      const rect = stageRef.current?.getBoundingClientRect();
      if (rect) setContainer({ width: rect.width, height: rect.height });
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(stageRef.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => setSource(canvas), [canvas.width, canvas.height]);
  const display = useMemo(() => {
    if (!container.width || !container.height || !source.width || !source.height) return null;
    const scale = Math.min(container.width / source.width, container.height / source.height);
    const width = source.width * scale;
    const height = source.height * scale;
    return { width, height, left: (container.width - width) / 2, top: (container.height - height) / 2 };
  }, [container, source]);
  return <div ref={stageRef} className="vision-stage">
    <img src={streamUrl} alt="40-channel Multi VLM video wall" onError={onStreamError} onLoad={(event) => {
      // Firefox fires load for every MJPEG frame; keep the same object so the stage does not re-render 26 times a second.
      const { naturalWidth: width, naturalHeight: height } = event.currentTarget;
      if (width > 0 && height > 0) setSource((old) => (old.width === width && old.height === height ? old : { width, height }));
    }} style={display ? { position: "absolute", left: display.left, top: display.top, width: display.width, height: display.height, objectFit: "fill" } : undefined} />
    {display && <div className="vision-overlay" style={{ left: display.left, top: display.top, width: display.width, height: display.height, transform: "none" }}>{children}</div>}
  </div>;
}

function MonitoringView({ streamUrl, onStreamError, channels, layout, visionFps, metrics, results, matchedChannels, question, texts }: { streamUrl: string; onStreamError: () => void; channels: Channel[]; layout: LayoutMetadata | null; visionFps: number; metrics: { power: number | null; tps: number }; results: Result[]; matchedChannels: number[]; question: string; texts: Texts }) {
  const channelByIndex = new Map(channels.map((channel) => [channel.channel_index, channel]));
  const canvas = layout?.canvas ?? { width: 831, height: 956 };
  const layoutChannels = layout?.channels ?? [];
  const compactChannels = layoutChannels.filter((entry) => entry.roi[2] < 200);
  const liveZones = layoutChannels.filter((entry) => entry.roi[2] >= 200).slice(0, 4);
  return <main className="monitor-shell">
    <header className="monitor-header"><div className="monitor-metrics"><div className="metric-icons"><img src="/icons/carbon_ai-business-impact-assessment.svg" alt="" /><img src="/icons/ic_round-wifi-off.svg" alt="" /><img src="/icons/material-symbols_wifi-tethering-off.svg" alt="" /></div><div className="metric-values"><b>Power :<em className="metric-number">{metrics.power == null ? "--" : metrics.power.toFixed(1) + "W"}</em></b><b>FPS :<em className="metric-number">{visionFps > 0 ? visionFps.toFixed(1) : "--"}</em></b><b>TPS :<em className="metric-number">{metrics.tps > 0 ? metrics.tps.toFixed(1) : "--"}</em></b></div></div><div className="monitor-query">{question || texts.monitorPlaceholder}<img src="/icons/line-md_chat.svg" alt="" /></div></header>
    <section className="monitor-wall"><ResponsiveVisionStage streamUrl={streamUrl} canvas={canvas} onStreamError={onStreamError}>
      {layoutChannels.filter(entry => matchedChannels.includes(entry.channel_index)).map(entry => <span key={`match-${entry.channel_index}`} className="vision-channel-match" style={{ left: `${entry.roi[0] / canvas.width * 100}%`, top: `${entry.roi[1] / canvas.height * 100}%`, width: `${entry.roi[2] / canvas.width * 100}%`, height: `${entry.roi[3] / canvas.height * 100}%` }} />)}
      {compactChannels.map((entry) => {
        const channel = channelByIndex.get(entry.channel_index);
        const [x, y] = entry.roi;
        return <span key={`cam-label-${entry.channel_index}`} className={channel?.has_detection ? "stage-label active" : "stage-label"} style={{ left: `${(x / canvas.width) * 100}%`, top: `${(y / canvas.height) * 100}%` }}>Cam.{entry.channel_index + 1}</span>;
      })}
      {liveZones.map((entry, index) => {
        const [x, y] = entry.roi;
        return <span key={`zone-label-${entry.channel_index}`} className={`zone-label zone-${index}`} style={{ left: `${((x + 10) / canvas.width) * 100}%`, top: `${((y + 10) / canvas.height) * 100}%` }}>{texts.zones[index]}</span>;
      })}
      {liveZones.map((entry) => {
        const [x, y, width] = entry.roi;
        return <span key={`live-${entry.channel_index}`} className="live-badge" style={{ left: `${((x + width - 10) / canvas.width) * 100}%`, top: `${((y + 10) / canvas.height) * 100}%` }}><i aria-hidden="true" />Live</span>;
      })}
    </ResponsiveVisionStage><div className="monitor-results"><ResultsGrid results={results} large /></div></section>
  </main>;
}
