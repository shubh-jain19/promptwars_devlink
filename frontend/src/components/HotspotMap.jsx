import React, { useEffect, useRef } from "react";
import L from "leaflet";

function buildPopupElement(ward) {
  const container = document.createElement("div");
  container.style.fontSize = "12px";
  container.style.lineHeight = "1.4";

  const titleEl = document.createElement("strong");
  titleEl.textContent = `${ward.ward_code} — ${ward.name}`;
  container.appendChild(titleEl);
  container.appendChild(document.createElement("br"));

  container.appendChild(document.createTextNode(`Zone: ${ward.zone}`));
  container.appendChild(document.createElement("br"));

  container.appendChild(document.createTextNode("Total Complaints: "));
  const totalBold = document.createElement("b");
  totalBold.textContent = String(ward.total_complaints);
  container.appendChild(totalBold);
  container.appendChild(document.createTextNode(" | Active: "));
  const activeBold = document.createElement("b");
  activeBold.textContent = String(ward.active_complaints);
  container.appendChild(activeBold);
  container.appendChild(document.createElement("br"));

  container.appendChild(document.createTextNode("SLA Breached: "));
  const breachBold = document.createElement("b");
  breachBold.textContent = String(ward.sla_breached);
  container.appendChild(breachBold);

  if (ward.clusters && ward.clusters.length > 0) {
    container.appendChild(document.createElement("br"));
    const clLabel = document.createElement("strong");
    clLabel.textContent = "Clusters: ";
    container.appendChild(clLabel);
    container.appendChild(
      document.createTextNode(
        ward.clusters.map((c) => `${c.cluster_code} (${c.complaint_count})`).join(", ")
      )
    );
  }
  return container;
}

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

      circle.bindPopup(buildPopupElement(w));
      circle.on("click", () => {
        if (onSelectWard) onSelectWard(w.ward_id);
      });
      circle.addTo(lg);
    });
  }, [hotspots, selectedWardId, lowBandwidth, onSelectWard]);

  if (lowBandwidth) {
    return (
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white p-3">
        <div className="mb-2 text-xs font-semibold text-amber-900">
          Low-Bandwidth Mode: Text Hotspot Matrix (Interactive map tiles disabled to save data)
        </div>
        <table className="w-full text-left text-xs">
          <caption className="sr-only">Ward-wise complaint density and SLA breach summary</caption>
          <thead>
            <tr className="border-b text-slate-600">
              <th scope="col" className="py-1.5">Ward</th>
              <th scope="col" className="py-1.5">Total</th>
              <th scope="col" className="py-1.5">Active</th>
              <th scope="col" className="py-1.5">SLA Breached</th>
            </tr>
          </thead>
          <tbody>
            {hotspots.map((w) => {
              const isSelected = selectedWardId && Number(selectedWardId) === w.ward_id;
              return (
                <tr key={w.ward_id} className="border-b last:border-0 hover:bg-slate-50">
                  <td className="py-1.5 font-medium">
                    <button
                      type="button"
                      aria-pressed={Boolean(isSelected)}
                      onClick={() => onSelectWard && onSelectWard(w.ward_id)}
                      className={`rounded px-1.5 py-0.5 text-left hover:underline ${
                        isSelected ? "bg-indigo-100 font-bold text-indigo-900" : "text-slate-900"
                      }`}
                    >
                      {w.ward_code} {w.name}
                    </button>
                  </td>
                  <td className="py-1.5 font-bold">{w.total_complaints}</td>
                  <td className="py-1.5">{w.active_complaints}</td>
                  <td className="py-1.5 text-rose-700 font-semibold">{w.sla_breached}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="relative">
      <div
        ref={mapRef}
        role="region"
        aria-label="Ward-wise grievance hotspot interactive map"
        className="h-[340px] w-full rounded-xl border border-slate-200"
      />
      <div className="mt-2 flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-red-600" aria-hidden="true" /> Critical Hotspot (90+)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-orange-600" aria-hidden="true" /> High Density (55–89)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-600" aria-hidden="true" /> Elevated (30–54)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-sky-600" aria-hidden="true" /> Normal (&lt;30)
        </span>
      </div>
    </div>
  );
}
