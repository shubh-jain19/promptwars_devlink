import React, { useEffect, useRef } from "react";
import L from "leaflet";

export default function HotspotMap({ hotspots, selectedWardId, onSelectWard, lowBandwidth }) {
  const mapRef = useRef(null);
  const instanceRef = useRef(null);
  const layerGroupRef = useRef(null);

  useEffect(() => {
    if (lowBandwidth || !mapRef.current || instanceRef.current) return;

    const map = L.map(mapRef.current, {
      center: [28.6139, 77.209],
      zoom: 11,
      scrollWheelZoom: false,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);

    layerGroupRef.current = L.layerGroup().addTo(map);
    instanceRef.current = map;

    return () => {
      map.remove();
      instanceRef.current = null;
      layerGroupRef.current = null;
    };
  }, [lowBandwidth]);

  useEffect(() => {
    if (lowBandwidth || !layerGroupRef.current) return;
    const lg = layerGroupRef.current;
    lg.clearLayers();

    hotspots.forEach((w) => {
      const count = w.total_complaints || 0;
      const color =
        count >= 90 ? "#dc2626" : count >= 55 ? "#ea580c" : count >= 30 ? "#d97706" : "#0284c7";
      const radius = Math.max(10, Math.min(34, 8 + count * 0.22));
      const isSelected = selectedWardId && Number(selectedWardId) === w.ward_id;

      const circle = L.circleMarker([w.latitude, w.longitude], {
        radius,
        color: isSelected ? "#1e1b4b" : color,
        weight: isSelected ? 3 : 1.5,
        fillColor: color,
        fillOpacity: 0.45,
      });

      const clusterText =
        w.clusters && w.clusters.length > 0
          ? `<br/><strong>Clusters:</strong> ${w.clusters.map((c) => `${c.cluster_code} (${c.complaint_count})`).join(", ")}`
          : "";

      circle.bindPopup(
        `<div style="font-size:12px;line-height:1.4">
          <strong>${w.ward_code} — ${w.name}</strong><br/>
          Zone: ${w.zone}<br/>
          Total Complaints: <b>${w.total_complaints}</b> | Active: <b>${w.active_complaints}</b><br/>
          SLA Breached: <b>${w.sla_breached}</b>${clusterText}
        </div>`
      );
      circle.on("click", () => {
        if (onSelectWard) onSelectWard(w.ward_id);
      });
      circle.addTo(lg);
    });
  }, [hotspots, selectedWardId, lowBandwidth, onSelectWard]);

  if (lowBandwidth) {
    return (
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white p-3">
        <div className="mb-2 text-xs font-semibold text-amber-800">
          Low-Bandwidth Mode: Text Hotspot Matrix (Interactive map tiles disabled to save data)
        </div>
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b text-slate-500">
              <th className="py-1.5">Ward</th>
              <th className="py-1.5">Total</th>
              <th className="py-1.5">Active</th>
              <th className="py-1.5">SLA Breached</th>
            </tr>
          </thead>
          <tbody>
            {hotspots.map((w) => (
              <tr
                key={w.ward_id}
                onClick={() => onSelectWard && onSelectWard(w.ward_id)}
                className="cursor-pointer border-b last:border-0 hover:bg-slate-50"
              >
                <td className="py-1.5 font-medium">
                  {w.ward_code} {w.name}
                </td>
                <td className="py-1.5 font-bold">{w.total_complaints}</td>
                <td className="py-1.5">{w.active_complaints}</td>
                <td className="py-1.5 text-rose-700">{w.sla_breached}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="relative">
      <div ref={mapRef} className="h-[340px] w-full rounded-xl border border-slate-200" />
      <div className="mt-2 flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-red-600" /> Critical Hotspot (90+)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-orange-600" /> High Density (55–89)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-600" /> Elevated (30–54)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-sky-600" /> Normal (&lt;30)
        </span>
      </div>
    </div>
  );
}
