import React, { useState, useEffect } from "react";
import {
  Clock,
  AlertOctagon,
  Upload,
  CheckCircle,
  BrainCircuit,
  Wrench,
  RefreshCw,
} from "lucide-react";
import { apiRequest } from "../api";

export default function DepartmentPortal({ departments, wards, user, onRequireAuth }) {
  const [selectedDeptId, setSelectedDeptId] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [complaints, setComplaints] = useState([]);
  const [clusters, setClusters] = useState([]);
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");

  // Resolution modal/inline editor
  const [editingId, setEditingId] = useState(null);
  const [newStatus, setNewStatus] = useState("In Progress");
  const [resNotes, setResNotes] = useState("");
  const [evFile, setEvFile] = useState(null);

  // Preventive action proposal
  const [proposeClusterId, setProposeClusterId] = useState("");
  const [actionTitle, setActionTitle] = useState("");
  const [actionDesc, setActionDesc] = useState("");
  const [actionCost, setActionCost] = useState(350000);

  const effectiveDeptId =
    user?.role === "department" && user.department_id
      ? String(user.department_id)
      : selectedDeptId;

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [effectiveDeptId, statusFilter]);

  async function loadData() {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ limit: "40" });
      if (effectiveDeptId !== "All") qs.set("department_id", effectiveDeptId);
      if (statusFilter !== "All") qs.set("status", statusFilter);

      const [cRes, clRes, ovRes] = await Promise.all([
        apiRequest(`/complaints?${qs.toString()}`),
        apiRequest("/clusters"),
        apiRequest("/analytics/overview"),
      ]);
      setComplaints(cRes.items || []);
      const filteredClusters =
        effectiveDeptId === "All"
          ? clRes.items || []
          : (clRes.items || []).filter((cl) => String(cl.department_id) === String(effectiveDeptId));
      setClusters(filteredClusters);
      setOverview(ovRes);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleStatusSave(cid) {
    if (!user || !["department", "admin"].includes(user.role)) {
      onRequireAuth();
      return;
    }
    setError("");
    setMsg("");
    try {
      const fd = new FormData();
      fd.append("status", newStatus);
      if (resNotes) fd.append("resolution_notes", resNotes);
      if (evFile) fd.append("evidence", evFile);

      await apiRequest(`/complaints/${cid}/status`, {
        method: "PATCH",
        body: fd,
      });
      setEditingId(null);
      setResNotes("");
      setEvFile(null);
      setMsg("Complaint status and resolution evidence updated.");
      loadData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRunSlaCheck() {
    if (!user || !["department", "admin"].includes(user.role)) {
      onRequireAuth();
      return;
    }
    setError("");
    setMsg("");
    try {
      const res = await apiRequest("/sla/run-check", { method: "POST" });
      setMsg(
        `SLA Check Complete: ${res.checked_overdue} overdue items checked, ${res.newly_breached} newly breached, ${res.escalated_level_2} escalated to Level 2.`
      );
      loadData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleProposeAction(e) {
    e.preventDefault();
    if (!user || !["department", "admin"].includes(user.role)) {
      onRequireAuth();
      return;
    }
    setError("");
    setMsg("");
    try {
      const targetCluster = clusters.find((c) => String(c.id) === String(proposeClusterId));
      await apiRequest("/actions", {
        method: "POST",
        body: JSON.stringify({
          cluster_id: targetCluster ? targetCluster.id : null,
          ward_id: targetCluster ? targetCluster.ward_id : wards[0]?.id,
          category: targetCluster ? targetCluster.category : "Water Supply",
          department_id:
            effectiveDeptId !== "All"
              ? Number(effectiveDeptId)
              : targetCluster?.department_id || departments[0]?.id,
          title: actionTitle,
          description: actionDesc,
          estimated_cost_inr: Number(actionCost),
        }),
      });
      setActionTitle("");
      setActionDesc("");
      setMsg("Preventive action proposed and queued for Admin approval.");
    } catch (err) {
      setError(err.message);
    }
  }

  const breachedCount = complaints.filter((c) => c.sla_breached).length;
  const escalatedCount = complaints.filter((c) => c.escalation_level > 0).length;

  return (
    <div className="space-y-6">
      {(!user || !["department", "admin"].includes(user.role)) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
          <span>
            <b>Read-Only Preview:</b> Sign in as a Department Nodal Officer or Admin to update statuses, upload resolution evidence, or propose preventive actions.
          </span>
          <button
            type="button"
            onClick={onRequireAuth}
            className="rounded-xl bg-amber-700 px-3 py-1.5 font-bold text-white hover:bg-amber-800"
          >
            Sign In as Officer
          </button>
        </div>
      )}

      {/* Filter & SLA Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label="Filter grievances by department"
            value={effectiveDeptId}
            disabled={user?.role === "department" && Boolean(user.department_id)}
            onChange={(e) => setSelectedDeptId(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800"
          >
            <option value="All">All Civic Departments</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter grievances by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800"
          >
            {["All", "Submitted", "Assigned", "In Progress", "Escalated", "Reopened", "Resolved", "Verified Closed"].map(
              (s) => (
                <option key={s} value={s}>
                  Status: {s}
                </option>
              )
            )}
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-xl bg-rose-50 px-3 py-1.5 text-xs font-bold text-rose-800">
            <AlertOctagon className="h-3.5 w-3.5" aria-hidden="true" />
            SLA Breached (view): {breachedCount}
          </span>
          <span className="inline-flex items-center gap-1 rounded-xl bg-amber-50 px-3 py-1.5 text-xs font-bold text-amber-900">
            <Clock className="h-3.5 w-3.5" aria-hidden="true" />
            Escalated: {escalatedCount}
          </span>
          <button
            type="button"
            onClick={handleRunSlaCheck}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-bold text-white hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Run SLA Escalation Check
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800"
        >
          {error}
        </div>
      )}
      {msg && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900"
        >
          {msg}
        </div>
      )}

      {/* AI Root-Cause Alerts for Department */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="mb-3 flex items-center gap-2">
          <BrainCircuit className="h-5 w-5 text-indigo-700" aria-hidden="true" />
          <h2 className="text-sm font-bold text-slate-900">
            AI Root-Cause Alerts &amp; Recurrence Risk Predictions
          </h2>
        </div>
        {clusters.length === 0 ? (
          <p className="text-xs text-slate-600">No recurring clusters flagged for this department filter.</p>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {clusters.map((cl) => (
              <div key={cl.id} className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-indigo-700">{cl.cluster_code}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                      cl.recurrence_prediction.risk_label === "High"
                        ? "bg-rose-100 text-rose-900"
                        : cl.recurrence_prediction.risk_label === "Medium"
                        ? "bg-amber-100 text-amber-900"
                        : "bg-emerald-100 text-emerald-900"
                    }`}
                  >
                    Predicted Risk: {cl.recurrence_prediction.risk_label} ({cl.recurrence_prediction.risk_pct}%)
                  </span>
                </div>
                <div className="mt-1.5 font-bold text-slate-900">{cl.title}</div>
                <p className="mt-1 text-slate-700">{cl.probable_root_cause}</p>
                <div className="mt-2 flex flex-wrap items-center justify-between text-[11px] text-slate-600">
                  <span>Confirmed Volume: <b>{cl.complaint_count}</b></span>
                  <span>Cluster Confidence: <b>{(cl.confidence_score * 100).toFixed(0)}%</b></span>
                  <span>Status: <b>{cl.status}</b></span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Main Grid: Assigned Queue + Propose Preventive Action */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
          <h2 className="mb-3 text-sm font-bold text-slate-900">
            Assigned Grievance Queue ({complaints.length})
          </h2>
          {loading ? (
            <p className="py-8 text-center text-xs text-slate-600">Loading department queue...</p>
          ) : (
            <div className="space-y-3">
              {complaints.map((c) => (
                <div key={c.id} className="rounded-xl border border-slate-200 p-3.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-indigo-700">{c.tracking_code}</span>
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-semibold text-slate-800">
                        {c.ward_name}
                      </span>
                      {c.sla_breached && (
                        <span className="rounded bg-rose-100 px-2 py-0.5 font-bold text-rose-900">
                          SLA BREACHED (L{c.escalation_level})
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-700">{c.status}</span>
                      <button
                        type="button"
                        aria-expanded={editingId === c.id}
                        onClick={() => {
                          setEditingId(editingId === c.id ? null : c.id);
                          setNewStatus(c.status === "Submitted" ? "In Progress" : c.status);
                          setResNotes(c.resolution_notes || "");
                        }}
                        className="rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-bold text-indigo-800 hover:bg-indigo-100"
                      >
                        Manage / Resolve
                      </button>
                    </div>
                  </div>
                  <div className="mt-1.5 font-bold text-slate-900">{c.title}</div>
                  <p className="mt-0.5 text-slate-600 line-clamp-2">{c.description}</p>

                  {editingId === c.id && (
                    <div className="mt-3 space-y-2 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <select
                          aria-label={`Update status for ${c.tracking_code}`}
                          value={newStatus}
                          onChange={(e) => setNewStatus(e.target.value)}
                          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        >
                          {["Assigned", "In Progress", "Resolved", "Escalated"].map((st) => (
                            <option key={st} value={st}>
                              {st}
                            </option>
                          ))}
                        </select>
                        <label
                          htmlFor={`dept-ev-${c.id}`}
                          className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-700 focus-within:ring-2 focus-within:ring-indigo-600"
                        >
                          <Upload className="h-3.5 w-3.5 text-indigo-700" aria-hidden="true" />
                          <span className="truncate">{evFile ? evFile.name : "Upload Resolution Evidence"}</span>
                          <input
                            id={`dept-ev-${c.id}`}
                            type="file"
                            accept=".png,.jpg,.jpeg,.webp,.pdf,.txt"
                            onChange={(e) => setEvFile(e.target.files?.[0] || null)}
                            className="sr-only"
                          />
                        </label>
                      </div>
                      <textarea
                        rows={2}
                        aria-label={`Field engineer resolution notes for ${c.tracking_code}`}
                        value={resNotes}
                        onChange={(e) => setResNotes(e.target.value)}
                        placeholder="Field engineer inspection notes & corrective work performed..."
                        className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                      />
                      <button
                        type="button"
                        onClick={() => handleStatusSave(c.id)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 font-bold text-white hover:bg-emerald-800"
                      >
                        <CheckCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        Save Update
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Propose Preventive Action + Dept Performance */}
        <div className="space-y-5">
          <form
            onSubmit={handleProposeAction}
            className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
          >
            <div className="flex items-center gap-2">
              <Wrench className="h-4 w-4 text-indigo-700" aria-hidden="true" />
              <h3 className="text-sm font-bold text-slate-900">Propose Preventive Action</h3>
            </div>
            <select
              aria-label="Link preventive action to root-cause cluster"
              value={proposeClusterId}
              onChange={(e) => setProposeClusterId(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs text-slate-900"
            >
              <option value="">Link to Root-Cause Cluster (Optional)</option>
              {clusters.map((cl) => (
                <option key={cl.id} value={cl.id}>
                  {cl.cluster_code} — {cl.title}
                </option>
              ))}
            </select>
            <input
              type="text"
              required
              aria-label="Preventive intervention title"
              value={actionTitle}
              onChange={(e) => setActionTitle(e.target.value)}
              placeholder="Preventive intervention title"
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs text-slate-900"
            />
            <textarea
              rows={3}
              required
              aria-label="Engineering scope and expected repeat reduction"
              value={actionDesc}
              onChange={(e) => setActionDesc(e.target.value)}
              placeholder="Engineering scope & expected repeat reduction..."
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs text-slate-900"
            />
            <div>
              <label htmlFor="dept-action-cost" className="mb-1 block text-[11px] font-semibold text-slate-700">
                Estimated Budget (INR)
              </label>
              <input
                id="dept-action-cost"
                type="number"
                min={0}
                value={actionCost}
                onChange={(e) => setActionCost(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs text-slate-900"
              />
            </div>
            <button
              type="submit"
              className="w-full rounded-xl bg-indigo-700 py-2 text-xs font-bold text-white hover:bg-indigo-800"
            >
              Submit Proposal to Admin
            </button>
          </form>

          {overview && (
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <h3 className="mb-3 text-sm font-bold text-slate-900">Department SLA Scorecard</h3>
              <div className="space-y-2.5 text-xs">
                {overview.department_performance.map((dp) => (
                  <div key={dp.department_id} className="rounded-lg bg-slate-50 p-2.5">
                    <div className="flex justify-between font-bold text-slate-800">
                      <span className="truncate pr-2">{dp.name}</span>
                      <span className="text-indigo-700">{dp.resolution_rate_pct}% resolved</span>
                    </div>
                    <div className="mt-1 flex justify-between text-[11px] text-slate-600">
                      <span>Total: {dp.total}</span>
                      <span>SLA Compliance: {dp.sla_compliance_pct}%</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
