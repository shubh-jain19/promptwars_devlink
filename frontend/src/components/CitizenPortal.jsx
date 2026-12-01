import React, { useState, useEffect, useRef } from "react";
import {
  Mic,
  MicOff,
  MapPin,
  Sparkles,
  Send,
  Save,
  RefreshCw,
  Search,
  ThumbsUp,
  CheckCircle2,
  RotateCcw,
  AlertTriangle,
  EyeOff,
  FileUp,
  MessageSquareHeart,
} from "lucide-react";
import { apiRequest, resolveApiUrl } from "../api";
import { REGIONAL_LANGUAGES } from "../i18n";

const DRAFTS_KEY = "nivaran_offline_drafts";
const SPEECH_LANG_MAP = {
  en: "en-IN",
  hi: "hi-IN",
  mr: "mr-IN",
  ta: "ta-IN",
  bn: "bn-IN",
};

export default function CitizenPortal({ t, lang, wards, categories, user, isOnline, onRequireAuth }) {
  const [tab, setTab] = useState("submit"); // submit | track | community
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [wardId, setWardId] = useState("");
  const [locationText, setLocationText] = useState("");
  const [gpsCoords, setGpsCoords] = useState({ lat: "", lng: "" });
  const [submissionLang, setSubmissionLang] = useState(lang);
  const [isAnonymous, setIsAnonymous] = useState(false);
  const [file, setFile] = useState(null);
  const [manualCategory, setManualCategory] = useState("");

  const [listening, setListening] = useState(false);
  const recognitionRef = useRef(null);

  const [aiPreview, setAiPreview] = useState(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitResult, setSubmitResult] = useState(null);
  const [error, setError] = useState("");

  // Offline drafts
  const [drafts, setDrafts] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(DRAFTS_KEY) || "[]");
    } catch {
      return [];
    }
  });

  // Track & Community state
  const [searchCode, setSearchCode] = useState("");
  const [complaints, setComplaints] = useState([]);
  const [loadingList, setLoadingList] = useState(false);
  const [selectedComplaint, setSelectedComplaint] = useState(null);
  const [reopenReason, setReopenReason] = useState("");
  const [feedbackRating, setFeedbackRating] = useState(5);
  const [feedbackComment, setFeedbackComment] = useState("");
  const [actionMsg, setActionMsg] = useState("");

  const effectiveWardId = wardId || (wards[0]?.id ? String(wards[0].id) : "");

  useEffect(() => {
    if (tab === "track" || tab === "community") {
      loadComplaints();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, user]);

  async function loadComplaints(query = searchCode) {
    setLoadingList(true);
    setError("");
    try {
      const qs = new URLSearchParams({ limit: "30" });
      if (query.trim()) qs.set("search", query.trim());
      if (tab === "track" && user && !query.trim()) qs.set("mine", "true");
      const data = await apiRequest(`/complaints?${qs.toString()}`);
      setComplaints(data.items || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingList(false);
    }
  }

  function toggleVoice() {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      setError("Web Speech API voice recognition is not supported in this browser.");
      return;
    }
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const rec = new SpeechRec();
    rec.lang = SPEECH_LANG_MAP[submissionLang] || "en-IN";
    rec.continuous = true;
    rec.interimResults = false;
    rec.onresult = (event) => {
      const transcript = Array.from(event.results)
        .map((r) => r[0].transcript)
        .join(" ");
      setDescription((prev) => (prev ? `${prev} ${transcript}` : transcript));
      if (!title) {
        setTitle(transcript.slice(0, 80));
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    rec.start();
    setListening(true);
  }

  function captureGPS() {
    setError("");
    const fallbackWard = () => {
      const w = wards.find((x) => Number(x.id) === Number(effectiveWardId));
      if (w) setGpsCoords({ lat: String(w.latitude), lng: String(w.longitude) });
    };
    if (!navigator.geolocation) {
      fallbackWard();
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setGpsCoords({
          lat: pos.coords.latitude.toFixed(6),
          lng: pos.coords.longitude.toFixed(6),
        });
      },
      fallbackWard,
      { timeout: 4000 }
    );
  }

  async function handleAIPreview() {
    if (!title.trim() && !description.trim()) {
      setError("Enter a title or description before running AI preview.");
      return;
    }
    setError("");
    setAiLoading(true);
    try {
      const res = await apiRequest("/ai/preview", {
        method: "POST",
        body: JSON.stringify({
          title,
          description,
          ward_id: effectiveWardId ? Number(effectiveWardId) : null,
        }),
      });
      setAiPreview(res);
      if (!manualCategory && res.classification?.category) {
        setManualCategory(res.classification.category);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setAiLoading(false);
    }
  }

  function saveOfflineDraft() {
    if (!title.trim()) {
      setError("Enter at least a title to save an offline draft.");
      return;
    }
    setError("");
    const next = [
      ...drafts,
      {
        id: Date.now(),
        title,
        description,
        ward_id: Number(effectiveWardId || 1),
        location_text: locationText,
        language: submissionLang,
        is_anonymous: isAnonymous,
        category: manualCategory,
        saved_at: new Date().toISOString(),
      },
    ];
    localStorage.setItem(DRAFTS_KEY, JSON.stringify(next));
    setDrafts(next);
    setTitle("");
    setDescription("");
    setActionMsg("Offline draft saved locally in browser storage.");
  }

  async function syncOfflineDrafts() {
    if (!isOnline || drafts.length === 0) return;
    setSubmitting(true);
    setError("");
    setActionMsg("");
    try {
      const remaining = [];
      let synced = 0;
      for (const d of drafts) {
        try {
          await apiRequest("/complaints", {
            method: "POST",
            body: JSON.stringify(d),
          });
          synced += 1;
        } catch {
          remaining.push(d);
        }
      }
      localStorage.setItem(DRAFTS_KEY, JSON.stringify(remaining));
      setDrafts(remaining);
      if (synced > 0) {
        setActionMsg(`Synced ${synced} offline draft(s) to PostgreSQL.`);
      }
      if (remaining.length > 0) {
        setError(`${remaining.length} draft(s) could not sync (check minimum title/description length).`);
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setActionMsg("");
    setSubmitResult(null);
    if (!isOnline) {
      saveOfflineDraft();
      return;
    }
    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("title", title);
      fd.append("description", description);
      fd.append("ward_id", String(effectiveWardId || 1));
      fd.append("location_text", locationText);
      fd.append("language", submissionLang);
      fd.append("is_anonymous", String(isAnonymous));
      if (manualCategory) fd.append("category", manualCategory);
      if (gpsCoords.lat) fd.append("latitude", gpsCoords.lat);
      if (gpsCoords.lng) fd.append("longitude", gpsCoords.lng);
      if (file) fd.append("attachment", file);

      const res = await apiRequest("/complaints", {
        method: "POST",
        body: fd,
      });
      setSubmitResult(res);
      setTitle("");
      setDescription("");
      setLocationText("");
      setFile(null);
      setAiPreview(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCommunityConfirm(id) {
    setError("");
    setActionMsg("");
    try {
      const sessionToken =
        localStorage.getItem("nivaran_session") || `sess-${Math.random().toString(36).slice(2, 10)}`;
      localStorage.setItem("nivaran_session", sessionToken);
      const res = await apiRequest(`/complaints/${id}/confirm`, {
        method: "POST",
        body: JSON.stringify({ session_token: sessionToken }),
      });
      setComplaints((prev) =>
        prev.map((c) =>
          c.id === id ? { ...c, community_confirmations_count: res.community_confirmations_count } : c
        )
      );
      setActionMsg(res.message || "Community confirmation recorded.");
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleVerify(id, verified) {
    if (!user) {
      onRequireAuth();
      return;
    }
    setError("");
    setActionMsg("");
    try {
      const updated = await apiRequest(`/complaints/${id}/verify`, {
        method: "POST",
        body: JSON.stringify({ verified, reopen_reason: reopenReason }),
      });
      setSelectedComplaint(updated);
      setComplaints((prev) => prev.map((c) => (c.id === id ? updated : c)));
      setReopenReason("");
      setActionMsg(verified ? "Resolution verified and closed." : "Complaint reopened for department action.");
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleFeedback(id) {
    setError("");
    setActionMsg("");
    try {
      const res = await apiRequest(`/complaints/${id}/feedback`, {
        method: "POST",
        body: JSON.stringify({ rating: feedbackRating, comment: feedbackComment }),
      });
      setFeedbackComment("");
      setActionMsg(`Feedback saved! NLTK Sentiment: ${res.sentiment.sentiment_label} (${res.sentiment.sentiment_score})`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleSelectDetail(id) {
    setError("");
    try {
      const detail = await apiRequest(`/complaints/${id}`);
      setSelectedComplaint(detail);
    } catch (err) {
      setError(err.message);
    }
  }

  const citizenTabs = [
    { id: "submit", label: t.citizen.submitTab },
    { id: "track", label: t.citizen.trackTab },
    { id: "community", label: t.citizen.communityTab },
  ];

  function handleTabKeyDown(e, index) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const nextIdx =
      e.key === "ArrowRight"
        ? (index + 1) % citizenTabs.length
        : (index - 1 + citizenTabs.length) % citizenTabs.length;
    setTab(citizenTabs[nextIdx].id);
  }

  return (
    <div className="space-y-5">
      {/* Sub-navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-3 shadow-xs">
        <div role="tablist" aria-label="Citizen Portal Sections" className="flex flex-wrap gap-2">
          {citizenTabs.map((item, idx) => {
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                id={`citizen-tab-${item.id}`}
                type="button"
                role="tab"
                aria-selected={active}
                aria-controls={`citizen-panel-${item.id}`}
                onClick={() => setTab(item.id)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
                className={`rounded-xl px-4 py-2 text-xs font-bold transition ${
                  active
                    ? "bg-indigo-700 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>

        {drafts.length > 0 && (
          <button
            type="button"
            onClick={syncOfflineDrafts}
            disabled={!isOnline || submitting}
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-100 px-3 py-2 text-xs font-bold text-amber-900 hover:bg-amber-200 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            {t.citizen.syncDraftsBtn} ({drafts.length})
          </button>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800"
        >
          {error}
        </div>
      )}
      {actionMsg && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900"
        >
          {actionMsg}
        </div>
      )}

      {/* TAB 1: LODGE GRIEVANCE */}
      {tab === "submit" && (
        <div
          id="citizen-panel-submit"
          role="tabpanel"
          aria-labelledby="citizen-tab-submit"
          className="grid grid-cols-1 gap-6 lg:grid-cols-3"
        >
          <form
            onSubmit={handleSubmit}
            className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-2"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-base font-bold text-slate-900">{t.citizen.submitTab}</h2>
                <p className="text-xs text-slate-600">
                  AI-assisted categorization, duplicate alert, GPS &amp; multilingual voice intake
                </p>
              </div>
              <button
                type="button"
                aria-pressed={listening}
                onClick={toggleVoice}
                className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold ${
                  listening
                    ? "bg-rose-600 text-white animate-pulse"
                    : "border border-indigo-200 bg-indigo-50 text-indigo-800 hover:bg-indigo-100"
                }`}
              >
                {listening ? (
                  <MicOff className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <Mic className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                {listening ? t.citizen.voiceStop : t.citizen.voiceBtn}
              </button>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="citizen-ward" className="mb-1 block text-xs font-semibold text-slate-700">
                  {t.citizen.wardLabel}
                </label>
                <select
                  id="citizen-ward"
                  value={effectiveWardId}
                  onChange={(e) => setWardId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                >
                  {wards.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.ward_code} — {lang === "hi" ? w.name_hi : w.name} ({w.zone})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="citizen-lang" className="mb-1 block text-xs font-semibold text-slate-700">
                  {t.citizen.langLabel}
                </label>
                <select
                  id="citizen-lang"
                  value={submissionLang}
                  onChange={(e) => setSubmissionLang(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                >
                  {REGIONAL_LANGUAGES.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="citizen-title" className="mb-1 block text-xs font-semibold text-slate-700">
                {t.citizen.titleLabel}
              </label>
              <input
                id="citizen-title"
                type="text"
                required
                minLength={4}
                maxLength={240}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={t.citizen.titlePlaceholder}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </div>

            <div>
              <label htmlFor="citizen-desc" className="mb-1 block text-xs font-semibold text-slate-700">
                {t.citizen.descLabel}
              </label>
              <textarea
                id="citizen-desc"
                rows={4}
                required
                minLength={8}
                maxLength={5000}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={t.citizen.descPlaceholder}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="citizen-location" className="mb-1 block text-xs font-semibold text-slate-700">
                  {t.citizen.locationLabel}
                </label>
                <input
                  id="citizen-location"
                  type="text"
                  maxLength={240}
                  value={locationText}
                  onChange={(e) => setLocationText(e.target.value)}
                  placeholder="Block C / Near Main Pump House"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900"
                />
              </div>

              <div>
                <label htmlFor="citizen-category" className="mb-1 block text-xs font-semibold text-slate-700">
                  Category (Auto-predicted by AI if blank)
                </label>
                <select
                  id="citizen-category"
                  value={manualCategory}
                  onChange={(e) => setManualCategory(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                >
                  <option value="">Auto-detect via AI NLP</option>
                  {categories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <span className="mb-1 block text-xs font-semibold text-slate-700">
                  {t.citizen.fileLabel}
                </span>
                <label
                  htmlFor="citizen-file"
                  className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-700 hover:bg-slate-100 focus-within:ring-2 focus-within:ring-indigo-600"
                >
                  <FileUp className="h-4 w-4 text-indigo-700" aria-hidden="true" />
                  <span className="truncate">{file ? file.name : "Choose PNG/JPG/PDF (max 10MB)"}</span>
                  <input
                    id="citizen-file"
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp,.pdf,.txt"
                    onChange={(e) => setFile(e.target.files?.[0] || null)}
                    className="sr-only"
                  />
                </label>
              </div>

              <div className="flex flex-col justify-end">
                <button
                  type="button"
                  onClick={captureGPS}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <MapPin className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
                  {gpsCoords.lat ? `GPS: ${gpsCoords.lat}, ${gpsCoords.lng}` : t.citizen.gpsBtn}
                </button>
              </div>
            </div>

            <label
              htmlFor="citizen-anon"
              className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-medium text-slate-700"
            >
              <input
                id="citizen-anon"
                type="checkbox"
                checked={isAnonymous}
                onChange={(e) => setIsAnonymous(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-indigo-600"
              />
              <EyeOff className="h-3.5 w-3.5 text-slate-600" aria-hidden="true" />
              {t.citizen.anonLabel}
            </label>

            <div className="flex flex-wrap gap-3 pt-2">
              <button
                type="button"
                onClick={handleAIPreview}
                disabled={aiLoading}
                className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-300 bg-indigo-50 px-4 py-2.5 text-xs font-bold text-indigo-800 hover:bg-indigo-100"
              >
                <Sparkles className="h-4 w-4" aria-hidden="true" />
                {aiLoading ? "Analyzing..." : t.citizen.aiPreviewBtn}
              </button>

              <button
                type="button"
                onClick={saveOfflineDraft}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50"
              >
                <Save className="h-4 w-4" aria-hidden="true" />
                {t.citizen.saveDraftBtn}
              </button>

              <button
                type="submit"
                disabled={submitting}
                className="ml-auto inline-flex items-center gap-1.5 rounded-xl bg-indigo-700 px-5 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-indigo-800 disabled:opacity-50"
              >
                <Send className="h-4 w-4" aria-hidden="true" />
                {submitting ? "Submitting..." : t.citizen.submitBtn}
              </button>
            </div>
          </form>

          {/* AI Preview & Receipt Sidebar */}
          <div className="space-y-4">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                <Sparkles className="h-4 w-4 text-indigo-700" aria-hidden="true" />
                Live AI Intake Intelligence
              </h3>
              <p className="mt-1 text-xs text-slate-600">
                Uses Scikit-learn TF-IDF + spaCy/NLTK &amp; SentenceTransformer cosine similarity against live PostgreSQL complaints.
              </p>

              {aiPreview ? (
                <div className="mt-4 space-y-3 text-xs">
                  <div className="rounded-xl bg-indigo-50 p-3">
                    <div className="font-bold text-indigo-900">Predicted Category &amp; Priority</div>
                    <div className="mt-1 flex items-center justify-between">
                      <span className="font-semibold text-slate-800">
                        {aiPreview.classification.category}
                      </span>
                      <span className="rounded bg-white px-2 py-0.5 font-bold text-indigo-700">
                        {(aiPreview.classification.category_confidence * 100).toFixed(0)}% conf
                      </span>
                    </div>
                    <div className="mt-1.5 flex items-center justify-between gap-2">
                      <span>Priority: <b>{aiPreview.classification.priority}</b></span>
                      <span className="text-[11px] text-slate-600">
                        Keywords: {(aiPreview.classification.keywords || []).join(", ")}
                      </span>
                    </div>
                  </div>

                  <div className="rounded-xl border border-slate-200 p-3">
                    <div className="font-bold text-slate-800">
                      Semantic Duplicate Check ({aiPreview.duplicate_detection.model})
                    </div>
                    {aiPreview.duplicate_detection.matches.length === 0 ? (
                      <p className="mt-1 text-emerald-800">No near-duplicate active complaints detected.</p>
                    ) : (
                      <div className="mt-2 space-y-2">
                        {aiPreview.duplicate_detection.is_potential_duplicate && (
                          <div className="flex items-center gap-1 text-amber-800 font-semibold">
                            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                            Similar grievance already reported! Consider confirming it instead:
                          </div>
                        )}
                        {aiPreview.duplicate_detection.matches.map((m) => (
                          <div key={m.id} className="rounded-lg bg-slate-50 p-2">
                            <div className="flex justify-between font-semibold">
                              <span>{m.tracking_code}</span>
                              <span className="text-indigo-700">{(m.similarity * 100).toFixed(1)}% match</span>
                            </div>
                            <div className="text-slate-700 line-clamp-2">{m.title}</div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="mt-4 rounded-xl border border-dashed border-slate-300 p-4 text-center text-xs text-slate-600">
                  Fill in title &amp; description, then click &ldquo;Run AI Check&rdquo; to preview classification and semantic duplicates.
                </div>
              )}
            </div>

            {submitResult && (
              <div
                role="status"
                aria-live="polite"
                className="rounded-2xl border border-emerald-200 bg-emerald-50 p-5 text-xs"
              >
                <div className="flex items-center gap-2 font-bold text-emerald-900 text-sm">
                  <CheckCircle2 className="h-5 w-5 text-emerald-700" aria-hidden="true" />
                  Submitted: {submitResult.complaint.tracking_code}
                </div>
                <p className="mt-1 text-emerald-900">
                  Routed to <b>{submitResult.complaint.department_name}</b> • Priority:{" "}
                  <b>{submitResult.complaint.ai_priority}</b>
                </p>
                {submitResult.complaint.image_analysis && submitResult.complaint.image_analysis.analyzed && (
                  <div className="mt-3 rounded-xl bg-white p-3 text-slate-700">
                    <div className="font-bold text-indigo-800">
                      {submitResult.complaint.image_analysis.simulation_badge}
                    </div>
                    <div className="mt-1">
                      Issue Cue: <b>{submitResult.complaint.image_analysis.inferred_visual_issue}</b>
                    </div>
                    <div>
                      Quality: {submitResult.complaint.image_analysis.quality_flag} (Sharpness:{" "}
                      {submitResult.complaint.image_analysis.sharpness_laplacian})
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2 & 3: TRACK & VERIFY / COMMUNITY CONFIRM */}
      {(tab === "track" || tab === "community") && (
        <div
          id={`citizen-panel-${tab}`}
          role="tabpanel"
          aria-labelledby={`citizen-tab-${tab}`}
          className="space-y-4"
        >
          <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" aria-hidden="true" />
              <input
                type="text"
                aria-label="Search grievances by tracking ID, keyword, or landmark"
                value={searchCode}
                onChange={(e) => setSearchCode(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && loadComplaints()}
                placeholder="Search by tracking ID (e.g. CPG-2026-0001), keyword, or landmark..."
                className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm text-slate-900"
              />
            </div>
            <button
              type="button"
              onClick={() => loadComplaints()}
              className="rounded-xl bg-indigo-700 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-800"
            >
              Search
            </button>
          </div>

          {loadingList ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
              Loading live complaints from PostgreSQL...
            </div>
          ) : complaints.length === 0 ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
              No matching complaints found.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {complaints.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-xs"
                >
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-bold text-indigo-700">
                        {c.tracking_code}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                          {c.status}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                            c.ai_priority === "Critical"
                              ? "bg-rose-100 text-rose-900"
                              : c.ai_priority === "High"
                              ? "bg-amber-100 text-amber-900"
                              : "bg-sky-100 text-sky-900"
                          }`}
                        >
                          {c.ai_priority}
                        </span>
                      </div>
                    </div>

                    <h3 className="mt-2 text-sm font-bold text-slate-900">{c.title}</h3>
                    <p className="mt-1 text-xs text-slate-600 line-clamp-2">{c.description}</p>
                    <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-600">
                      <span>{c.ward_name}</span>
                      <span aria-hidden="true">•</span>
                      <span>{c.category}</span>
                      <span aria-hidden="true">•</span>
                      <span>SLA: {c.sla_remaining_hours}h left</span>
                      {c.is_synthetic && (
                        <span className="rounded bg-slate-100 px-1.5 py-0.2 text-[10px] text-slate-700">
                          Synthetic Seed
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                    <button
                      type="button"
                      onClick={() => handleSelectDetail(c.id)}
                      className="text-xs font-bold text-indigo-700 hover:underline"
                    >
                      Inspect &amp; Verify →
                    </button>

                    <button
                      type="button"
                      onClick={() => handleCommunityConfirm(c.id)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-800 hover:bg-indigo-100"
                    >
                      <ThumbsUp className="h-3.5 w-3.5" aria-hidden="true" />
                      Confirm ({c.community_confirmations_count})
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Selected Complaint Verification & Feedback Drawer/Card */}
          {selectedComplaint && (
            <div
              role="region"
              aria-label={`Details for complaint ${selectedComplaint.tracking_code}`}
              className="rounded-2xl border-2 border-indigo-200 bg-white p-6 shadow-md"
            >
              <div className="flex items-start justify-between gap-4">
                <div>
                  <span className="font-mono text-xs font-bold text-indigo-700">
                    {selectedComplaint.tracking_code}
                  </span>
                  <h3 className="text-base font-bold text-slate-900">{selectedComplaint.title}</h3>
                  <p className="mt-1 text-xs text-slate-600">{selectedComplaint.description}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedComplaint(null)}
                  className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200"
                >
                  Close
                </button>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-xl bg-slate-50 p-4 text-xs space-y-1.5 text-slate-800">
                  <div><b>Status:</b> {selectedComplaint.status}</div>
                  <div><b>Department:</b> {selectedComplaint.department_name}</div>
                  <div><b>Ward:</b> {selectedComplaint.ward_name} ({selectedComplaint.location_text})</div>
                  <div><b>Resolution Notes:</b> {selectedComplaint.resolution_notes || "Pending resolution"}</div>
                  {selectedComplaint.resolution_evidence_url && (
                    <a
                      href={resolveApiUrl(selectedComplaint.resolution_evidence_url)}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-block font-bold text-indigo-700 underline"
                    >
                      View Uploaded Resolution Evidence
                    </a>
                  )}
                  {selectedComplaint.cluster && (
                    <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-amber-900">
                      <b>Root-Cause Cluster ({selectedComplaint.cluster.cluster_code}):</b>{" "}
                      {selectedComplaint.cluster.probable_root_cause}
                    </div>
                  )}
                </div>

                <div className="space-y-3">
                  {selectedComplaint.status === "Resolved" && (
                    <div className="rounded-xl border border-slate-200 p-3 space-y-2">
                      <div className="text-xs font-bold text-slate-800">
                        Citizen Resolution Verification
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => handleVerify(selectedComplaint.id, true)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-800"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          Verify &amp; Close
                        </button>
                      </div>
                      <div className="flex gap-2 pt-1">
                        <input
                          type="text"
                          aria-label="Reason for reopening complaint if issue persists"
                          value={reopenReason}
                          onChange={(e) => setReopenReason(e.target.value)}
                          placeholder="Reason if issue persists..."
                          className="flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-900"
                        />
                        <button
                          type="button"
                          onClick={() => handleVerify(selectedComplaint.id, false)}
                          className="inline-flex items-center gap-1 rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-bold text-white hover:bg-rose-800"
                        >
                          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                          Reopen
                        </button>
                      </div>
                    </div>
                  )}

                  <div className="rounded-xl border border-slate-200 p-3 space-y-2">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                      <MessageSquareHeart className="h-4 w-4 text-indigo-700" aria-hidden="true" />
                      Voluntary Resolution Feedback (NLTK Sentiment)
                    </div>
                    <div className="flex items-center gap-2 text-xs" role="group" aria-label="Resolution star rating">
                      <span>Rating:</span>
                      {[1, 2, 3, 4, 5].map((r) => (
                        <button
                          key={r}
                          type="button"
                          aria-label={`Rate ${r} out of 5`}
                          aria-pressed={feedbackRating === r}
                          onClick={() => setFeedbackRating(r)}
                          className={`h-7 w-7 rounded font-bold ${
                            feedbackRating === r
                              ? "bg-indigo-700 text-white"
                              : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                          }`}
                        >
                          {r}
                        </button>
                      ))}
                    </div>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        aria-label="Voluntary resolution feedback comment"
                        value={feedbackComment}
                        onChange={(e) => setFeedbackComment(e.target.value)}
                        placeholder="Share voluntary feedback..."
                        className="flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-900"
                      />
                      <button
                        type="button"
                        onClick={() => handleFeedback(selectedComplaint.id)}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-bold text-white hover:bg-slate-800"
                      >
                        Submit
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
