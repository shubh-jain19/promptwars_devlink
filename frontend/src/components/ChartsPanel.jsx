import React from "react";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  Filler,
} from "chart.js";
import { Bar, Line } from "react-chartjs-2";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  Filler
);

export function PreventionComparisonChart({ kpi }) {
  if (!kpi || !kpi.available) return null;

  const data = {
    labels: ["Baseline 30-Day Window", "Post-Intervention 30-Day Window"],
    datasets: [
      {
        label: `${kpi.ward_name} — ${kpi.category} Repeat Complaints`,
        data: [kpi.baseline_repeat_count, kpi.post_repeat_count],
        backgroundColor: ["rgba(220, 38, 38, 0.8)", "rgba(5, 150, 105, 0.85)"],
        borderRadius: 8,
        barThickness: 48,
      },
    ],
  };

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
    },
    scales: {
      y: { beginAtZero: true, grid: { color: "#f1f5f9" } },
      x: { grid: { display: false } },
    },
  };

  return (
    <div
      className="h-52 w-full"
      role="img"
      aria-label={`Pre and post prevention bar chart for ${kpi.ward_name} ${kpi.category}: baseline ${kpi.baseline_repeat_count} vs post-action ${kpi.post_repeat_count} (${kpi.observed_reduction_pct}% reduction)`}
    >
      <Bar data={data} options={options} />
    </div>
  );
}

export function TrendLineChart({ dailyTrend }) {
  const labels = (dailyTrend || []).map((d) => d.date.slice(5));
  const counts = (dailyTrend || []).map((d) => d.count);

  const data = {
    labels,
    datasets: [
      {
        label: "Daily Complaints",
        data: counts,
        borderColor: "#4338ca",
        backgroundColor: "rgba(67, 56, 202, 0.12)",
        fill: true,
        tension: 0.3,
        pointRadius: 2,
      },
    ],
  };

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: {
      y: { beginAtZero: true, grid: { color: "#f1f5f9" } },
      x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
    },
  };

  return (
    <div
      className="h-56 w-full"
      role="img"
      aria-label={`60-day daily complaint volume trend chart across ${labels.length} active days`}
    >
      <Line data={data} options={options} />
    </div>
  );
}

export function CategoryBarChart({ byCategory }) {
  const data = {
    labels: (byCategory || []).map((c) => c.category),
    datasets: [
      {
        label: "Complaints",
        data: (byCategory || []).map((c) => c.count),
        backgroundColor: "#0284c7",
        borderRadius: 6,
      },
    ],
  };

  const options = {
    indexAxis: "y",
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: {
      x: { beginAtZero: true, grid: { color: "#f1f5f9" } },
      y: { grid: { display: false } },
    },
  };

  return (
    <div
      className="h-56 w-full"
      role="img"
      aria-label={`Horizontal bar chart showing complaint volume across ${(byCategory || []).length} civic categories`}
    >
      <Bar data={data} options={options} />
    </div>
  );
}
