import React, { useState, useEffect } from "react";
import {
  Activity,
  Map as MapIcon,
  Brain,
  Cpu,
  ShieldAlert,
  CheckCircle2,
  XCircle,
  Send,
  RefreshCw,
  TrendingDown,
  Info,
} from "lucide-react";
import { apiRequest } from "../api";
import HotspotMap from "./HotspotMap";
import {
  PreventionComparisonChart,
  TrendLineChart,
  CategoryBarChart,
} from "./ChartsPanel";

export default function AdminPortal({ wards, categories, user, lowBandwidth, onRequireAuth }) {
  const [subTab, setSubTab] = useState("overview"); // overview | prevention | innovation | governance
  const [overview, setOverview] = useState(null);
  const [hotspots, setHotspots] = useState([]);
  const [selectedWardId, setSelectedWardId] = useState("All");
  const [selectedCat, setSelectedCat] = useState("All");

  // Prevention KPI (Demo spotlight defaults to Ward 12 Water Supply)
  const [kpiWardId, setKpiWardId] = useState("12");
  const [kpiCat, setKpiCat] = useState("Water Supply");
  const [preventionKpi, setPreventionKpi] = useState(null);

  const [clusters, setClusters] = useState([]);
  const [actions, setActions] = useState([]);

  // Innovation layer state
  const [digitalTwin, setDigitalTwin] = useState(null);
  const [knowledgeGraph, setKnowledgeGraph] = useState(null);
  const [maintenance, setMaintenance] = useState(null);
  const [whatIfParams, setWhatIfParams] = useState({
    ward_id: "7",
    category: "Sanitation & Drainage",
    crew_boost_pct: 25,
    budget_lakhs: 6,
    preventive_upgrade: true,
  });
  const [whatIfResult, setWhatIfResult] = useState(null);
  const [copilotQ, setCopilotQ] = useState("Summarize the Ward 12 water supply prevention KPI and top active root-cause cluster.");
  const [copilotRes, setCopilotRes] = useState(null);

  // Governance state
  const [usersList, setUsersList] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [anomalies, setAnomalies] = useState([]);

  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const w12 = wards.find((w) => w.ward_code === "W-12");
    if (w12) setKpiWardId(String(w12.id));
  }, [wards]);

  useEffect(() => {
    loadOverviewAndHotspots();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCat]);

  useEffect(() => {
    loadPreventionKpi();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kpiWardId, kpiCat]);

  useEffect(() => {
    if (subTab === "prevention") loadClustersAndActions();
    if (subTab === "innovation") loadInnovation();
    if (subTab === "governance" && user?.role === "admin") loadGovernance();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subTab, user]);

  async function loadOverviewAndHotspots() {
    setLoading(true);
    try {
      const qs = selectedCat !== "All" ? `?category=${encodeURIComponent(selectedCat)}` : "";
      const [ov, hs, cl, act] = await Promise.all([
        apiRequest("/analytics/overview"),
        apiRequest(`/analytics/hotspots${qs}`),
        apiRequest("/clusters"),
        apiRequest("/actions"),
      ]);
      setOverview(ov);
      setHotspots(hs.items || []);
      setClusters(cl.items || []);
      setActions(act.items || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function loadPreventionKpi() {
    try {
      const qs = new URLSearchParams();
      if (kpiWardId && kpiWardId !== "All") qs.set("ward_id", kpiWardId);
      if (kpiCat && kpiCat !== "All") qs.set("category", kpiCat);
      const data = await apiRequest(`/analytics/prevention-kpi?${qs.toString()}`);
      setPreventionKpi(data);
    } catch (err) {
      setError(err.message);
    }
  }

  async function loadClustersAndActions() {
    try {
      const [cl, act] = await Promise.all([apiRequest("/clusters"), apiRequest("/actions")]);
      setClusters(cl.items || []);
      setActions(act.items || []);
    } catch (err) {
      setError(err.message);
    }
  }

  async function loadInnovation() {
    try {
      const [dt, kg, pm] = await Promise.all([
        apiRequest("/innovation/digital-twin"),
        apiRequest("/innovation/knowledge-graph"),
        apiRequest("/innovation/predictive-maintenance"),
      ]);
      setDigitalTwin(dt);
      setKnowledgeGraph(kg);
      setMaintenance(pm);
    } catch (err) {
      setError(err.message);
    }
  }

  async function loadGovernance() {
    try {
      const [u, l, a] = await Promise.all([
        apiRequest("/admin/users"),
        apiRequest("/admin/audit-logs"),
        apiRequest("/admin/anomalies"),
      ]);
      setUsersList(u.items || []);
      setAuditLogs(l.items || []);
      setAnomalies(a.items || []);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRecluster() {
    if (!user || !["admin", "department"].includes(user.role)) {
      onRequireAuth();
      return;
    }
    setLoading(true);
    try {
      const res = await apiRequest("/clusters/recompute", { method: "POST" });
      setMsg(`AI Re-Clustering complete: ${res.clusters_processed} clusters analyzed from live PostgreSQL embeddings.`);
      loadClustersAndActions();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleActionDecision(aid, status) {
    if (!user || user.role !== "admin") {
      onRequireAuth();
      return;
    }
    try {
      await apiRequest(`/actions/${aid}/decision`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setMsg(`Preventive Action updated to ${status}.`);
      loadClustersAndActions();
      loadPreventionKpi();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRunWhatIf() {
    try {
      const res = await apiRequest("/innovation/what-if", {
        method: "POST",
        body: JSON.stringify(whatIfParams),
      });
      setWhatIfResult(res);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCopilotAsk(e) {
    e.preventDefault();
    try {
      const res = await apiRequest("/innovation/copilot", {
        method: "POST",
        body: JSON.stringify({ question: copilotQ }),
      });
      setCopilotRes(res);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="space-y-6">
      {/* Admin Sub-Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-3 shadow-xs">
        <div className="flex flex-wrap gap-2">
          {[
            { id: "overview", label: "Command Overview & Hotspots", icon: MapIcon },
            { id: "prevention", label: "Root-Cause, Predictions & Actions", icon: Brain },
            { id: "innovation", label: "Innovation Lab (Simulations & Copilot)", icon: Cpu },
            { id: "governance", label: "RBAC, Anomalies & Audit Logs", icon: ShieldAlert },
          ].map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                onClick={() => setSubTab(tab.id)}
                className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold transition ${
                  subTab === tab.id
                    ? "bg-indigo-700 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {tab.label}
              </button>
            );
          })}
        </div>
        {loading && <span className="text-xs font-medium text-indigo-700">Refreshing DB metrics...</span>}
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          {error}
        </div>
      )}
      {msg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          {msg}
        </div>
      )}

      {/* SUBTAB 1: EXECUTIVE OVERVIEW, PREVENTION KPI & HOTSPOTS */}
      {subTab === "overview" && overview && (
        <div className="space-y-6">
          {/* Top KPI Cards */}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
            {[
              { label: "Total DB Complaints", val: overview.summary.total_complaints, sub: `${overview.summary.synthetic_records} synth / ${overview.summary.live_submitted_records} live` },
              { label: "Active Backlog", val: overview.summary.open_complaints, sub: "Pending resolution" },
              { label: "Resolved / Verified", val: overview.summary.resolved_complaints, sub: "Closed & evidence logged" },
              { label: "SLA Breached", val: overview.summary.sla_breached, sub: "Auto-escalated alerts", tone: "text-rose-700" },
              { label: "Repeat Cluster Rate", val: `${overview.summary.repeat_cluster_rate_pct}%`, sub: "Cluster-linked complaints", tone: "text-indigo-700" },
            ].map((card) => (
              <div key={card.label} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  {card.label}
                </div>
                <div className={`mt-1 text-2xl font-extrabold ${card.tone || "text-slate-900"}`}>
                  {card.val}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">{card.sub}</div>
              </div>
            ))}
          </div>

          {/* KEY KPI: PREVENTION SUCCESS SPOTLIGHT */}
          <div className="rounded-2xl border-2 border-emerald-200 bg-white p-5 shadow-xs">
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
              <div>
                <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 px-3 py-0.5 text-[11px] font-bold text-emerald-900">
                  <TrendingDown className="h-3.5 w-3.5" />
                  KEY KPI — PREVENTION SUCCESS (30-DAY PRE/POST COMPARISON)
                </div>
                <h2 className="mt-2 text-base font-extrabold text-slate-900">
                  {preventionKpi?.available
                    ? `${preventionKpi.action_code}: ${preventionKpi.title}`
                    : "Select a completed preventive action filter"}
                </h2>
              </div>

              <div className="flex flex-wrap gap-2">
                <select
                  value={kpiWardId}
                  onChange={(e) => setKpiWardId(e.target.value)}
                  className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-semibold"
                >
                  <option value="All">All Wards</option>
                  {wards.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.ward_code} {w.name}
                    </option>
                  ))}
                </select>
                <select
                  value={kpiCat}
                  onChange={(e) => setKpiCat(e.target.value)}
                  className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-semibold"
                >
                  <option value="All">All Categories</option>
                  {categories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {preventionKpi?.available ? (
              <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-3">
                <div className="space-y-3 text-xs">
                  <div className="grid grid-cols-3 gap-2">
                    <div className="rounded-xl bg-rose-50 p-3 text-center">
                      <div className="text-[11px] text-rose-700">Baseline (30d)</div>
                      <div className="text-xl font-extrabold text-rose-800">
                        {preventionKpi.baseline_repeat_count}
                      </div>
                    </div>
                    <div className="rounded-xl bg-emerald-50 p-3 text-center">
                      <div className="text-[11px] text-emerald-700">Post-Action (30d)</div>
                      <div className="text-xl font-extrabold text-emerald-800">
                        {preventionKpi.post_repeat_count}
                      </div>
                    </div>
                    <div className="rounded-xl bg-indigo-50 p-3 text-center">
                      <div className="text-[11px] text-indigo-700">Observed Reduction</div>
                      <div className="text-xl font-extrabold text-indigo-800">
                        {preventionKpi.observed_reduction_pct}%
                      </div>
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3 space-y-1 text-[11px] text-slate-600">
                    <div><b>Data Coverage:</b> {preventionKpi.data_coverage}</div>
                    <div><b>Methodology:</b> {preventionKpi.methodology_note}</div>
                  </div>
                </div>
                <div className="lg:col-span-2">
                  <PreventionComparisonChart kpi={preventionKpi} />
                </div>
              </div>
            ) : (
              <p className="mt-4 text-xs text-slate-500">
                No completed preventive intervention exists for this ward/category filter yet. Try Ward 12 (Water Supply) or Ward 11 (Sanitation &amp; Drainage).
              </p>
            )}
          </div>

          {/* Hotspot Map + Charts */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-900">Ward-Wise Grievance Hotspot Map</h3>
                  <p className="text-xs text-slate-500">
                    Click any ward marker to inspect cluster density and SLA breaches
                  </p>
                </div>
                <select
                  value={selectedCat}
                  onChange={(e) => setSelectedCat(e.target.value)}
                  className="rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs"
                >
                  <option value="All">All Categories</option>
                  {categories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <HotspotMap
                hotspots={hotspots}
                selectedWardId={selectedWardId}
                onSelectWard={(id) => setSelectedWardId(String(id))}
                lowBandwidth={lowBandwidth}
              />
            </div>

            <div className="space-y-6">
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <h3 className="mb-3 text-sm font-bold text-slate-900">60-Day Complaint Volume Trend</h3>
                <TrendLineChart dailyTrend={overview.daily_trend} />
              </div>
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <h3 className="mb-3 text-sm font-bold text-slate-900">Complaints by Category</h3>
                <CategoryBarChart byCategory={overview.by_category} />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* SUBTAB 2: ROOT-CAUSE CLUSTERS, RECURRENCE PREDICTIONS & PREVENTIVE ACTIONS */}
      {subTab === "prevention" && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                AI Root-Cause Clusters &amp; Scikit-learn Recurrence Predictions
              </h2>
              <p className="text-xs text-slate-500">
                Confirmed complaint facts are separated from statistical RandomForest recurrence estimates.
              </p>
            </div>
            <button
              onClick={handleRecluster}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-700 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Re-Run Live AI Clustering
            </button>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {clusters.map((cl) => (
              <div key={cl.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs text-xs space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-indigo-700">
                    {cl.cluster_code} • {cl.ward_name}
                  </span>
                  <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-semibold text-slate-700">
                    {cl.status}
                  </span>
                </div>
                <h3 className="text-sm font-bold text-slate-900">{cl.title}</h3>

                <div className="rounded-xl bg-slate-50 p-3">
                  <div className="font-bold text-slate-800">Confirmed Facts &amp; Supporting Evidence</div>
                  <div className="mt-1 text-slate-600">
                    Volume: <b>{cl.complaint_count}</b> complaints • Cluster Confidence:{" "}
                    <b>{(cl.confidence_score * 100).toFixed(1)}%</b>
                  </div>
                  <div className="mt-1 text-slate-600">
                    Top Evidence Phrases:{" "}
                    <b>{(cl.supporting_evidence?.top_phrases || []).join(", ")}</b>
                  </div>
                  <div className="mt-1 text-slate-700">
                    <b>Probable Root Cause:</b> {cl.probable_root_cause}
                  </div>
                </div>

                <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3">
                  <div className="flex items-center justify-between font-bold text-amber-900">
                    <span>MODEL ESTIMATE — Recurrence Risk</span>
                    <span>
                      {cl.recurrence_prediction.risk_label} ({cl.recurrence_prediction.risk_pct}%)
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-amber-800">
                    {cl.recurrence_prediction.disclaimer}
                  </p>
                </div>
              </div>
            ))}
          </div>

          {/* Preventive Actions Approval Queue */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <h3 className="mb-3 text-sm font-bold text-slate-900">
              Preventive Action Approval &amp; Outcome Tracking
            </h3>
            <div className="space-y-3">
              {actions.map((a) => (
                <div
                  key={a.id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 p-4 text-xs"
                >
                  <div className="space-y-1 max-w-2xl">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-indigo-700">{a.action_code}</span>
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-semibold">{a.ward_name}</span>
                      <span className="rounded bg-indigo-50 px-2 py-0.5 font-bold text-indigo-800">
                        {a.status}
                      </span>
                    </div>
                    <div className="text-sm font-bold text-slate-900">{a.title}</div>
                    <p className="text-slate-600">{a.description}</p>
                    <div className="text-[11px] text-slate-500">
                      Est. Cost: ₹{Number(a.estimated_cost_inr).toLocaleString("en-IN")}
                      {a.kpi_30d?.observed_reduction_pct !== null &&
                        a.kpi_30d?.observed_reduction_pct !== undefined && (
                          <span className="ml-3 font-bold text-emerald-700">
                            Observed 30d Reduction: {a.kpi_30d.observed_reduction_pct}% ({a.kpi_30d.baseline_repeat_count} → {a.kpi_30d.post_repeat_count})
                          </span>
                        )}
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    {a.status === "Proposed" && (
                      <>
                        <button
                          onClick={() => handleActionDecision(a.id, "Approved")}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-bold text-white hover:bg-emerald-700"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </button>
                        <button
                          onClick={() => handleActionDecision(a.id, "Rejected")}
                          className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 font-bold text-white hover:bg-rose-700"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject
                        </button>
                      </>
                    )}
                    {a.status === "Approved" && (
                      <button
                        onClick={() => handleActionDecision(a.id, "Completed")}
                        className="inline-flex items-center gap-1 rounded-lg bg-indigo-700 px-3 py-1.5 font-bold text-white hover:bg-indigo-800"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Mark Intervention Completed
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* SUBTAB 3: INNOVATION LAYER (CLEARLY LABELLED SIMULATIONS + DB COPILOT) */}
      {subTab === "innovation" && (
        <div className="space-y-6">
          <div className="flex items-center gap-2 rounded-2xl border border-indigo-200 bg-indigo-50 p-4 text-xs text-indigo-950">
            <Info className="h-4 w-4 shrink-0 text-indigo-700" />
            <span>
              <b>Innovation Layer Disclosure:</b> Digital Twin, What-If Simulator, Knowledge Graph, and Resource Allocation are MVP simulations driven by live PostgreSQL counts and are never presented as confirmed real-world measurements. The AI Copilot queries actual database records.
            </span>
          </div>

          {/* AI Copilot + What-If Simulator */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-900">AI Governance Copilot (DB-Grounded)</h3>
                <span className="rounded bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                  LIVE SQL RETRIEVAL
                </span>
              </div>
              <form onSubmit={handleCopilotAsk} className="flex gap-2">
                <input
                  type="text"
                  value={copilotQ}
                  onChange={(e) => setCopilotQ(e.target.value)}
                  className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs"
                  placeholder="Ask about Ward 12 KPI, SLA breaches, or root causes..."
                />
                <button
                  type="submit"
                  className="inline-flex items-center gap-1 rounded-xl bg-indigo-700 px-4 py-2 text-xs font-bold text-white"
                >
                  <Send className="h-3.5 w-3.5" />
                  Ask
                </button>
              </form>
              {copilotRes && (
                <div className="rounded-xl bg-slate-50 p-3.5 text-xs space-y-2">
                  <p className="leading-relaxed text-slate-800">{copilotRes.answer}</p>
                  {copilotRes.cited_records?.length > 0 && (
                    <div className="border-t border-slate-200 pt-2">
                      <div className="font-bold text-slate-600">Cited Records:</div>
                      {copilotRes.cited_records.map((r) => (
                        <div key={r.tracking_code} className="text-[11px] text-slate-600">
                          • <b>{r.tracking_code}</b> ({r.ward}, {r.status}): {r.title}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-900">What-If Preventive Simulator</h3>
                <span className="rounded bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">
                  SIMULATION
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <select
                  value={whatIfParams.ward_id}
                  onChange={(e) => setWhatIfParams({ ...whatIfParams, ward_id: e.target.value })}
                  className="rounded-xl border border-slate-300 px-2.5 py-2"
                >
                  {wards.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.ward_code} {w.name}
                    </option>
                  ))}
                </select>
                <select
                  value={whatIfParams.category}
                  onChange={(e) => setWhatIfParams({ ...whatIfParams, category: e.target.value })}
                  className="rounded-xl border border-slate-300 px-2.5 py-2"
                >
                  {categories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
                <div>
                  <label className="text-[11px] font-semibold">
                    Crew Boost: +{whatIfParams.crew_boost_pct}%
                  </label>
                  <input
                    type="range"
                    min="0"
                    max="60"
                    value={whatIfParams.crew_boost_pct}
                    onChange={(e) =>
                      setWhatIfParams({ ...whatIfParams, crew_boost_pct: Number(e.target.value) })
                    }
                    className="w-full"
                  />
                </div>
                <div>
                  <label className="text-[11px] font-semibold">
                    Budget: ₹{whatIfParams.budget_lakhs} Lakhs
                  </label>
                  <input
                    type="range"
                    min="1"
                    max="25"
                    value={whatIfParams.budget_lakhs}
                    onChange={(e) =>
                      setWhatIfParams({ ...whatIfParams, budget_lakhs: Number(e.target.value) })
                    }
                    className="w-full"
                  />
                </div>
              </div>
              <button
                onClick={handleRunWhatIf}
                className="w-full rounded-xl bg-slate-900 py-2 text-xs font-bold text-white"
              >
                Run Simulated Impact Projection
              </button>
              {whatIfResult && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs">
                  <div className="font-bold text-amber-900">{whatIfResult.badge}</div>
                  <div className="mt-1 grid grid-cols-3 gap-2 text-center">
                    <div>
                      <div className="text-[10px]">Baseline</div>
                      <div className="font-extrabold">{whatIfResult.baseline_complaints_in_scope}</div>
                    </div>
                    <div>
                      <div className="text-[10px]">Simulated Reduction</div>
                      <div className="font-extrabold text-emerald-700">
                        {whatIfResult.simulated_repeat_reduction_pct}%
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px]">SLA Recovery</div>
                      <div className="font-extrabold">{whatIfResult.simulated_sla_recovery_days}d</div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Digital Twin */}
          {digitalTwin && (
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-900">
                  Virtual Civic Digital Twin — Ward Infrastructure Health
                </h3>
                <span className="rounded bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">
                  {digitalTwin.badge}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
                {digitalTwin.wards.map((w) => (
                  <div
                    key={w.ward_id}
                    className={`rounded-xl border p-3 text-xs ${
                      w.status_band === "Critical Stress"
                        ? "border-rose-200 bg-rose-50/70"
                        : w.status_band === "Elevated"
                        ? "border-amber-200 bg-amber-50/70"
                        : "border-emerald-200 bg-emerald-50/50"
                    }`}
                  >
                    <div className="flex justify-between font-bold">
                      <span>{w.ward_code}</span>
                      <span>{w.simulated_infra_health}% health</span>
                    </div>
                    <div className="font-semibold text-slate-800">{w.name}</div>
                    <div className="mt-1 text-[11px] text-slate-600">
                      Backlog: {w.active_backlog} | Breaches: {w.sla_breaches}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Cross-Department Knowledge Graph & Predictive Maintenance */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {knowledgeGraph && (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-3 flex items-center justify-between">
                  <h3 className="text-sm font-bold text-slate-900">Cross-Department Knowledge Graph</h3>
                  <span className="rounded bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">
                    SIMULATION
                  </span>
                </div>
                <div className="space-y-2 text-xs">
                  {knowledgeGraph.edges
                    .filter((e) => e.relation === "CASCADES_TO")
                    .map((e, i) => {
                      const src = knowledgeGraph.nodes.find((n) => n.id === e.source);
                      const tgt = knowledgeGraph.nodes.find((n) => n.id === e.target);
                      return (
                        <div key={i} className="rounded-xl bg-slate-50 p-2.5">
                          <div className="font-bold text-slate-800">
                            {src?.label} → {tgt?.label}
                          </div>
                          <div className="text-[11px] text-slate-600">{e.reason}</div>
                        </div>
                      );
                    })}
                </div>
              </div>
            )}

            {maintenance && (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-3 flex items-center justify-between">
                  <h3 className="text-sm font-bold text-slate-900">
                    Predictive Maintenance &amp; Crew Reallocation
                  </h3>
                  <span className="rounded bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">
                    SIMULATED RECOMMENDATION
                  </span>
                </div>
                <div className="space-y-2 text-xs">
                  {maintenance.resource_allocations.slice(0, 6).map((ra) => (
                    <div key={ra.department_id} className="flex items-center justify-between rounded-xl bg-slate-50 p-2.5">
                      <div>
                        <div className="font-bold text-slate-800">{ra.department_name}</div>
                        <div className="text-[11px] text-slate-500">Active backlog: {ra.active_backlog}</div>
                      </div>
                      <div className="text-right">
                        <div className="font-bold text-indigo-700">
                          {ra.current_crews} → {ra.recommended_crews} crews
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {ra.shift_delta >= 0 ? `+${ra.shift_delta}` : ra.shift_delta} shift
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* SUBTAB 4: GOVERNANCE, RBAC, ANOMALIES & AUDIT LOGS */}
      {subTab === "governance" && (
        <div className="space-y-6">
          {user?.role !== "admin" ? (
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-center text-xs text-amber-900">
              <p className="font-bold">Admin RBAC Required</p>
              <p className="mt-1">Sign in as Civic Admin Commissioner to view user permissions, non-accusatory anomaly flags, and system audit logs.</p>
              <button
                onClick={onRequireAuth}
                className="mt-3 rounded-xl bg-indigo-700 px-4 py-2 font-bold text-white"
              >
                Sign In as Admin
              </button>
            </div>
          ) : (
            <>
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <h3 className="mb-2 text-sm font-bold text-slate-900">
                  Non-Accusatory Anomaly Review Queue ({anomalies.length})
                </h3>
                <p className="mb-3 text-xs text-slate-500">
                  Submissions are never automatically blocked or accused; velocity/near-duplicate signals are surfaced neutrally for human verification.
                </p>
                <div className="space-y-2 text-xs">
                  {anomalies.map((a) => (
                    <div key={a.id} className="rounded-xl border border-amber-200 bg-amber-50/50 p-3">
                      <div className="font-bold">{a.tracking_code} — {a.title}</div>
                      <div className="text-slate-600">{a.anomaly_reason}</div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                  <h3 className="mb-3 text-sm font-bold text-slate-900">RBAC Users ({usersList.length})</h3>
                  <div className="space-y-2 text-xs">
                    {usersList.map((u) => (
                      <div key={u.id} className="flex items-center justify-between rounded-xl bg-slate-50 p-2.5">
                        <div>
                          <div className="font-bold text-slate-800">{u.full_name}</div>
                          <div className="text-[11px] text-slate-500">{u.email}</div>
                        </div>
                        <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 text-[11px] font-bold uppercase text-indigo-800">
                          {u.role}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                  <h3 className="mb-3 text-sm font-bold text-slate-900">Recent Audit Trail</h3>
                  <div className="max-h-72 space-y-2 overflow-y-auto text-xs">
                    {auditLogs.map((l) => (
                      <div key={l.id} className="rounded-xl border border-slate-100 bg-slate-50 p-2">
                        <div className="flex justify-between font-bold text-slate-800">
                          <span>{l.action}</span>
                          <span className="text-[11px] text-slate-500">{l.actor_role}</span>
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {l.entity_type} #{l.entity_id} • {new Date(l.created_at).toLocaleString()}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
